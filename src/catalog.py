"""Bounded cache for the public places response. No session, text or trip information."""
import gzip
from hashlib import sha256
import hmac
import json
from threading import Lock
from time import monotonic

from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry


def connect(url):
    return Redis.from_url(url, socket_timeout=0.35, socket_connect_timeout=0.2, max_connections=12,
                          retry=Retry(NoBackoff(), 0))


def encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()


def key_for(raw):
    return "damdien:places:v1:" + sha256(raw).hexdigest()


def signature(secret, key, compressed):
    return hmac.digest(secret, key.encode() + compressed, "sha256")


def publish(data, client, secret):
    raw = encode(data)
    key = key_for(raw)
    compressed = gzip.compress(raw, compresslevel=6, mtime=0)
    client.set(key, signature(secret, key, compressed) + compressed, ex=900)
    return {"before": len(raw), "after": len(compressed)}


class CatalogCache:
    def __init__(self, data, client=None, secret=None):
        self.raw = encode(data)
        self.key = key_for(self.raw)
        self.client = client
        self.secret = secret
        self.retry_after = 0
        self.probe = Lock()

    def get(self):
        if self.client is None or not self.secret:
            return self.raw, "local"
        half_open = self.retry_after != 0
        if half_open and (monotonic() < self.retry_after or not self.probe.acquire(blocking=False)):
            return self.raw, "circuit"
        try:
            value = self.client.get(self.key)
            self.retry_after = 0
        except RedisError:
            self.retry_after = monotonic() + 30
            return self.raw, "fallback"
        finally:
            if half_open:
                self.probe.release()
        if value is None:
            return self.raw, "miss"
        mac, compressed = value[:32], value[32:]
        if not hmac.compare_digest(mac, signature(self.secret, self.key, compressed)):
            return self.raw, "invalid"
        return compressed, "hit"
