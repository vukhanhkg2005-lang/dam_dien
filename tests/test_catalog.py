import gzip
import os
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from redis.exceptions import TimeoutError
from src.catalog import CatalogCache, encode, publish


class CatalogTest(unittest.TestCase):
    def test_unavailable_cache_trips_and_recovers(self):
        backend = Mock()
        backend.get.side_effect = TimeoutError()
        snapshot = {"stations":{"a":{"places":[]}}}
        cache = CatalogCache(snapshot, backend, b"verification")
        with patch("src.catalog.monotonic", return_value=100):
            self.assertEqual(cache.get(), (encode(snapshot), "fallback"))
            self.assertEqual(cache.get()[1], "circuit")
            self.assertEqual(backend.get.call_count, 1)
        backend.get.side_effect = None
        backend.get.return_value = None
        with patch("src.catalog.monotonic", return_value=135):
            self.assertEqual(cache.get()[1], "miss")

    @unittest.skipUnless(os.getenv("TEST_REDIS_URL"), "live Redis")
    def test_signed_snapshot_ttl_and_corruption(self):
        import redis
        client = redis.Redis.from_url(os.environ["TEST_REDIS_URL"])
        self.addCleanup(client.close)
        data = {"stations": {uuid4().hex: {"places": []}}}
        catalog = CatalogCache(data, client, b"test")
        self.addCleanup(client.delete, catalog.key)
        publish(data, client, b"test")
        self.assertGreater(client.ttl(catalog.key), 0)
        payload, status = catalog.get()
        self.assertEqual(status, "hit")
        self.assertEqual(gzip.decompress(payload), encode(data))
        client.set(catalog.key, b"malformed", ex=5)
        self.assertEqual(catalog.get(), (encode(data), "invalid"))
