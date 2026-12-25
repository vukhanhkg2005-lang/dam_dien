import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from eval.workflows import local_server
from src.agent.safety import validate_plan
from src.highway import load_model
from src.planner import estimate_segments
from src.routes import Routes
from src.server import ROOT
from src.trips import Trips, Problem
from src.vehicles import VEHICLES
from tests.test_http import Client


class HighwayTripTest(unittest.TestCase):
    def setUp(self):
        (ROOT / ".local").mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=ROOT / ".local")
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "energy.sqlite3"
        self.routes = Routes()
        self.service = Trips(self.db, self.routes)
        self.body = dict(origin="start", destination="end", vehicle_id="vf5", soc=58, weather="dry")

    def test_forecast_can_only_raise_budget_on_expressway_segments(self):
        service = self.service
        base = service.preview(self.body)
        slow, normal, fast = [service.preview(dict(self.body, highway_kmh=v)) for v in (80, 100, 120)]
        self.assertLess(slow["highway"]["rate"], normal["highway"]["rate"])
        self.assertEqual(slow["range_km"], base["range_km"])
        self.assertEqual(normal["rate"], base["rate"])
        self.assertLess(fast["range_km"], normal["range_km"])
        self.assertGreater(fast["highway"]["kwh"], normal["highway"]["kwh"])
        self.assertEqual(fast["highway"]["km"], fast["highway_km"])
        trip = service.create("owner", dict(self.body, highway_kmh=120))
        self.assertEqual(fast["highway"], trip["highway"])
        vehicle = service.vehicle_for(trip)
        self.assertGreater(vehicle.highway_kwh_100km, VEHICLES["vf5"].highway_kwh_100km)
        nodes = service.route_for(trip)["nodes"]
        old = estimate_segments(nodes, "dry", False, VEHICLES["vf5"])[0]
        new = estimate_segments(nodes, "dry", False, vehicle)[0]
        for i, node in enumerate(nodes[1:], 1):
            self.assertGreaterEqual(new[i]-new[i-1], old[i]-old[i-1])
            if not node["highway_km"]:
                self.assertEqual(new[i]-new[i-1], old[i]-old[i-1])
        self.assertIsNone(validate_plan(service.route_for(trip), vehicle, trip, trip["active"]))
        self.assertIsNotNone(validate_plan(service.route_for(trip), VEHICLES["vf5"], trip, trip["active"]))

    def test_replanning_and_restart_use_the_pinned_energy_budget(self):
        trip = self.service.create("owner", dict(self.body, highway_kmh=115, ambient_c=10))
        pending = self.service.change("owner", trip["id"], "event", {"kind": "traffic", "revision": 1})
        self.assertEqual(pending["state"], "pending")
        with patch("src.trips.load_model", side_effect=ValueError):
            restarted = Trips(self.db, self.routes)
        restored = restarted.change("owner", trip["id"], "decision", {"accept": True, "revision": 2})
        self.assertEqual(restored["highway"], trip["highway"])
        self.assertEqual(restored["active"], pending["proposal"])
        self.assertGreaterEqual(restored["active"]["min_soc"], 10)
        self.assertFalse(restarted.preview(self.body)["ml_available"])
        with self.assertRaises(Problem) as missing:
            restarted.create("owner", dict(self.body, highway_kmh=120))
        self.assertEqual(missing.exception.status, 503)

    def test_api_validates_inputs_and_skips_non_highway_routes(self):
        with local_server(self.db) as server:
            client = Client(server.server_port)
            for invalid in ({"highway_kmh": True}, {"highway_kmh": 75}, {"highway_kmh": 121},
                            {"highway_kmh": 120, "vehicle_id": "vf3"}, {"ambient_c": 7},
                            {"highway_kmh": 90, "ambient_c": 55}, {"highway": {"rate": 1}}):
                for path in ("/api/preview", "/api/trips"):
                    self.assertEqual(client.request(path, self.body | invalid)[0], 400)
            plain = dict(self.body, origin="danang", destination="hoian")
            before = client.request("/api/preview", plain)[1]
            after = client.request("/api/preview", dict(plain, highway_kmh=120))[1]
            self.assertEqual(before["highway_km"], 0)
            self.assertEqual(before, after)
            status, reply = client.request("/api/preview", dict(self.body, vehicle_id="vf8", highway_kmh=120))
            self.assertEqual(status, 200)
            self.assertEqual(reply["highway"]["version"], load_model().version)
            self.assertEqual(reply["highway"]["reference_rate"], 26.55)
