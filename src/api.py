"""FastAPI transport for the existing trip service. No public admin or model routes."""
import argparse
from contextlib import ExitStack, asynccontextmanager
import hashlib
import logging
import os
import re
import secrets
from typing import Literal

from fastapi import FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .manuals.search import get_index
from .catalog import CatalogCache, connect
from .model_registry import load_active
from .monitor import Monitor
from .routes import Routes
from .server import ROOT, FILES
from .trip_store import Problem
from .trips import Trips
from .vehicles import VEHICLES

LOG = logging.getLogger("ev")
HEADERS = {
    "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                               "img-src 'self' data: https://tile.openstreetmap.org; frame-ancestors 'none'; "
                               "base-uri 'none'; form-action 'none'",
}


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    def body(self):
        return self.model_dump(exclude_unset=True)


class Plan(Payload):
    soc: float = Field(ge=0, le=100)
    weather: Literal["dry", "rain"]
    origin: str = "start"
    destination: str = "end"
    vehicle_id: str = "reference"
    highway_kmh: int = 100
    ambient_c: float = 25


class Ask(Payload):
    text: str = Field(min_length=1, max_length=240)
    trip_id: str | None = Field(None, pattern=r"^[A-Za-z0-9_-]{24}$")
    revision: int | None = None
    driving_mode: bool | None = None

    @model_validator(mode="after")
    def valid_context(self):
        if (not self.text.strip() or ("revision" in self.model_fields_set and
                (not self.trip_id or self.revision is None)) or
                ("driving_mode" in self.model_fields_set and self.driving_mode is None)):
            raise ValueError("invalid chat context")
        return self


class Revision(Payload):
    revision: int


class Decision(Revision):
    accept: bool


class Incident(Revision):
    kind: Literal["full", "offline", "drain", "traffic", "advance", "outage"]


class Charge(Revision):
    station_id: str
    minutes: int = Field(ge=5, le=120)


class Risk(Revision):
    mode: Literal["fast", "balanced", "cautious"]
    version: str


def session(request: Request, response: Response):
    token = request.cookies.get("ev_session", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        token = secrets.token_urlsafe(32)
        response.set_cookie("ev_session", token, httponly=True, samesite="strict")
    return hashlib.sha256(token.encode()).hexdigest()


def failure(code, message):
    return JSONResponse({"error": message}, status_code=code, headers=HEADERS)


def open_service(stack, path, dsn):
    routes = Routes()
    if dsn:
        from langgraph.checkpoint.postgres import PostgresSaver
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool
        from .pg_store import PgStore
        store = PgStore(dsn)
        stack.callback(store.close)
        # Never reuse a connection holding an approval lock for checkpoint I/O.
        pool = stack.enter_context(ConnectionPool(dsn, min_size=1, max_size=4, timeout=5,
            kwargs={"autocommit": True, "prepare_threshold": None, "row_factory": dict_row, "connect_timeout": 4}))
        saver = PostgresSaver(pool)
        saver.setup()
        store.sync_stations(routes)
        service = Trips(None, routes, checkpointer=saver, store=store)
    else:
        service = Trips(path or ROOT / ".local/phase5/local.sqlite3", routes)
    pair = load_active() if path is None else None
    if pair is not None:
        service.curve, service.scores = pair
    stack.enter_context(service.agent.keep_open())
    return service


def build_app(*, path=None, port=8765, intent_router=None, warm=False, dsn=None, redis_url=None, key=None,
              exporter=None, endpoint=None, hourly_usd=None, internal_metrics=False):
    """An explicit SQLite path isolates tests from all environment-configured services."""
    @asynccontextmanager
    async def lifespan(app):
        with ExitStack() as stack:
            app.state.monitor = Monitor(exporter, endpoint, hourly_usd)
            stack.callback(app.state.monitor.provider.shutdown)
            app.state.service = open_service(stack, path, dsn)
            cache = stack.enter_context(connect(redis_url)) if redis_url else None
            app.state.catalog = CatalogCache(app.state.service.routes.places, cache, key)
            if warm:
                try:
                    index = get_index()
                    LOG.info("manuals=%s passages=%d", "hybrid" if index.vectors else "bm25", len(index.chunks))
                except (ValueError, OSError):
                    LOG.warning("manuals=unavailable")
            yield

    app = FastAPI(title="Dặm điện", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def protect(request: Request, call_next):
        host = request.headers.get("host")
        if (internal_metrics and request.method == "GET" and request.url.path == "/metrics"
                and host == f"api:{port}" and not request.headers.get("origin")):
            return await call_next(request)
        if (host not in {f"127.0.0.1:{port}", f"localhost:{port}"} or
                request.headers.get("origin") not in (None, f"http://{host}")):
            return failure(403, "Chỉ hỗ trợ truy cập từ máy cục bộ.")
        if request.method == "POST":
            if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
                return failure(415, "API cần nội dung JSON.")
            length = request.headers.get("content-length", "")
            if not re.fullmatch("[0-9]{1,5}", length) or int(length) > 2048 or "transfer-encoding" in request.headers:
                return failure(413, "Nội dung quá dài hoặc thiếu độ dài.")
        try:
            result = await app.state.monitor.observe(request, call_next)
        except Exception as exc:
            LOG.error("action=unavailable error=%s", type(exc).__name__)
            return failure(503, "Tạm thời chưa xử lý được yêu cầu.")
        result.headers.update(HEADERS)
        return result

    @app.exception_handler(RequestValidationError)
    async def invalid(request, error):
        return failure(400, "Thông tin gửi lên chưa đúng mẫu.")

    @app.exception_handler(Problem)
    async def domain_error(request, error):
        return failure(error.status, str(error))

    @app.get("/healthz")
    def health():
        return {"status": "ok"}

    @app.get("/metrics")
    def metrics():
        return Response(app.state.monitor.render(), media_type="text/plain; version=0.0.4")

    @app.get("/readyz")
    def ready():
        service = app.state.service
        with service.store.connect() as db:
            db.execute("SELECT 1 FROM trips LIMIT 0")
        return {"status": "ready", "storage": "postgres" if dsn else "sqlite",
                "energy": service.curve.version if service.curve else None}

    @app.get("/api/stations/nearby")
    def nearby(lat: float = Query(ge=-90, le=90), lon: float = Query(ge=-180, le=180),
               radius_m: int = Query(ge=1, le=100000, default=10000)):
        if not dsn:
            raise Problem(503, "Chức năng này cần PostGIS.")
        return app.state.service.store.nearby(lat, lon, radius_m)

    @app.get("/api/vehicles")
    def vehicles():
        return [v.public() for v in VEHICLES.values()]

    @app.get("/api/regions")
    def regions():
        return app.state.service.routes.catalog

    @app.get("/api/places")
    def places(request: Request):
        catalog = app.state.catalog
        payload, status = catalog.raw, "local"
        accepts = request.headers.get("accept-encoding", "").lower().split(",")
        if "gzip" in {coding.strip() for coding in accepts}:
            payload, status = catalog.get()
        headers = {"Vary": "Accept-Encoding", "X-Catalog-Cache": status}
        if status == "hit":
            headers["Content-Encoding"] = "gzip"
        return Response(payload, media_type="application/json", headers=headers)

    @app.get("/api/corridor")
    def corridor():
        return app.state.service.corridor

    @app.post("/api/preview")
    def preview(payload: Plan):
        return app.state.service.preview(payload.body())

    @app.post("/api/trips", status_code=201)
    def create(payload: Plan, request: Request, response: Response):
        return app.state.service.create(session(request, response), payload.body())

    @app.get("/api/trips/{trip_id}")
    def get_trip(trip_id: str, request: Request, response: Response):
        return app.state.service.get(session(request, response), trip_id)

    def register(action, schema):
        def mutate(trip_id: str, payload: schema, request: Request, response: Response):
            service = app.state.service
            owner = session(request, response)
            if action == "charge-preview":
                return service.preview_charge(owner, trip_id, payload.body())
            if action == "risk-preview":
                return service.preview_risk(owner, trip_id, payload.body())
            return service.change(owner, trip_id, action, payload.body())

        app.post("/api/trips/{trip_id}/" + action, name=action)(mutate)

    for action, schema in (("risk", Risk), ("event", Incident), ("charge", Charge),
                           ("charge-preview", Charge), ("risk-preview", Revision), ("decision", Decision)):
        register(action, schema)

    @app.post("/api/ask")
    def ask(payload: Ask, request: Request, response: Response):
        return app.state.service.chat(session(request, response), payload.trip_id, payload.text,
                                      payload.driving_mode, intent_router, payload.revision)

    @app.get("/{asset:path}")
    def static(asset: str):
        if "/" + asset not in FILES:
            raise Problem(404, "Không tìm thấy tài nguyên.")
        name, content = FILES["/" + asset]
        return Response((ROOT / "web" / name).read_bytes(), media_type=content)

    return app


def main():
    import uvicorn
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--remote-intent", action="store_true")
    args = parser.parse_args()
    router = None
    if args.remote_intent:
        from .openrouter import load_openrouter
        router = load_openrouter(ROOT / ".env")
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    container = os.getenv("DAMDIEN_CONTAINER") == "1"
    dsn = os.environ.get("DATABASE_URL")
    if container and not dsn:
        parser.error("PostgreSQL is required for the container profile")
    rate = os.getenv("COMPUTE_USD_HOUR")
    uvicorn.run(build_app(port=args.port, intent_router=router, warm=True, dsn=dsn,
                          endpoint=os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"), internal_metrics=container,
                          hourly_usd=float(rate) if rate else None,
                          redis_url=os.getenv("REDIS_URL"), key=os.getenv("CATALOG_KEY", "").encode()),
                host="0.0.0.0" if container else "127.0.0.1", port=args.port, access_log=False, proxy_headers=False)


if __name__ == "__main__":
    main()
