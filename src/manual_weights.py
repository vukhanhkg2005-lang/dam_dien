"""Content-addressed release manifest for the two offline multilingual encoders."""
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".local" / "manuals"
WEIGHTS = {
    "bge-m3-ONNX": (
        "25b9af8e87a38eb120cfe87125383677b9cd309e",
        {"tokenizer.json": (17082799, "249df0778f236f6ece390de0de746838ef25b9d6954b68c2ee71249e0a9d8fd4"),
         "onnx/model_int8.onnx": (568479395, "2237f770aad5c71bbc1fc2d361a57f9a37400574cc9eff32626f0cdb49234730")}),
    "bge-reranker-v2-m3-ONNX": (
        "6f5ff65298512715a1e669753bc754d2bc8f367b",
        {"tokenizer.json": (17082900, "8bf8afbfd11306bd872018c53bfdf2e160a56f8edbcf49933324404791c148d3"),
         "onnx/model_int8.onnx": (570727094, "912fc1215c2dbff6499700534bd8d31253af01573861abbfc43afd1fab6cce5d")}),
}


def verified(path, size, digest):
    if not path.is_file() or path.stat().st_size != size:
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == digest
