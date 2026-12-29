"""Track, compare and atomically switch a local pair of highway and risk models."""
import argparse
import json
import os
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from eval.model_shadow import compare, drift
from src.model_registry import RELEASES, ROOT, digest, pointer, read_bundle, read_release, unpack

NAME = "damdien-energy"


def encode(value):
    return json.dumps(value, sort_keys=True, allow_nan=False).encode()


def atomic(path, raw):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def tracking(uri):
    os.environ["MLFLOW_DISABLE_TELEMETRY"] = "true"
    os.environ["MLFLOW_ENABLE_ARTIFACTS_PROGRESS_BAR"] = "false"
    if uri.startswith("file:"):
        os.environ["MLFLOW_ALLOW_FILE_STORE"] = "true"
    from mlflow import MlflowClient
    return MlflowClient(tracking_uri=uri, registry_uri=uri)


def record(client, root, action, metrics, params, bundle=None):
    experiment = client.get_experiment_by_name(NAME)
    location = (root / "artifacts").resolve().as_uri() if client.tracking_uri.startswith("sqlite:") else None
    eid = experiment.experiment_id if experiment else client.create_experiment(NAME, artifact_location=location)
    run = client.create_run(eid, run_name=action)
    rid = run.info.run_id
    try:
        for key, value in params.items():
            client.log_param(rid, key, value)
        for key, value in metrics.items():
            client.log_metric(rid, key, float(value))
        if bundle:
            with tempfile.TemporaryDirectory(dir=root) as temp:
                artifact = Path(temp) / "bundle.json"
                artifact.write_bytes(encode(bundle))
                client.log_artifact(rid, str(artifact), "pair")
        client.set_terminated(rid)
    except Exception:
        client.set_terminated(rid, "FAILED")
        raise
    return run.info


def stage(client, root, champion, source):
    candidate = read_bundle(source)
    report = compare(champion, candidate)
    audit = json.loads(candidate["eval/highway.json"])
    tags = dict(sha256=digest(encode(candidate)), baseline=digest(encode(champion)))
    params = dict(tags, estimator=audit["estimator"], validation=audit["validation"],
                  evaluation_sha256=digest((ROOT / "eval/model_shadow.py").read_bytes()),
                  sklearn=audit["sklearn"], model_sha256=audit["model_sha256"],
                  windows_sha256=json.loads(candidate["models/highway.json"])["sources"]["windows.csv"])
    run = record(client, root, "shadow", report, params, candidate)
    if not client.search_registered_models(filter_string=f"name = '{NAME}'"):
        client.create_registered_model(NAME)
    version = client.create_model_version(NAME, f"{run.artifact_uri}/pair", run_id=run.run_id, tags=tags)
    return dict(version=str(version.version), run_id=run.run_id, **report)


def fetch(client, root, champion, version):
    model = client.get_model_version(NAME, version)
    run = client.get_run(model.run_id)
    params = run.data.params
    if (model.status != "READY" or run.info.status != "FINISHED" or run.data.metrics.get("passed") != 1
            or params["baseline"] != digest(encode(champion))):
        raise ValueError("Failed or stale shadow. Stage again against the active model.")
    with tempfile.TemporaryDirectory(dir=root) as temp:
        path = client.download_artifacts(model.run_id, "pair/bundle.json", str(Path(temp).resolve()))
        raw = Path(path).read_bytes()
    if digest(raw) != params["sha256"] or digest(raw) != model.tags["sha256"]:
        raise ValueError("Registry artifact digest mismatch")
    candidate = json.loads(raw)
    if not compare(champion, candidate)["passed"]:
        raise ValueError("Paired release checks failed")
    return dict(version=str(version), run_id=model.run_id, sha256=digest(raw)), raw


@contextmanager
def publisher(root, expected):
    lock = root / ".switch"
    lock.touch(exist_ok=False)
    try:
        if pointer(root) != expected:
            raise ValueError("Active release changed while evaluating")
        yield
    finally:
        lock.unlink()


def switch(args, state, champion):
    root = args.root
    old = state["current"] if state else dict(version="shipped", sha256=digest(encode(champion)))
    if args.action == "rollback":
        if not state or not state.get("previous"):
            raise ValueError("No previous release")
        new = state["previous"]
        unpack(read_release(root, new))
    else:
        if old["version"] == args.version:
            raise ValueError("Version already active")
        new, raw = fetch(tracking(args.tracking_uri), root, champion, args.version)
        atomic(root / (new["sha256"] + ".json"), raw)
        if not state:
            atomic(root / (old["sha256"] + ".json"), encode(champion))
    change = dict(action=args.action, previous=old, current=new, utc=datetime.now(timezone.utc).isoformat())
    # Only one publisher. Readers observe the complete old or new pointer.
    with publisher(root, state):
        drift_path = root / (old["sha256"] + ".drift.json")
        if args.action == "promote" and drift_path.exists() and json.loads(drift_path.read_bytes())["alert"]:
            raise ValueError("Unresolved drift alert for the active release")
        history = state["history"] if state else []
        atomic(root / "active.json", encode({**change, "history": [*history, change]}))
    return change


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=RELEASES)
    parser.add_argument("--tracking-uri", default=os.getenv("MLFLOW_TRACKING_URI", (ROOT / ".local/mlruns").as_uri()))
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("stage").add_argument("--source", type=Path, default=ROOT)
    sub.add_parser("promote").add_argument("version")
    sub.add_parser("rollback")
    sub.add_parser("status")
    sub.add_parser("drift").add_argument("--labels", type=Path, required=True)
    args = parser.parse_args(argv)
    root = args.root
    root.mkdir(parents=True, exist_ok=True)
    state = pointer(root)
    champion = read_release(root, state["current"]) if state else read_bundle(ROOT)
    unpack(champion)
    if args.action == "status":
        return state or dict(current=dict(version="shipped", sha256=digest(encode(champion))))
    if args.action == "stage":
        return stage(tracking(args.tracking_uri), root, champion, args.source)
    if args.action == "drift":
        raw = args.labels.read_bytes()
        labels = json.loads(raw)
        report = drift(champion, labels["outer"] if isinstance(labels, dict) else labels)
        params = dict(sha256=digest(encode(champion)), labels_sha256=digest(raw))
        run = record(tracking(args.tracking_uri), root, "drift", report, params)
        result = dict(run_id=run.run_id, **params, **report)
        with publisher(root, state):
            atomic(root / (params["sha256"] + ".drift.json"), encode(result))
        return result
    return switch(args, state, champion)


if __name__ == "__main__":
    result = main()
    print(json.dumps(result, indent=2))
    if not result.get("passed", True) or result.get("alert"):
        raise SystemExit(2)
