"""Fit a nonnegative Ridge curve with out-of-trip predictions for every window."""
import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import scipy
import sklearn
from sklearn.linear_model import Ridge
from sklearn.model_selection import LeaveOneGroupOut

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.highway import AUDIT, FEATURES, MODEL, Curve, features
from src.vehicles import VEHICLES

DATA = ROOT / "data" / "energy"
BOOTSTRAP_DRAWS = 10_000
SEED = 42


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read(name, manifest):
    raw = (DATA / name).read_bytes()
    if digest(raw) != manifest["derived"][name]["sha256"]:
        raise ValueError("Snapshot checksum mismatch")
    return list(csv.DictReader(raw.decode("utf-8").splitlines()))


def anchors(rows):
    """Only exact Canadian trims in the existing profiles, with the same AC-to-pack assumption."""
    result = {}
    for vid in ("vf8", "vf9"):
        matches = [r for r in rows if r["year"] == "2024" and r["make"] == "VinFast"
                   and r["model"] == vid.upper() + " ECO"]
        if len(matches) != 1:
            raise ValueError("Missing or ambiguous Eco trim")
        rate = round(float(matches[0]["highway"]) * .90, 3)
        if rate != VEHICLES[vid].highway_kwh_100km:
            raise ValueError("Check changes to the vehicle reference profile")
        result[vid] = rate
    return result


def score(residual, speed, trips):
    # Aggregate signed kWh errors before taking absolute values for each trip.
    errors = [np.average(residual[trips == t], weights=speed[trips == t]) for t in np.unique(trips)]
    return dict(mae=round(float(np.mean(abs(residual))), 5),
                rmse=round(float(np.sqrt(np.mean(residual ** 2))), 5),
                bias=round(float(np.mean(residual)), 5),
                trip_mae=round(float(np.mean(np.abs(errors))), 5),
                trip_abs_p90=round(float(np.quantile(np.abs(errors), .9)), 5))


def paired_reduction(trips, actual, baseline, model):
    """Resample whole trips jointly for both methods. OOF predictions stay fixed."""
    _, group, count = np.unique(trips, return_inverse=True, return_counts=True)
    delta = np.abs(baseline - actual) - np.abs(model - actual)
    totals = np.bincount(group, weights=delta)
    draws = np.random.default_rng(SEED).integers(len(count), size=(BOOTSTRAP_DRAWS, len(count)))
    gains = totals[draws].sum(axis=1) / count[draws].sum(axis=1)
    lower, upper = np.quantile(gains, [.025, .975])
    return dict(estimate=round(float(delta.mean()), 5), groups=len(count),
                p025=round(float(lower), 5), p975=round(float(upper), 5))


def fit(x, y):
    return Ridge(alpha=1.0, positive=True, tol=1e-8, solver="lbfgs").fit(x, y)


def train():
    manifest = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
    rows = read("windows.csv", manifest)
    references = anchors(read("bev.csv", manifest))
    group = np.array([r["trip"] for r in rows])
    speed, temp, y = np.array([[float(r[k]) for k in ("kmh", "temp_c", "kwh_100km")] for r in rows]).T
    x = np.array([features(v, t) for v, t in zip(speed, temp)])
    predictions = {name: np.full(len(rows), np.nan) for name in ("constant", "speed_band", "model")}
    folds = []
    for train_ids, test_ids in LeaveOneGroupOut().split(x, y, group):
        if set(group[train_ids]) & set(group[test_ids]):
            raise RuntimeError("Trip leakage")
        model = fit(x[train_ids], y[train_ids])
        predictions["constant"][test_ids] = y[train_ids].mean()
        for idx in test_ids:
            # Stronger alternative: training-only mean in the same 20 km/h speed band.
            band = train_ids[speed[train_ids] // 20 == speed[idx] // 20]
            predictions["speed_band"][idx] = y[band].mean() if len(band) else y[train_ids].mean()
        predictions["model"][test_ids] = model.predict(x[test_ids])
        folds.append(dict(trip=str(group[test_ids[0]]), windows=len(test_ids)))
    if any(not np.all(np.isfinite(a)) for a in predictions.values()):
        raise ValueError("Missing out-of-trip predictions")
    metrics = {}
    for name, lower in [("all", 0), ("80+", 80), ("100+", 100), ("120+", 120)]:
        m = speed >= lower
        metrics[name] = dict(windows=int(m.sum()), trips=len(np.unique(group[m])))
        for method, pred in predictions.items():
            metrics[name][method] = score(pred[m] - y[m], speed[m], group[m])
        metrics[name]["mae_reduction"] = {
            key: paired_reduction(group[m], y[m], predictions[key][m], predictions["model"][m])
            for key in ("constant", "speed_band")
        }
    for segment in ("all", "100+"):
        for key in ("mae", "trip_mae"):
            if metrics[segment]["model"][key] >= metrics[segment]["constant"][key]:
                raise ValueError("No improvement over the flat training baseline")
    # Final deployment refit uses all groups only after the out-of-fold evaluation.
    final = fit(x, y)
    model = dict(schema=1, features=FEATURES, weights=[round(float(c), 9) for c in final.coef_],
                 intercept=round(float(final.intercept_), 9), anchors=references,
                 sources={k: row["sha256"] for k, row in manifest["derived"].items()})
    portable = Curve("check", model["intercept"], tuple(model["weights"]), tuple(references.items()))
    if not np.allclose([portable.predict(v, t) for v, t in zip(speed, temp)], final.predict(x), atol=1e-7, rtol=0):
        raise ValueError("Export differs from fitted estimator")
    raw = (json.dumps(model, indent=2) + "\n").encode()
    report = dict(model_sha256=digest(raw), estimator="Ridge(alpha=1.0, positive=True)",
                  sklearn=sklearn.__version__, numpy=np.__version__, scipy=scipy.__version__,
                  validation="LeaveOneGroupOut(trip)",
                  bootstrap=dict(unit="trip", draws=BOOTSTRAP_DRAWS, seed=SEED, refit=False),
                  held_out_trips=len(folds), metrics=metrics, folds=folds)
    return raw, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Reproduce the committed scores and model offline")
    args = parser.parse_args()
    raw, report = train()
    if args.check:
        if MODEL.read_bytes() != raw or json.loads(AUDIT.read_text(encoding="utf-8")) != report:
            raise SystemExit("Model or metrics differ from release")
    else:
        MODEL.write_bytes(raw)
        AUDIT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["metrics"], indent=2))


if __name__ == "__main__":
    main()
