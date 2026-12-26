"""BM25 + dense retrieval, reciprocal rank fusion and cross-encoder reranking."""
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
import logging
from math import log
import re
from threading import Lock

from ..assistant_scope import normalize
from .corpus import Chunk, load_chunks
from .vectors import INDEX, Vectors

LOG = logging.getLogger(__name__)
_INIT = Lock()


def tokens(text):
    return re.findall(r"vf ?[356789]|[a-z]+|\d+", re.sub(r"\bvf +(\d)", r"vf\1", normalize(text)))


def fuse(*rankings):
    scores = Counter()
    for ranking in rankings:
        for rank, key in enumerate(ranking, 1):
            scores[key] += 1 / (60 + rank)
    return sorted(scores, key=scores.get, reverse=True)


@dataclass(frozen=True)
class Hits:
    mode: str
    ranked: tuple[Chunk, ...]
    sparse: tuple[str, ...]
    dense: tuple[str, ...]
    fused: tuple[str, ...]


class Index:
    def __init__(self, chunks, vectors=None):
        self.chunks = chunks
        self.vectors = vectors
        self.counts = [Counter(tokens(c.passage)) for c in chunks]
        avg = sum(c.total() for c in self.counts) / len(chunks)
        self.lengths = [1.5 * (0.25 + 0.75 * c.total() / avg) for c in self.counts]
        df = Counter(t for c in self.counts for t in c)
        self.idf = {t: log(1 + (len(chunks) - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def search(self, text, vehicle, *, expansion=""):
        scope = {i for i, c in enumerate(self.chunks) if "*" in c.cars or vehicle in c.cars}
        terms = sorted(set(tokens(text + " " + expansion)) & self.idf.keys())

        def bm25(i):
            freq = self.counts[i]
            return sum(self.idf[t] * freq[t] * 2.5 / (freq[t] + self.lengths[i]) for t in terms)

        def ids(indices):
            return tuple(self.chunks[i].id for i in indices)

        sparse = [i for i in sorted(scope, key=lambda i: (-bm25(i), i)) if bm25(i) > 0]
        if self.vectors and self.vectors.lock.acquire(timeout=0.2):
            try:
                dense = [i for i in self.vectors.search(text, len(self.chunks)) if i in scope]
                fused = fuse(sparse[:10], dense[:10])
                shortlist = fused[:2]
                if shortlist:
                    # Include the leading clause for names and units, without feeding
                    # expanded keywords back to the cross-encoder as user input.
                    snippets = [" ".join(self.chunks[i].passage.split()[:20]) for i in shortlist]
                    scores = self.vectors.rerank(text, snippets)
                    ranked = sorted(shortlist, key=dict(zip(shortlist, scores, strict=True)).get, reverse=True)
                    return Hits("hybrid", tuple(self.chunks[i] for i in ranked + fused[len(shortlist):]),
                                ids(sparse), ids(dense), ids(fused))
            except Exception as exc:
                LOG.warning("manual_search_failure %s", type(exc).__name__)
            finally:
                self.vectors.lock.release()
        return Hits("bm25", tuple(self.chunks[i] for i in sparse), ids(sparse), (), ())


@lru_cache(maxsize=1)
def _load():
    chunks = load_chunks()
    vectors = None
    if INDEX.is_file():
        try:
            vectors = Vectors(chunks)
        except Exception as exc:
            LOG.warning("manual_vectors_unavailable %s", type(exc).__name__)
    return Index(chunks, vectors)


def get_index():
    with _INIT:
        return _load()
