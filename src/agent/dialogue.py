"""Turn scoped Vietnamese requests into allowlisted tool calls."""
import re

from langchain_core.messages import AIMessage

from ..assistant_nlu import BLOCKED, MODELS, OUTSIDE, extract_place, extract_soc, phrase
from ..assistant_scope import normalize
from ..vehicles import VEHICLES
from .tools import (get_charge_schedule, get_station_status, get_vehicle_profile, predict_energy,
                    search_nearby_places)

TOTAL = phrase(r"tong|ca (?:chuyen|tuyen|hanh trinh)|tat ca|cong lai|het thay")
PROFILE = phrase(r"dung luong|bao nhieu kwh|pin may kwh|thong so|ho so xe|cong suat sac")
STATUS = phrase(r"tinh trang|trang thai|con cho|trong khong|con trong|dang trong|con tru|con hoat dong|con dung duoc")
DESTINATION = phrase(r"(?:toi|den|tai|o) (?:dich|noi|diem cuoi)|cuoi (?:chuyen|hanh trinh)")
CATEGORY = {
    "cafe": phrase(r"ca phe|cafe|ca fe|coffee"),
    "rest": phrase(r"nghi (?:ngoi|chan)|cho nghi|cong vien"),
    "play": phrase(r"vui choi|tham quan|giai tri|di choi"),
    "food": phrase(r"an uong|quan an|nha hang|an (?:gi|o dau|trua|toi|sang)"),
}


def invoke_tool(tool, **args):
    call = {"name": tool.name, "args": args, "id": "trip-query"}
    return {"messages": [AIMessage(content="", tool_calls=[call])]}


def station_in_question(text, context):
    """Disambiguate e.g. two Long Thành stations using the selected corridor."""
    for node in context.route["nodes"]:
        for alias in node["name"].split("·"):
            if phrase(re.escape(normalize(alias))).search(text):
                return node["id"]
    return extract_place(text)


def resolve_stop(text, context, named):
    if named:
        return named
    stops = context.trip["active"]["stops"]
    if not stops:
        return None
    if phrase(r"(?:lan|tram|diem)(?: sac)? cuoi").search(text):
        return stops[-1]["id"]
    ordinal = re.search(r"\b(?:lan|tram|diem)(?: sac)? (?:thu )?(\d+|hai|ba)\b", text)
    if ordinal:
        value = ordinal[1]
        index = int({"hai": "2", "ba": "3"}.get(value, value)) - 1
        return stops[index]["id"] if 0 <= index < len(stops) else None
    return stops[0]["id"]


def route_question(state, context):
    text = normalize(context.question)
    if BLOCKED.search(text) or OUTSIDE.search(text):
        return {}
    label = state["extraction"]["intent"]
    models = MODELS.findall(text)
    vehicle = "vf" + models[-1] if models else None
    if vehicle and vehicle not in VEHICLES:
        return {"answer": "Mẫu xe này chưa có trong danh mục. Hãy chọn VF 3, 5, 6, 7, 8 hoặc 9."}
    trip = context.trip
    if PROFILE.search(text) and (vehicle or trip and trip["state"] == "active"):
        return invoke_tool(get_vehicle_profile, vehicle_id=vehicle or context.vehicle.id)
    if not trip or trip["state"] != "active":
        return {}
    named = station_in_question(text, context)
    if named and not any(n["id"] == named for n in context.route["nodes"]):
        return {"answer": "Điểm bạn hỏi nằm ngoài tuyến đã chọn. Hãy kiểm tra lại tên trạm."}
    station = resolve_stop(text, context, named)
    if STATUS.search(text) and (named or phrase("tram|tru").search(text)):
        if not station:
            return {"answer": "Bạn muốn kiểm tra trạm nào trên tuyến?"}
        return invoke_tool(get_station_status, station_id=station)
    category = next((key for key, pattern in CATEGORY.items() if pattern.search(text)), None)
    if station and (label == "amenity" or category):
        return invoke_tool(search_nearby_places, station_id=station, category=category or "all")
    soc = extract_soc(context.question)
    weather = None
    if phrase(r"neu|gia su|doi sang troi").search(text):
        if phrase("troi kho|het mua").search(text):
            weather = "dry"
        elif phrase(r"mua|mua lon").search(text):
            weather = "rain"
    if vehicle or soc is not None or weather or label == "energy" and (named or DESTINATION.search(text)):
        target = named if named != context.route["nodes"][-1]["id"] and not DESTINATION.search(text) else None
        return invoke_tool(predict_energy, vehicle_id=vehicle, soc=soc, weather=weather, station_id=target)
    if label == "charge" or phrase(r"sac|nap dien").search(text) and phrase("phut|bao lau").search(text):
        scope = "total" if not named and TOTAL.search(text) else "stop"
        return invoke_tool(get_charge_schedule, station_id=station if scope == "stop" else None, scope=scope)
    return {}
