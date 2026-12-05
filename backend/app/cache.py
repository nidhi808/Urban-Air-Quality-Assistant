"""Two-tier async cache: L1 in-process TTLCache (<0.1ms) + L2 Redis (shared across workers)."""

from __future__ import annotations

import logging
import time
from typing import Dict, Optional, Tuple

from cachetools import TTLCache

from app.config import get_settings

logger = logging.getLogger(__name__)

# L1 hot cache keeps repeated reads sub-millisecond without a network hop to Redis
_L1_CACHE: TTLCache = TTLCache(maxsize=256, ttl=60)
# L2 local fallback if REDIS_URL is absent or unreachable; per-entry expiry enforces caller ttl_seconds
_L2_FALLBACK: TTLCache = TTLCache(maxsize=512, ttl=3600)
_LOCAL_EXPIRY: Dict[str, Tuple[str, float]] = {}

_REDIS_CLIENT = None
_REDIS_COOLDOWN_UNTIL = 0.0
REDIS_RETRY_COOLDOWN_SECONDS = 30.0


def _mark_redis_unavailable(exc: Optional[Exception] = None, action: str = "connection") -> None:
    """Clear broken Redis client and wait cooldown seconds before retrying."""
    global _REDIS_CLIENT, _REDIS_COOLDOWN_UNTIL
    _REDIS_CLIENT = None
    _REDIS_COOLDOWN_UNTIL = time.monotonic() + REDIS_RETRY_COOLDOWN_SECONDS
    if exc is not None:
        logger.warning("Redis %s unavailable (%s); using local fallback for %.0fs.", action, type(exc).__name__, REDIS_RETRY_COOLDOWN_SECONDS)


async def _get_redis():
    global _REDIS_CLIENT, _REDIS_COOLDOWN_UNTIL
    if time.monotonic() < _REDIS_COOLDOWN_UNTIL:
        return None
    settings = get_settings()
    if not settings.redis_url:
        return None
    if _REDIS_CLIENT is None:
        try:
            import redis.asyncio as aioredis

            _REDIS_CLIENT = aioredis.from_url(
                settings.redis_url,
                decode_responses=True,
                socket_connect_timeout=5,
                socket_timeout=5,
                retry_on_timeout=True,
                health_check_interval=30,
                max_connections=20,
            )
            await _REDIS_CLIENT.ping()
            _REDIS_COOLDOWN_UNTIL = 0.0
        except Exception as exc:
            _mark_redis_unavailable(exc, "connection")
            return None
    return _REDIS_CLIENT


def _read_local_unexpired(key: str) -> Optional[str]:
    entry = _LOCAL_EXPIRY.get(key)
    if entry is not None:
        val, expires_at = entry
        if time.monotonic() < expires_at:
            return val
        _LOCAL_EXPIRY.pop(key, None)
        _L1_CACHE.pop(key, None)
        _L2_FALLBACK.pop(key, None)
        return None
    return None


async def cache_get(key: str) -> Optional[str]:
    local_val = _read_local_unexpired(key)
    if local_val is not None:
        return local_val

    client = await _get_redis()
    if client is not None:
        try:
            val = await client.get(key)
            if val is not None:
                _L1_CACHE[key] = val
                _LOCAL_EXPIRY[key] = (val, time.monotonic() + 60.0)
                return val
        except Exception as exc:
            _mark_redis_unavailable(exc, "cache_get")
    return None


async def cache_set(key: str, value: str, ttl_seconds: int = 600) -> None:
    if ttl_seconds <= 0:
        await cache_delete(key)
        return
    expires_at = time.monotonic() + float(ttl_seconds)
    if len(_LOCAL_EXPIRY) > 512:
        now = time.monotonic()
        expired = [k for k, (_, exp) in _LOCAL_EXPIRY.items() if now >= exp]
        for k in expired:
            _LOCAL_EXPIRY.pop(k, None)
            _L1_CACHE.pop(k, None)
            _L2_FALLBACK.pop(k, None)
    _LOCAL_EXPIRY[key] = (value, expires_at)
    _L1_CACHE[key] = value
    _L2_FALLBACK[key] = value
    client = await _get_redis()
    if client is not None:
        try:
            await client.set(key, value, ex=int(ttl_seconds))
        except Exception as exc:
            _mark_redis_unavailable(exc, "cache_set")


async def cache_delete(key: str) -> None:
    _LOCAL_EXPIRY.pop(key, None)
    _L1_CACHE.pop(key, None)
    _L2_FALLBACK.pop(key, None)
    client = await _get_redis()
    if client is not None:
        try:
            await client.delete(key)
        except Exception as exc:
            _mark_redis_unavailable(exc, "cache_delete")


async def cache_status() -> str:
    client = await _get_redis()
    if client is not None:
        try:
            await client.ping()
            return "l1_memory+l2_redis"
        except Exception as exc:
            _mark_redis_unavailable(exc, "ping")
    return "l1_memory_ttl"


async def close_redis() -> None:
    global _REDIS_CLIENT, _REDIS_COOLDOWN_UNTIL
    if _REDIS_CLIENT is not None:
        try:
            await _REDIS_CLIENT.aclose()
        except Exception:
            pass
        _REDIS_CLIENT = None
    _REDIS_COOLDOWN_UNTIL = 0.0
