import argparse
import json

from . import audit, release
from .sources import CACHE, OUT


def main():
    parser = argparse.ArgumentParser(description=release.__doc__)
    parser.add_argument("action", choices=("build", "check", "profiles"))
    action = parser.parse_args().action
    raw = release.build() if action == "build" else release.check()
    if action == "profiles":
        CACHE.mkdir(parents=True, exist_ok=True)
        path = CACHE / "profiles.jsonl"
        with path.open("w", encoding="utf8", newline="\n") as f:
            for row in audit.profiles(audit.decode(raw)):
                f.write(json.dumps(row, allow_nan=False) + "\n")
        print(path)
    print(OUT, release.LOCK, "OK")


if __name__ == "__main__":
    main()
