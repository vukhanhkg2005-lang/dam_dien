"""HTTP conversations scored against approved state, independently replayed plans and previews."""
from collections import Counter
from itertools import permutations
import json
import re
import tempfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from eval.dialogue import observing
from eval.phase6_routes import audit
from src.agent import graph
from src.api import build_app
from src.planner import plan
from src.server import ROOT
from src.vehicles import VEHICLES

NUMBER = re.compile(r"(?<![\d.,])(-?\d+(?:[.,]\d+)?)\s*(%|phút|kWh|kW|lần sạc|km/h|km|°C)")
MODELS = tuple(VEHICLES)


def fact_check(anchors, facts):
    """Reject missing evidence, incorrect units and extra numeric claims."""
    def matches(answer):
        values = [(unit, float(n.replace(",", "."))) for n, unit in NUMBER.findall(answer)]
        return bool(answer and all(a in answer for a in anchors) and values == list(facts))
    return matches


def grade(expected, actual, traces):
    return actual == expected and traces == [[(name, "success") for name, _ in expected]]


def draft(option):
    return {"edit":dict(revision=1, station_id=option["station_id"], minutes=option["minutes"]),
            "station":option["station"].split(" · ")[0], "next":option["next_point"]["name"].split(" · ")[0],
            "next_soc":option["next_point"]["arrival_soc"], "total_min":option["proposed_total_min"]}


class Audit:
    def __init__(self, client, routes, calls, args):
        self.client, self.routes, self.calls, self.args = client, routes, calls, args
        self.totals, self.failures, self.examples = Counter(), Counter(), []
        self.sessions = set()

    def start(self, key, **body):
        if key in self.sessions:
            raise ValueError("Duplicate conversation")
        self.sessions.add(key)
        self.key, self.ok = key, True
        self.totals["sessions"] += 1
        res = self.client.post("/api/trips", json=body)
        self.trip = res.json()
        if res.status_code != 201 or self.trip["state"] != "active":
            raise ValueError(f"Invalid fixture {key}")
        self.path = "/api/trips/" + self.trip["id"]
        self.route = self.routes.select(body["origin"], body["destination"])
        self.config = dict(start_id=body["origin"], vehicle=VEHICLES[body["vehicle_id"]],
                           statuses={}, traffic=False, soc=body["soc"], weather=body["weather"])
        if audit(self.route, self.config, self.trip["active"]):
            raise ValueError("Approved plan fails independent replay")

    def turn(self, text, expected, check, *, driving=False, review=None):
        self.args.clear()
        self.calls.traces.clear()
        res = self.client.post("/api/ask", json=dict(text=text, driving_mode=driving,
                               trip_id=self.trip["id"], revision=1))
        reply = res.json()
        answer = reply.get("answer", "")
        snapshot = self.client.get(self.path)
        checks = dict(tool=grade(expected, self.args, self.calls.traces),
                      grounded=res.status_code == 200 and check(answer) and not reply.get("sources"),
                      unchanged=snapshot.status_code == 200 and snapshot.json() == self.trip,
                      review=review == reply.get("review"),
                      concise=not driving or 0 < len(answer.split()) <= 24)
        self.totals["turns"] += 1
        self.totals["calls"] += len(self.args)
        self.totals["chains"] += len(self.args) > 1
        self.totals["driving"] += driving
        self.totals["drafts"] += review is not None
        for metric, success in checks.items():
            if not success:
                self.ok = False
                self.failures[metric] += 1
                if len(self.examples) < 18:
                    self.examples.append([self.key, self.totals["turns"], metric, expected[0][0],
                                          [name for name, _ in self.args]])
        self.totals["tool_ok"] += checks["tool"]
        self.totals["grounded_ok"] += checks["grounded"] and checks["review"]

    def close(self):
        self.totals["completed"] += self.ok

    def predict(self, text, model, soc, weather, *, driving=False):
        args = dict(vehicle_id=model, soc=soc, weather=weather, station_id=None)
        cfg = self.config | dict(vehicle=VEHICLES[model], soc=soc, weather=weather or self.config["weather"])
        reference = plan(self.route, **cfg)
        if audit(self.route, cfg, reference):
            raise ValueError("Reference failed replay")
        if reference["safe"]:
            anchors = ["Mô phỏng", VEHICLES[model].name.removeprefix("VinFast "), "Đến đích còn"]
            facts = [("%",soc), ("%",reference["legs"][-1]["arrival_soc"]), ("lần sạc",len(reference["stops"]))]
            if not driving:
                facts.append(("phút", reference["total_min"]))
                anchors.append("trời mưa" if cfg["weather"] == "rain" else "trời khô")
        else:
            anchors, facts = ["chưa tìm được"], [("%",10)]
        self.turn(text, [("predict_energy", args)], fact_check(anchors, facts), driving=driving)

    def route_sessions(self, index, origin, dest):
        model = MODELS[index % len(MODELS)]
        car = VEHICLES[model]
        body = dict(origin=origin, destination=dest, vehicle_id=MODELS[(index+2)%6], weather="dry", soc=95)
        self.start(f"energy-{index}", **body)
        self.turn(f"Dung lượng pin {model}?", [("get_vehicle_profile", {"vehicle_id":model})],
                  fact_check([car.name], [("kWh", car.battery_kwh), ("%", 70), ("kW", car.charging_kw)]))
        level = 63 + index % 32
        self.predict(f"Nếu đi {model} với pin {level}% thì sao?", model, level, None)
        value = 40.5 + index % 21
        self.predict(f"Thế còn {str(value).replace('.', ',')}%?", model, value, None)
        self.predict("Vậy nếu trời mưa?", model, value, "rain", driving=True)
        self.close()

        self.start(f"schedule-{index}", **(body | dict(vehicle_id=model, weather="rain", soc=100)))
        stops = self.trip["active"]["stops"]
        total = sum(s["charge_min"] + s.get("queue_min",0) for s in stops)
        check = (fact_check(["tổng cộng"], [("lần sạc",len(stops)), ("phút",total)]) if stops
                 else fact_check(["không cần sạc"], []))
        self.turn("Tổng thời gian sạc cả chuyến?", [("get_charge_schedule",dict(station_id=None, scope="total"))],
                  check, driving=True)
        self.predict(f"Nếu chạy {model} với pin 9%?", model, 9, None)
        self.turn("Cần sạc mấy lần?", [("predict_energy",dict(vehicle_id=model, soc=9, weather=None,
                  station_id=None, include_schedule=True))], fact_check(["chưa tìm được"], [("%",10)]))
        self.turn("Pin khi đến đích theo lịch hiện tại?", [("predict_energy",dict(vehicle_id=None, soc=None,
                  weather=None, station_id=None))], fact_check(["đến đích"], [("%",self.trip["active"]["legs"][-1]["arrival_soc"])]))
        self.close()

    def trial(self, i, j):
        self.start(f"trial-{i}-{j}", origin="start", destination="end", vehicle_id="vf5", weather="dry",
                   soc=22 + (i+j) % 10)
        stop = self.trip["active"]["stops"][0]
        key = stop["id"]
        node = next(n for n in self.route["nodes"] if n["id"] == key)
        name = node["name"].split(" · ")[0]
        a, b = 12+i, 24+j
        options = []
        for k, minutes in enumerate((a, b)):
            opt = self.client.post(self.path+"/charge-preview", json=dict(
                station_id=key, minutes=minutes, revision=1)).json()
            opt["station"] = name
            options.append(opt)
            args = dict(station_id=key, minutes=minutes, include_range=False)
            if opt["safe"]:
                facts = [("phút", minutes), ("%", opt["departure_soc"])]
                if not opt["previous_next_reachable"]:
                    facts.append(("%",10))
                check = fact_check([draft(opt)["next"]], facts + [("%", draft(opt)["next_soc"])])
            else:
                check = fact_check(["Chưa có phương án"], [("%",10)])
            text = f"Sạc tại {name} {minutes}p được không?" if k == 0 else f"Vậy còn {minutes} phút?"
            self.turn(text, [("simulate_charge",args)], check, review=draft(opt) if opt["safe"] else None)
        viable = sorted((o for o in options if o["safe"]), key=lambda o:o["proposed_total_min"])
        if len(viable) != 2:
            raise ValueError(f"Invalid trials {self.key}")
        best, other = viable
        delta = round(other["proposed_total_min"] - best["proposed_total_min"], 1)
        times = [best["minutes"], other["minutes"], delta] if delta else [a,b]
        check = fact_check(["sớm hơn" if delta else "đều"], [("phút", m) for m in times + [best["proposed_total_min"]]])
        self.turn("Phương án nào nhanh hơn?", [("compare_routes",dict(station_id=key, first=a, second=b))],
                  check, review=draft(best) if delta else None)
        window = options[1]
        places = self.routes.places["stations"][key]["places"]
        cafe = min((p for p in places if p["kind"] == "cafe" and 2*p["walk_min"]+p["visit_min"] <= b),
                   key=lambda p:(p["walk_min"],-p["visit_min"]), default=None)
        def visit(answer):
            # The UI permits the short or long wording, both must prove fit in the requested window.
            if f'{b} phút' not in answer or f'{draft(window)["next_soc"]:g}%' not in answer:
                return False
            if not cafe:
                return f"Chưa có điểm phù hợp trong {b} phút" in answer
            used = 2*cafe["walk_min"] + cafe["visit_min"]
            return (cafe["name"][:49] in answer and f'{used} phút, dư {b-used} phút' in answer)
        self.turn(f"Sạc {b} phút ở {name} ghé cà phê kịp không?", [
            ("simulate_charge", dict(station_id=key, minutes=b, include_range=False)),
            ("search_nearby_places", dict(station_id=key, minutes=b, category="cafe"))],
            visit, review=draft(window))
        self.turn("Trạm đó còn chỗ không?", [("get_station_status",dict(station_id=key))],
                  fact_check([name, "còn chỗ", "giả lập"], [("kW",node["charger_kw"])]))
        self.close()


def run():
    folder = ROOT / ".local"
    folder.mkdir(exist_ok=True)
    recorded = []
    execute_tool = graph.trace_tool

    def capture(request, execute):
        recorded.append((request.tool.name, dict(request.tool_call["args"])))
        return execute_tool(request, execute)

    with tempfile.TemporaryDirectory(dir=folder) as tmp, observing() as calls, patch.object(graph,"trace_tool",capture):
        app = build_app(path=Path(tmp)/"sessions.sqlite")
        with TestClient(app, base_url=URL) as client:
            audit = Audit(client, app.state.service.routes, calls, recorded)
            pairs = [(a["id"],b["id"]) for r in audit.routes.catalog for a,b in permutations(r["nodes"],2)]
            for i, pair in enumerate(pairs):
                audit.route_sessions(i, *pair)
            for i in range(10):
                for j in range(10):
                    audit.trial(i, j)
    t = audit.totals
    scores = dict(tool_accuracy=t["tool_ok"]/t["turns"], grounded=t["grounded_ok"]/t["turns"],
                  completion=t["completed"]/t["sessions"])
    passed = (t["sessions"] >= 300 and t["turns"] >= 1300 and t["chains"] >= 100 and
              scores["tool_accuracy"] >= .98 and scores["grounded"] >= .98 and scores["completion"] >= .95
              and not any(audit.failures[k] for k in ("unchanged", "review", "concise")))
    return dict(passed=passed, counts=dict(t), scores=scores, failures=dict(audit.failures), examples=audit.examples)


URL = "http://127.0.0.1:8765"
if __name__ == "__main__":
    report = run()
    print(json.dumps(report, indent=2))
    raise SystemExit(not report["passed"])
