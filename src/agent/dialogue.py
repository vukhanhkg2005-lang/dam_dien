"""Turn scoped Vietnamese requests into allowlisted tool calls."""
import re

from langchain_core.messages import AIMessage

from ..assistant_nlu import (BLOCKED, INCIDENT_CUES, MODELS, OUTSIDE, PERCENT, SOC_VALUE,
                             extract_place, extract_soc, phrase)
from ..assistant_scope import normalize
from ..vehicles import VEHICLES
from .tools import (compare_risk, compare_routes, estimate_highway, get_charge_schedule, get_station_status, get_vehicle_profile,
                    lookup_manual, predict_energy, propose_replan, search_nearby_places, simulate_charge)

TOTAL = phrase(r"tong|ca (?:chuyen|tuyen|hanh trinh)|tat ca|cong lai|het thay")
PROFILE = phrase(r"dung luong|bao nhieu kwh|pin may kwh|thong so|ho so xe|cong suat sac")
STATUS = phrase(r"tinh trang|trang thai|con cho|trong khong|con trong|dang trong|con tru|con hoat dong|"
                r"con dung duoc|(?:day|hong|kin cho) (?:chua|khong)")
DESTINATION = phrase(r"(?:toi|den|tai|o) (?:dich|noi|diem cuoi)|cuoi (?:chuyen|hanh trinh)")
FOLLOW_UP = phrase(r"^(?:the|vay|neu|con|hay|doi sang|thu)|thi sao|(?:o|den|toi|luc|thoi gian|muc) do|tram (?:do|ay|nay)")
RANGE = phrase(r"km|bao xa|tam di|quang duong")
COMPARE = phrase(r"so sanh|nhanh (?:hon|nhat)|som hon|toi uu hon|phuong an nao|lua chon nao")
REVIEW = phrase(r"(?:chon|dung|xem|ap dung|lay|duyet) (?:phuong an|lich sac|muc) (?:vua roi|do|nay|ay)")
CURRENT = phrase(r"hien tai|lich goc|lich cu|da duyet|ban dau|thuc te")
STOP_COUNT = phrase(r"(?:dung|sac|ghe tram) (?:may|bao nhieu) (?:lan|tram)|"
                    r"(?:may|bao nhieu) lan (?:dung|sac)|(?:phai|can) (?:dung )?sac (?:nua )?khong")
UNRESOLVED_STATION = phrase(
    r"(?:tram|tru)(?: sac)? (?!(?:sac|do|ay|nay|dau|ke|tiep|cuoi|thu|hai|ba|o|tai|co|con|dang|"
    r"bao|bi|hong|loi|day|kin|het|mat|khong|toi|trong|nao|tren|sap|hoat|gan|da (?:day|hong|het)|[0-9]+)\b)[a-z0-9]+"
)
MINUTES = re.compile(r"(?<![\d.,])(-?\d+(?:[.,]\d+)?)\s*(?:ph[uú]t|p|min)\b", re.I)
TIME_ONLY = re.compile(r"(?:(?:the|vay|con|neu|chi|thu|sac|trong|lay|doi sang) )*"
                       r"\d+ *(?:phut|p|min)(?: (?:thi sao|duoc khong|du khong|thoi|nhe))?")
CHARGING = phrase("sac|nap dien")
RISK = phrase("rui ro (?:thieu |het |tut |ve )?pin|rui ro (?:cua )?(?:lich|hanh trinh)|"
              "nguy co (?:thieu|het|tut) pin|so sanh (?:cac )?(?:muc du phong|rui ro)|"
              "muc du phong (?:nao|pin nao)|lich sac (?:nao )?(?:it rui ro|an toan)")
STRATEGIES = {"balanced": phrase("can bang"), "cautious": phrase("than trong|uu tien (?:an toan|du phong)"),
              "fast": phrase("nhanh nhat|uu tien thoi gian")}
SPEED = re.compile(r"(?<![\d.,])(-?\d+(?:[.,]\d+)?)\s*(?:km\s*/?\s*(?:h|giờ|gio)|kph)\b", re.I)
SPEED_PAIR = re.compile(r"(?<![\d.,])(-?\d+)\s*(?:và|va|hay|với|voi|vs|so với|hoặc)\s*$", re.I)
SPEED_ONLY = re.compile(r"(?:the |vay )?con (\d{2,3})(?: thi sao)?")
UNKNOWN_STOP = re.compile(
    r"\b(?:sac|dung|tram sac) (?:o|tai) (?:tram )?"
    r"(?!(?:dau|day|do|nay|tram|cuoi|thu|ke|tiep)\b)\w+"
)
TWO_TIMES = re.compile(r"(?<![\d.,])(-?\d+(?:[.,]\d+)?)\s*(?:và|va|hay|hoặc|hoac|với|voi|vs|/)\s*-?\d+\s*(?:ph[uú]t|p|min)\b", re.I)
CATEGORY = {
    "cafe": phrase(r"ca phe|cafe|ca fe|coffee"),
    "rest": phrase(r"nghi (?:ngoi|chan)|cho nghi|cong vien"),
    "play": phrase(r"vui choi|tham quan|giai tri|di choi"),
    "food": phrase(r"an uong|quan an|nha hang|an (?:gi|o dau|trua|toi|sang)"),
}


def invoke_tool(tool, **args):
    call = {"name": tool.name, "args": args, "id": tool.name}
    return {"messages": [AIMessage(content="", tool_calls=[call])],
            "selected_tool": {"tool": tool.name, "args": args}}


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


def charge_times(question):
    values = MINUTES.findall(question)
    pair = TWO_TIMES.search(question)
    if pair:
        values.insert(0, pair[1])
    return values


def recent_trials(history):
    """Compare only consecutive simulations at the same station."""
    if history and history[-1].get("tool") == "compare_routes":
        args = history[-1]["args"]
        return args["station_id"], [args["first"], args["second"]]
    station = None
    times = []
    for turn in reversed(history):
        if turn.get("tool") != "simulate_charge":
            break
        args = turn["args"]
        if station and station != args["station_id"]:
            break
        station = args["station_id"]
        if args["minutes"] not in times:
            times.insert(0, args["minutes"])
        if len(times) == 2:
            break
    return station, times


def route_trial(context, history, station, times, comparing, include_range):
    values = [int(t) for t in times]
    if len(values) == 2 and values[0] == values[1]:
        return {"answer": "Hãy chọn hai thời lượng sạc khác nhau để so sánh."}
    if comparing and len(values) < 2:
        previous_station, previous = recent_trials(history)
        if previous_station == station:
            values = list(dict.fromkeys([*previous, *values]))[-2:]
        if len(values) < 2:
            return {"answer": "Bạn muốn so sánh hai thời lượng sạc nào tại cùng một trạm?"}
    stops = context.trip["active"]["stops"]
    if not any(s["id"] == station for s in stops):
        return {"answer": "Hãy chọn một trạm trong lịch sạc hiện tại."}
    if station == stops[-1]["id"]:
        return {"answer": "Chỉ có thể chỉnh thời gian ở các lần sạc trước trạm cuối."}
    if len(values) == 2:
        return invoke_tool(compare_routes, station_id=station, first=values[0], second=values[1])
    return invoke_tool(simulate_charge, station_id=station, minutes=values[0], include_range=include_range)


def route_energy(text, label, context, last, follow, named, vehicle):
    soc = extract_soc(context.question)
    previous = last.get("args", {})
    weather = None
    if phrase("neu|gia su|doi sang troi").search(text) or follow and last.get("tool") == "predict_energy":
        if phrase("troi kho|het mua").search(text):
            weather = "dry"
        elif phrase("mua").search(text):
            weather = "rain"
    if follow and last.get("tool") == "predict_energy" and (vehicle or soc is not None or weather or named):
        vehicle = vehicle or previous["vehicle_id"]
        soc = previous["soc"] if soc is None else soc
        weather = weather or previous["weather"]
    if label == "energy" and follow and phrase(r"(?:den|toi|o) do|tram (?:do|ay|nay)").search(text):
        named = named or previous.get("station_id")
    destination = DESTINATION.search(text)
    if vehicle or soc is not None or weather or label == "energy" and (named or destination):
        target = named if named != context.route["nodes"][-1]["id"] and not destination else None
        return invoke_tool(predict_energy, vehicle_id=vehicle, soc=soc, weather=weather, station_id=target)
    return {}


def highway_question(context, text, vehicle, last):
    previous = last.get("args", {}) if last.get("tool") == "estimate_highway" else {}
    matches = list(SPEED.finditer(context.question))
    speeds = [m[1] for m in matches]
    if len(matches) == 1:
        pair = SPEED_PAIR.search(context.question[:matches[0].start()])
        if pair:
            speeds.insert(0, pair[1])
    if previous and (short := SPEED_ONLY.fullmatch(text)):
        speeds = [short[1]]
    if not speeds and not (phrase("cao toc").search(text) and phrase("pin|hao|kwh|ton|dien").search(text)):
        return None
    if len(speeds) > 2 or any(not s.isdecimal() or not 80 <= int(s) <= 120 for s in speeds):
        return {"answer": "Hãy chọn tối đa hai tốc độ nguyên từ 80 đến 120 km/h để mô phỏng."}
    if previous and FOLLOW_UP.search(text) and not CURRENT.search(text):
        vehicle = vehicle or previous["vehicle_id"]
    vehicle = vehicle or context.vehicle.id
    if vehicle not in VEHICLES:
        return {"answer": "Hãy chọn mẫu xe để dự báo tiêu hao cao tốc."}
    selected = context.trip.get("highway", {}).get("speed", 100)
    rain = context.trip["weather"] == "rain"
    if phrase("troi mua|gap mua").search(text):
        rain = True
    elif phrase("troi kho|het mua").search(text):
        rain = False
    elif previous and FOLLOW_UP.search(text) and not CURRENT.search(text):
        rain = previous["rain"]
    return invoke_tool(estimate_highway, vehicle_id=vehicle, speed=int(speeds[0]) if speeds else selected,
                       second=int(speeds[1]) if len(speeds) > 1 else None, rain=rain)


def route_question(state, context):
    text = normalize(context.question)
    if BLOCKED.search(text) or OUTSIDE.search(text) or phrase("giam gia|khuyen mai|chiet khau").search(text):
        return {}
    label = state["extraction"]["intent"]
    models = MODELS.findall(text)
    vehicle = "vf" + models[-1] if models else None
    if vehicle and vehicle not in VEHICLES:
        return {"answer": "Mẫu xe này chưa có trong danh mục. Hãy chọn VF 3, 5, 6, 7, 8 hoặc 9."}
    if any(not 0 <= float(m[1].replace(",", ".")) <= 100
           for pattern in (PERCENT, SOC_VALUE) for m in pattern.finditer(context.question)):
        return {"answer": "Mức pin phải nằm trong khoảng từ 0 đến 100%."}
    trip = context.trip
    history = state.get("conversation_history", [])
    last = history[-1] if history else {}
    times = charge_times(context.question)
    if times and SPEED.search(context.question):
        return {"answer": "Hãy chọn tốc độ trong thiết lập chuyến trước khi thử thời lượng sạc."}
    if manual := state.get("manual"):
        return manual if "answer" in manual else invoke_tool(lookup_manual, **manual)
    if trip and trip["state"] == "active" and not times:
        modes = [key for key, pattern in STRATEGIES.items() if pattern.search(text)]
        if RISK.search(text) or (modes and (last.get("tool") == "compare_risk" or
                phrase("muc du phong|phuong an can bang|phuong an than trong|chien luoc").search(text))):
            if (SPEED.search(context.question) or vehicle and vehicle != context.vehicle.id
                    or phrase("neu troi|gia su|tram hong|tram day").search(text)):
                return {"answer": "Chỉ so sánh được rủi ro với cấu hình hiện tại. Hãy cập nhật chuyến trước."}
            target = modes[0] if len(modes) == 1 else "all"
            if not modes and phrase("dang dung|hien tai").search(text):
                target = "current"
            return invoke_tool(compare_risk, mode=target)
        highway = highway_question(context, text, vehicle, last)
        if highway:
            return highway
    if PROFILE.search(text) and (vehicle or trip and trip["state"] == "active"):
        return invoke_tool(get_vehicle_profile, vehicle_id=vehicle or context.vehicle.id)
    if not trip or trip["state"] != "active":
        return {}
    previous = last.get("args", {})
    previous_minutes = last.get("window", previous.get("minutes"))
    current = CURRENT.search(text)
    follow = bool(FOLLOW_UP.search(text) and not current)
    location_text = text
    charging = CHARGING.search(text)
    if times and charging:
        # In "sạc ở A ... đến B", only A is the stop being edited.
        target = re.compile(r" (?:den|toi) ").search(text, charging.end())
        if target:
            location_text = text[:target.start()]
    named = station_in_question(location_text, context)
    if named and not any(n["id"] == named for n in context.route["nodes"]):
        return {"answer": "Điểm bạn hỏi nằm ngoài tuyến đã chọn. Hãy kiểm tra lại tên trạm."}
    if not named and UNKNOWN_STOP.search(location_text):
        return {"answer": "Tôi chưa xác định được trạm này trên tuyến. Bạn cho biết tên trạm nhé."}
    status = STATUS.search(text) and not phrase("khong con cho").search(text)
    if not named and (status or times) and UNRESOLVED_STATION.search(location_text):
        return {"answer": "Chưa xác định được trạm trên tuyến. Hãy kiểm tra lại tên trạm."}
    if len(times) > 2 or any(not t.isdecimal() or not 5 <= int(t) <= 120 for t in times):
        return {"answer": "Hãy chọn một hoặc hai thời lượng sạc, từ 5 đến 120 phút nguyên."}
    comparing = bool(COMPARE.search(text))
    category = next((key for key, pattern in CATEGORY.items() if pattern.search(text)), None)
    visit = category or ("all" if label == "amenity" else None)
    if not visit and TIME_ONLY.fullmatch(text):
        visit = last.get("visit_category") or previous.get("category")
    review = REVIEW.search(text)
    use_previous = not current and (follow or comparing or review or visit or times and not charging)
    contextual = previous.get("station_id") if use_previous else None
    station = resolve_stop(text, context, named or contextual)
    if status and (named or phrase("tram|tru").search(text)):
        if not station:
            return {"answer": "Bạn muốn kiểm tra trạm nào trên tuyến?"}
        return invoke_tool(get_station_status, station_id=station)
    incident_text = re.sub(r"\b(?:o|tai) day\b", "", text)
    incident = next((kind for kind, pattern in INCIDENT_CUES.items() if pattern.search(incident_text)), None)
    if times or comparing or incident or review:
        soc = extract_soc(context.question)
        if ((vehicle and vehicle != context.vehicle.id) or (soc is not None and soc != trip["soc"])
                or len(set(models)) > 1):
            return {"answer": "Xe hoặc mức pin khác chuyến hiện tại. Hãy lập chuyến mới rồi thử lại."}
        if (trip["weather"] == "dry" and phrase("troi mua|gap mua").search(text)
                or trip["weather"] == "rain" and phrase("troi kho|het mua").search(text)):
            return {"answer": "Thời tiết khác chuyến hiện tại. Hãy chọn lại thời tiết và lập chuyến mới để thử."}
        if incident and (times or comparing):
            return {"answer": "Bạn muốn mô phỏng sự cố hay thử thời lượng sạc trên lịch hiện tại?"}
    if incident:
        affected = station if incident in ("full", "offline") else None
        return invoke_tool(propose_replan, incident=incident, station_id=affected)
    if times and not (contextual or named or charging):
        return {"answer": "Bạn muốn thử thời gian sạc ở trạm nào?"}
    if review and not times and not comparing:
        if not previous_minutes or not contextual or contextual != station:
            return {"answer": "Bạn muốn thử sạc bao nhiêu phút ở trạm nào?"}
        return route_trial(context, history, station, [previous_minutes], False, False)
    distance = bool(RANGE.search(text))
    if times or comparing:
        distance = distance or bool(follow and previous.get("include_range") and not visit
                                    and not phrase("pin|soc|phan tram").search(text))
        trial = route_trial(context, history, station, times, comparing, distance)
        if visit and "selected_tool" in trial:
            trial["visit_category"] = visit
        return trial
    if distance and follow and contextual == station and previous_minutes and not visit:
        return route_trial(context, history, station, [previous_minutes], False, True)
    if follow and named and label == "other" and not vehicle:
        if last.get("tool") == "get_charge_schedule":
            return invoke_tool(get_charge_schedule, station_id=named, scope="stop")
        if last.get("tool") == "search_nearby_places":
            return invoke_tool(search_nearby_places, station_id=named, category=previous["category"], minutes=None)
        if last.get("tool") == "get_station_status":
            return invoke_tool(get_station_status, station_id=named)
    if station and visit:
        minutes = previous_minutes if station == contextual else None
        return invoke_tool(search_nearby_places, station_id=station, category=visit, minutes=minutes)
    if not named and (STOP_COUNT.search(text) or label == "charge" and TOTAL.search(text)):
        if not current and last.get("tool") == "predict_energy" and not vehicle and extract_soc(context.question) is None:
            return invoke_tool(predict_energy, vehicle_id=previous["vehicle_id"], soc=previous["soc"],
                               weather=previous["weather"], station_id=None, include_schedule=True)
        if not vehicle and extract_soc(context.question) is None:
            return invoke_tool(get_charge_schedule, station_id=None, scope="total")
    energy = route_energy(text, label, context, last, follow, named, vehicle)
    if energy:
        return energy
    if label == "charge" or charging and phrase("phut|bao lau").search(text):
        scope = "total" if not named and TOTAL.search(text) else "stop"
        return invoke_tool(get_charge_schedule, station_id=station if scope == "stop" else None, scope=scope)
    return {}
