"""Live loopback contract. Creates a synthetic trip in the review instance."""
import time
import unittest

import httpx

URL = "http://127.0.0.1:8765"
PLAN = {"soc": 25, "weather": "dry", "vehicle_id": "vf5", "origin": "start", "destination": "end"}


class LiveStack(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(httpx.Client(base_url=URL, timeout=10, trust_env=False))

    def test_storage_and_map(self):
        self.assertIn("Dặm điện", self.client.get("/").text)
        ready = self.client.get("/readyz").json()
        self.assertEqual(ready["storage"], "postgres")
        self.assertTrue(ready["energy"])
        rows = self.client.get("/api/regions").json()
        p = next(n for n in rows[0]["nodes"] if n["charger_kw"])
        query = dict(lat=p["lat"], lon=p["lon"], radius_m=1)
        nearest = self.client.get("/api/stations/nearby", params=query)
        self.assertEqual(nearest.json()[0]["id"], p["id"])

    def test_signed_celery_snapshot(self):
        for _ in range(15):
            response = self.client.get("/api/places", headers={"Accept-Encoding": "gzip"})
            if response.headers.get("x-catalog-cache") == "hit":
                break
            time.sleep(1)
        self.assertEqual(response.headers.get("x-catalog-cache"), "hit")
        raw = self.client.get("/api/places", headers={"Accept-Encoding": "identity"})
        self.assertTrue(response.json()["stations"])
        self.assertTrue(response.content == raw.content)

    def test_approval_and_manuals(self):
        created = self.client.post("/api/trips", json=PLAN)
        self.assertEqual(created.status_code, 201)
        trip_id = created.json()["id"]
        path = "/api/trips/" + trip_id
        with httpx.Client(base_url=URL, trust_env=False) as stranger:
            self.assertEqual(stranger.get(path).status_code, 404)
        for trim in ("Eco", "Comfort", "thế hệ mới"):
            q = {"text": f"VF 8 {trim} sạc DC tối đa bao nhiêu kW?", "trip_id": trip_id}
            reply = self.client.post("/api/ask", json=q).json()
            if trim == "Eco":
                self.assertEqual(reply["sources"][0]["id"], "vf8-base-peak")
            else:
                self.assertIn("Chưa có tài liệu", reply["answer"])
                self.assertNotIn("sources", reply)
        event = self.client.post(path + "/event", json={"kind": "traffic", "revision": 1})
        self.assertEqual(event.json()["state"], "pending")
        self.assertTrue(self.client.get(path).json() == event.json())
        body = {"revision": 2, "accept": True}
        self.assertEqual(self.client.post(path + "/decision", json=body).json()["revision"], 3)
        self.assertEqual(self.client.post(path + "/decision", json=body).status_code, 409)


if __name__ == "__main__":
    unittest.main(verbosity=2)
