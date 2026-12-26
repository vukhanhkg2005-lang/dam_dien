"""Parse only reviewed first-party summaries. No runtime URLs or uploads."""
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re

CORPUS = Path(__file__).resolve().parents[2] / "data" / "manuals"
CARS = frozenset("vf3 vf5 vf6 vf6plus vf7 vf7plus vf7awd vf8 vf8plus vf9 vf9plus".split())


@dataclass(frozen=True)
class Chunk:
    id: str
    cars: tuple[str, ...]
    topic: str
    section: str
    heading: str
    body: str
    title: str
    url: str

    @property
    def passage(self):
        return f"{self.heading}. {self.body}"

    def citation(self):
        return {"id": self.id, "title": self.title, "section": self.section, "url": self.url}


def parse(stem, doc):
    header, *blocks = doc.strip().split("\n## ")
    title, url = header.strip().split("\n\n")
    if not (blocks and title.startswith("# VinFast ") and
            re.fullmatch(r"https://vinfastauto\.com/vn_vi/[a-z0-9/-]+", url)):
        raise ValueError("Untrusted source")
    result = []
    for block in blocks:
        metadata, body = block.strip().split("\n\n")
        suffix, scope, topic, section, heading = metadata.split(" | ")
        cars = tuple(scope.split(","))
        if not (re.fullmatch("[a-z0-9-]+", suffix) and topic.isalpha() and
                (scope == "*" or set(cars) <= CARS) and 1 <= len(body.split()) <= 24 and
                all(s.strip() and not re.search(r"[\r\n<>]|https?:", s)
                    for s in (title, section, heading, body))):
            raise ValueError(f"Invalid chunk in {stem}")
        result.append(Chunk(f"{stem}-{suffix}", cars, topic, section, heading, body, title[2:], url))
    return result


def snapshot(root):
    chunks = []
    entries = {}
    for path in sorted(root.glob("*.md")):
        data = path.read_bytes()
        parsed = parse(path.stem, data.decode("utf-8"))
        chunks.extend(parsed)
        entries[path.name] = {"sha256": sha256(data).hexdigest(), "chunks": len(parsed)}
    if not chunks or len({c.id for c in chunks}) != len(chunks):
        raise ValueError("Missing or duplicate passages")
    return tuple(chunks), entries


def load_chunks(root=CORPUS):
    chunks, entries = snapshot(root)
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("files") != entries:
        raise ValueError("Manual corpus differs from reviewed manifest")
    return chunks
