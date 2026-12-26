"""Explicit setup only. No remote model code, network requests or downloads during inference."""
import sys
import tempfile
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.manual_weights import CACHE, WEIGHTS, verified


def fetch(url, path, size, digest):
    if verified(path, size, digest):
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        stage = Path(tmp) / "pending"
        with urlopen(url, timeout=120) as response, stage.open("wb") as out:
            while block := response.read(1024*1024):
                if out.tell() + len(block) > size:
                    raise ValueError("Unexpected model size")
                out.write(block)
        if not verified(stage, size, digest):
            raise ValueError("Model integrity check failed")
        stage.replace(path)


if __name__ == "__main__":
    for model, (revision, files) in WEIGHTS.items():
        for name, (size, digest) in files.items():
            url = f"https://huggingface.co/onnx-community/{model}/resolve/{revision}/{name}"
            fetch(url, CACHE / model / name, size, digest)
            print(model, name, "OK", flush=True)
