"""Exercise a running offline loopback server without touching a user's trip."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
from threading import Barrier
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from eval.manual_gate import load_cases
from src.assistant_nlu import MODELS
from src.assistant_scope import normalize
from src.manuals.corpus import load_chunks
from tests.test_http import Client


def run(port):
    passages = {c.id: c for c in load_chunks()}
    explicit = [c for c in load_cases() if c["expected"] in passages and MODELS.search(normalize(c["text"]))]
    # Confirm the server really has the dense models before applying load.
    def ask(i):
        case = explicit[i % len(explicit)]
        expected = passages[case["expected"]]
        payload = {"text": case["text"], "driving_mode": bool(i % 2)}
        status, out = Client(port).request("/api/ask", payload)
        if status != 200 or out.get("answer") != expected.body or out.get("sources") != [expected.citation()]:
            return "incorrect"
        return out.get("retrieval", "missing_mode")

    if ask(0) != "hybrid":
        raise SystemExit("Expected a warm hybrid server")
    count = 50
    barrier = Barrier(count, timeout=15)

    def worker(i):
        barrier.wait()
        start = perf_counter()
        try:
            result = ask(i)
        except (OSError, ValueError):
            result = "unavailable"
        return result, (perf_counter() - start) * 1000

    with ThreadPoolExecutor(max_workers=count) as pool:
        results = list(pool.map(worker, range(count)))
    counts = Counter(mode for mode, _ in results)
    return dict(passed=counts["hybrid"] > 0 and counts["hybrid"] + counts["bm25"] == count,
                requests=count, distinct_questions=len(explicit), counts=counts,
                max_ms=round(max(t for _, t in results), 2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    report = run(parser.parse_args().port)
    print(json.dumps(report, indent=2))
    sys.exit(not report["passed"])
