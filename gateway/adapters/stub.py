"""Fake model adapter for load-testing.

Sleeps a randomized 50-200ms (simulates LLM latency) and returns a canned
response with a synthetic token count. Lets candidates run the load test
without burning real LLM credits.

TODO candidate: add a per-model latency profile (Llama is faster, GPT-4o is
slower) and surface that in the load-test results.
"""

from __future__ import annotations

import asyncio
import random
from dataclasses import dataclass
from typing import Any


@dataclass
class AdapterResponse:
    completion: str
    tokens_used: int
    model: str


class StubAdapter:
    """Deterministic-ish fake model. No network, no cost."""

    def __init__(self, model: str, latency_ms_range: tuple[int, int] = (50, 200)):
        self.model = model
        self._lo, self._hi = latency_ms_range

    async def complete(self, messages: list[dict[str, Any]]) -> AdapterResponse:
        latency_ms = random.randint(self._lo, self._hi)
        await asyncio.sleep(latency_ms / 1000.0)

        # Token count loosely scales with input size; floor of 50 keeps the
        # numbers meaningful for the budget-exhaustion demo.
        input_text = " ".join(m.get("content", "") for m in messages)
        approx_input_tokens = max(10, len(input_text) // 4)
        completion_tokens = random.randint(50, 200)

        return AdapterResponse(
            completion=f"[stub:{self.model}] simulated response ({latency_ms}ms)",
            tokens_used=approx_input_tokens + completion_tokens,
            model=self.model,
        )
