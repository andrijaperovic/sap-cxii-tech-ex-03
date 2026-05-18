"""Per-tenant cost attribution.

Tracks token spend per tenant and decides whether a tenant has exceeded their
daily budget. The reference implementation is in-process and synchronous —
which is fine at 3 tenants. At 50, you'll want to make this async / batched
(see the scaling extrapolation in docs/architecture-template.md).
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict
from dataclasses import dataclass


# Rough $-per-1k-tokens table for the models we stub. Real numbers vary.
# TODO candidate: pull this from the tenant config or a central price-list service.
PRICE_PER_1K_TOKENS_USD: dict[str, float] = {
    "gpt-4o": 0.005,
    "gpt-4o-mini": 0.00015,
    "claude-sonnet-4-6": 0.003,
    "llama-3-8b": 0.0002,
}


@dataclass
class TenantUsage:
    tokens_today: int = 0
    requests_today: int = 0
    cost_usd_today: float = 0.0


class CostAttributor:
    """Records and aggregates per-tenant usage. In-process, thread-safe."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._usage: dict[str, TenantUsage] = defaultdict(TenantUsage)
        # Naive UTC-day rollover. Production would need timezone-aware billing windows.
        self._day_started_at = self._current_day()

    @staticmethod
    def _current_day() -> int:
        return int(time.time() // 86400)

    def _maybe_rollover(self) -> None:
        today = self._current_day()
        if today != self._day_started_at:
            self._usage.clear()
            self._day_started_at = today

    def record_usage(
        self, tenant_id: str, tokens_used: int, model: str
    ) -> TenantUsage:
        """Record one completed request. Returns the tenant's updated usage."""
        price = PRICE_PER_1K_TOKENS_USD.get(model, 0.001)
        cost = (tokens_used / 1000.0) * price
        with self._lock:
            self._maybe_rollover()
            usage = self._usage[tenant_id]
            usage.tokens_today += tokens_used
            usage.requests_today += 1
            usage.cost_usd_today += cost
            return TenantUsage(
                tokens_today=usage.tokens_today,
                requests_today=usage.requests_today,
                cost_usd_today=usage.cost_usd_today,
            )

    def has_budget(self, tenant_id: str, daily_token_budget: int) -> bool:
        with self._lock:
            self._maybe_rollover()
            return self._usage[tenant_id].tokens_today < daily_token_budget

    def snapshot(self) -> dict[str, TenantUsage]:
        """Return a copy of all tenants' current usage. For /admin/usage endpoints."""
        with self._lock:
            self._maybe_rollover()
            return {tid: TenantUsage(**u.__dict__) for tid, u in self._usage.items()}
