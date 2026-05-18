"""Model router — picks the right adapter for a tenant.

Looks up the tenant's `preferred_model` from `TenantConfig` and dispatches to
the matching adapter. In this scaffold every model is served by `StubAdapter`,
so candidates can focus on the routing/isolation logic rather than wiring real
upstreams.

TODO candidate: add real adapters (OpenAIAdapter, AnthropicAdapter, ...) and
discuss where the model->adapter mapping should live (config file, registry
service, or hard-coded enum) in your write-up.
"""

from __future__ import annotations

from typing import Any

from .adapters.stub import AdapterResponse, StubAdapter
from .tenant_config import TenantConfig


class ModelRouter:
    """Resolves a tenant's preferred model to a concrete adapter instance."""

    def __init__(self) -> None:
        # Pre-instantiate one adapter per known model. In production this would
        # be a connection-pool-per-upstream so we're not paying TLS handshake
        # cost on every request.
        self._adapters: dict[str, StubAdapter] = {}

    def _adapter_for(self, model: str) -> StubAdapter:
        if model not in self._adapters:
            self._adapters[model] = StubAdapter(model=model)
        return self._adapters[model]

    async def dispatch(
        self, tenant: TenantConfig, messages: list[dict[str, Any]]
    ) -> AdapterResponse:
        adapter = self._adapter_for(tenant.preferred_model)
        return await adapter.complete(messages)
