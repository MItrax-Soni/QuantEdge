"""Request-ID propagation, access logging and a small in-process rate limiter."""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections import defaultdict, deque

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import get_settings
from app.core.errors import RateLimitedError

log = logging.getLogger("quantedge.access")


class RequestIdMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):  # type: ignore[override]
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
        request.state.request_id = rid
        start = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - start) * 1000
        response.headers["x-request-id"] = rid
        # Never log query strings or bodies: they can contain credentials.
        log.info("%s %s %s %.1fms rid=%s", request.method, request.url.path, response.status_code, elapsed_ms, rid)
        return response


class SlidingWindowLimiter:
    """Simple per-key sliding-window limiter. Process-local: adequate for a single API instance.

    For multi-instance deployments replace with a Redis-backed limiter.
    """

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window_s: float = 60.0) -> None:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > window_s:
                q.popleft()
            if len(q) >= limit:
                raise RateLimitedError(
                    f"Rate limit exceeded: at most {limit} requests per {int(window_s)}s for this operation",
                    details={"retry_after_seconds": int(window_s - (now - q[0])) + 1},
                )
            q.append(now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = SlidingWindowLimiter()


def expensive_limit(request: Request) -> None:
    """FastAPI dependency: rate-limit expensive endpoints per client."""
    s = get_settings()
    client = request.client.host if request.client else "unknown"
    auth = request.headers.get("authorization", "") or request.cookies.get(s.cookie_name, "")
    key = f"{request.url.path}:{auth[-24:] or client}"
    limiter.check(key, s.expensive_rate_limit_per_minute)
