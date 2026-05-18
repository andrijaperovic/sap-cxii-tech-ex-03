"""Tenant configuration loader.

Loads `tenants.yaml`, merges per-tenant overrides over the `defaults` block,
and exposes a typed `TenantConfig` object the rest of the gateway can rely on.

The schema is intentionally identical to what would scale to 50 tenants; the
only difference at 50 is the length of the `tenants` map.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable

import yaml


@dataclass(frozen=True)
class TenantConfig:
    """Resolved configuration for a single tenant (defaults already merged)."""

    tenant_id: str
    rate_limit_rpm: int
    daily_token_budget: int
    preferred_model: str
    data_residency: str
    sla_tier: str  # "gold" | "silver"

    @property
    def is_gold(self) -> bool:
        return self.sla_tier.lower() == "gold"


class TenantRegistry:
    """In-memory tenant registry — loads once from YAML.

    TODO candidate: in production, swap this for a control-plane fetch
    (etcd / Consul / Postgres) so tenants can be added without redeploy.
    """

    def __init__(self, configs: Dict[str, TenantConfig]):
        self._configs = configs

    @classmethod
    def from_yaml(cls, path: str | os.PathLike) -> "TenantRegistry":
        raw = yaml.safe_load(Path(path).read_text())
        defaults = raw.get("defaults", {})
        tenants_raw = raw.get("tenants", {}) or {}

        configs: Dict[str, TenantConfig] = {}
        for tenant_id, overrides in tenants_raw.items():
            merged = {**defaults, **(overrides or {})}
            try:
                configs[tenant_id] = TenantConfig(
                    tenant_id=tenant_id,
                    rate_limit_rpm=int(merged["rate_limit_rpm"]),
                    daily_token_budget=int(merged["daily_token_budget"]),
                    preferred_model=str(merged["preferred_model"]),
                    data_residency=str(merged["data_residency"]),
                    sla_tier=str(merged["sla_tier"]),
                )
            except KeyError as missing:
                raise ValueError(
                    f"tenant '{tenant_id}' is missing required field {missing}"
                ) from missing
        return cls(configs)

    def get(self, tenant_id: str) -> TenantConfig:
        try:
            return self._configs[tenant_id]
        except KeyError:
            raise KeyError(f"unknown tenant: {tenant_id}") from None

    def all(self) -> Iterable[TenantConfig]:
        return self._configs.values()

    def __contains__(self, tenant_id: str) -> bool:
        return tenant_id in self._configs

    def __len__(self) -> int:
        return len(self._configs)
