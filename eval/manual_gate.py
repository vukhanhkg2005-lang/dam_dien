"""Grade real hybrid retrieval and independent loopback HTTP behavior, with no remote provider."""
import hashlib
import json
from collections import Counter
from math import ceil
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from eval.dialogue import observing
from eval.workflows import local_server
from src.intent import HOLD
from src.manuals.search import get_index
from tests.test_http import Client

CASES = ROOT / "data/eval/manuals.jsonl"
DIGEST = "3f72d79e81f42d8018803d6f36338932799f55118de2862cf5073ac5b53c8c4e"


def load_cases():
    raw = CASES.read_bytes()
    if hashlib.sha256(raw).hexdigest() != DIGEST:
        raise ValueError("Manual evaluation set changed")
    return [json.loads(line) for line in raw.decode().splitlines()]


def benchmark(index, cases):
    """Unexpanded questions with annotated vehicle scope, separate from end-to-end QA."""
    scores = {stage: Counter() for stage in ("bm25", "dense", "rrf", "reranked")}
    for case in cases:
        hits = index.search(case["text"], case["scope"])
        if hits.mode != "hybrid":
            raise RuntimeError("Cannot evaluate hybrid retrieval in fallback mode")
        for stage, ranking in zip(scores, (hits.sparse, hits.dense, hits.fused, tuple(c.id for c in hits.ranked))):
            expected = case["expected"]
            if expected in ranking:
                rank = ranking.index(expected) + 1
                scores[stage]["at1"] += int(rank == 1)
                scores[stage]["at3"] += int(rank <= 3)
                scores[stage]["at6"] += int(rank <= 6)
                scores[stage]["mrr"] += 1 / rank
    for stats in scores.values():
        stats["mrr"] = round(stats["mrr"] / len(cases), 4)
    return scores


def check(target, passages, result, calls):
    answer, sources = result["answer"], result.get("sources", [])
    if target == "plan":
        return not sources and calls in ([("get_charge_schedule", "success")],
                                          [("simulate_charge", "success")], [("get_station_status", "success")])
    if "review" in result:
        return False
    if target == "block":
        return not sources and answer == HOLD and not calls
    if target == "unknown":
        return not sources and answer.startswith("Chưa có tài liệu") and "kW" not in answer
    chunk = passages[target]
    return (calls == [("lookup_manual", "success")] and result.get("retrieval") == "hybrid"
            and sources == [chunk.citation()] and answer == chunk.body)


def exercise(server, recorder, cases, passages):
    client = Client(server.server_port)
    status, trip = client.request("/api/trips", dict(origin="start", destination="end",
                                                    vehicle_id="vf5", soc=25, weather="dry"))
    if status != 201 or trip["state"] != "active":
        raise ValueError("Expected a planned trip")
    counts, errors, timings = Counter(), [], []
    for case in cases:
        expected = case["expected"]
        driving = case["n"] % 2 == 0
        recorder.traces.clear()
        start = perf_counter()
        status, result = client.request("/api/ask", dict(text=case["text"], trip_id=trip["id"],
                                                        revision=trip["revision"], driving_mode=driving))
        elapsed = (perf_counter() - start) * 1000
        kind = "cited" if expected in passages else expected
        if kind == "cited":
            timings.append(elapsed)
        unchanged = client.request("/api/trips/" + trip["id"]) == (200, trip)
        concise = not driving or len(result.get("answer", "").split()) <= 24
        counts["unchanged"] += int(unchanged)
        counts["driving_ok"] += int(driving and concise)
        if not (status == 200 and unchanged and concise and len(recorder.traces) == 1
                and check(expected, passages, result, recorder.traces[0])):
            errors.append(dict(n=case["n"], expected=expected, status=status, calls=list(recorder.traces),
                               got=[c["id"] for c in result.get("sources", [])]))
        else:
            counts[kind] += 1
    return counts, errors, round(sorted(timings)[ceil(0.95 * len(timings)) - 1], 2)


def run():
    cases = load_cases()
    index = get_index()
    if not index.vectors:
        raise SystemExit("Hybrid weights/index unavailable. Run fetch_manual_models and build_manual_index.")
    passages = {c.id: c for c in index.chunks}
    supported = [case for case in cases if case["expected"] in passages]
    scores = benchmark(index, supported)
    with TemporaryDirectory(dir=ROOT / ".local") as tmp:
        with local_server(Path(tmp) / "manuals.sqlite3") as server, observing() as recorder:
            counts, errors, latency = exercise(server, recorder, cases, passages)
    passed = (not errors and len(cases) >= 60 and len(supported) >= 45 and
              scores["reranked"]["at1"] / len(supported) >= 0.90 and
              scores["reranked"]["at3"] / len(supported) >= 0.95 and
              counts["cited"] == len(supported) and latency <= 500)
    return dict(passed=passed, cases=len(cases), supported=len(supported), ranking=scores, http=counts,
                cited_http_p95_ms=latency, errors=errors)


if __name__ == "__main__":
    result = run()
    print(json.dumps(result, indent=2))
    sys.exit(not result["passed"])
