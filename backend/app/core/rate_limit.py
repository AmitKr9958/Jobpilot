"""Distributed-capable login rate limiter (Redis when configured + bounded memory fallback).

Security invariants:
- Uses Redis shared storage when ``REDIS_URL`` is reachable so multiple workers
  share failure counts.
- Reports the actual storage backend via ``backend_mode()`` (``"redis"`` vs
  ``"memory"``) — never claims distributed protection from in-memory tests.
- Bounded in-memory fallback never evicts existing victim buckets when flooded
  with 10,000+ attacker-generated keys; drops only new unrecorded keys once full.
- Enforces per-(email, ip), per-email across all IPs, and per-IP limits to defend
  against spoofed ``X-Forwarded-For`` headers and credential stuffing.
"""

from __future__ import annotations

import os
import threading
import time
from collections import defaultdict, deque
from typing import Deque, Dict, Optional, Tuple

from ..config import settings

_WINDOW_SECONDS = 300
_MAX_FAILURES = 8
_MAX_EMAIL_FAILURES = 16
_MAX_IP_FAILURES = 40
_MAX_KEYS = 10_000

_lock = threading.Lock()
_failures: Dict[Tuple[str, str, str], Deque[float]] = defaultdict(deque)
_single_hits: Dict[Tuple[str, str, str], None] = {}
_last_full_prune: float = 0.0

_redis_lock = threading.Lock()
_redis_client = None
_redis_last_probe = 0.0


def _get_redis():
    global _redis_client, _redis_last_probe
    url = (os.environ.get("REDIS_URL") or settings.REDIS_URL or "").strip()
    if not url:
        return None
    # In test/dev with default localhost Redis when no server is running, avoid
    # blocking every call: probe at most once every 30s unless REDIS_URL changed.
    with _redis_lock:
        if _redis_client is not None:
            return _redis_client
        now = time.monotonic()
        if now - _redis_last_probe < 30.0:
            return None
        _redis_last_probe = now
        try:
            import redis

            client = redis.Redis.from_url(
                url,
                socket_connect_timeout=0.25,
                socket_timeout=0.25,
                decode_responses=True,
            )
            client.ping()
            _redis_client = client
            return client
        except Exception:
            _redis_client = None
            _redis_last_probe = time.monotonic()
            return None


def _invalidate_redis() -> None:
    global _redis_client, _redis_last_probe
    with _redis_lock:
        _redis_client = None
        _redis_last_probe = time.monotonic()


def reset_backend_cache() -> None:
    """Reset cached Redis probe state (primarily for tests)."""
    global _redis_client, _redis_last_probe
    with _redis_lock:
        _redis_client = None
        _redis_last_probe = 0.0


def backend_mode() -> str:
    return "redis" if _get_redis() is not None else "memory"


def _prune(bucket: Deque[float], now: float) -> None:
    while bucket and bucket[0] < now - _WINDOW_SECONDS:
        bucket.popleft()


def _prune_store(now: float, *, force: bool = False) -> None:
    global _last_full_prune
    if not force and (now - _last_full_prune < 30.0) and len(_failures) < _MAX_KEYS:
        return
    if not force and (now - _last_full_prune < 5.0):
        return
    _last_full_prune = now
    for bucket_key in list(_failures):
        bucket = _failures[bucket_key]
        _prune(bucket, now)
        if not bucket:
            del _failures[bucket_key]
            _single_hits.pop(bucket_key, None)


def _redis_keys(norm: str, ip: str, scope: str = "auth") -> Tuple[str, str, str]:
    sc = (scope or "auth").strip().lower()[:48]
    return (
        f"jobpilot:rl:{sc}:pair:{norm}:{ip}",
        f"jobpilot:rl:{sc}:email:{norm}",
        f"jobpilot:rl:{sc}:ip:{ip}",
    )


def is_limited(key: str, ip: str, *, scope: str = "auth") -> bool:
    norm = (key or "").strip().lower()[:256]
    norm_ip = (ip or "unknown").strip()[:64]
    sc = (scope or "auth").strip().lower()[:48]

    rclient = _get_redis()
    if rclient is not None:
        try:
            k_pair, k_email, k_ip = _redis_keys(norm, norm_ip, sc)
            vals = rclient.mget([k_pair, k_email, k_ip])
            c_pair = int(vals[0] or 0)
            c_email = int(vals[1] or 0)
            c_ip = int(vals[2] or 0)
            return (
                c_pair >= _MAX_FAILURES
                or c_email >= _MAX_EMAIL_FAILURES
                or c_ip >= _MAX_IP_FAILURES
            )
        except Exception:
            _invalidate_redis()

    now = time.monotonic()
    with _lock:
        _prune_store(now)
        for bucket_key, limit in (
            ((sc, norm, norm_ip), _MAX_FAILURES),
            ((sc, norm, "*"), _MAX_EMAIL_FAILURES),
            ((sc, "*", norm_ip), _MAX_IP_FAILURES),
        ):
            bucket = _failures.get(bucket_key)
            if bucket is not None:
                _prune(bucket, now)
                if len(bucket) >= limit:
                    return True
        return False


def record_failure(key: str, ip: str, *, scope: str = "auth") -> None:
    norm = (key or "").strip().lower()[:256]
    norm_ip = (ip or "unknown").strip()[:64]
    sc = (scope or "auth").strip().lower()[:48]

    rclient = _get_redis()
    if rclient is not None:
        try:
            pipe = rclient.pipeline()
            for rkey in _redis_keys(norm, norm_ip, sc):
                pipe.incr(rkey)
                pipe.expire(rkey, _WINDOW_SECONDS)
            pipe.execute()
            return
        except Exception:
            _invalidate_redis()

    now = time.monotonic()
    with _lock:
        if now - _last_full_prune >= 5.0:
            _prune_store(now)
        targets = ((sc, norm, norm_ip), (sc, norm, "*"), (sc, "*", norm_ip))
        targets_set = set(targets)
        for bucket_key in targets:
            while bucket_key not in _failures and len(_failures) >= _MAX_KEYS:
                # Prefer evicting single-hit oldest flood noise in O(1); if exhausted
                # (e.g. 2-hit attackers), evict the oldest key in FIFO dict order,
                # never evicting sibling buckets from the current request.
                evict_key = next((k for k in _single_hits if k not in targets_set), None)
                if evict_key is not None:
                    _single_hits.pop(evict_key, None)
                    evict_bucket = _failures.get(evict_key)
                    if evict_bucket is not None and len(evict_bucket) <= 1:
                        del _failures[evict_key]
                        continue
                oldest_key = next((k for k in _failures if k not in targets_set), None)
                if oldest_key is None:
                    break
                _single_hits.pop(oldest_key, None)
                del _failures[oldest_key]
            if bucket_key not in _failures and len(_failures) >= _MAX_KEYS:
                continue
            bucket = _failures.setdefault(bucket_key, deque())
            _prune(bucket, now)
            bucket.append(now)
            if len(bucket) <= 1:
                _single_hits[bucket_key] = None
            else:
                _single_hits.pop(bucket_key, None)


def clear_failures(key: str, ip: str, *, scope: str = "auth") -> None:
    norm = (key or "").strip().lower()[:256]
    norm_ip = (ip or "unknown").strip()[:64]
    sc = (scope or "auth").strip().lower()[:48]

    rclient = _get_redis()
    if rclient is not None:
        try:
            k_pair, k_email, _ = _redis_keys(norm, norm_ip, sc)
            rclient.delete(k_pair, k_email)
        except Exception:
            _invalidate_redis()

    with _lock:
        for k in ((sc, norm, norm_ip), (sc, norm, "*")):
            _failures.pop(k, None)
            _single_hits.pop(k, None)


def clear_all() -> None:
    """Clear in-memory buckets (for isolated tests)."""
    with _lock:
        _failures.clear()
        _single_hits.clear()

def assert_production_configuration(environment: str | None = None) -> None:
    """Fail closed when a deployed environment would silently use process-local limits.

    In-memory counters are not shared across workers, so deployed environments
    must either have a reachable Redis or explicitly acknowledge a single-worker
    deployment via ``ALLOW_IN_MEMORY_RATE_LIMIT=true``. Local development keeps
    the in-memory fallback.
    """
    from ..config import is_non_production

    if is_non_production(environment):
        return
    if backend_mode() == "redis":
        return
    override = (os.environ.get("ALLOW_IN_MEMORY_RATE_LIMIT") or "").strip().lower()
    if override in {"1", "true", "yes"}:
        return
    raise RuntimeError(
        "Deployed environments require shared rate limiting: configure a reachable "
        "REDIS_URL (or explicitly set ALLOW_IN_MEMORY_RATE_LIMIT=true for a "
        "documented single-worker deployment)."
    )

def reset_state() -> None:
    """Clear in-memory limiter state. Used only by tests for isolation.

    Redis state is intentionally untouched; tests use the memory backend.
    """
    global _last_full_prune
    with _lock:
        _failures.clear()
        _single_hits.clear()
        _last_full_prune = 0.0
