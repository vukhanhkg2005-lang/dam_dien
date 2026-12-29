"""Ground answers in reviewed passages. The planner owns all trip calculations."""
import re

from ..assistant_nlu import BLOCKED, MODELS, OUTSIDE, phrase
from ..assistant_scope import normalize
from .corpus import CARS
from .search import get_index

# Query expansions describe the requested field, never an answer or a source ID.
# A field may require a narrower condition within a family of safety instructions.
FIELDS = {
    "peak": ("peak", "công suất tối đa sạc nhanh DC", ""),
    "ac": ("ac", "giới hạn sạc AC điện xoay chiều", ""),
    "pack": ("pack", "dung lượng pin khả dụng", ""),
    "duration": ("duration", "thời gian sạc nhanh từ 10% lên 70%", ""),
    "range": ("range", "tầm đi theo chu trình công bố", ""),
    "stations": ("stations", "loại trụ sạc tương thích", ""),
    "home": ("home", "bộ sạc tại nhà", ""),
    "adapter": ("adapter", "sạc di động bộ chuyển đổi", ""),
    "connector": ("connector", "chuẩn đầu cắm trụ công cộng", ""),
    "hatch": ("hatch", "mở nắp hốc sạc", ""),
    "ports": ("ports", "số cổng sạc trên trụ", ""),
    "storage": ("care", "bảo quản pin thuê đỗ lâu ngày", "bao quan"),
    "repair": ("care", "lỗi pin sửa cáp cao áp", "cao ap"),
    "accident": ("care", "kiểm tra pin sau va chạm", "va cham"),
    "low": ("care", "pin thuê yếu dưới 5%", "duoi 5"),
    "cable": ("cable", "bảo quản bộ sạc cáp di động", ""),
    "fault": ("fault", "bộ sạc báo lỗi đèn nháy đỏ", ""),
    "blue": ("wall", "đèn xanh dương sạc treo tường", "xanh duong"),
    "start": ("wall", "khởi động sạc treo tường", "khoi dong"),
    "unlock": ("wall", "rút đầu sạc treo tường bị khóa", "rut"),
}
COMPOUND = {"power_limits": ("ac", "peak"), "station_limit": ("stations", "peak"),
            "fast_charge": ("peak", "duration")}
PER_CAR = {"peak", "ac", "pack", "duration", "range", "stations", "home", "adapter", "hatch", *COMPOUND}
UNKNOWN = "Chưa có tài liệu xác nhận thông tin này. Hãy kiểm tra hướng dẫn đúng phiên bản xe."
UNSUPPORTED_VF8 = phrase("the he moi|comfort")
FOLLOW = re.compile(r"(?:(?:the|vay|con|voi|xe|ban|cua|toi|thi|sao|nhe|vf *\d|eco|plus|awd) *)+")
FOLLOW_NEW_VF8 = re.compile(r"(?:(?:the he moi|comfort|the|vay|con|voi|xe|ban|cua|toi|thi|sao|nhe|vf *8) *)+")


def field_for(text, previous):
    def has(pattern):
        return phrase(pattern).search(text)

    # Distinguish vehicle limits from station ratings and from a trip simulation.
    if has("ac") and has("dc"):
        return "power_limits"
    power = has("toi da|may kw|bao nhieu kw|dinh|cong suat|gioi han|kw|peak")
    if has("sac") and has(r"\d+ (?:len|den|toi) \d+|10 70") and has("ac|dc|nhanh|theo hang|vf ?[356789]"):
        return "fast_charge" if power else "duration"
    if has("bao quan|cat giu|luu kho|cat cap") and has("cap|bo sac|day sac"):
        return "cable"
    if has("loi pin|pin (?:bi )?(?:hong|bao loi|gap su co|bi loi)|su co pin|thao (?:cap|pin)|sua (?:cap|pin)") or (
            has("cao ap") and has("thao|sua|hong|dut|loi")):
        return "repair"
    if has("va cham|tai nan|dam xe") and has("pin|xe dien"):
        return "accident"
    if has("pin thue") and has("duoi 5|con 5|yeu"):
        return "low"
    if has("pin") and has("bao quan|do lau|dau lau|de lau|lau ngay|luu kho|cat xe|khong su dung lau"):
        return "storage"
    if has("sac") and has("treo tuong|wallbox"):
        if has("rut|mo khoa|dung sac|ket thuc|thao"):
            return "unlock"
        if has("xanh duong|xanh lam"):
            return "blue"
        if has("khoi dong|xanh la|san sang"):
            return "start"
    if has("bo sac|sac di dong|he thong sac|den sac|sac bao loi") and has("den do|loi|nhay do|hong"):
        return "fault"
    if has("mo|bat") and has("nap sac|hoc sac|nap cong sac|cua sac"):
        return "hatch"
    if has("may cong|bao nhieu cong|so cong") and has("tru"):
        return "ports"
    if has("chuan (?:cong|dau|sac)|dau cam|ccs ?2|type ?2|loai cong sac|cong sac gi"):
        return "connector"
    if has("sac di dong|bo chuyen doi|adapter"):
        return "adapter"
    if has("sac (?:tai |o )?nha|bo sac tai nha"):
        return "home"
    if has("tru") and has("tuong thich|phu hop|loai tru|dung (?:duoc )?tru|sac duoc tru|cam duoc tru"):
        return "station_limit" if power and has("va|con|nhung") else "stations"
    if has("cao toc|den dich|lich sac|tram tiep|luc den|gia su|du phong|thoi tiet|trung binh"):
        return None
    documented = has("theo hang|cong bo|tai lieu|nha san xuat|thong so|vinfast")
    if has("nedc|wltp") or (documented and has("tam di|tam hoat dong|bao xa|km|quang duong")):
        return "range"
    if has("dung luong|kwh|pin kha dung") and (documented or has("plus|awd|eco") or previous):
        return "pack"
    if has("sac") and (has("10 (?:(?:len|den|toi) )?70") or
                       documented and has("bao lau|thoi gian|phut")):
        return "duration"
    if has("ac|xoay chieu|sac cham"):
        return "ac"
    if has("dc|mot chieu|sac nhanh|sac") and power:
        return "peak"
    if has("dc") and (previous or has("vf ?[356789]|xe")):
        return "peak"
    if previous and FOLLOW.fullmatch(text) and has("vf ?[356789]|eco|plus|awd"):
        return previous
    return None


def resolve(text, last, current):
    """Return bounded tool parameters only. Raw questions never enter graph history."""
    if BLOCKED.search(text) or OUTSIDE.search(text):
        return None
    prior = last.get("args", {}) if last.get("tool") == "lookup_manual" else {}
    if prior and last.get("references") and re.fullmatch(
            r"(?:(?:the|vay|cho toi|xem|xin|gui|cho minh|ban|lay|link) )*"
            r"(?:nguon|trich dan|tham khao|lay o dau)(?: (?:tu|o|dau|nao|vay|di|nhe|voi|tai lieu))*", text):
        return {**prior, "references": last["references"]}
    field = field_for(text, prior.get("field"))
    cars = set(MODELS.findall(text))
    if not field:
        # A short trim switch can inherit a prior vehicle-specific manual topic.
        if (prior.get("field") in PER_CAR and UNSUPPORTED_VF8.search(text)
                and FOLLOW_NEW_VF8.fullmatch(text)
                and (cars == {"8"} or (not cars and prior.get("vehicle_id") in ("vf8", "vf8plus")))):
            return {"answer": UNKNOWN}
        return None
    if len(cars) > 1 or phrase("eco va plus|plus va eco").search(text):
        return {"answer": "Hãy hỏi từng phiên bản xe để tôi đối chiếu đúng tài liệu."}
    if phrase("20[0-9]{2}|pro|max|lux|standard|tesla|byd|hyundai|kia|vinfast lux|vf e34").search(text):
        return {"answer": UNKNOWN}
    vehicle = "vf" + next(iter(cars)) if cars else None
    if not vehicle:
        vehicle = current if phrase("xe (?:cua )?(?:toi|minh|nay)|dang chon").search(text) else prior.get("vehicle_id")
        vehicle = vehicle or current
    if field in PER_CAR and vehicle not in CARS:
        return {"answer": "Bạn muốn tra tài liệu cho xe nào? Hãy cho biết mẫu xe và phiên bản."}
    if vehicle and field in PER_CAR:
        model = vehicle[:3]
        # The reviewed VF 8 documents cover Eco/Plus, not the new generation.
        if model == "vf8" and UNSUPPORTED_VF8.search(text):
            return {"answer": UNKNOWN}
        if phrase("awd|hai cau").search(text):
            vehicle = model + "awd"
        elif phrase("plus").search(text):
            vehicle = model if model == "vf5" else model + "plus"
        elif phrase("eco").search(text):
            vehicle = model if model != "vf5" else None
        if vehicle not in CARS:
            return {"answer": UNKNOWN}
    if field in ("duration", "fast_charge"):
        numbers = re.findall(r"\b\d+\b", MODELS.sub("", text))
        if phrase("ac|sac cham").search(text) or (numbers and numbers != ["10", "70"]):
            return {"answer": UNKNOWN}
    return {"vehicle_id": vehicle if vehicle in CARS else None, "field": field}


def supported(hits, vehicle_id, field, text, rating):
    topic, _, condition = FIELDS[field]
    if field == "ports":
        condition = rating
    if field == "peak" and vehicle_id in ("vf9", "vf9plus"):
        topic = "missing"
    for chunk in hits.ranked[:6]:
        if chunk.topic != topic or condition not in normalize(chunk.passage):
            continue
        if field in PER_CAR and vehicle_id not in chunk.cars:
            continue
        if field == "range" and any(unit in text and unit not in normalize(chunk.body) for unit in ("wltp", "nedc")):
            continue
        return chunk
    return None


def lookup(question, vehicle_id, field, references=None):
    fields = COMPOUND.get(field, (field,))
    if references:
        # Resolve only IDs from the authenticated last turn, against the current manifest.
        by_id = {c.id: c for c in get_index().chunks}
        previous = [by_id.get(key) for key in references]
        if len(previous) != len(fields) or any(
                not c or ("*" not in c.cars and vehicle_id not in c.cars) for c in previous):
            return {"answer": UNKNOWN}
        return compose(previous, fields, "reference")
    rating = None
    if field == "ports":
        ratings = re.findall(r"(?<![\w.,])(\d+(?:[.,]\d+)?)\s*kw\b", question, re.I)
        if not ratings:
            return {"answer": "Bạn muốn hỏi số cổng của trụ công suất bao nhiêu kW?"}
        if len(ratings) != 1 or ratings[0] not in ("120", "150", "250"):
            return {"answer": UNKNOWN}
        rating = ratings[0]
    expansion = " ".join(FIELDS[f][1] for f in fields)
    hits = get_index().search(question, vehicle_id, expansion=expansion)
    evidence = [supported(hits, vehicle_id, f, normalize(question), rating) for f in fields]
    if not all(evidence):
        return {"answer": UNKNOWN, "retrieval": hits.mode}
    return compose(evidence, fields, hits.mode)


def compose(evidence, fields, mode):
    answer = " ".join(c.body for c in evidence)
    short = answer
    if len(answer.split()) > 24:
        peak = evidence[fields.index("peak")]
        short = peak.body + " Dừng xe an toàn để xem thêm."
    return {"answer": answer, "short": short, "sources": [c.citation() for c in evidence], "retrieval": mode}
