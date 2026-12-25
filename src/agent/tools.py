"""Read-only LangGraph tools. The server injects the authenticated trip snapshot."""
from typing import Annotated, Any, Literal

from langchain_core.tools import tool
from langgraph.prebuilt import ToolRuntime
from pydantic import Field

from ..planner import station_feed
from ..vehicles import VEHICLES

TripRuntime = ToolRuntime[Any, dict]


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


@tool
def get_charge_schedule(station_id: str | None, scope: Literal["total", "stop"], runtime: TripRuntime) -> dict:
    """Read the remaining charge and queue durations, for one stop or the trip."""
    trip = runtime.context.trip
    stops = trip["active"]["stops"]
    if not stops:
        return reply("Theo kế hoạch, bạn có thể đến đích mà không cần sạc.")
    if scope == "total":
        minutes = sum(s["charge_min"] for s in stops)
        wait = sum(s.get("queue_min", 0) for s in stops)
        return reply(f"Còn {len(stops)} lần sạc. Tổng dừng {minutes + wait:g} phút, "
                     f"gồm {minutes:g} phút sạc và {wait:g} phút chờ.",
                     f"Còn {len(stops)} lần sạc, tổng cộng {minutes + wait:g} phút kể cả chờ.")
    stop = scheduled_stop(trip["active"], station_id)
    if not stop:
        return reply("Điểm này không nằm trong lịch sạc còn lại.")
    minutes, wait = stop["charge_min"], stop.get("queue_min", 0)
    return reply(f"Tại {station_name(stop)}, sạc {minutes:g} phút và chờ {wait:g} phút. "
                 f"Tổng dừng {minutes + wait:g} phút.")


@tool
def predict_energy(vehicle_id: str | None, soc: Annotated[float | None, Field(ge=0, le=100)],
                   weather: Literal["rain", "dry"] | None, station_id: str | None,
                   runtime: TripRuntime) -> dict:
    """Recompute a hypothetical trip from the current checkpoint or inspect an approved arrival."""
    context = runtime.context
    trip = context.trip
    vehicle = VEHICLES.get(vehicle_id) if vehicle_id else context.vehicle
    if not vehicle:
        return reply("Chưa có hồ sơ cho mẫu xe này.")
    initial = trip["soc"] if soc is None else soc
    weather = weather or trip["weather"]
    modified = (vehicle.id, initial, weather) != (context.vehicle.id, trip["soc"], trip["weather"])
    plan = trip["active"]
    if modified:
        scenario = dict(trip, vehicle_id=vehicle.id, soc=initial, weather=weather)
        plan = context.plan_trip(scenario)
    if not plan:
        return reply("Mô phỏng chưa tìm được lộ trình giữ đủ 10% pin. Hãy kiểm tra lại mức pin hoặc điểm đi.")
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
                         runtime: TripRuntime) -> dict:
    """Select a visit that fits both walks and the scheduled charging window."""
    context = runtime.context
    stop = scheduled_stop(context.trip["active"], station_id)
    if not stop:
        return reply("Điểm này không nằm trong lịch sạc còn lại.")
    node = route_node(context, station_id)
    window = stop["charge_min"]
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
                 f'Ghé {name}. Cả đi và về dự kiến {duration:g} phút.')


READ_TOOLS = (get_vehicle_profile, get_station_status, get_charge_schedule, predict_energy, search_nearby_places)
