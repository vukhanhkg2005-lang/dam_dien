import tempfile
import unittest
from pathlib import Path

from src.manuals.corpus import CORPUS, load_chunks, parse


class ManualCorpusTest(unittest.TestCase):
    def test_reference_integrity(self):
        chunks = load_chunks()
        self.assertGreaterEqual(len(chunks), 40)
        self.assertEqual(len(chunks), len({c.id for c in chunks}))
        self.assertTrue(all(c.section and c.url.startswith("https://vinfastauto.com/vn_vi/") for c in chunks))
        for key in ("vf3", "vf5", "vf6", "vf7", "vf8", "vf9"):
            self.assertTrue(any(key in c.cars and c.topic == "pack" for c in chunks))
        self.assertFalse(any("vf9" in c.cars and c.topic == "peak" for c in chunks))

    def test_manifest_detects_local_corruption_and_rejects_untrusted_links(self):
        (CORPUS.parents[1] / ".local").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=CORPUS.parents[1] / ".local") as tmp:
            root = Path(tmp)
            for path in CORPUS.iterdir():
                (root / path.name).write_bytes(path.read_bytes())
            source = root / "vf8.md"
            doc = source.read_text(encoding="utf-8")
            source.write_text(doc.replace("149 kW", "350 kW"), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_chunks(root)
            for value in ("https://vinfastauto.com.invalid", "http://vinfastauto.com", "javascript:"):
                with self.assertRaises(ValueError):
                    parse("vf8", doc.replace("https://vinfastauto.com", value))
