"""FastAPI entrypoint for the multi-tenant LLM gateway.

Wires together: tenant config -> auth -> rate limiter -> budget check ->
model router -> cost attribution.

Run locally:
    uvicorn gateway.app:app --reload --port 8000

Or directly:
    python -m gateway.app
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, Field

from .cost_attribution import CostAttributor
from .model_router import ModelRouter
from .rate_limiter import InMemoryRateLimiter, RateLimiter
from .tenant_config import TenantConfig, TenantRegistry


# ---------- request / response models ----------------------------------------

class ChatMessage(BaseModel):
    role: str = Field(..., description='e.g. "system" | "user" | "assistant"')
    content: str


class ChatRequest(BaseModel):
    tenant_id: str
    messages: list[ChatMessage]


class ChatResponse(BaseModel):
    completion: str
    model: str
    tokens_used: int
    tenant_id: str
    tokens_today: int
    cost_usd_today: float


# ---------- lifespan: wire singletons ----------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    tenants_path = os.environ.get("TENANTS_CONFIG", "tenants.example.yaml")
    app.state.tenants = TenantRegistry.from_yaml(tenants_path)
    app.state.rate_limiter = InMemoryRateLimiter()
    app.state.cost = CostAttributor()
    app.state.router_ = ModelRouter()
    yield


app = FastAPI(title="Multi-tenant LLM Gateway (reference impl)", lifespan=lifespan)


# ---------- auth (stub) ------------------------------------------------------

def auth_dependency(
    request: Request,
    authorization: str | None = Header(default=None),
) -> None:
    """Stub auth.

    TODO candidate: replace with real JWT validation (XSUAA, IAS, or your own
    OIDC issuer). The JWT should carry the tenant claim — don't trust
    `tenant_id` from the request body in production.
    """
    if os.environ.get("AUTH_ENABLED", "false").lower() == "true":
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="missing bearer token")


# ---------- helpers ----------------------------------------------------------

def _resolve_tenant(request: Request, tenant_id: str) -> TenantConfig:
    registry: TenantRegistry = request.app.state.tenants
    if tenant_id not in registry:
        raise HTTPException(status_code=404, detail=f"unknown tenant: {tenant_id}")
    return registry.get(tenant_id)


# ---------- endpoints --------------------------------------------------------

@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/v1/chat", response_model=ChatResponse)
async def chat(
    body: ChatRequest,
    request: Request,
    _: None = Depends(auth_dependency),
) -> ChatResponse:
    tenant = _resolve_tenant(request, body.tenant_id)

    # 1. Rate limit
    rl: RateLimiter = request.app.state.rate_limiter
    decision = rl.check(tenant.tenant_id, tenant.rate_limit_rpm)
    if not decision.allowed:
        raise HTTPException(
            status_code=429,
            detail={
                "reason": "rate_limited",
                "retry_after_seconds": decision.retry_after_seconds,
            },
            headers={"Retry-After": str(int(decision.retry_after_seconds) + 1)},
        )

    # 2. Budget check (pre-flight)
    cost: CostAttributor = request.app.state.cost
    if not cost.has_budget(tenant.tenant_id, tenant.daily_token_budget):
        raise HTTPException(
            status_code=402,
            detail={
                "reason": "daily_budget_exceeded",
                "daily_token_budget": tenant.daily_token_budget,
            },
        )

    # 3. Dispatch to model
    router_: ModelRouter = request.app.state.router_
    msgs: list[dict[str, Any]] = [m.model_dump() for m in body.messages]
    resp = await router_.dispatch(tenant, msgs)

    # 4. Attribute cost (post-flight; tokens_used is only known after the call)
    usage = cost.record_usage(tenant.tenant_id, resp.tokens_used, resp.model)

    return ChatResponse(
        completion=resp.completion,
        model=resp.model,
        tokens_used=resp.tokens_used,
        tenant_id=tenant.tenant_id,
        tokens_today=usage.tokens_today,
        cost_usd_today=round(usage.cost_usd_today, 6),
    )


@app.get("/admin/usage")
def admin_usage(request: Request) -> dict[str, dict[str, Any]]:
    """Per-tenant usage snapshot. Behind real auth in production."""
    cost: CostAttributor = request.app.state.cost
    return {
        tid: {
            "tokens_today": u.tokens_today,
            "requests_today": u.requests_today,
            "cost_usd_today": round(u.cost_usd_today, 6),
        }
        for tid, u in cost.snapshot().items()
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("gateway.app:app", host="0.0.0.0", port=8000, reload=False)
