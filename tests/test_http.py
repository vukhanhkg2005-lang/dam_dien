import concurrent.futures
import http.cookiejar
import json
import logging
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import Mock

from src.server import ROOT, serve


class Client:
    def __init__(self, port):
        self.base = f"http://127.0.0.1:{port}"
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def request(self, path, payload=None, **headers):
        if payload is not None:
            headers.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(self.base + path, headers=headers,
                                     data=None if payload is None else json.dumps(payload).encode())
        try:
            with self.opener.open(req, timeout=8) as response:
                data = response.read()
                return response.status, json.loads(data) if response.headers.get_content_type() == "application/json" else data
        except urllib.error.HTTPError as error:
            with error:
                return error.code, json.load(error)


class HTTPTest(unittest.TestCase):
    def setUp(self):
        local = ROOT / ".local"
        local.mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=local)
        self.addCleanup(tmp.cleanup)
        self.server = serve(0, Path(tmp.name) / "trip.db")
        thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": .02}, daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.client = Client(self.server.server_port)

    def create(self, soc=58):
        status, trip = self.client.request("/api/trips", {"soc": soc, "weather": "dry"})
        self.assertEqual(status, 201, trip)
        return "/api/trips/" + trip["id"], trip

    def test_driving_mode_uses_boolean_remembers_trip_and_returns_verified_facts(self):
        _, trip = self.create()
        question = {"trip_id": trip["id"], "text": "Tổng thời gian chờ và sạc?"}
        for invalid in (None, 1, "true"):
            self.assertEqual(self.client.request("/api/ask", question | {"driving_mode": invalid})[0], 400)
        self.assertEqual(self.client.request("/api/ask", question | {"trip_id": ""})[0], 404)
        status, short = self.client.request("/api/ask", question | {"driving_mode": True})
        total = sum(stop["charge_min"] + stop.get("queue_min", 0) for stop in trip["active"]["stops"])
        self.assertEqual(status, 200)
        self.assertLessEqual(len(short["answer"].split()), 24)
        self.assertIn(f"{total:g} phút", short["answer"])
        self.assertEqual(self.client.request("/api/ask", question), (200, short))
        self.assertNotEqual(self.client.request("/api/ask", question | {"driving_mode": False})[1], short)

    def test_selected_journey_preview_and_persistence(self):
        regions = self.client.request("/api/regions")[1]
        self.assertEqual({r["id"] for r in regions}, {"south", "central", "vungtau", "cantho"})
        vehicles = self.client.request("/api/vehicles")[1]
        self.assertEqual({v["id"] for v in vehicles}, {"vf3", "vf5", "vf6", "vf7", "vf8", "vf9"})
        for asset in ("vf3.webp", "vf7.png", "vf8.png", "vf9.png"):
            self.assertEqual(self.client.request("/vehicles/" + asset)[0], 200)
        body = dict(origin="hoian", destination="danang", vehicle_id="vf5", soc=58, weather="dry")
        status, preview = self.client.request("/api/preview", body)
        self.assertEqual(status, 200)
        self.assertEqual(preview["distance_km"], 29.6)
        self.assertEqual([preview["nodes"][i]["id"] for i in (0, -1)], ["hoian", "danang"])
        self.assertGreater(preview["range_km"], preview["distance_km"])
        status, trip = self.client.request("/api/trips", body)
        self.assertEqual(status, 201)
        stored = self.client.request("/api/trips/" + trip["id"])[1]
        for key in ("origin", "destination", "vehicle_id"):
            self.assertEqual(stored[key], body[key])
        self.assertGreaterEqual(stored["active"]["min_soc"], 10)
        self.assertEqual(self.client.request("/api/preview", body | {"destination": "end"})[0], 400)

    def test_chat_offer_requires_separate_review_and_owner_approval(self):
        trip = self.client.request("/api/trips", dict(origin="start", destination="end",
                                                       vehicle_id="vf5", soc=25, weather="dry"))[1]
        path = "/api/trips/" + trip["id"]
        def ask(text, **options):
            return self.client.request("/api/ask", {"trip_id": trip["id"], "text": text, **options})

        for text in ("Thử sạc 10 phút", "Thế còn 25 phút?", "Chọn phương án nhanh hơn"):
            status, result = ask(text)
            self.assertEqual(status, 200, result)
        offer = result["review"]
        self.assertEqual(offer["edit"], {"station_id": "thaodien", "minutes": 25, "revision": 1})
        self.assertGreaterEqual(offer["next_soc"], 10)
        self.assertEqual(self.client.request(path)[1], trip)
        self.assertEqual(ask("Sạc thử 10 phút", revision=0)[0], 409)
        self.assertNotIn("review", ask("Sạc thử 10 phút", driving_mode=True)[1])
        self.assertEqual(ask("Có", tool_calls=[{"name": "commit_plan"}])[0], 400)
        self.assertEqual(self.client.request(path)[1], trip)
        pending = self.client.request(path + "/charge", offer["edit"])[1]
        self.assertEqual(pending["state"], "pending")
        self.assertNotIn("review", ask("Chọn phương án nhanh hơn")[1])
        self.assertEqual(self.client.request(path)[1], pending)
        self.assertEqual(self.client.request(path + "/charge", offer["edit"])[0], 409)
        accepted = self.client.request(path + "/decision", {"revision": 2, "accept": True})[1]
        self.assertEqual(accepted["active"]["stops"][0]["charge_min"], 25)

    def test_chat_keeps_simulated_incident_out_of_the_approved_plan(self):
        path, trip = self.create()
        old = trip["active"]["stops"][0]["name"]
        for text in (f"Nếu trạm {old} hỏng thì đi đâu?", "Giả sử trạm tới đầy, đi đâu tiếp?"):
            status, result = self.client.request("/api/ask", {"text": text, "trip_id": trip["id"]})
            self.assertEqual(status, 200)
            self.assertIn("Mô phỏng", result["answer"])
            self.assertNotIn(old, result["answer"])
            self.assertEqual(self.client.request(path)[1], trip)
        outage = self.client.request("/api/ask", {"text": "Nếu mất kết nối trạm sạc?", "trip_id": trip["id"]})
        self.assertIn("10%", outage[1]["answer"])
        self.assertNotIn("review", outage[1])

    def test_cantho_trip_is_selectable_from_public_catalog(self):
        region = next(r for r in self.client.request("/api/regions")[1] if r["id"] == "cantho")
        origin, destination = region["nodes"][0]["id"], region["nodes"][-1]["id"]
        body = dict(origin=origin, destination=destination, vehicle_id="vf6", soc=95, weather="dry")
        status, preview = self.client.request("/api/preview", body)
        self.assertEqual(status, 200, preview)
        self.assertGreater(preview["distance_km"], 130)
        self.assertEqual(preview["highway_km"], 0)  # OSRM snapshot follows QL1 through the selected town centers.
        self.assertEqual([preview["nodes"][i]["id"] for i in (0, -1)], [origin, destination])
        status, trip = self.client.request("/api/trips", body)
        self.assertEqual(status, 201, trip)
        self.assertEqual(trip["state"], "active")
        self.assertGreaterEqual(trip["active"]["min_soc"], 10)

    def test_approval_replay_and_arrival(self):
        path, trip = self.create()
        old_stop = trip["active"]["stops"][0]["id"]
        status, pending = self.client.request(path + "/event", {"kind": "full", "revision": 1})
        self.assertEqual(status, 200, pending)
        self.assertEqual(pending["state"], "pending")
        self.assertIsNone(pending["active"])
        self.assertNotIn(old_stop, [s["id"] for s in pending["proposal"]["stops"]])
        self.assertEqual(self.client.request(path)[1], pending)
        self.assertEqual(self.client.request(path + "/event", {"revision": 2, "kind": "advance"})[0], 409)
        def accept():
            return self.client.request(path + "/decision", {"revision": 2, "accept": True})
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            a, b = [f.result() for f in [pool.submit(accept), pool.submit(accept)]]
        self.assertEqual(sorted([a[0], b[0]]), [200, 409])
        trip = self.client.request(path)[1]
        for _ in range(len(trip["active"]["legs"])):
            self.assertGreaterEqual(trip["active"]["min_soc"], 10)
            status, trip = self.client.request(path + "/event", {"revision": trip["revision"], "kind": "advance"})
            self.assertEqual(status, 200, trip)
        self.assertEqual(trip["state"], "completed")
        self.assertEqual(trip["checkpoint"], "end")
        self.assertGreaterEqual(trip["soc"], 10)

    def test_rejection_and_unsafe_fallback(self):
        path, trip = self.create()
        status, pending = self.client.request(path + "/event", {"revision": 1, "kind": "traffic"})
        self.assertEqual(pending["state"], "pending")
        status, blocked = self.client.request(path + "/decision", {"revision": 2, "accept": False})
        self.assertEqual(blocked["state"], "blocked")
        self.assertIsNone(blocked["active"])
        path, _ = self.create()
        _, blocked = self.client.request(path + "/event", {"revision": 1, "kind": "outage"})
        self.assertEqual(blocked["state"], "blocked")
        self.assertIsNone(blocked["proposal"])
        self.assertEqual(self.create(9)[1]["state"], "blocked")

    def test_origin_owner_input_and_privacy(self):
        path, trip = self.create()
        stranger = Client(self.server.server_port)
        self.assertEqual(stranger.request(path)[0], 404)
        self.assertEqual(stranger.request(path + "/event", {"revision": 1, "kind": "drain"})[0], 404)
        self.assertEqual(stranger.request("/api/ask", {"trip_id": trip["id"], "text": "Pin?"})[0], 404)
        self.assertEqual(self.client.request("/api/corridor", Origin="https://example.org")[0], 403)
        self.assertEqual(self.client.request("/api/corridor", Host="example.org")[0], 403)
        self.assertEqual(self.client.request("/.local/main.sqlite3")[0], 404)
        self.assertEqual(self.client.request("/.env")[0], 404)
        self.assertEqual(self.client.request("/api/trips", {"soc": True, "weather": "rain"})[0], 400)
        self.assertEqual(self.client.request("/api/trips", {"soc": 50, "weather": "dry", "owner": "x"})[0], 400)
        question = "Email synthetic@example.invalid, pin còn bao nhiêu?"
        with self.assertLogs("ev", logging.INFO) as captured:
            status, reply = self.client.request("/api/ask", {"trip_id": trip["id"], "text": question})
        self.assertEqual(status, 200)
        self.assertLessEqual(len(reply["answer"]), 160)
        self.assertNotIn("synthetic", "".join(captured.output))
        self.assertNotIn(trip["id"], "".join(captured.output))
        for asset in ("/", "/app.js", "/app.css"):
            self.assertEqual(self.client.request(asset)[0], 200)

    def test_ask_calls_router_after_session_check_and_uses_planner_facts(self):
        _, trip = self.create()
        self.server.intent_router = Mock(return_value="energy")
        question = {"trip_id": trip["id"], "text": "Mưa thì tới trạm còn bao nhiêu pin?"}
        foreign = Client(self.server.server_port)
        self.assertEqual(foreign.request("/api/ask", question)[0], 404)
        self.server.intent_router.assert_not_called()
        status, reply = self.client.request("/api/ask", question)
        self.assertEqual(status, 200)
        self.server.intent_router.assert_called_once()
        self.assertIn("58%", reply["answer"])
        self.assertLessEqual(len(reply["answer"]), 160)

    def test_new_event_supersedes_unapproved_proposal(self):
        path, _ = self.create()
        _, first = self.client.request(path + "/event", {"revision": 1, "kind": "drain"})
        self.assertEqual(first["soc"], 47)
        self.assertEqual(first["state"], "pending")
        _, newer = self.client.request(path + "/event", {"revision": 2, "kind": "offline"})
        self.assertIsNone(newer["active"])
        self.assertEqual(newer["revision"], 3)
        self.assertEqual(self.client.request(path + "/decision", {"revision": 2, "accept": True})[0], 409)

    def test_safe_direct_fallback_from_achieved_checkpoint(self):
        path, _ = self.create()
        _, moved = self.client.request(path + "/event", {"revision": 1, "kind": "advance"})
        _, fallback = self.client.request(path + "/event", {"revision": 2, "kind": "outage"})
        self.assertEqual(fallback["state"], "pending")
        self.assertFalse(fallback["feed_available"])
        self.assertEqual(fallback["proposal"]["legs"][0]["from_id"], moved["checkpoint"])
        self.assertEqual(fallback["proposal"]["stops"], [])

    def test_manual_nonfinal_charge_requires_approval_and_can_add_station(self):
        body = dict(origin="start", destination="end", vehicle_id="vf5", soc=25, weather="dry")
        status, trip = self.client.request("/api/trips", body)
        self.assertEqual(status, 201)
        self.assertEqual([s["id"] for s in trip["active"]["stops"]], ["thaodien", "longkhanh"])
        path = "/api/trips/" + trip["id"]
        edit = {"revision": 1, "station_id": "thaodien", "minutes": 10}
        status, estimate = self.client.request(path + "/charge-preview", edit)
        self.assertEqual(status, 200, estimate)
        self.assertTrue(estimate["safe"])
        self.assertGreater(estimate["gain_soc"], 0)
        self.assertGreater(estimate["gain_km"], 0)
        self.assertIn("longthanh", estimate["added_stations"])
        self.assertEqual(estimate["previous_next"]["id"], "longkhanh")
        self.assertFalse(estimate["previous_next_reachable"])
        self.assertEqual(estimate["next_point"]["id"], "longthanh")
        self.assertTrue(estimate["next_point"]["simulated"])
        self.assertGreaterEqual(estimate["next_point"]["arrival_soc"], 10)
        self.assertAlmostEqual(estimate["time_delta_min"],
                               estimate["proposed_total_min"] - trip["active"]["total_min"], places=1)
        self.assertEqual(self.client.request(path)[1], trip)
        suggested = self.client.request(path + "/charge-preview", edit | {"minutes": 34})[1]["activity"]
        self.assertGreaterEqual(suggested["spare_min"], 0)
        self.assertEqual(suggested["total_min"] + suggested["spare_min"], 34)
        self.assertEqual(estimate["activity"]["name"], "WinMart")
        self.assertEqual(estimate["activity"]["spare_min"], 0)
        self.assertIsNone(self.client.request(path + "/charge-preview", edit | {"minutes": 5})[1]["activity"])
        status, pending = self.client.request(path + "/charge", edit)
        self.assertEqual(status, 200, pending)
        self.assertEqual(pending["state"], "pending")
        self.assertIsNone(pending["active"])
        self.assertEqual(pending["proposal"]["stops"][0]["charge_min"], 10)
        question = {"trip_id": trip["id"], "text": "Tôi nên làm gì trong lúc sạc?"}
        reply = self.client.request("/api/ask", question)[1]["answer"]
        self.assertIn("Phương án mới", reply)
        self.assertIn("WinMart", reply)
        self.assertIn("10 phút, dư 0 phút", reply)
        self.assertEqual(self.client.request(path + "/decision", {"revision": 2, "accept": True})[1]["state"], "active")

    def test_keep_approved_plan_after_trying_charge_change(self):
        body = dict(origin="start", destination="end", vehicle_id="vf5", soc=25, weather="dry")
        trip = self.client.request("/api/trips", body)[1]
        path = "/api/trips/" + trip["id"]
        _, pending = self.client.request(path + "/charge",
                                         {"revision": 1, "station_id": "thaodien", "minutes": 10})
        self.assertEqual(self.client.request(path)[1], pending)
        status, kept = self.client.request(path + "/decision", {"revision": 2, "accept": False})
        self.assertEqual(status, 200, kept)
        self.assertEqual(kept["state"], "active")
        self.assertEqual(kept["active"], trip["active"])
        self.assertIsNone(kept["proposal"])

    def test_incident_during_charge_review_invalidates_old_plan(self):
        body = dict(origin="start", destination="end", vehicle_id="vf5", soc=25, weather="dry")
        for kind in ("offline", "drain"):
            with self.subTest(kind=kind):
                trip = self.client.request("/api/trips", body)[1]
                path = "/api/trips/" + trip["id"]
                self.client.request(path + "/charge", {"revision": 1, "station_id": "thaodien", "minutes": 10})
                status, latest = self.client.request(path + "/event", {"revision": 2, "kind": kind})
                self.assertEqual(status, 200, latest)
                self.assertIsNone(latest["active"])
                self.assertNotIn("previous_plan", latest)
                self.assertEqual(self.client.request(path + "/decision", {"revision": 2, "accept": False})[0], 409)
                if latest["state"] == "pending":
                    self.assertGreaterEqual(latest["proposal"]["min_soc"], 10)
                    _, rejected = self.client.request(path + "/decision", {"revision": 3, "accept": False})
                    self.assertEqual(rejected["state"], "blocked")
                    self.assertIsNone(rejected["active"])
                else:
                    self.assertEqual(latest["state"], "blocked")

    def test_charge_edit_rejects_stale_foreign_or_last_stop(self):
        body = dict(origin="start", destination="end", vehicle_id="vf5", soc=25, weather="dry")
        trip = self.client.request("/api/trips", body)[1]
        path = "/api/trips/" + trip["id"]
        foreign = Client(self.server.server_port)
        edit = {"revision": 1, "station_id": "thaodien", "minutes": 10}
        self.assertEqual(foreign.request(path + "/charge-preview", edit)[0], 404)
        self.assertEqual(self.client.request(path + "/charge-preview", edit | {"minutes": 4})[0], 400)
        self.assertEqual(self.client.request(path + "/charge-preview", edit | {"station_id": "longkhanh"})[0], 409)
        self.assertEqual(self.client.request(path + "/charge-preview", edit | {"revision": 0})[0], 409)

    def test_second_charge_edit_preserves_first_approved_duration(self):
        body = dict(origin="start", destination="end", vehicle_id="vf5", soc=25, weather="dry")
        trip = self.client.request("/api/trips", body)[1]
        path = "/api/trips/" + trip["id"]
        first = {"revision": 1, "station_id": "thaodien", "minutes": 5}
        pending = self.client.request(path + "/charge", first)[1]
        active = self.client.request(path + "/decision", {"revision": pending["revision"], "accept": True})[1]
        self.assertEqual([s["id"] for s in active["active"]["stops"]], ["thaodien", "thuduc", "longkhanh"])
        second = {"revision": active["revision"], "station_id": "thuduc", "minutes": 10}
        status, preview = self.client.request(path + "/charge-preview", second)
        self.assertEqual(status, 200, preview)
        self.assertTrue(preview["safe"])
        self.assertEqual(preview["plan"]["charge_overrides"], {"thaodien": 5, "thuduc": 10})
        self.assertEqual([(s["id"], s["charge_min"]) for s in preview["plan"]["stops"][:2]],
                         [("thaodien", 5), ("thuduc", 10)])
        advanced = self.client.request(path + "/event", {"revision": active["revision"], "kind": "advance"})[1]
        status, preview = self.client.request(path + "/charge-preview", second | {"revision": advanced["revision"]})
        self.assertEqual(status, 200, preview)
        self.assertEqual(preview["plan"]["charge_overrides"], {"thuduc": 10})
