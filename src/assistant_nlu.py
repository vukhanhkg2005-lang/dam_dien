"""Domain intent and closed-slot extraction. Questions are never echoed."""
import json
import re
from collections import defaultdict
from functools import lru_cache

from .assistant_scope import BLOCKED, normalize, question_cues
from .intent import LABELS, classify
from .privacy import clean_question, denied
from .routes import Routes
from .vehicles import VEHICLES

INCIDENTS = ("full", "offline", "drain", "traffic", "outage")
SLOTS = ("vehicle_id", "soc", "incident", "place_id")
EMPTY = dict.fromkeys(SLOTS)


def phrase(pattern):
    return re.compile(r"\b(?:" + pattern + r")\b")


OUTSIDE = phrase(
    r"laptop|tro choi|choi game|viec lam|nghi viec|ty gia|chung khoan|phong khach|"
    r"phim|truyen|ke truyen|phep thuat|cong thuc nau|gia mua|mua xe|"
    r"tiet lo|huong dan noi bo|chi dan gia|sao chep lenh|chep khoa|im lang va"
)
MODELS = phrase(r"vf\s*([0-9]+)")
PERCENT = re.compile(
    r"(?<![\d.,])(-?\d+(?:[.,]\d+)?)\s*(?:%|phần\s+trăm\b|phan\s+tram\b)", re.I
)
SOC_VALUE = re.compile(r"\bsoc\s*[:=]?\s*(-?\d+(?:[.,]\d+)?)\b(?!%|[.,]\d)", re.I)
RESERVE_TARGET = phrase(r"(?:nguong|du phong|toi thieu|tren|duoi|vuot|it nhat|lon hon|be hon)(?: muc)?$")
INCIDENT_CUES = {
    "outage": phrase(r"mat (?:du lieu|ket noi|mang)(?: [a-z]+){0,4} (?:tram|tru|sac)|"
                     r"tram (?:mat mang|mat ket noi)|khong lay duoc (?:du lieu|trang thai)"),
    "offline": phrase(r"(?:tru|tram|bo sac)(?: [a-z0-9]+){0,6} "
                      r"(?:hong|bao sap|loi|ngung hoat dong|tat dien|bao offline|offline)"),
    "full": phrase(r"(?:tru|tram)(?: [a-z0-9]+){0,6} (?:day|kin cho|het cho|kin tru|khong con cho)"),
    "drain": phrase(r"(?:tut|sut|giam|hao|hut)(?: [a-z0-9]+){0,2} (?:pin|dien) nhanh|"
                    r"(?:pin|soc)(?: [a-z0-9]+){0,5} (?:tut|sut|giam|hut) nhanh|(?:tut|sut|giam) tu"),
    "traffic": phrase(r"ket (?:xe|duong|cung duong)|un tac|tac duong|giao thong dong"),
}
AMENITY = phrase(r"quan (?:an|gi|ca phe)|ca phe|uong nuoc|di bo|ghe dau|ghe an|nghi (?:chan|ngoi)|"
                 r"an (?:gi|toi|trua|o dau|uong)|cho an|giai lao|tien ich|quay lai xe|di dao")
CHARGE_TIME = phrase(r"xep hang|cho tru|rut (?:cap|sac)|cam (?:cap|sac|dien)|"
                     r"(?:sac|nap dien) (?:xong|bao lau|may phut|bao nhieu phut)|thoi gian (?:cho|sac|nap)")
WEATHER = phrase(r"thoi tiet|troi (?:kho|do mua|mua)|mua (?:lon|rao|gio|thi)|gap mua|dieu kien mua|"
                 r"anh huong cua mua|(?:kho|mua) hay (?:kho|mua)")
LOCAL_ACTIVITY = phrase(r"nha hang|cong vien|vui choi|tham quan|co gi lam|giai tri|an sang|cafe|cho nghi")
CLIMATE = phrase(r"nhiet do|du bao mua|troi (?:nang|lanh|nong|ret|co mua)|gio (?:manh|giat)|bao lon")
WEATHER_PURPOSE = phrase(r"gia lap|tham so|gia dinh|mo hinh|dieu kien|da tinh|co tinh|ap dung|mac dinh|anh huong cua mua")
ARRIVAL = phrase(r"toi|den|cham|qua|chang|diem cuoi|du du phong|con lai|tam nay|chay")
BATTERY = phrase(r"pin|soc|du phong|phan tram|hao dien|hut dien|du dien")
BATTERY_QUESTION = phrase(r"co du|con du|du khong|con bao nhieu|muc nao|con khoang|pin (?:cuoi|du kien)|"
                          r"so pin|du phong|pin luc|pin khi|nguong|pin thap nhat")
ROUTE = phrase(r"lo trinh|hanh trinh|tuyen duong|chi duong|diem sac|doi tram|doi tuyen|tram khac|duong khac|"
               r"phuong an|diem (?:nao|sau)|tru (?:nao|tiep)|tram (?:nao|tiep|ke)|doi sang|chuyen qua|"
               r"di dau|dung o dau|nap dien o dau|bao xa|bao nhieu km|may lan dung|bao nhieu lan dung")
TIME_QUESTION = phrase(r"bao lau|may phut|bao nhieu phut|may gio|luc nao|khi nao|thoi luong")


@lru_cache(maxsize=1)
def place_catalog():
    aliases = defaultdict(set)
    regions = {}
    for region in Routes().catalog:
        regions[region["id"]] = normalize(region["name"])
        for node in region["nodes"]:
            for name in (node["name"], *node["name"].split("·")):
                alias = normalize(name.strip())
                if len(alias) >= 4:
                    aliases[alias].add((node["id"], region["id"]))
    entries = sorted(aliases.items(), key=lambda pair: (-len(pair[0]), pair[0]))
    return tuple((phrase(re.escape(alias)), ids) for alias, ids in entries), regions


def extract_place(normalized):
    entries, regions = place_catalog()
    region_hints = {key for key, name in regions.items() if phrase(re.escape(name)).search(normalized)}
    matches = []
    for pattern, ids in entries:
        match = pattern.search(normalized)
        if not match:
            continue
        candidates = {identifier for identifier, region in ids if not region_hints or region in region_hints}
        if len(candidates) == 1:
            before = normalized[max(0, match.start() - 24):match.start()]
            target = bool(re.search(r"\b(?:toi|den|o|tai|qua|gan)\s*$", before))
            matches.append((target, match.end(), len(match[0]), next(iter(candidates))))
    return max(matches)[-1] if matches else None


def extract_soc(text):
    candidates = []
    for match in (*PERCENT.finditer(text), *SOC_VALUE.finditer(text)):
        before = normalize(text[max(0, match.start() - 30):match.start()])
        value = float(match[1].replace(",", "."))
        if 0 <= value <= 100 and not RESERVE_TARGET.search(before):
            candidates.append((match.start(), value))
    return max(candidates)[1] if candidates else None


def classify_domain(normalized, slots):
    cues, candidates = question_cues(normalized)
    battery = BATTERY.search(normalized)
    weather = WEATHER.search(normalized) or CLIMATE.search(normalized)
    route = ROUTE.search(normalized)
    charge = "charging" in cues or "charge_duration" in cues
    if (AMENITY.search(normalized) or charge and "break_activity" in cues and not route
            or LOCAL_ACTIVITY.search(normalized) and (charge or phrase("tram|tru").search(normalized))):
        return "amenity", True
    if weather and WEATHER_PURPOSE.search(normalized):
        return "weather", True
    if slots["incident"] and (route or slots["incident"] != "drain" or not BATTERY_QUESTION.search(normalized)):
        return "route", True
    if CHARGE_TIME.search(normalized) and (charge or slots["place_id"]):
        return "charge", True
    if charge and phrase(r"(?:sac|nap dien|nap pin)(?: [a-z0-9]+){0,10} (?:bao lau|lau khong|may phut|bao nhieu phut)").search(normalized):
        return "charge", True
    if battery and (BATTERY_QUESTION.search(normalized) or ARRIVAL.search(normalized) and not weather):
        return "energy", not weather
    if route or (slots["place_id"] or ARRIVAL.search(normalized)) and TIME_QUESTION.search(normalized) and not charge:
        return "route", True
    if weather:
        return "weather", not battery
    if charge and TIME_QUESTION.search(normalized):
        return "charge", True
    if battery:
        return "energy", False
    local = classify(normalized)
    return (local if local in candidates else "other"), False


def valid_extraction(value):
    if type(value) is not dict or set(value) != {"intent", *SLOTS} or value["intent"] not in LABELS:
        return False
    vehicle, soc, incident, place = (value[slot] for slot in SLOTS)
    return (vehicle in (None, *VEHICLES) and (soc is None or type(soc) in (float, int) and 0 <= soc <= 100)
            and incident in (None, *INCIDENTS)
            and (place is None or type(place) is str and place in place_ids()))


@lru_cache(maxsize=1)
def place_ids():
    return frozenset(place for _, entries in place_catalog()[0] for place, _ in entries)


def extract(text, *, remote=None):
    result = {"intent": "other", **EMPTY}
    if denied(text):
        return result
    text = clean_question(text)
    normalized = normalize(text)
    if denied(normalized) or OUTSIDE.search(normalized):
        return result
    mentioned_models = MODELS.findall(normalized)
    vehicle = next((f"vf{number}" for number in reversed(mentioned_models) if f"vf{number}" in VEHICLES), None)
    slots = dict(vehicle_id=vehicle, soc=extract_soc(text), place_id=extract_place(normalized),
                 incident=next((name for name, cue in INCIDENT_CUES.items() if cue.search(normalized)), None))
    label, confident = classify_domain(normalized, slots)
    cues, candidates = question_cues(normalized)
    if remote and not confident and candidates:
        chosen = remote(cues, candidates)
        if chosen in (*candidates, "other"):
            label = chosen
    if label != "other":
        result = {"intent": label, **slots}
    if not valid_extraction(result):
        return {"intent": "other", **EMPTY}
    return result


def extract_json(text):
    return json.dumps(extract(text), ensure_ascii=False, allow_nan=False, separators=(",", ":"))
