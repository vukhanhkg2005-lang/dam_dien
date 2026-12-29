"""Compare paired trip-level out-of-fold predictions and replay fitted curves separately."""
import csv
import json
import math
from collections import defaultdict
from statistics import fmean

from src.model_registry import ROOT, digest, unpack
from src.risk import SCALE, quantile


def label_index(rows):
    indexed = {}
    for row in rows:
        key = row["trip"]
        if (not isinstance(key, str) or not key or key in indexed
                or any(type(row[k]) not in (int, float) or not math.isfinite(row[k]) or row[k] <= 0
                       for k in ("point", "observed", "p80", "p95"))
                or row["p80"] > row["p95"]):
            raise ValueError("Missing, duplicate or invalid trip measurements")
        indexed[key] = row
    return indexed


def summary(rows):
    return dict(mae=fmean(abs(r["observed"] - r["point"]) for r in rows),
                p80_hits=sum(r["observed"] <= r["p80"] for r in rows),
                p95_hits=sum(r["observed"] <= r["p95"] for r in rows))


def evidence(bundle, groups, hashes):
    curve, scores = unpack(bundle)
    report = json.loads(bundle["eval/risk_calibration.json"])
    audit = json.loads(bundle["eval/highway.json"])
    records = label_index(report["outer"])
    if (json.loads(bundle["models/highway.json"])["sources"] != hashes
            or records.keys() != groups.keys() or len(scores) != len(groups)
            or audit["held_out_trips"] != len(records) or report["trips"] != len(records)):
        raise ValueError("Wrong data snapshot or fold membership")
    for key, segments in groups.items():
        observed = fmean([y for v, t, y in segments], weights=[v for v, t, y in segments])
        if abs(records[key]["observed"] - observed) > 0.000001:
            raise ValueError("Holdout labels differ from the energy snapshot")
    # The report rounds both inputs to six decimals. Check the implied ratios
    # using bounds so rounding at an integer basis point does not fail a release.
    def ratios(eps):
        return sorted(math.ceil((r["observed"] + eps) / (r["point"] - eps) * SCALE)
                      for r in records.values())
    if not all(lo <= score <= hi for lo, score, hi in zip(ratios(-5e-7), scores, ratios(5e-7))):
        raise ValueError("Calibration scores do not reproduce the held-out residuals")
    metrics = summary(records.values())
    if (any(report[k] != metrics[k] for k in ("p80_hits", "p95_hits"))
            or any(report[f"p{p}_bp"] != quantile(scores, p) for p in (80, 95))
            or abs(audit["metrics"]["all"]["model"]["trip_mae"] - metrics["mae"]) > 1e-5):
        raise ValueError("Audit metrics disagree with held-out predictions")
    return curve, records, metrics


def compare(champion, candidate):
    data = ROOT / "data" / "energy"
    hashes = {name: digest((data / name).read_bytes()) for name in ("windows.csv", "bev.csv")}
    groups = defaultdict(list)
    with (data / "windows.csv").open(encoding="utf-8", newline="") as source:
        for r in csv.DictReader(source):
            groups[r["trip"]].append(tuple(float(r[k]) for k in ("kmh", "temp_c", "kwh_100km")))
    old, refs, base = evidence(champion, groups, hashes)
    new, trials, test = evidence(candidate, groups, hashes)
    deltas = [abs(trials[t]["point"] - refs[t]["observed"]) - abs(refs[t]["point"] - refs[t]["observed"])
              for t in groups]
    # These final curves were fitted on all windows. This checks serving behavior,
    # not held-out accuracy. No trip state is created, resumed or updated.
    shifts = [abs(new.predict(v, c) / old.predict(v, c) - 1)
              for rows in groups.values() for v, c, _ in rows]
    passed = (fmean(deltas) <= 0 and test["p80_hits"] >= base["p80_hits"]
              and test["p95_hits"] >= base["p95_hits"] and max(shifts) <= 0.10)
    return dict(passed=passed, paired_trips=len(groups), windows=len(shifts), mae_delta=fmean(deltas),
                champion_mae=base["mae"], max_relative_shift=max(shifts),
                improved=sum(d < 0 for d in deltas), worse=sum(d > 0 for d in deltas), **test)


def drift(bundle, rows):
    """One independent, labelled observation per trip, in kWh/100 km."""
    reference = json.loads(bundle["eval/risk_calibration.json"])["outer"]
    batch = label_index(rows)
    if len(batch) < 30:
        raise ValueError("At least 30 distinct labelled trips required")
    ref, actual = summary(reference), summary(batch.values())
    ratio = actual["mae"] / ref["mae"]
    miss = 1 - actual["p95_hits"] / len(batch)
    return dict(alert=ratio > 1.25 or miss > .10, trips=len(batch), reference_trips=len(reference),
                reference_mae=ref["mae"], mae_ratio=ratio, p95_miss_rate=miss, **actual)
