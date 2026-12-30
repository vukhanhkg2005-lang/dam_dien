"""Trip ownership and transitions through a transactional trip store."""
import hashlib
import json
import math
import secrets

from .agent.graph import AgentGraph, RequestContext, telemetry
from .agent.safety import validate_plan
from .highway import budget_vehicle, load_model
from .planner import RESERVE, charge_target_for_minutes, estimate_segments, plan
from .privacy import clean_question, denied
from .risk import MODES, load_scores, margin, policy, replay
from .routes import preview
from .trip_store import Problem, TripStore
from .vehicles import REFERENCE, VEHICLES


def fields(body, required, optional=()):
    if type(body) is not dict or not set(required) <= body.keys() <= set(required) | set(optional):
        raise Problem(400, "Thông tin gửi lên chưa đúng mẫu.")


class Trips:
    def __init__(self, path, routes, *, checkpointer=None, store=None):
        self.store = TripStore(path) if store is None else store
        self.path = self.store.path
        if self.path is None and checkpointer is None:
            raise ValueError("A database-backed checkpointer is required.")
        self.routes = routes
        self.corridor = routes.legacy
        try:
            self.curve = load_model()
        except (OSError, ValueError, TypeError, KeyError, OverflowError):
            self.curve = None
        try:
            self.scores = load_scores() if self.curve else None
        except (OSError, ValueError, TypeError, KeyError, OverflowError):
            self.scores = None
        graph_path = self.path.with_suffix(".graph.sqlite3") if self.path else None
        self.agent = AgentGraph(graph_path, checkpointer=checkpointer)

    def route_for(self, trip):
        return self.routes.select(trip["origin"], trip["destination"]) if "origin" in trip else self.corridor

    @staticmethod
    def vehicle_for(trip):
        return budget_vehicle(VEHICLES.get(trip.get("vehicle_id"), REFERENCE), trip.get("highway"))

    def calculate(self, trip, charge_override=None, excluded=()):
        route = self.route_for(trip)
        statuses = dict(trip["statuses"])
        if not trip["feed_available"]:
            # Unknown occupancy cannot support a proposed stop.
            statuses = {n["id"]: "offline" for n in route["nodes"] if n["charger_kw"] > 0}
        statuses.update(dict.fromkeys(excluded, "offline"))
        overrides = trip.get("preserve_minutes", {})
        active_overrides = (trip["active"].get("charge_overrides", {})
                            if charge_override and trip["active"] else overrides)
        remaining_ids = {stop["id"] for stop in trip["active"]["stops"]} if trip["active"] else set()
        active_overrides = {station: minutes for station, minutes in active_overrides.items()
                            if station in remaining_ids and station not in excluded}
        return plan(route, soc=trip["soc"], start_id=trip["checkpoint"],
                    weather=trip["weather"], statuses=statuses, traffic=trip["traffic"],
                      vehicle=self.vehicle_for(trip), budget_bp=margin(trip.get("risk")),
                    charge_override=charge_override, charge_overrides=active_overrides)

    def charge_option(self, trip, body, excluded=()):
        fields(body, ("revision", "station_id", "minutes"))
        if type(body["revision"]) is not int or body["revision"] != trip["revision"]:
            raise Problem(409, "Hành trình đã thay đổi. Hãy tải lại trước khi duyệt.")
        if trip["state"] != "active" or not trip["active"] or len(trip["active"]["stops"]) < 2:
            raise Problem(409, "Chỉ điều chỉnh khi hành trình còn ít nhất hai lần sạc.")
        station_id, minutes = body["station_id"], body["minutes"]
        if type(station_id) is not str or type(minutes) is not int or not 5 <= minutes <= 120:
            raise Problem(400, "Thời gian sạc phải là số phút từ 5 đến 120.")
        eligible = {s["id"]: s for s in trip["active"]["stops"][:-1]}
        if station_id not in eligible:
            raise Problem(409, "Chỉ điều chỉnh một lần sạc chưa phải cuối trong kế hoạch hiện tại.")
        route = self.route_for(trip)
        vehicle = self.vehicle_for(trip)
        if station_id in excluded:
            return dict(safe=False, plan=None, message="Trạm đã chọn không đạt kiểm tra an toàn.")
        try:
            proposal = self.calculate(trip, {"station_id": station_id, "minutes": minutes}, excluded)
        except ValueError as error:
            raise Problem(400, str(error)) from None
        previous = eligible[station_id]
        changed = next((s for s in proposal["stops"] if s["id"] == station_id), None)
        station = next(n for n in route["nodes"] if n["id"] == station_id)
        arrival = changed["arrival_soc"] if changed else previous["arrival_soc"]
        departure = (changed["departure_soc"] if changed else
                     charge_target_for_minutes(round(arrival * 10), minutes, station["charger_kw"], vehicle) / 10)
        start_index = route["nodes"].index(station)
        remaining_nodes = route["nodes"][start_index:]
        energies, _ = estimate_segments(remaining_nodes, trip["weather"], trip["traffic"], vehicle,
                                        margin(trip.get("risk")))
        remaining_km = remaining_nodes[-1]["km"] - remaining_nodes[0]["km"]
        km_per_soc_point = remaining_km * 10 / energies[-1]
        active = trip["active"]
        old_ids = {s["id"] for s in active["stops"]}
        old_leg = next(leg for leg in active["legs"] if leg["from_id"] == station_id)
        node_indices = {node["id"]: i for i, node in enumerate(remaining_nodes)}
        old_next_energy = energies[node_indices[old_leg["to_id"]]]
        old_next_reachable = round(departure * 10) - old_next_energy >= RESERVE

        def next_point(leg):
            node = remaining_nodes[node_indices[leg["to_id"]]]
            return dict(id=node["id"], name=node["name"], km=leg["km"], arrival_soc=leg["arrival_soc"],
                        simulated=node.get("station_location") == "simulated",
                        destination=node["id"] == remaining_nodes[-1]["id"])

        new_leg = next((leg for leg in proposal["legs"] if leg["from_id"] == station_id), None)
        summary = dict(safe=proposal["safe"], station_id=station_id, minutes=minutes,
                       station_simulated=station.get("station_location") == "simulated",
                       previous_minutes=previous["charge_min"], previous_next=next_point(old_leg),
                       previous_next_reachable=old_next_reachable,
                       next_point=next_point(new_leg) if new_leg else None,
                       previous_total_min=active["total_min"],
                       proposed_total_min=proposal["total_min"] if proposal["safe"] else None,
                       time_delta_min=round(proposal["total_min"] - active["total_min"], 1)
                       if proposal["safe"] else None,
                       activity=changed.get("activity") if changed else None,
                       arrival_soc=arrival, departure_soc=departure,
                       gain_soc=round(departure - arrival, 1),
                       gain_km=round((departure - arrival) * km_per_soc_point, 1),
                       range_km=round(max(0, departure - RESERVE / 10) * km_per_soc_point, 1),
                       added_stations=[s["id"] for s in proposal["stops"] if s["id"] not in old_ids],
                       message=("Phương án mới giữ dự phòng pin tối thiểu 10%." if proposal["safe"] else
                                "Chưa tìm được lộ trình giữ 10% pin với thời gian sạc này. Thử tăng số phút sạc."))
        if proposal["safe"]:
            proposal["charge_adjustment"] = summary
        return summary | {"plan": proposal if proposal["safe"] else None}

    def preview_charge(self, owner, trip_id, body):
        return self.review_charge(self.get(owner, trip_id), body)

    def _risk_scores(self, trip):
        if trip["state"] != "active":
            raise Problem(409, "Chỉ so sánh lịch khi hành trình đang hoạt động.")
        if "risk" in trip:
            margin(trip["risk"])
            return trip["risk"]["scores"]
        highway = trip.get("highway")
        if not self.scores or (highway and (not self.curve or highway["version"] != self.curve.version)):
            raise Problem(503, "Chưa có dữ liệu sai số phù hợp. Lịch đang dùng vẫn được giữ.")
        return self.scores

    def _risk_option(self, trip, snapshot):
        mode = snapshot["mode"]
        selected = mode == trip.get("risk", {}).get("mode", "fast")
        if selected:
            candidate = trip["active"]
        else:
            scenario = dict(trip, risk=snapshot, preserve_minutes=trip["active"].get("charge_overrides", {}))
            candidate = self.plan_for(scenario)
        item = dict(mode=mode, selected=selected, available=bool(candidate), budget_bp=margin(snapshot))
        if candidate:
            stress = replay(self.route_for(trip), self.vehicle_for(trip), trip["soc"], trip["weather"],
                            trip["traffic"], candidate, snapshot["scores"])
            item.update(total_min=candidate["total_min"], delta_min=round(
                        candidate["total_min"] - trip["active"]["total_min"], 1),
                        stops=[dict(id=s["id"], minutes=s["charge_min"]) for s in candidate["stops"]],
                        replay=stress)
        return item, candidate

    def compare_risk(self, trip):
        scores = self._risk_scores(trip)
        snapshots = [policy(mode, scores) for mode in MODES]
        return dict(revision=trip["revision"], version=snapshots[0]["version"],
                    options=[self._risk_option(trip, snap)[0] for snap in snapshots])

    def preview_risk(self, owner, trip_id, body):
        fields(body, ("revision",))
        trip = self.get(owner, trip_id)
        self.require_revision(trip, body["revision"])
        return self.compare_risk(trip)

    def stage_risk(self, trip, body):
        if type(body["mode"]) is not str or body["mode"] not in MODES or type(body["version"]) is not str:
            raise Problem(400, "Lựa chọn dự phòng chưa đúng.")
        scores = self._risk_scores(trip)
        snapshot = policy(body["mode"], scores)
        if body["version"] != snapshot["version"]:
            raise Problem(409, "Dữ liệu sai số đã thay đổi. Hãy so sánh lại.")
        item, candidate = self._risk_option(trip, snapshot)
        if item["selected"]:
            raise Problem(409, "Đang sử dụng lựa chọn này.")
        if not candidate:
            raise Problem(422, "Không đủ pin cho mức dự phòng này. Lịch cũ vẫn được giữ.")
        trip.update(previous_plan=trip["active"], proposed_risk=snapshot, active=None,
                    proposal=candidate, state="pending",
                    message="Kiểm tra mức dự phòng và lịch sạc trước khi duyệt.")

    def review_charge(self, trip, body):
        initial = None

        def calculate(excluded):
            nonlocal initial
            option = self.charge_option(trip, body, excluded)
            if initial is None:
                initial = option
            return option["plan"], option

        result = self.agent.run({"action": "charge"}, self.context(trip, calculate=calculate))
        if result["proposed_plan"]:
            return result["option"]
        return initial | dict(safe=False, plan=None, next_point=None,
                              message=result["option"]["message"] if result["violation"] == "unreachable"
                              else "Phương án không đạt kiểm tra an toàn.")

    def context(self, trip=None, **options):
        return RequestContext(trip=trip, route=self.route_for(trip) if trip else None, curve=self.curve,
                              vehicle=self.vehicle_for(trip) if trip else None, **options)

    def plan_for(self, trip, *, incident=None):
        context = self.context(trip, calculate=lambda excluded: (self.calculate(trip, excluded=excluded), None))
        action = "plan" if incident is None else "incident"
        return self.agent.run({"action": action, "active_incident": incident}, context)["proposed_plan"]

    def inputs(self, body):
        fields(body, ("soc", "weather"), ("origin", "destination", "vehicle_id", "highway_kmh", "ambient_c"))
        soc = body["soc"]
        if type(soc) not in (float, int) or not math.isfinite(soc) or not 0 <= soc <= 100:
            raise Problem(400, "Mức pin phải từ 0 đến 100%.")
        if body["weather"] not in ("dry", "rain"):
            raise Problem(400, "Chọn thời tiết khô ráo hoặc mưa.")
        vid = body.get("vehicle_id", "reference")
        if type(vid) is not str or (vid != "reference" and vid not in VEHICLES):
            raise Problem(400, "Mẫu xe chưa có hồ sơ.")
        origin, dest = body.get("origin", "start"), body.get("destination", "end")
        try:
            route = self.routes.select(origin, dest)
        except ValueError as error:
            raise Problem(400, str(error)) from None
        vehicle = VEHICLES.get(vid, REFERENCE)
        forecast = None
        if "ambient_c" in body and "highway_kmh" not in body:
            raise Problem(400, "Cần chọn tốc độ mô phỏng cao tốc.")
        if "highway_kmh" in body:
            if not self.curve:
                raise Problem(503, "Chưa có mô hình hợp lệ. Hãy dùng mức tiêu hao mặc định.")
            if vehicle is REFERENCE:
                raise Problem(400, "Hãy chọn mẫu xe để mô phỏng cao tốc.")
            km = sum(n["highway_km"] for n in route["nodes"])
            try:
                forecast = self.curve.forecast(vehicle, km, body["highway_kmh"],
                                               body.get("ambient_c", 25), body["weather"] == "rain")
            except ValueError as error:
                raise Problem(400, str(error)) from None
        return route, budget_vehicle(vehicle, forecast), forecast

    def preview(self, body):
        route, vehicle, forecast = self.inputs(body)
        return preview(route, vehicle, body["soc"], body["weather"]) | {
            "ml_available": self.curve is not None, "highway": forecast}

    def create(self, owner, body):
        route, vehicle, forecast = self.inputs(body)
        trip = dict(id=secrets.token_urlsafe(18), revision=1, checkpoint=route["nodes"][0]["id"], soc=body["soc"],
                    weather=body["weather"], statuses={}, traffic=False, feed_available=True,
                    active=None, proposal=None)
        if set(body) - {"soc", "weather"}:
            trip.update(origin=route["nodes"][0]["id"], destination=route["nodes"][-1]["id"],
                        vehicle_id=vehicle.id, initial_soc=body["soc"])
        if forecast:
            trip["highway"] = forecast
        result = self.plan_for(trip)
        trip.update(state="active" if result else "blocked", active=result,
                    message=result["message"] if result else "Chưa đủ dự phòng 10% cho hành trình này.")
        with self.store.connect(write=True) as db:
            self.store.insert(db, owner, trip)
        return trip

    def get(self, owner, trip_id):
        with self.store.connect() as db:
            trip, job = self._read(db, owner, trip_id)
        if job and job[2] is not None:
            return self._finalize_decision(owner, trip_id, trip["revision"], recover=True)
        return trip

    def _read(self, db, owner, trip_id):
        trip = self.store.read(db, owner, trip_id)
        job = self.store.approval(db, trip_id, trip["revision"]) if trip["state"] == "pending" else None
        return trip, job

    def ask(self, owner, trip_id, question, driving_mode, remote):
        return self.chat(owner, trip_id, question, driving_mode, remote)["answer"]

    def chat(self, owner, trip_id, question, driving_mode, remote, revision=None):
        trip = None
        stored_mode, history = False, []
        if trip_id is not None:
            with self.store.connect() as db:
                trip, job = self._read(db, owner, trip_id)
                stored_mode, history = self.store.dialogue(db, trip_id)
            if job and job[2] is not None:
                trip = self._finalize_decision(owner, trip_id, trip["revision"], recover=True)
            if revision is not None:
                self.require_revision(trip, revision)
        sanitized = clean_question(question)
        restricted = not sanitized or denied(question) or denied(sanitized)
        context = self.context(trip, question="" if restricted else sanitized, restricted=restricted,
                               remote=None if restricted else remote, plan_trip=self.plan_for,
                               compare_risk=self.compare_risk,
                               review_charge=self.review_charge, simulate_event=self.simulate_event)
        result = self.agent.run(telemetry(context) | {
            "action": "ask", "driving_mode": stored_mode if driving_mode is None else driving_mode,
            "conversation_history": history,
        }, context)
        if trip:
            self.store.remember_turn(owner, trip, history, result["driving_mode"], result["conversation_history"][-1])
        reply = {"answer": result["answer"]}
        if result.get("sources"):
            reply.update(sources=result["sources"], retrieval=result["retrieval"])
        if result.get("review"):
            reply["review"] = result["review"]
        return reply

    def change(self, owner, trip_id, action, body):
        if action == "charge":
            fields(body, ("revision", "station_id", "minutes"))
        elif action == "risk":
            fields(body, ("revision", "mode", "version"))
        elif action == "decision":
            fields(body, ("revision", "accept"))
            return self._claim_decision(owner, trip_id, body["revision"], body["accept"])
        elif action == "event":
            fields(body, ("revision", "kind"))
        else:
            raise Problem(404, "Không tìm thấy tài nguyên.")
        with self.store.connect(write=True) as db:
            trip = self.store.read(db, owner, trip_id, lock=True)
            self.require_revision(trip, body["revision"])
            if action == "charge":
                self.charge(trip, body)
            elif action == "risk":
                self.stage_risk(trip, body)
            else:
                self.event(trip, body["kind"])
            trip["revision"] += 1
            if trip["state"] == "pending":
                self._stage_approval(db, trip, body.get("kind"))
            self.store.save(db, owner, trip)
            return trip

    @staticmethod
    def require_revision(trip, revision):
        if type(revision) is not int or revision != trip["revision"]:
            raise Problem(409, "Hành trình đã thay đổi. Hãy tải lại trước khi duyệt.")

    @staticmethod
    def approval_fingerprint(trip):
        data = {key: trip.get(key) for key in ("revision", "checkpoint", "soc", "weather", "statuses",
                                               "traffic", "feed_available", "proposal", "previous_plan")}
        for key in ("highway", "risk", "proposed_risk"):
            if key in trip:
                data[key] = trip[key]
        return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    def _stage_approval(self, db, trip, incident=None, existing=None):
        fingerprint = self.approval_fingerprint(trip)
        thread = existing[0] if existing else secrets.token_urlsafe(24)
        if existing and existing[1] != fingerprint:
            raise Problem(409, "Phương án đã thay đổi. Hãy tải lại hành trình.")
        mode, history = self.store.dialogue(db, trip["id"])
        self.agent.stage(thread, telemetry(self.context(trip)) | {
            "review_revision": trip["revision"], "fingerprint": fingerprint, "proposed_plan": trip["proposal"],
            "active_incident": incident, "driving_mode": mode, "conversation_history": history,
        })
        if not existing:
            self.store.stage(db, trip, thread, fingerprint)

    def approval_snapshot(self, trip_id):
        """Internal evaluation probe. HTTP access to trips is independently owner-checked."""
        with self.store.connect() as db:
            thread = self.store.latest_thread(db, trip_id)
        return self.agent.snapshot(thread) if thread else None

    def _claim_decision(self, owner, trip_id, revision, accept):
        if type(accept) is not bool:
            raise Problem(400, "Chọn duyệt hoặc từ chối.")
        with self.store.connect(write=True) as db:
            trip = self.store.read(db, owner, trip_id, lock=True)
            self.require_revision(trip, revision)
            if trip["state"] != "pending":
                raise Problem(409, "Hiện chưa có phương án chờ duyệt.")
            job = self.store.approval(db, trip_id, revision)
            if job is None or not self.agent.snapshot(job[0]).values:
                proposed = dict(trip, risk=trip.get("proposed_risk", trip.get("risk")))
                if validate_plan(self.route_for(trip), self.vehicle_for(trip), proposed, trip["proposal"]):
                    raise Problem(409, "Phương án đã lưu cần được tính lại trước khi duyệt.")
                self._stage_approval(db, trip, existing=job)
                job = self.store.approval(db, trip_id, revision)
            if job[2] is not None and bool(job[2]) != accept:
                raise Problem(409, "Quyết định khác đang được xử lý.")
            self.store.claim(db, trip_id, revision, accept)
        return self._finalize_decision(owner, trip_id, revision)

    def _finalize_decision(self, owner, trip_id, revision, *, recover=False):
        with self.store.connect(write=True) as db:
            trip = self.store.read(db, owner, trip_id, lock=True)
            if recover and trip["revision"] != revision:
                return trip
            self.require_revision(trip, revision)
            thread, fingerprint, decision = self.store.approval(db, trip_id, revision)
            if decision is None or fingerprint != self.approval_fingerprint(trip):
                raise Problem(409, "Phương án đã thay đổi. Hãy tải lại hành trình.")
            accept = bool(decision)
            chosen = trip.get("proposal") if accept else trip.get("previous_plan")
            check = dict(trip, risk=trip["proposed_risk"]) if accept and "proposed_risk" in trip else trip
            if chosen and validate_plan(self.route_for(trip), self.vehicle_for(trip), check, chosen):
                trip.update(active=None, proposal=None, state="blocked", message="Lịch sạc cần được tính lại để giữ đủ pin.")
                trip.pop("previous_plan", None)
                trip.pop("proposed_risk", None)
            else:
                if not self.agent.snapshot(thread).values:
                    self._stage_approval(db, trip, existing=(thread, fingerprint, decision))
                self.agent.resume(thread, accept, revision, fingerprint)
                self.decide(trip, accept)
            trip["revision"] += 1
            self.store.save(db, owner, trip)
            return trip

    def charge(self, trip, body):
        option = self.review_charge(trip, body)
        if not option["safe"]:
            raise Problem(422, option["message"])
        trip.update(previous_plan=trip["active"], active=None, proposal=option["plan"], state="pending",
                    message="Chọn dùng phương án mới hoặc giữ kế hoạch đã duyệt.")

    @staticmethod
    def decide(trip, accept):
        if type(accept) is not bool:
            raise Problem(400, "Chọn duyệt hoặc từ chối.")
        if trip["state"] != "pending":
            raise Problem(409, "Hiện chưa có phương án chờ duyệt.")
        previous = trip.pop("previous_plan", None)
        proposed = trip.pop("proposed_risk", None)
        if accept and proposed:
            trip["risk"] = proposed
        trip["active"] = trip["proposal"] if accept else previous
        trip["proposal"] = None
        trip["state"] = "active" if trip["active"] else "blocked"
        if accept:
            trip["message"] = "Đã duyệt phương án mới."
        else:
            trip["message"] = "Đã giữ kế hoạch đã duyệt." if previous else "Đã dừng theo lựa chọn của tài xế."

    def simulate_event(self, trip, kind, station_id):
        # Only the simulated station feed is mutated in place by event().
        scenario = dict(trip, statuses=dict(trip["statuses"]))
        self.event(scenario, kind, station_id=station_id)
        return scenario["proposal"]

    def event(self, trip, kind, *, station_id=None):
        if kind not in ("full", "offline", "drain", "traffic", "advance", "outage"):
            raise Problem(400, "Sự kiện chưa được hỗ trợ.")
        if trip["state"] not in ("active", "pending"):
            raise Problem(409, "Hành trình hiện không thể đi tiếp.")
        last = trip.get("previous_plan") or trip["proposal"] or trip["active"]
        if kind == "advance":
            if trip["state"] != "active":
                raise Problem(409, "Hãy duyệt phương án trước khi đi tiếp.")
            self.advance(trip, last)
            return
        if kind in ("full", "offline"):
            if not last["stops"]:
                raise Problem(409, "Chặng còn lại không cần dừng sạc.")
            trip["statuses"][station_id or last["stops"][0]["id"]] = kind
        elif kind == "drain":
            trip["soc"] = max(0, trip["soc"] - 11)
        elif kind == "traffic":
            trip["traffic"] = True
        else:
            trip["feed_available"] = False
        # An incident supersedes the trial and the saved plan under the same revision lock.
        trip.pop("previous_plan", None)
        trip.pop("proposed_risk", None)
        result = self.plan_for(trip, incident=kind)
        trip.update(active=None, state="pending" if result else "blocked", proposal=result)
        prefix = "Mất kết nối trụ sạc. " if kind == "outage" else ""
        trip["message"] = prefix + ("Có phương án mới, hãy duyệt để đi tiếp." if result else
                                    "Chưa giữ được 10% pin theo mức dự phòng đã chọn." if trip.get("risk") else
                                    "Chưa đủ dự phòng 10% cho hành trình này.")

    @staticmethod
    def advance(trip, active):
        arrived, *remaining = active["legs"]
        trip["checkpoint"] = arrived["to_id"]
        trip["soc"] = remaining[0]["departure_soc"] if remaining else arrived["arrival_soc"]
        future = {leg["to_id"] for leg in remaining}
        stops = [s for s in active["stops"] if s["id"] in future]
        active.update(legs=remaining, stops=stops, min_soc=min([trip["soc"]] + [l["arrival_soc"] for l in remaining]),
                      total_min=round(sum(l["drive_min"] for l in remaining) +
                                      sum(s["charge_min"] + s.get("queue_min", 0) for s in stops), 1))
        trip["state"] = "active" if remaining else "completed"
        trip["message"] = "Đã tới mốc tiếp theo và hoàn tất phần sạc dự kiến." if remaining else "Đã tới đích."
        active["message"] = trip["message"]
