"""Tenant-aware load test for the LLM gateway.

Generates mixed traffic across 3 fake tenants. Each tenant is a separate
Locust user class with its own request weight, so you can observe per-tenant
latency and budget behaviour independently.

Run:
    locust -f loadtest/locustfile.py --host http://localhost:8000 \
        --users 30 --spawn-rate 10 --run-time 60s --headless \
        --csv loadtest/results/run1

Capture the per-tenant p50/p95 from the resulting `_stats.csv` and put them
in your architecture doc. Also capture the failure-rate spike when `initech`
exhausts its daily budget (~70-90s into the run, depending on token roll).
"""

from __future__ import annotations

import random

from locust import HttpUser, between, task


SAMPLE_PROMPTS = [
    "Summarise the latest sales for region EMEA.",
    "What was our highest-margin product line last quarter?",
    "Draft a 1-paragraph status update for the leadership review.",
    "List the top 3 churn risks across our enterprise accounts.",
    "Compare Q1 and Q2 spend by department.",
]


def _build_payload(tenant_id: str) -> dict:
    return {
        "tenant_id": tenant_id,
        "messages": [
            {"role": "system", "content": "You are a helpful enterprise assistant."},
            {"role": "user", "content": random.choice(SAMPLE_PROMPTS)},
        ],
    }


class _TenantUserBase(HttpUser):
    """Base — subclasses set `tenant_id` and `weight`."""

    abstract = True
    tenant_id: str = ""
    wait_time = between(0.1, 0.3)  # ~3-10 RPS per simulated user

    @task
    def chat(self) -> None:
        payload = _build_payload(self.tenant_id)
        with self.client.post(
            "/v1/chat",
            json=payload,
            name=f"/v1/chat[{self.tenant_id}]",
            catch_response=True,
        ) as resp:
            if resp.status_code == 200:
                resp.success()
            elif resp.status_code == 429:
                # Expected during burst — count as success for the rate-limit case
                # so candidates can decide whether to mark it as a failure instead.
                resp.success()
            elif resp.status_code == 402:
                # Budget exceeded — also expected for the initech tenant.
                resp.success()
            else:
                resp.failure(f"unexpected status: {resp.status_code} body={resp.text}")


class AcmeUser(_TenantUserBase):
    tenant_id = "acme"
    weight = 3   # Gold-tier, mid volume


class GlobexUser(_TenantUserBase):
    tenant_id = "globex"
    weight = 5   # Gold-tier, biggest caller — drives the bulk of traffic


class InitechUser(_TenantUserBase):
    tenant_id = "initech"
    weight = 2   # Silver-tier, intentionally tight budget — exhausts mid-run
