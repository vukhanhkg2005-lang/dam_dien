import hashlib
import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from scripts.energy_v2.sources import acquire, check, verify_archive


class SourceTest(unittest.TestCase):
    def setUp(self):
        local = Path(".local/ml/v2")
        local.mkdir(parents=True, exist_ok=True)
        cache = tempfile.TemporaryDirectory(dir=local)
        self.addCleanup(cache.cleanup)
        self.target = Path(cache.name) / "test.zip"
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("field/example", b"ok")
        self.data = buf.getvalue()
        self.spec = {"bytes": len(self.data), "sha256": hashlib.sha256(self.data).hexdigest()}

    def test_cache_is_verified_even_offline(self):
        with self.assertRaises(FileNotFoundError):
            acquire(self.target, self.spec)
        acquire(self.target, self.spec, lambda p: p.write_bytes(self.data))
        self.assertEqual(acquire(self.target, self.spec), self.spec["sha256"])
        self.target.write_bytes(self.data[::-1])
        with self.assertRaises(ValueError):
            acquire(self.target, self.spec)

    def test_login_html_and_wrong_hash_never_replace_a_valid_cache(self):
        self.target.write_bytes(self.data)
        for bad in (b"<html>", self.data[::-1]):
            with self.assertRaises(ValueError):
                acquire(self.target, self.spec, lambda p: p.write_bytes(bad), refresh=True)
            self.assertEqual(self.target.read_bytes(), self.data)
        self.assertEqual(list(self.target.parent.iterdir()), [self.target])

    def test_md5_checked_before_recording_sha256_and_reject_broken_zip(self):
        self.target.write_bytes(self.data)
        spec = {"bytes": len(self.data), "md5": hashlib.md5(self.data).hexdigest()}
        self.assertEqual(check(self.target, spec), self.spec["sha256"])
        with self.assertRaises(ValueError):
            check(self.target, spec | {"md5": "0" * 32})
        self.target.write_bytes(b"not a zip")
        with self.assertRaises(ValueError):
            verify_archive(self.target)
