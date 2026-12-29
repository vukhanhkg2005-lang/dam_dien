"""Require live dashboards, scrape and recent graph spans after production_smoke."""
import os
import time
from datetime import datetime, timedelta, timezone
import httpx


def read(client, port, path, **kwargs):
    response = client.get(f"http://127.0.0.1:{port}{path}", **kwargs)
    response.raise_for_status()
    return response.json()


def check(client):
    auth = ("admin", os.environ["GRAFANA_PASSWORD"])
    dashboard = read(client, 3000, "/api/dashboards/uid/damdien", auth=auth)["dashboard"]
    panels = dashboard["panels"]
    if len(panels) != 6:
        raise ValueError("Unexpected panel count")
    for panel in panels:
        read(client, 3000, "/api/datasources/proxy/uid/dd-prom/api/v1/query",
             auth=auth, params={"query": panel["targets"][0]["expr"]})
    print("Grafana resolved all six Prometheus queries.")
    for _ in range(20):
        query = 'up{job="damdien"} == 1 and on(job) damdien_trips_total > 0'
        up = read(client, 9090, "/api/v1/query", params={"query": query})["data"]["result"]
        now = datetime.now(timezone.utc)
        traces = read(client, 16686, "/api/v3/traces", params={
            "query.service_name": "damdien-api", "query.operation_name": "POST /api/ask",
            "query.start_time_min": (now - timedelta(minutes=5)).isoformat(),
            "query.start_time_max": now.isoformat(), "query.num_traces": 20})
        if up and any(span["name"] == "lookup_manual"
                      for resource in traces["result"].get("resourceSpans", [])
                      for scope in resource["scopeSpans"] for span in scope["spans"]):
            print("Prometheus scraped live trips and Jaeger received a manual tool span.")
            return
        time.sleep(2)
    raise RuntimeError("Missing API scrape or recent tool trace")


if __name__ == "__main__":
    with httpx.Client(timeout=5, trust_env=False) as client:
        check(client)
