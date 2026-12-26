"""Pin a human-reviewed source snapshot or check it without changing files."""
import argparse
from datetime import date
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.manuals.corpus import CORPUS, load_chunks, snapshot


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reviewed-on", type=date.fromisoformat, help="rewrite manifest after source review")
    reviewed = parser.parse_args().reviewed_on
    if reviewed:
        manifest = {"reviewed": reviewed.isoformat(), "files": snapshot(CORPUS)[1]}
        (CORPUS / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
    chunks = load_chunks()
    print(f"{len(chunks)} passages from {len({c.url for c in chunks})} sources")
