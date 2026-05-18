"""Per-tenant rate limiter.

Defines an abstract `RateLimiter` interface plus a simple in-memory token-bucket
implementation. The in-memory variant is correct for a single-process gateway —
when you scale horizontally, swap it for the Redis-backed implementation.

TODO candidate: implement `RedisRateLimiter` using an atomic Lua script
(GETSET + EXPIRE pattern, or use a sliding-window-counter library). Discuss
hot-key risk for high-RPS tenants in your write-up.
"""

from __future__ import annotations

import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class RateLimitDecision:
    allowed: bool
    remaining: int
    retry_after_seconds: float = 0.0


class RateLimiter(ABC):
    """Abstract per-tenant rate limiter."""

    @abstractmethod
    def check(self, tenant_id: str, rate_limit_rpm: int) -> RateLimitDecision:
        """Account for one request from `tenant_id` and return the decision."""


class InMemoryRateLimiter(RateLimiter):
    """Token-bucket rate limiter, in-process.

    Buckets are keyed by tenant_id. Each bucket refills at `rate_limit_rpm/60`
    tokens per second, capped at `rate_limit_rpm` (i.e. one minute of burst).
    Thread-safe via a single mutex (fine at a few hundred RPS — replace with
    per-key locks or Redis at higher scale).
    """

    def __init__(self) -> None:
        self._buckets: dict[str, tuple[float, float]] = {}  # tenant -> (tokens, last_ts)
        self._lock = threading.Lock()

    def check(self, tenant_id: str, rate_limit_rpm: int) -> RateLimitDecision:
        now = time.monotonic()
        refill_per_sec = rate_limit_rpm / 60.0
        capacity = float(rate_limit_rpm)

        with self._lock:
            tokens, last_ts = self._buckets.get(tenant_id, (capacity, now))
            elapsed = max(0.0, now - last_ts)
            tokens = min(capacity, tokens + elapsed * refill_per_sec)

            if tokens >= 1.0:
                tokens -= 1.0
                self._buckets[tenant_id] = (tokens, now)
                return RateLimitDecision(allowed=True, remaining=int(tokens))

            self._buckets[tenant_id] = (tokens, now)
            retry_after = (1.0 - tokens) / refill_per_sec if refill_per_sec > 0 else 60.0
            return RateLimitDecision(
                allowed=False, remaining=0, retry_after_seconds=retry_after
            )


# TODO candidate: implement and justify in the write-up.
# class RedisRateLimiter(RateLimiter):
#     """Sliding-window-counter rate limiter backed by Redis.
#
#     Considerations to discuss:
#       - Atomic increment + TTL via Lua script
#       - Per-tenant key sharding (avoid one hot tenant pinning a single shard)
#       - Latency budget — every gateway request adds one Redis round-trip
#       - Failure mode: Redis unreachable — fail-open or fail-closed?
#     """
#     ...
