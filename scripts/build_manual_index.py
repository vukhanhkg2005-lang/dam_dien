"""Build the local dense passage index from verified documents and models."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.manuals.corpus import load_chunks
from src.manuals.vectors import build, fingerprint


if __name__ == "__main__":
    chunks = load_chunks()
    build(chunks)
    print(len(chunks), fingerprint(chunks))
