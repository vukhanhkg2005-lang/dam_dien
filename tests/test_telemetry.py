import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from src.api import build_app
from src.server import ROOT


class TelemetryTest(unittest.TestCase):
    def test_only_route_templates_and_bounded_agent_metadata_leave_process(self):
        (ROOT / ".local").mkdir(exist_ok=True)
        exporter = InMemorySpanExporter()
        with tempfile.TemporaryDirectory(dir=ROOT / ".local") as tmp:
            app = build_app(path=Path(tmp)/"test.db", exporter=exporter, hourly_usd=0.25)
            with TestClient(app, base_url="http://127.0.0.1:8765") as client:
                trip = client.post("/api/trips",json={"soc":25,"weather":"dry"}).json()
                payload = {"trip_id":trip["id"],"text":"Có bao nhiêu lần sạc? user@example.invalid"}
                self.assertEqual(client.post("/api/ask", json=payload).status_code, 200)
                self.assertEqual(client.get("/api/trips/"+trip["id"]).status_code, 200)
                self.assertEqual(client.get("/bad-address-example").status_code, 404)
                metrics = client.get("/metrics").text
                cookie = client.cookies.get("ev_session")
        spans = exporter.get_finished_spans()
        evidence = metrics + "".join(s.to_json() for s in spans)
        for private in (cookie, trip["id"], "example.invalid", "bad-address", "Còn bao nhiêu"):
            self.assertNotIn(private, evidence)
        self.assertIn("damdien_http_seconds_bucket", metrics)
        self.assertIn("damdien_inference_estimated_usd_total", metrics)
        self.assertIn("damdien_agent_seconds_count", metrics)
        self.assertIn("get_charge_schedule", metrics)
        self.assertTrue(any(s.name == "intent_router_node" and s.parent for s in spans))
        self.assertTrue(any(s.name == "POST /api/ask" for s in spans))
