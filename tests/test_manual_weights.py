import io
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import fetch_manual_models as download


class FetchWeightsTest(unittest.TestCase):
    def test_invalid_or_oversized_download_never_replaces_previous_file(self):
        (download.ROOT / ".local").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=download.ROOT / ".local") as directory:
            path = Path(directory) / "model.onnx"
            path.write_bytes(b"old")
            sha = hashlib.sha256(b"good").hexdigest()
            for data in (b"bad!", b"good!", b"goo"):
                with patch.object(download, "urlopen", return_value=io.BytesIO(data)):
                    with self.assertRaises(ValueError):
                        download.fetch("https://huggingface.co/model", path, 4, sha)
                self.assertEqual(path.read_bytes(), b"old")
            with patch.object(download, "urlopen", return_value=io.BytesIO(b"good")):
                download.fetch("https://huggingface.co/model", path, 4, sha)
            with patch.object(download, "urlopen", side_effect=RuntimeError):
                download.fetch("https://huggingface.co/model", path, 4, sha)
            self.assertEqual(path.read_bytes(), b"good")
