"""Two-tier async cache: L1 in-process TTLCache (<0.1ms) + L2 Redis (shared across workers)."""

from __future__ import annotations

from typing import Optional

from cachetools import TTLCache

from app.config import get_settings

# L1 hot cache keeps repeated reads sub-millisecond without a network hop to Redis
_L1_CACHE: TTLCache = TTLCache(maxsize=256, ttl=60)
# L2 local fallback if REDIS_URL is absent or unreachable
_L2_FALLBACK: TTLCache = TTLCache(maxsize=256, ttl=600)

_REDIS_CLIENT = None
_REDIS_FAILED = False


async def _get_redis():
    global _REDIS_CLIENT, _REDIS_FAILED
    if _REDIS_FAILED:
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
                socket_connect_timeout=3,
                socket_timeout=3,
                max_connections=20,
            )
            await _REDIS_CLIENT.ping()
        except Exception:
            _REDIS_CLIENT = None
            _REDIS_FAILED = True
            return None
    return _REDIS_CLIENT


async def cache_get(key: str) -> Optional[str]:
    l1_val = _L1_CACHE.get(key)
    if l1_val is not None:
        return l1_val

    client = await _get_redis()
    if client is not None:
        try:
            val = await client.get(key)
            if val is not None:
                _L1_CACHE[key] = val
                return val
        except Exception:
            pass
    return _L2_FALLBACK.get(key)


async def cache_set(key: str, value: str, ttl_seconds: int = 600) -> None:
    _L1_CACHE[key] = value
    _L2_FALLBACK[key] = value
    client = await _get_redis()
    if client is not None:
        try:
            await client.set(key, value, ex=ttl_seconds)
        except Exception:
            pass


async def cache_status() -> str:
    client = await _get_redis()
    if client is not None:
        try:
            await client.ping()
            return "l1_memory+l2_redis"
        except Exception:
            pass
    return "l1_memory_ttl"


async def close_redis() -> None:
    global _REDIS_CLIENT
    if _REDIS_CLIENT is not None:
        try:
            await _REDIS_CLIENT.aclose()
        except Exception:
            pass
        _REDIS_CLIENT = None
