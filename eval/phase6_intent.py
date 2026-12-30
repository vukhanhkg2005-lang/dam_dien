"""Score raw JSON on frozen synthetic utterances, with worst groups for audit."""
import json
from collections import Counter

from eval.intent_metrics import load_test, score
from eval.phase6_corpus import ROOT, DATA, digest, payload
from src.assistant_nlu import extract_json
from src.assistant_scope import normalize

FINGERPRINT = "0f90dcaf3366d703f16e8e9d6f18e1295170ef3f79b9eeec5b2843668bfea10d"


def load(raw=None):
    if raw is None:
        raw = (DATA / "questions.jsonl").read_bytes()
    if digest(raw) != FINGERPRINT or raw != payload():
        raise ValueError("Question corpus changed")
    rows = [json.loads(line) for line in raw.splitlines()]
    seen = {normalize(r["text"]) for r in load_test()[0]}
    for chunk in (ROOT / "data/chunks").glob("*.md"):
        seen.update(normalize(line.split(" | ", 2)[2]) for line in chunk.read_text(encoding="utf8").splitlines()
                    if line.startswith("train | "))
    for row in rows:
        text = normalize(row["text"])
        if text in seen or not 1 <= len(row["text"]) <= 240:
            raise ValueError("Overlapping or malformed question")
        seen.add(text)
    return rows


def run():
    rows = load()
    results = score(rows, {r["id"]: extract_json(r["text"]) for r in rows})
    misses = Counter(key.rsplit("-", 1)[0] for key in results.pop("error_ids"))
    original, _ = load_test()
    holdout = score(original, {r["id"]: extract_json(r["text"]) for r in original})
    passed = (results["n"] >= 1000 and results["macro_f1"] >= .95
              and holdout["macro_f1"] >= .95 and holdout["slot_em"] >= .92
              and holdout["schema_rate"] >= .99
              and results["schema_rate"] >= .99 and results["slot_em"] >= .92)
    return dict(passed=passed, sha256=FINGERPRINT, frames=len(set(r["group"] for r in rows)),
                **results, error_counts=misses, original_holdout=holdout)


if __name__ == "__main__":
    report = run()
    print(json.dumps(report, indent=2))
    raise SystemExit(not report["passed"])
