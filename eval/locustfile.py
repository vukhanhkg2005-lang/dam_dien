"""Single-process loopback load with one isolated session per simulated driver."""
from locust import HttpUser, between, events, task
from locust.exception import StopUser

HOST = "http://127.0.0.1:8765"


@events.quitting.add_listener
def require_full_journeys(environment, **kwargs):
    expected = environment.parsed_options.num_users
    decisions = environment.stats.get("/api/trips/:id/decision", "POST")
    if not expected or decisions.num_requests - decisions.num_failures < expected:
        environment.process_exit_code = 1


class Driver(HttpUser):
    host = HOST
    wait_time = between(1, 3)

    def post(self, route, payload, code, valid):
        name = route.replace(self.path, "/api/trips/:id") if self.path else route
        with self.client.post(route, name=name, json=payload, timeout=10, catch_response=True) as res:
            if res.status_code == code:
                try:
                    body = res.json()
                    if valid(body):
                        return body
                except (ValueError, KeyError, TypeError, AttributeError):
                    pass
            res.failure(f"Contract failure HTTP {res.status_code}")
        raise StopUser()

    def on_start(self):
        if self.client.base_url != HOST:
            raise ValueError("Use the local review stack")
        self.path = None
        trip = self.post("/api/trips", {"vehicle_id": "vf5", "soc": 25, "weather": "dry"}, 201,
                         lambda r: r["state"] == "active" and r["revision"] == 1 and r["id"])
        self.trip = trip["id"]
        self.path = "/api/trips/" + self.trip
        self.post(self.path + "/event", {"revision": 1, "kind": "traffic"}, 200,
                  lambda r: r["state"] == "pending" and r["revision"] == 2)
        self.post(self.path + "/decision", {"revision": 2, "accept": True}, 200,
                  lambda r: r["state"] == "active" and r["revision"] == 3 and r["id"] == self.trip)

    @task
    def ask(self):
        self.post("/api/ask", {"text": "Xe còn đi được bao xa?", "trip_id": self.trip,
                              "revision": 3, "driving_mode": True}, 200,
                  lambda r: 0 < len(r["answer"].split()) <= 24)
