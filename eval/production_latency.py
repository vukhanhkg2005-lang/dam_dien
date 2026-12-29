"""Sequential FastAPI control at nominal load. Locust measures concurrent bursts separately."""
import json
import time

import httpx

from production_smoke import URL, PLAN


def run():
    samples = {"plan": [], "replan": [], "decision": [], "ask": []}
    limits = {"plan": 300, "replan": 300, "ask": 500}
    with httpx.Client(base_url=URL, timeout=10, trust_env=False) as client:
        ready = client.get("/readyz").json()
        if ready["storage"] != "postgres":
            raise RuntimeError("PostgreSQL review stack required")

        def call(name, path, **body):
            start = time.perf_counter()
            response = client.post(path, json=body)
            response.raise_for_status()
            result = response.json()
            if i >= 3:
                samples[name].append((time.perf_counter() - start) * 1000)
            return result

        for i in range(63):
            trip = call("plan", "/api/trips", **PLAN)
            path = "/api/trips/" + trip["id"]
            updated = call("replan", path + "/event", kind="traffic", revision=1)
            final = call("decision", path + "/decision", revision=2, accept=True)
            reply = call("ask", "/api/ask", text="Tôi cần sạc bao nhiêu phút?", driving_mode=True,
                         trip_id=trip["id"], revision=3)
            if (trip["state"] != "active" or updated["state"] != "pending" or final["revision"] != 3
                    or final["state"] != "active" or "phút" not in reply["answer"]
                    or len(reply["answer"].split()) > 24):
                raise ValueError("Incorrect trip, approval or driving response")
    p95 = {name: sorted(values)[56] for name, values in samples.items()}
    return {"passed": all(p95[k] <= v for k, v in limits.items()), "per_route": 60,
            "warmups": 3, "p95_ms": {k: round(v, 2) for k, v in p95.items()}, "limit_ms": limits}


if __name__ == "__main__":
    report = run()
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report["passed"] else 1)
