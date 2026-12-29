import tempfile
import os
from uuid import uuid4
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from src.api import build_app
from src.server import ROOT


class ApiTest(unittest.TestCase):
    def setUp(self):
        (ROOT / ".local").mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=ROOT / ".local")
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test.sqlite3"
        self.client = self.open_client()

    def open_client(self):
        return self.enterContext(TestClient(build_app(path=self.path), base_url="http://127.0.0.1:8765"))

    def create(self):
        data = {"soc": 25, "weather": "dry", "origin": "start", "destination": "end", "vehicle_id": "vf5"}
        self.assertEqual(self.client.post("/api/preview", json=data).status_code, 200)
        response = self.client.post("/api/trips", json=data)
        self.assertEqual(response.status_code, 201)
        self.assertIn("httponly", response.headers["set-cookie"].lower())
        return "/api/trips/" + response.json()["id"]

    def test_owner_and_durable_hitl(self):
        path = self.create()
        other = self.open_client()
        self.assertEqual(other.get(path).status_code, 404)
        self.assertEqual(self.client.get(path).json()["revision"], 1)
        result = self.client.post(path + "/event", json=dict(kind="traffic", revision=1))
        self.assertEqual(result.json()["state"], "pending")
        answer = self.client.post(path + "/decision", json=dict(revision=2, accept="true"))
        self.assertEqual(answer.status_code, 400)
        decision = dict(revision=2, accept=True)
        self.assertEqual(other.post(path + "/decision", json=decision).status_code, 404)
        other.cookies.update(self.client.cookies)
        self.assertEqual(other.post(path + "/decision", json=decision).json()["revision"], 3)
        self.assertEqual(self.client.post(path + "/decision", json=decision).status_code, 409)

    def test_edge_guards_and_static_assets(self):
        self.assertEqual(self.client.get("/healthz").status_code, 200)
        self.assertEqual(self.client.get("/readyz").status_code, 200)
        for path in ("/", "/app.js", "/api/places", "/api/regions", "/api/vehicles", "/api/corridor"):
            reply = self.client.get(path)
            self.assertEqual(reply.status_code, 200)
            self.assertIn("content-security-policy", reply.headers)
        self.assertEqual(self.client.get("/.env").status_code, 404)
        self.assertEqual(self.client.get("/", headers={"origin":"http://evil.invalid"}).status_code, 403)
        self.assertEqual(self.client.get("/", headers={"host":"bad.invalid"}).status_code, 403)
        self.assertEqual(self.client.post("/api/ask", content="text").status_code, 415)
        self.assertEqual(self.client.post("/api/ask", json={"text":"x"*2200}).status_code, 413)
        for data in ({"text":"x", "driving_mode":1}, {"text":"x","revision":1},
                     {"owner":"secret", "text":"email@secret.example"}, {"text":"  "}):
            r = self.client.post("/api/ask", json=data)
            self.assertEqual(r.status_code, 400)
            self.assertNotIn("secret", r.text)
        for soc in (True, "24", 101, -1):
            self.assertEqual(self.client.post("/api/trips",json={"soc":soc,"weather":"dry"}).status_code,400)

    def test_ask_and_drafts(self):
        path = self.create()
        payload = dict(trip_id=path.split("/")[-1], text="VF 8 Comfort sạc DC tối đa bao nhiêu kW?")
        self.assertIn("Chưa có tài liệu", self.client.post("/api/ask", json=payload).json()["answer"])
        payload.update(text="Sạc ở Thảo Điền 10 phút thì sao?")
        draft = self.client.post("/api/ask", json=payload).json()["review"]["edit"]
        self.assertEqual(self.client.post(path + "/charge-preview",json=draft).status_code, 200)
        self.assertEqual(self.client.post(path + "/risk-preview", json={"revision":1}).status_code, 200)
        self.assertEqual(self.client.post(path + "/charge", json=draft).json()["state"], "pending")


@unittest.skipUnless(os.getenv("TEST_DATABASE_URL"), "PostgreSQL integration")
class PgApiTest(unittest.TestCase):
    def test_api_restart_resume_and_spatial_query(self):
        import psycopg
        from psycopg import sql
        from psycopg.conninfo import make_conninfo
        dsn = os.environ["TEST_DATABASE_URL"]
        schema = "test_" + uuid4().hex
        db = self.enterContext(psycopg.connect(dsn, autocommit=True))
        db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        self.addCleanup(db.execute, sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
        scoped = make_conninfo(dsn, options=f"-csearch_path={schema},public")
        def start():
            return TestClient(build_app(dsn=scoped), base_url="http://127.0.0.1:8765")
        with start() as client:
            self.assertEqual(client.get("/readyz").json()["storage"], "postgres")
            t = client.post("/api/trips", json={"soc":58,"weather":"dry"}).json()
            path = "/api/trips/" + t["id"]
            pending = client.post(path+"/event",json={"revision":1,"kind":"full"}).json()
            self.assertEqual(pending["state"], "pending")
            cookies = dict(client.cookies)
        with start() as client:
            self.assertEqual(client.get(path).status_code, 404)
            client.cookies.update(cookies)
            self.assertEqual(client.get(path).json(), pending)
            r = client.post(path+"/decision", json={"revision":2,"accept":True})
            self.assertEqual(r.json()["revision"], 3)
            point = next(n for n in client.get("/api/regions").json()[0]["nodes"] if n["charger_kw"])
            result = client.get("/api/stations/nearby", params={"lat":point["lat"],"lon":point["lon"],"radius_m":1})
            self.assertEqual(result.json()[0]["id"], point["id"])
