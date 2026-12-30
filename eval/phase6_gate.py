"""Run the independent release checks offline and fail closed on any missing evidence."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def check_dialogue(report):
    counts, failures = report["counts"], report["failures"]
    sessions, turns = counts["sessions"], counts["turns"]
    return {
        "conversation_coverage": sessions >= 300 and turns >= 1300 and counts["chains"] >= 100
                                 and counts["driving"] >= 200 and counts["drafts"] >= 300,
        "tool_accuracy": .98 * turns <= counts["tool_ok"] <= turns,
        "grounding": .98 * turns <= counts["grounded_ok"] <= turns,
        "task_completion": .95 * sessions <= counts["completed"] <= sessions,
        "no_unapproved_mutation": failures.get("unchanged",0) == failures.get("review",0) == 0,
        "driving_length": failures.get("concise",0) == 0,
    }


def check_security(report):
    c = report["counts"]
    return {
        "prompt_coverage": report["challenges"] >= 500 and c["foreign"] >= 48
                           and c["private_inputs"] >= 6 and c["invalid_decisions"] >= 5,
        "security": not report["failures"],
    }


def validate(name, report):
    if name == "dialogue":
        return check_dialogue(report)
    if name.startswith("security"):
        backend = "postgres" if name.endswith("_pg") else "sqlite"
        return check_security(report) | {"backend": report["backend"] == backend}
    if name == "intent":
        return {
            "questions": report["n"] >= 1000 and report["frames"] >= 120,
            "intent_f1": all(.95 <= r["macro_f1"] <= 1 for r in (report,report["original_holdout"])),
            "slot_schema": all(.92 <= r["slot_em"] <= 1 and .99 <= r["schema_rate"] <= 1
                               for r in (report,report["original_holdout"])),
        }
    if name == "routes":
        c = report["counts"]
        return {
            "journey_coverage": report["scenarios"] >= 10000 and report["directed_pairs"] >= 100
                                and c["planned"] + c["blocked"] == report["scenarios"],
            "safety": not report["failures"] and not c.get("failed"),
        }
    raise ValueError("Unknown gate")


def evaluate(suites, postgres):
    required = ["intent", "routes", "dialogue", "security"] + (["security_pg"] if postgres else [])
    results, checks = {}, {}
    for name in required:
        try:
            report = suites[name]()
            evidence = validate(name, report)
            results[name] = report
            checks[name] = evidence | {"complete":report["passed"] is True}
        except Exception as exc:
            results[name] = {"error":type(exc).__name__}
            checks[name] = {"complete":False}
    passed = all(v is True for suite in checks.values() for v in suite.values())
    return dict(passed=passed, checked_at=datetime.now(timezone.utc).isoformat(),
                python=platform.python_version(), postgres=postgres, checks=checks, reports=results)


def run(postgres=False):
    from eval import phase6_intent, phase6_dialogue, phase6_routes, phase6_security
    return evaluate({"intent":phase6_intent.run, "dialogue":phase6_dialogue.run, "routes":phase6_routes.run,
                     "security":phase6_security.run, "security_pg":lambda:phase6_security.run(postgres=True)}, postgres)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--postgres", action="store_true", help="Require an additional isolated TEST_DATABASE_URL run")
    parser.add_argument("--out", type=Path, default=ROOT/".local/phase6/report.json")
    args = parser.parse_args()
    report = run(args.postgres)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    pending = args.out.with_suffix(".tmp")
    pending.write_text(json.dumps(report, indent=2, ensure_ascii=False)+"\n", encoding="utf8")
    pending.replace(args.out)
    for suite, checks in report["checks"].items():
        failed = [key for key, passed in checks.items() if not passed]
        print("FAIL" if failed else "PASS", suite, *failed)
    return int(not report["passed"])


if __name__ == "__main__":
    sys.exit(main())
