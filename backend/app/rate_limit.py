"""Redis-backed (with in-memory fallback) sliding/fixed-window rate limiter & proxy IP helper."""

from __future__ import annotations

import time
from typing import Dict, Tuple

from fastapi import Request

from app.cache import _get_redis

# In-memory fallback store: key -> (count, window_reset_epoch)
_LOCAL_COUNTERS: Dict[str, Tuple[int, float]] = {}


def extract_client_ip(request: Request) -> str:
    """Resolve real client IP behind reverse proxies (Nginx / Cloudflare / Render)."""
    xff = request.headers.get("x-forwarded-for")
    if xff:
        first_ip = xff.split(",")[0].strip()
        if first_ip:
            return first_ip
    x_real = request.headers.get("x-real-ip")
    if x_real:
        return x_real.strip()
    return request.client.host if request.client else "unknown"


async def check_rate_limit(
    client_ip: str,
    bucket: str,
    limit: int,
    window_seconds: int = 60,
) -> Tuple[bool, int, int]:
    """Return (allowed, remaining, retry_after_seconds)."""
    now = time.time()
    window_id = int(now // window_seconds)
    key = f"rl:{bucket}:{client_ip}:{window_id}"
    reset_in = max(1, int((window_id + 1) * window_seconds - now))

    redis_client = await _get_redis()
    if redis_client is not None:
        try:
            async with redis_client.pipeline(transaction=True) as pipe:
                pipe.incr(key)
                pipe.expire(key, window_seconds + 5)
                count, _ = await pipe.execute()
            remaining = max(0, limit - int(count))
            return int(count) <= limit, remaining, reset_in
        except Exception:
            pass

    # In-memory fallback
    if len(_LOCAL_COUNTERS) > 5000:
        _LOCAL_COUNTERS.clear()
    cur_count, expires_at = _LOCAL_COUNTERS.get(key, (0, now + window_seconds))
    if now > expires_at:
        cur_count = 0
        expires_at = now + window_seconds
    cur_count += 1
    _LOCAL_COUNTERS[key] = (cur_count, expires_at)
    remaining = max(0, limit - cur_count)
    return cur_count <= limit, remaining, max(1, int(expires_at - now))
