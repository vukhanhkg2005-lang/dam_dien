"""Loopback-only HTTP entry point for the trip agent."""
import argparse
import hashlib
import json
import logging
import re
import secrets
from contextlib import ExitStack
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .openrouter import load_openrouter
from .manuals.search import get_index
from .trips import Problem, Trips, fields
from .routes import Routes
from .vehicles import VEHICLES

ROOT = Path(__file__).resolve().parents[1]
FILES = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
         "/app.css": ("app.css", "text/css")}
for asset in ("garage.js", "garage.css", "explorer.js", "explorer.css",
              "vendor/leaflet/leaflet.js", "vendor/leaflet/leaflet.css"):
    FILES["/" + asset] = (asset, "text/css" if asset.endswith(".css") else "text/javascript")
for car in ("vf3.webp", "vf5.webp", "vf6.webp", "vf7.png", "vf8.png", "vf9.png"):
    FILES["/vehicles/" + car] = ("vehicles/" + car, "image/png" if car.endswith(".png") else "image/webp")
TRIP_ROUTE = re.compile(r"/api/trips/([A-Za-z0-9_-]{24})(?:/(event|decision|charge|charge-preview|risk|risk-preview))?")
SLOT = re.compile(r"[a-zA-Z0-9_-]{1,48}")
LOG = logging.getLogger("ev")


class Server(ThreadingHTTPServer):
    request_queue_size = 128
    daemon_threads = False

    def __init__(self, address, trips, intent_router):
        self.resources = ExitStack()
        self.trips = trips
        self.intent_router = intent_router
        with ExitStack() as setup:
            anchor = setup.enter_context(trips.store.connect())
            # Keep the WAL open between requests to avoid repeated setup and checkpointing.
            anchor.execute("SELECT 1 FROM trips LIMIT 1").fetchone()
            setup.enter_context(trips.agent.keep_open())
            super().__init__(address, Handler)
            self.resources = setup.pop_all()

    def server_close(self):
        try:
            super().server_close()
        finally:
            self.resources.close()


class Handler(BaseHTTPRequestHandler):
    server_version = "DamDien"
    sys_version = ""

    def setup(self):
        super().setup()
        self.connection.settimeout(8)

    def log_message(self, *args):
        pass

    def reply(self, status, body, mime="application/json", cookie=None):
        payload = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; "
                         "connect-src 'self'; img-src 'self' data: https://tile.openstreetmap.org; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        if cookie:
            self.send_header("Set-Cookie", f"ev_session={cookie}; Path=/; HttpOnly; SameSite=Strict")
        self.end_headers()
        self.wfile.write(payload)

    def session(self):
        cookie = SimpleCookie()
        cookie.load(self.headers.get("Cookie", ""))
        entry = cookie.get("ev_session")
        fresh = not entry or not re.fullmatch(r"[A-Za-z0-9_-]{43}", entry.value)
        token = secrets.token_urlsafe(32) if fresh else entry.value
        return hashlib.sha256(token.encode()).hexdigest(), token if fresh else None

    def body(self):
        if self.headers.get_content_type() != "application/json":
            raise Problem(415, "API cần nội dung JSON.")
        raw_length = self.headers.get("Content-Length", "")
        if not raw_length.isascii() or not raw_length.isdigit() or len(raw_length) > 5 or int(raw_length) > 2048:
            raise Problem(413, "Nội dung quá dài hoặc thiếu độ dài.")
        try:
            result = json.loads(self.rfile.read(int(raw_length)).decode("utf-8"))
        except (ValueError, UnicodeError, RecursionError):
            raise Problem(400, "Nội dung JSON không hợp lệ.") from None
        if not isinstance(result, dict):
            raise Problem(400, "API cần một đối tượng JSON.")
        return result

    def handle_api(self):
        host = self.headers.get("Host")
        port = self.server.server_port
        if host not in {f"127.0.0.1:{port}", f"localhost:{port}"}:
            raise Problem(403, "Chỉ chấp nhận truy cập cục bộ.")
        if self.headers.get("Origin") not in (None, f"http://{host}"):
            raise Problem(403, "Nguồn yêu cầu không hợp lệ.")
        if self.command == "GET" and self.path in FILES:
            name, mime = FILES[self.path]
            return self.reply(200, (ROOT / "web" / name).read_bytes(), mime)
        service = self.server.trips
        if self.command == "GET" and self.path in ("/api/vehicles", "/api/regions", "/api/places"):
            public = {"/api/vehicles": [v.public() for v in VEHICLES.values()],
                      "/api/regions": service.routes.catalog, "/api/places": service.routes.places}
            return self.reply(200, public[self.path])
        if self.command == "POST" and self.path == "/api/preview":
            return self.reply(200, service.preview(self.body()))
        owner, cookie = self.session()
        status = 200
        match = TRIP_ROUTE.fullmatch(self.path)
        if self.command == "GET" and self.path == "/api/corridor":
            result = service.corridor
        elif self.command == "GET" and match and not match[2]:
            result = service.get(owner, match[1])
        elif self.command == "POST" and self.path == "/api/trips":
            result = service.create(owner, self.body())
            status = 201
        elif self.command == "POST" and match and match[2]:
            body = self.body()
            previews = {"charge-preview": service.preview_charge, "risk-preview": service.preview_risk}
            if match[2] in previews:
                result = previews[match[2]](owner, match[1], body)
            else:
                result = service.change(owner, match[1], match[2], body)
        elif self.command == "POST" and self.path == "/api/ask":
            body = self.body()
            fields(body, ("text",), ("trip_id", "driving_mode", "revision"))
            question = body["text"]
            if type(question) is not str or not 1 <= len(question.strip()) <= 240:
                raise Problem(400, "Nhập câu hỏi dài từ 1 tới 240 ký tự.")
            if body.get("trip_id") is not None and type(body["trip_id"]) is not str:
                raise Problem(400, "Mã hành trình không hợp lệ.")
            if "driving_mode" in body and type(body["driving_mode"]) is not bool:
                raise Problem(400, "Chế độ lái xe phải là true hoặc false.")
            if "revision" in body and (type(body["revision"]) is not int or not body.get("trip_id")):
                raise Problem(400, "Phiên bản hành trình không hợp lệ.")
            result = service.chat(owner, body.get("trip_id"), question, body.get("driving_mode"),
                                  self.server.intent_router, body.get("revision"))
        else:
            raise Problem(404, "Không tìm thấy tài nguyên.")
        # Log only fixed action categories and result codes.
        action = match[2] if match and match[2] else "request"
        LOG.info("action=%s status=%d", action, status)
        self.reply(status, result, cookie=cookie)

    def dispatch(self):
        try:
            self.handle_api()
        except Problem as problem:
            LOG.info("action=rejected status=%d", problem.status)
            self.reply(problem.status, {"error": str(problem)})
        except (ConnectionError, TimeoutError):
            return
        except Exception:
            LOG.error("action=internal_error status=500")
            self.reply(500, {"error": "Có lỗi nội bộ. Hãy tải lại hành trình."})

    do_GET = dispatch
    do_POST = dispatch


def serve(port, path, *, intent_router=None):
    return Server(("127.0.0.1", port), Trips(path, Routes()), intent_router)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default=8765, type=int)
    parser.add_argument("--slot", default="main", type=str)
    parser.add_argument("--offline", action="store_true", help="disable the remote intent provider")
    args = parser.parse_args()
    if not SLOT.fullmatch(args.slot):
        parser.error("invalid local database slot")
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        index = get_index()
        LOG.info("manuals=%s passages=%d", "hybrid" if index.vectors else "bm25", len(index.chunks))
    except (ValueError, OSError):
        LOG.warning("manuals=unavailable")
    with serve(args.port, ROOT / ".local" / (args.slot + ".sqlite3"),
               intent_router=None if args.offline else load_openrouter(ROOT / ".env")) as server:
        print(f"http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
