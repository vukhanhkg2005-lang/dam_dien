"""Lazy CPU inference. Nothing here downloads models or records queries."""
from hashlib import sha256
import json
from threading import Lock

from ..manual_weights import CACHE, WEIGHTS, verified

EMBED = "bge-m3-ONNX"
RERANK = "bge-reranker-v2-m3-ONNX"
INDEX = CACHE / "passages.npz"
SIZE = 1024


def fingerprint(chunks):
    payload = [WEIGHTS[EMBED], "cls-l2-128-v1", [(c.id, c.passage) for c in chunks]]
    return sha256(json.dumps(payload).encode()).hexdigest()


class Encoder:
    def __init__(self, name):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        root = CACHE / name
        if not all(verified(root / file, *expected) for file, expected in WEIGHTS[name][1].items()):
            raise ValueError("Missing or damaged encoder")
        self.tokenizer = Tokenizer.from_file(str(root / "tokenizer.json"))
        self.tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
        self.tokenizer.enable_truncation(max_length=128)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 5
        options.inter_op_num_threads = 1
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        options.add_session_config_entry("session.disable_prepacking", "1")
        options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_BASIC
        self.model = ort.InferenceSession(str(root / "onnx/model_int8.onnx"), sess_options=options,
                                          providers=["CPUExecutionProvider"])

    def __call__(self, items):
        import numpy as np
        tokens = self.tokenizer.encode_batch(items)
        output = self.model.run(None, {
            "input_ids": np.array([t.ids for t in tokens], dtype=np.int64),
            "attention_mask": np.array([t.attention_mask for t in tokens], dtype=np.int64),
        })[0]
        if output.ndim == 2:
            return output[:, 0]
        cls = output[:, 0, :]
        return cls / np.linalg.norm(cls, axis=1, keepdims=True)


def build(chunks):
    import numpy as np
    encode = Encoder(EMBED)
    matrix = np.vstack([encode([c.passage for c in chunks[i:i + 4]]) for i in range(0, len(chunks), 4)])
    temp = INDEX.with_suffix(".tmp.npz")
    np.savez(temp, version=fingerprint(chunks), vectors=matrix)
    temp.replace(INDEX)


class Vectors:
    def __init__(self, chunks):
        import numpy as np
        with np.load(INDEX, allow_pickle=False) as data:
            if data["version"].item() != fingerprint(chunks):
                raise ValueError("Stale passage index")
            vectors = data["vectors"]
        if vectors.shape != (len(chunks), SIZE) or not np.allclose(np.linalg.norm(vectors, axis=1), 1, atol=1e-4):
            raise ValueError("Invalid passage vectors")
        from qdrant_client import QdrantClient, models
        self.lock = Lock()
        self.encode = Encoder(EMBED)
        self.score = Encoder(RERANK)
        self.client = QdrantClient(":memory:")
        self.client.create_collection("manuals", vectors_config=models.VectorParams(
            size=SIZE, distance=models.Distance.COSINE))
        self.client.upsert("manuals", points=[models.PointStruct(id=i, vector=row.tolist())
                                              for i, row in enumerate(vectors)])

    def search(self, text, limit):
        vector = self.encode([text])[0]
        return [p.id for p in self.client.query_points("manuals", query=vector.tolist(), limit=limit,
                                                       with_payload=False).points]

    def rerank(self, text, passages):
        return self.score([(text, passage) for passage in passages]).tolist()
