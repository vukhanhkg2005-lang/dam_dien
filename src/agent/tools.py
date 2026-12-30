"""Read-only LangGraph tools. The server injects the authenticated trip snapshot."""
from typing import Annotated, Any, Literal

from langchain_core.tools import tool
from langgraph.prebuilt import ToolRuntime
from pydantic import Field

from ..planner import station_feed
from ..manuals.answer import lookup
from ..vehicles import VEHICLES

TripRuntime = ToolRuntime[Any, dict]
ChargeMinutes = Annotated[int, Field(strict=True, ge=5, le=120)]


def reply(answer, short=None, **facts):
    return {"answer": answer, "short": short or answer, **facts}


def station_name(node):
    return node["name"].split(" · ")[0]


def scheduled_stop(plan, station_id):
    stops = plan["stops"]
    return next((s for s in stops if s["id"] == station_id), None)


def route_node(context, station_id):
    return next((node for node in context.route["nodes"] if node["id"] == station_id), None)


@tool
def lookup_manual(vehicle_id: str | None, field: str, runtime: TripRuntime,
                  references: list[str] | None = None) -> dict:
    """Find a supported, cited manufacturer statement. Cannot modify a trip."""
    return reply(**lookup(runtime.context.question, vehicle_id, field, references))


@tool
def get_vehicle_profile(vehicle_id: str) -> dict:
    """Return server-side battery capacity and mean DC charging power."""
    vehicle = VEHICLES.get(vehicle_id)
    if not vehicle:
        return reply("Chưa có hồ sơ cho mẫu xe này.")
    return reply(f"{vehicle.name} có pin khả dụng {vehicle.battery_kwh:g} kWh. "
                 f"Sạc nhanh trung bình từ 10–70% khoảng {vehicle.charging_kw:g} kW.")


@tool
def get_station_status(station_id: str, runtime: TripRuntime) -> dict:
    """Read only simulated station availability on the current route."""
    context = runtime.context
    node = route_node(context, station_id)
    if not node or not node["charger_kw"]:
        return reply("Điểm này không có trụ sạc trong dữ liệu của tuyến.")
    if not context.trip["feed_available"]:
        return reply("Mất kết nối trạm. Chưa xác minh được tình trạng trụ.")
    feed = station_feed(context.route["nodes"], context.trip["statuses"])
    state = {"available": "còn chỗ", "busy": "đang có hàng chờ", "full": "đã đầy", "offline": "đang hỏng"}
    return reply(f'{station_name(node)} {state[feed[station_id]]} theo dữ liệu giả lập. '
                 f'Công suất trụ {node["charger_kw"]:g} kW.')


def total_schedule(stops, prefix=""):
    if not stops:
        return reply(prefix + "Có thể đến đích mà không cần sạc.")
    minutes = sum(s["charge_min"] for s in stops)
    wait = sum(s.get("queue_min", 0) for s in stops)
    return reply(prefix + f"Còn {len(stops)} lần sạc. Tổng dừng {minutes + wait:g} phút, "
                 f"gồm {minutes:g} phút sạc và {wait:g} phút chờ.",
                 prefix + f"Còn {len(stops)} lần sạc, tổng cộng {minutes + wait:g} phút kể cả chờ.")


@tool
def get_charge_schedule(station_id: str | None, scope: Literal["total", "stop"], runtime: TripRuntime) -> dict:
    """Read the remaining charge and queue durations, for one stop or the trip."""
    trip = runtime.context.trip
    stops = trip["active"]["stops"]
    if not stops or scope == "total":
        return total_schedule(stops)
    stop = scheduled_stop(trip["active"], station_id)
    if not stop:
        return reply("Điểm này không nằm trong lịch sạc còn lại.")
    minutes, wait = stop["charge_min"], stop.get("queue_min", 0)
    return reply(f"Tại {station_name(stop)}, sạc {minutes:g} phút và chờ {wait:g} phút. "
                 f"Tổng dừng {minutes + wait:g} phút.")


@tool
def predict_energy(vehicle_id: str | None, soc: Annotated[float | None, Field(ge=0, le=100)],
                   weather: Literal["rain", "dry"] | None, station_id: str | None,
                   runtime: TripRuntime, include_schedule: bool = False) -> dict:
    """Recompute a hypothetical trip from the current checkpoint or inspect an approved arrival."""
    context = runtime.context
    trip = context.trip
    vehicle = VEHICLES.get(vehicle_id) if vehicle_id else context.vehicle
    if not vehicle:
        return reply("Chưa có hồ sơ cho mẫu xe này.")
    if vehicle.id == "vf3" and trip.get("highway", {}).get("speed", 0) > 100:
        return reply("Hãy chọn tốc độ mô phỏng tối đa 100 km/h khi chuyển sang VF 3.")
    initial = trip["soc"] if soc is None else soc
    weather = weather or trip["weather"]
    modified = (vehicle.id, initial, weather) != (context.vehicle.id, trip["soc"], trip["weather"])
    plan = trip["active"]
    if modified:
        scenario = dict(trip, vehicle_id=vehicle.id, soc=initial, weather=weather)
        plan = context.plan_trip(scenario)
    if not plan:
        return reply("Mô phỏng chưa tìm được lộ trình giữ đủ 10% pin. Hãy kiểm tra lại mức pin hoặc điểm đi.")
    if include_schedule:
        label = vehicle.name.removeprefix("VinFast ")
        return total_schedule(plan["stops"], f"Mô phỏng {label}, pin {initial:g}%. " if modified else "")
    if station_id:
        stop = scheduled_stop(plan, station_id)
        if not stop:
            return reply("Điểm này không thuộc lịch dừng sạc của phương án đang xét.")
        return reply(f'Đến {station_name(stop)} còn {stop["arrival_soc"]:g}% pin. '
                     f'Sau sạc dự kiến {stop["departure_soc"]:g}%.')
    final = plan["legs"][-1]["arrival_soc"]
    if modified:
        condition = "mưa" if weather == "rain" else "khô"
        label = vehicle.name.removeprefix("VinFast ")
        return reply(f'Mô phỏng {label}, pin {initial:g}%, trời {condition}. Đến đích còn {final:g}% '
                     f'sau {len(plan["stops"])} lần sạc. Thời gian {plan["total_min"]:g} phút.',
                     f'Mô phỏng {label}, pin {initial:g}%. Đến đích còn {final:g}% sau {len(plan["stops"])} lần sạc.')
    return reply(f"Dự kiến đến đích còn {final:g}% pin theo kế hoạch hiện tại.")


@tool
def search_nearby_places(station_id: str, category: Literal["food", "rest", "play", "cafe", "all"],
                         minutes: ChargeMinutes | None, runtime: TripRuntime) -> dict:
    """Select a visit that fits both walks and the scheduled charging window."""
    context = runtime.context
    stop = scheduled_stop(context.trip["active"], station_id)
    if not stop:
        return reply("Điểm này không nằm trong lịch sạc còn lại.")
    node = route_node(context, station_id)
    window = stop["charge_min"]
    if minutes is not None:
        if stop == context.trip["active"]["stops"][-1]:
            return reply("Chỉ có thể chỉnh thời gian ở các lần sạc trước trạm cuối.")
        if not charge_trial(context, station_id, minutes)["safe"]:
            return reply("Lịch sạc thử chưa đủ dự phòng 10%. Hãy chọn thời lượng sạc khác.")
        window = minutes
    candidates = []
    for place in node["amenities"]:
        duration = 2 * place["walk_min"] + place["visit_min"]
        if duration <= window and category in ("all", place.get("category"), place.get("kind")):
            candidates.append((duration, place))
    if not candidates:
        return reply(f"Chưa có điểm phù hợp trong {window:g} phút sạc tại {station_name(node)}.")
    duration, place = min(candidates, key=lambda x: (x[1]["walk_min"], -x[1]["visit_min"]))
    name = place["name"]
    if len(name) > 50:
        name = name[:49].rstrip() + "…"
    return reply(f'{station_name(node)} có {name}. Đi bộ mỗi chiều {place["walk_min"]:g} phút. '
                 f'Cả đi, ghé và về {duration:g} phút, dư {window - duration:g} phút.',
                 f'Ghé {name}. Cả đi và về {duration:g} phút, dư {window - duration:g} phút.')


def charge_trial(context, station_id, minutes):
    # The cache lives for one HTTP request, including its dependent visit lookup.
    key = (station_id, minutes)
    if key not in context.trials:
        context.trials[key] = context.review_charge(context.trip, {
            "revision": context.trip["revision"], "station_id": station_id, "minutes": minutes,
        })
    return context.trials[key]


def review_card(context, option):
    """Only a draft. POST /charge recalculates it before starting the human interrupt."""
    station_id = option["station_id"]
    return {
        "edit": {"station_id": station_id, "minutes": option["minutes"], "revision": context.trip["revision"]},
        "station": station_name(route_node(context, station_id)),
        "next": station_name(option["next_point"]),
        "next_soc": option["next_point"]["arrival_soc"],
        "total_min": option["proposed_total_min"],
    }


@tool
def simulate_charge(station_id: str, minutes: ChargeMinutes, include_range: bool, runtime: TripRuntime) -> dict:
    """Preview a non-final charging duration using the same safety graph as the slider."""
    context = runtime.context
    option = charge_trial(context, station_id, minutes)
    if not option["safe"]:
        return reply("Chưa có phương án giữ đủ 10% pin. Hãy thử sạc lâu hơn.")
    onward = option["next_point"]
    previous = option["previous_next"]
    old_name = station_name(previous)
    new_name = station_name(onward)
    reason = "" if option["previous_next_reachable"] else f"Đi thẳng tới {old_name} sẽ dưới 10%. "
    if include_range:
        return reply(f'Sạc {minutes} phút thêm khoảng {option["gain_km"]:g} km. '
                     f'Tầm đi tới mức 10% pin là {option["range_km"]:g} km. {reason}',
                     f'Sạc {minutes} phút. Dự kiến đi được {option["range_km"]:g} km trước khi còn 10% pin.',
                     review=review_card(context, option))
    summary = (f'Sạc {minutes} phút, rời trạm với {option["departure_soc"]:g}% pin. '
               f'{reason}Tới {new_name} còn {onward["arrival_soc"]:g}%.')
    short = f'Mô phỏng {minutes} phút. {reason}Tới {new_name} còn {onward["arrival_soc"]:g}%.'
    return reply(summary, short, review=review_card(context, option))


@tool
def compare_routes(station_id: str, first: ChargeMinutes, second: ChargeMinutes, runtime: TripRuntime) -> dict:
    """Compare two validated trials by elapsed journey time, including any new stops."""
    options = [charge_trial(runtime.context, station_id, duration) for duration in (first, second)]
    valid = [option for option in options if option["safe"]]
    if not valid:
        return reply("Cả hai phương án đều thiếu dự phòng 10%. Hãy tăng thời gian sạc.")
    if len(valid) == 1:
        return reply(f'Chỉ phương án sạc {valid[0]["minutes"]} phút giữ đủ 10% pin.',
                     review=review_card(runtime.context, valid[0]))
    best, other = sorted(valid, key=lambda option: option["proposed_total_min"])
    difference = round(other["proposed_total_min"] - best["proposed_total_min"], 1)
    duration = best["proposed_total_min"]
    if not difference:
        return reply(f"Sạc {first} phút hay {second} phút đều mất {duration:g} phút cả chuyến. Bạn muốn chọn mức nào?")
    return reply(f'Sạc {best["minutes"]} phút thay vì {other["minutes"]} phút giúp đến đích sớm hơn '
                 f'{difference:g} phút. Tổng thời gian còn lại {duration:g} phút.',
                 f'Sạc {best["minutes"]} phút giúp đến đích sớm hơn {difference:g} phút.',
                 review=review_card(runtime.context, best))


@tool
def propose_replan(incident: Literal["full", "offline", "drain", "traffic", "outage"],
                   station_id: str | None, runtime: TripRuntime) -> dict:
    """Replan on a copy of the trip. A hypothetical incident never changes the real feed."""
    context = runtime.context
    if incident in ("full", "offline"):
        if not station_id:
            return reply("Chặng còn lại không có trạm dừng sạc trong kế hoạch.")
        if not scheduled_stop(context.trip["active"], station_id):
            return reply("Trạm này không nằm trong lịch sạc còn lại.")
    plan = context.simulate_event(context.trip, incident, station_id)
    if not plan:
        return reply("Mô phỏng không tìm được lộ trình giữ đủ 10% pin. Hãy dừng ở nơi an toàn.")
    if not plan["stops"]:
        return reply(f'Mô phỏng có thể đi thẳng, tới đích còn {plan["legs"][-1]["arrival_soc"]:g}% pin.')
    first = plan["stops"][0]
    if station_id and station_id != context.trip["active"]["stops"][0]["id"]:
        name = station_name(route_node(context, station_id))
        stops = " → ".join(station_name(s) for s in plan["stops"])
        return reply(f'Mô phỏng bỏ trạm {name}. Lịch sạc mới qua {stops}. '
                     f'Pin thấp nhất {plan["min_soc"]:g}%. Lịch hiện tại vẫn được giữ.',
                     f'Mô phỏng bỏ trạm {name}. Ghé {station_name(first)} trước, còn {first["arrival_soc"]:g}% pin.')
    summary = f'Mô phỏng ghé {station_name(first)}, tới nơi còn {first["arrival_soc"]:g}% pin.'
    return reply(f'{summary} Còn {plan["total_min"]:g} phút đến đích. Lịch hiện tại vẫn được giữ.', summary)


@tool
def estimate_highway(vehicle_id: str, speed: int, second: int | None, rain: bool, runtime: TripRuntime) -> dict:
    """Estimate only the remaining highway kilometres, optionally comparing two speeds."""
    context = runtime.context
    trip = context.trip
    nodes = context.route["nodes"]
    start = next(i for i, node in enumerate(nodes) if node["id"] == trip["checkpoint"])
    km = sum(node.get("highway_km", 0) for node in nodes[start + 1:])
    if not km:
        return reply("Chặng còn lại không có đoạn cao tốc trong dữ liệu bản đồ.")
    saved = trip.get("highway", {})
    if not context.curve or saved.get("version", context.curve.version) != context.curve.version:
        return reply("Mô hình cao tốc chưa sẵn sàng cho chuyến này. Lịch đã duyệt vẫn được giữ.")
    vehicle = VEHICLES[vehicle_id]
    temp = saved.get("temp_c", 25)
    try:
        first = context.curve.forecast(vehicle, km, speed, temp, rain)
        other = context.curve.forecast(vehicle, km, second, temp, rain) if second is not None else None
    except ValueError as error:
        return reply(str(error))
    label = vehicle_id.upper()
    if other:
        diff = abs(round(other["kwh"] - first["kwh"], 2))
        summary = (f'{speed} km/h tốn {first["kwh"]:g} kWh, {second} km/h tốn {other["kwh"]:g} kWh. '
                   f'Chênh {diff:g} kWh.')
        return reply(f'Mô phỏng {label} trên {km:.1f} km cao tốc. {summary}',
                     f'Mô phỏng cao tốc. {summary}')
    condition = "mưa" if rain else "khô"
    return reply(f'Mô phỏng {label}, {speed} km/h, {temp:g} °C, trời {condition}. '
                 f'{km:.1f} km cao tốc còn lại tốn khoảng {first["kwh"]:g} kWh '
                 f'({first["battery_pct"]:g}% pin), chưa tính dốc và biên dự phòng.',
                 f'Mô phỏng {speed} km/h, {km:.1f} km cao tốc tốn khoảng {first["battery_pct"]:g}% pin, chưa tính dốc.')


@tool
def compare_risk(mode: Literal["fast", "balanced", "cautious", "current", "all"], runtime: TripRuntime) -> dict:
    """Read and explain stress replays on the current revision. Cannot stage or approve a change."""
    context = runtime.context
    options = context.compare_risk(context.trip)["options"]
    current = next(o for o in options if o["selected"])
    labels = {"fast": "Nhanh", "balanced": "Cân bằng", "cautious": "Thận trọng"}

    def count(option):
        stress = option["replay"]
        return f'{stress["breaches"]}/{stress["trials"]}'

    if mode == "all":
        facts = [labels[o["mode"]] + " " + (count(o) if o["available"] else "không khả thi") for o in options]
        return reply("Số lần dưới 10% pin trong mô phỏng. " + ", ".join(facts) + ". Lịch đang dùng vẫn giữ nguyên.",
                     f'Lịch hiện tại dưới 10% pin trong {count(current)} mô phỏng. Dừng xe để so sánh.')
    choice = current if mode == "current" else next(o for o in options if o["mode"] == mode)
    label = labels[choice["mode"]]
    if not choice["available"]:
        return reply(f"{label} chưa có lịch giữ đủ 10% pin. Lịch đang dùng vẫn giữ nguyên.")
    delta = choice["delta_min"]
    cost = ("Thêm" if delta > 0 else "Bớt") + f" {abs(delta):g} phút" if delta else "Cùng thời gian"
    stops = choice["stops"]
    first = ("Ghé " + station_name(route_node(context, stops[0]["id"])) + " trước") if stops else "Đi thẳng"
    return reply(f"{label} dưới 10% pin trong {count(choice)} mô phỏng. {first}. {cost} so với lịch hiện tại.",
                 f"{label} dưới 10% pin trong {count(choice)} mô phỏng. {cost}.")


READ_TOOLS = (get_vehicle_profile, get_station_status, get_charge_schedule, predict_energy, estimate_highway, compare_risk,
              search_nearby_places, simulate_charge, compare_routes, propose_replan, lookup_manual)
