"""Simple in-memory rate limiting for POST endpoints (docs/briefs/S4-lumen-api.md: "simple
in-memory" is explicitly what's asked for -- no Redis, no distributed store, one process only).

Fixed window per client IP: at most `MAX_REQUESTS` POSTs per `WINDOW_S` seconds.
"""

from __future__ import annotations

import time
from collections import defaultdict

from fastapi import HTTPException, Request

MAX_REQUESTS = 20
WINDOW_S = 10.0

_hits: dict[str, list[float]] = defaultdict(list)


def _client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def rate_limit(request: Request) -> None:
    """FastAPI dependency: raises 429 once a client exceeds `MAX_REQUESTS` in `WINDOW_S` seconds."""
    now = time.monotonic()
    key = _client_key(request)
    hits = [t for t in _hits[key] if now - t < WINDOW_S]
    if len(hits) >= MAX_REQUESTS:
        raise HTTPException(status_code=429, detail="rate limit exceeded, slow down")
    hits.append(now)
    _hits[key] = hits


def reset_rate_limits() -> None:
    """Test-only: clears all buckets so test order doesn't bleed into rate-limit failures."""
    _hits.clear()
