"""Nested trip-wise cross-fitting for a relative energy error distribution."""
import argparse
import hashlib
import itertools
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.train_highway import DATA, fit, read
from src.highway import MODEL, features, load_model
from src.risk import ARTIFACT, REPORT, SCALE, quantile


def calibrate():
    manifest = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
    rows = read("windows.csv", manifest)
    speed, temp, y = np.array([[float(r[k]) for k in ("kmh", "temp_c", "kwh_100km")] for r in rows]).T
    groups = np.array([r["trip"] for r in rows])
    trips = np.unique(groups).tolist()
    x = np.array([features(v, t) for v, t in zip(speed, temp)])
    # Equal time windows: speed weights convert rates into a per-distance trip average.
    means, actual, masks = {}, {}, {}
    for trip in trips:
        mask = groups == trip
        masks[trip] = mask
        means[trip] = np.average(x[mask], weights=speed[mask], axis=0)
        actual[trip] = float(np.average(y[mask], weights=speed[mask]))
    curve = load_model()
    refit = fit(x, y)
    if (not np.allclose(refit.coef_, curve.weights, atol=1e-7, rtol=0)
            or abs(refit.intercept_ - curve.intercept) > 1e-7):
        raise ValueError("Reproduce the Phase 2 fit before calibrating")
    pred, inner = {}, {t: [] for t in trips}
    scores = []
    ablation = {key: [] for key in ("constant", "speed_only", "speed_temperature")}
    for trip in trips:
        train = ~masks[trip]
        for name, n in zip(ablation, (0, 1, 3)):
            if n:
                model = fit(x[train, :n], y[train])
                estimate = float(means[trip][:n] @ model.coef_ + model.intercept_)
            else:
                estimate = float(y[train].mean())
            ablation[name].append(abs(estimate - actual[trip]))
        pred[trip] = estimate
        scores.append(math.ceil(actual[trip] / estimate * SCALE))

    # For outer test i, estimate each calibration residual j on a model trained
    # without either i or j. Reuse only the fit, never the target, for (j, i).
    pairs = 0
    for a, b in itertools.combinations(trips, 2):
        train = ~(masks[a] | masks[b])
        fit_ab = fit(x[train], y[train])
        for test, held in ((a, b), (b, a)):
            estimate = float(means[held] @ fit_ab.coef_ + fit_ab.intercept_)
            inner[test].append(actual[held] / estimate)
        pairs += 1

    outer = []
    for t in trips:
        ratios = sorted(inner[t])
        width = quantile(sorted(abs(r - 1) for r in ratios), 95)
        outer.append(dict(trip=t, observed=round(actual[t], 6), point=round(pred[t], 6),
                          low=round(max(0, 1 - width) * pred[t], 6), high=round((1 + width) * pred[t], 6),
                          p80=round(quantile(ratios, 80) * pred[t], 6),
                          p95=round(quantile(ratios, 95) * pred[t], 6)))
    scores.sort()
    artifact = dict(schema=1, model_sha256=hashlib.sha256(MODEL.read_bytes()).hexdigest(), ratios_bp=scores)
    raw = (json.dumps(artifact, indent=2) + "\n").encode()
    report = dict(method="Nested leave-one-trip-out, empirical relative errors", pair_fits=pairs,
                  risk_sha256=hashlib.sha256(raw).hexdigest(), trips=len(outer),
                  trip_mae={k: round(float(np.mean(v)), 5) for k, v in ablation.items()},
                  interval95_hits=sum(r["low"] <= r["observed"] <= r["high"] for r in outer),
                  mean_width=round(float(np.mean([r["high"] - r["low"] for r in outer])), 5),
                  p80_hits=sum(r["observed"] <= r["p80"] for r in outer),
                  p95_hits=sum(r["observed"] <= r["p95"] for r in outer),
                  p80_bp=quantile(scores, 80), p95_bp=quantile(scores, 95), outer=outer)
    return raw, report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    raw, report = calibrate()
    if args.check:
        if ARTIFACT.read_bytes() != raw or json.loads(REPORT.read_text(encoding="utf-8")) != report:
            raise SystemExit("Calibration or coverage differs from release")
    else:
        ARTIFACT.write_bytes(raw)
        REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print({k: v for k, v in report.items() if k != "outer"})
