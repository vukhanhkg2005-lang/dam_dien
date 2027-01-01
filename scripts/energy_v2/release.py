"""Immutable canonical CSV. Rebuilds compare in memory and never replace the release."""
import gzip
import hashlib
import json
import tempfile
from pathlib import Path

from . import audit, readers
from .sources import ARCHIVE, BASE, BMW, CACHE, KU, OUT, RW, WINDOWS_SHA

# Hash of uncompressed, canonical UTF-8 CSV. Independent of gzip implementation.
LOCK = "29b226e4f6578492827997a17585068677fae35af739ddd6135ab951f1be8de4"
LICENSE = "https://creativecommons.org/licenses/by/4.0/"


def provenance():
    bmw = json.loads((BMW / "manifest.json").read_bytes())["sources"]["bmw.zip"]
    return dict(
        bmw=dict(**BASE, url=bmw["url"], original=bmw["original"], citation=bmw["credit"],
                 version="2020; v1 project archive pinned by SHA-256", license=bmw["license"],
                 hz=10, file="bmw.zip", doi="10.21227/6jr9-5235", clock="Time [s] from trip start"),
        rwth=dict(**ARCHIVE, file=RW, dataset="https://publications.rwth-aachen.de/record/979878",
                  license=LICENSE, version="1 (2024-03-26)", doi="10.18154/RWTH-2024-01907",
                  paper="https://doi.org/10.1016/j.est.2024.111030",
                  citation="Rücker, Fabian, Jan Figgener, Ilka Schoeneberger and Dirk Uwe Sauer (2024). "
                           "Dataset to Battery Electric Vehicles in Commercial Fleets: Use profiles, "
                           "battery aging, and open-access data. RWTH Aachen University.",
                  readme_sha256="d5c3cb8523050f06ce5f6502a71a8194f2243b43166807647d07f341a9065494",
                  hash_origin="Local SHA-256 of the official version 1 archive; ZIP CRC verified",
                  hz=1, clock="round((time_num-719529)*86400), local civil time, then relative to trip start",
                  specs_A10_kg_kwh_kmh=readers.SPECS),
        ku=dict(version="2.0 (2025-09-04)", doi="10.48804/8KPDTW", license=LICENSE,
                url="https://rdr.kuleuven.be/dataset.xhtml?persistentId=doi%3A10.48804%2F8KPDTW",
                paper="https://www.nature.com/articles/s41597-025-06148-5",
                citation="Aboubacar Yasko, Mohamed, Adamou Moussa Issaka, Fanghao Tian, Hussain Syed Kazmi, "
                         "Johan Driesen and Wilmar Martinez Martinez (2025). BEV energy dynamics dataset. KU Leuven RDR V2.",
                expected_from_catalogue=KU, local_sha256=None, admitted=False,
                reason="RDR intranet-only during holiday closure. No archive, README or field data verified locally."))


def encode(obj):
    return (json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n").encode()


def locked(raw):
    if hashlib.sha256(raw).hexdigest() != LOCK:
        raise ValueError("Frozen release mismatch. Do not replace V2. Investigate and version separately.")


def artifacts(raw, ingestion):
    locked(raw)
    rows = audit.decode(raw)
    splits = audit.split_manifest(rows, LOCK)
    stats = audit.quality(rows, readers.baseline(), ingestion)
    manifest = dict(version="2.0.0", sources=provenance(), admitted=["bmw", "rwth"],
                    baseline_sha256=WINDOWS_SHA, modified="Trip matching, motion filtering, 60 s integration, "
                    "pseudonymization, no absolute dates or coordinates, vehicle grouping.",
                    units=dict(power_w="-volts * amps; positive discharge", net_kwh="trapezoid(power_w, seconds)/3600000",
                               distance_km="trapezoid(kmh, seconds)/3600", kwh_100km="100 * net_kwh / distance_km",
                               temperatures="degrees Celsius", soc="percent, 0..100", missing="empty CSV field = null"),
                    derived=dict(file="windows.csv.gz", rows=len(rows), csv_bytes=len(raw), csv_sha256=LOCK,
                                 split_sha256=hashlib.sha256(encode(splits)).hexdigest(),
                                 quality_sha256=hashlib.sha256(encode(stats)).hexdigest()),
                    policy=dict(pretrip_context_only=["family", "mass_kg", "capacity_kwh"],
                                observed_features_are_not_inputs=True, calibration_is_not_test=True,
                                training_allowlist=[], model_trained=False))
    return {"manifest.json": encode(manifest), "split.json": encode(splits),
            "quality.json": encode(stats), "quality.md": markdown(stats, splits).encode()}


def markdown(stats, splits):
    labels = ("Tất cả", "≥80 km/h", "≥100 km/h", "≥120 km/h", ">25 °C", "≥30 °C",
              "≥100 km/h và >25 °C", "≥100 km/h và ≥30 °C")
    def cell(x):
        return f"{x['windows']} / {x['trips']} / {x['vehicles']}"
    sections = ("baseline", "rwth", "combined")
    lines = ["# Chất lượng dữ liệu điện năng V2", "",
             "Mỗi ô đếm **cửa sổ / chuyến / xe**. Một xe có thể đóng góp nhiều chuyến. "
             "V2 gồm lại đúng các cửa sổ BMW của bản gốc và phần bổ sung RWTH.", "",
             "| Điều kiện theo trung bình 60 giây | BMW gốc | RWTH mới | V2 |",
             "|---|---:|---:|---:|"]
    for label, group in zip(labels, audit.GROUPS, strict=True):
        lines.append("| " + label + " | " + " | ".join(cell(stats[k]["coverage"][group]) for k in sections) + " |")
    lines += ["", "| Tập | km tích phân | Giờ | km/h | °C môi trường | Thiếu nhiệt độ |",
              "|---|---:|---:|---|---|---:|"]
    for k in sections:
        s = stats[k]
        lines.append(f"| {k} | {s['km']:.2f} | {s['duration_s']/3600:.2f} | "
                     f"{s['speed_kmh'][0]:.2f} – {s['speed_kmh'][1]:.2f} | "
                     f"{s['ambient_c'][0]:.2f} – {s['ambient_c'][1]:.2f} | {s['missing_count']['ambient_c']} |")
    lines += ["", "## Phân tập cố định theo xe", "", "| Tập | Tổng | ≥100 km/h | ≥100 km/h và >25 °C |",
              "|---|---:|---:|---:|"]
    for k, group in splits["splits"].items():
        lines.append(f"| {k} | " + " | ".join(cell(group["coverage"][j]) for j in ("all", "ge100", "ge100_gt25")) + " |")
    lines += ["", "## Đối soát đầu vào", "",
              "| Nguồn | Tệp đo | Dòng đo | Chuyến đầu vào | Cửa sổ xét | Loại | Giữ | Có tái sinh | Nhãn âm |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for k, a in stats["ingestion"].items():
        n = stats[k]["coverage"]["all"]["windows"]
        diag = stats["labels"][k]
        lines.append(f"| {k} | {a['telemetry_files']} | {a['field_rows']} | {a['raw_trips']} | "
                     f"{a['candidate_windows']} | {a['candidate_windows']-n} | {n} | "
                     f"{diag['windows_with_regen']} | {diag['negative_windows']} |")
    lines += ["", "| Nguồn | Đơn vị loại và lý do | Số lượng |", "|---|---|---:|"]
    for k, a in stats["ingestion"].items():
        for reason, count in sorted(a.items()):
            if reason.startswith("reject_"):
                lines.append(f"| {k} | {reason[7:]} | {count} |")
    lines += ["", "## Kiểm tra chéo RWTH", ""]
    for field, label in (("power_check_kwh", "Năng lượng (kWh)"), ("odometer_delta_km", "Quãng đường (km)")):
        v = stats["labels"]["rwth"][field]
        lines.append(f"- {label} tích phân được {v['integrated']:.3f}, cột đối chiếu {v['reference']:.3f}. "
                     f"Chênh lệch tổng {v['relative_difference_pct']:+.2f}%.")
    p = stats["labels"]["rwth"]["profiles"]
    lines.append(f"- {p['paired_ge5km']} đoạn liên tục từ 5 km có tổng {p['integrated_ge5km']:.2f} km theo tốc độ "
                 f"và {p['odometer_ge5km']:.2f} km theo công-tơ-mét. Chưa hiệu chỉnh sai lệch.")
    lines += ["", "## Số cửa sổ khuyết theo cột", "", "| Cột | BMW | RWTH | V2 |", "|---|---:|---:|---:|"]
    for field in sorted(stats["combined"]["missing_count"]):
        lines.append("| " + field + " | " + " | ".join(str(stats[k]["missing_count"][field])
                                                      for k in ("bmw", "rwth", "combined")) + " |")
    lines += ["", "Nhiệt độ thiếu không được tính vào bất kỳ nhóm nhiệt độ nào. "
              "RWTH chưa bổ sung mẫu ≥100 km/h ở ≥30 °C. Tập final không có mẫu ≥100 km/h ở >25 °C.",
              "", "[Nguồn, từ điển, giới hạn và cách tái tạo](../../docs/energy_v2.md) · "
              "[Báo cáo máy đọc được](quality.json) · [Phân tập](split.json)", ""]
    return "\n".join(lines)


def compare(files):
    for name, expected in files.items():
        if (OUT / name).read_bytes() != expected:
            raise ValueError(f"Release mismatch: {name}")


def check():
    with gzip.open(OUT / "windows.csv.gz", "rb") as stream:
        raw = stream.read(3_000_000)
    locked(raw)
    ingestion = json.loads((OUT / "quality.json").read_bytes())["ingestion"]
    compare(artifacts(raw, ingestion))
    return raw


def build():
    b, a = readers.bmw()
    r, c = readers.rwth()
    rows = b + r
    assignments = audit.membership(rows)
    for row in rows:
        row["split"] = assignments[row["vehicle_id"]]
    raw = audit.csv_bytes(rows)
    files = artifacts(raw, {"bmw": a, "rwth": c})
    if OUT.exists():
        if check() != raw:
            raise ValueError("Different canonical payload")
        compare(files)
    else:
        with tempfile.TemporaryDirectory(dir=CACHE) as work:
            stage = Path(work) / "energy_v2"
            stage.mkdir()
            for name, content in files.items():
                (stage / name).write_bytes(content)
            (stage / "windows.csv.gz").write_bytes(gzip.compress(raw, compresslevel=9, mtime=0))
            stage.rename(OUT)
        check()
    return raw
