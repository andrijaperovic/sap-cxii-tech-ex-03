# sap-cxii-tech-ex-03

Technical Exercise for SAP — **AI Architect, Round 2 take-home**.

## Goal

Design a **multi-tenant LLM gateway** that serves **50 enterprise customers**. Each customer has:

- Their own preferred model (OpenAI, Anthropic, a private Llama, SAP AI Core, etc.)
- Their own rate limit and daily token budget
- Their own data-residency requirement (eu-west, us-east, ksa-local, ...)
- One of two SLA tiers — **Gold** (p95 ≤ 1500ms) or **Silver** (p95 ≤ 5000ms)

You'll deliver an architecture document, a small reference implementation, and a load test that exercises it.

**Time budget:** 8–10 hours.

---

## What we're testing

- Architecture reasoning at scale: multi-tenancy, isolation, cost attribution
- Capacity-planning fluency: queueing math, throughput sizing, p95 estimation
- Engineering rigor: ability to ship a working seam, not just diagram one
- Trade-off articulation under cost, security, and SLA constraints

---

## Required deliverables

### 1. Architecture doc (≤ 5 pages, diagrams welcome)

Use [`docs/architecture-template.md`](docs/architecture-template.md) as the skeleton — the section headers are the required sections, in order:

1. Component diagram (gateway, auth, router, rate-limiter, cost-attribution, observability, model adapters)
2. Tenant isolation strategy — where in the stack does isolation live (network, process, logical) and why
3. Workload model — per-tenant request rate × avg tokens × distribution shape
4. Capacity-planning math — Little's law + basic queueing analysis to size the model-serving tier; show p95 under steady-state and a defined burst
5. Cost model — per-token unit cost → per-tenant invoice line; how granular is attribution, batch or real-time?
6. Failure-mode table — at minimum: model API down, tenant exceeds budget, rate-limiter down, downstream rate-limited. For each: detection mechanism, fallback path, MTTR estimate
7. Observability metric tree — what we measure per tenant vs aggregate, what gets alerted on
8. Scaling extrapolation — ½ page on 3 → 50 (see deliverable 3 below)

### 2. Reference implementation

A small working repo (this scaffold is your starting point) with:

- **Tenant config file** ([`tenants.example.yaml`](tenants.example.yaml)) for **3 fake tenants** — config schema mirrors what would scale to 50
- **Working rate-limiter** (Redis or in-memory — your choice, justify)
- **Model router** (can stub the actual model calls — see [`gateway/adapters/stub.py`](gateway/adapters/stub.py))
- A **load-test script** ([`loadtest/locustfile.py`](loadtest/locustfile.py)) that runs **mixed traffic against the 3 fake tenants** at ~100 RPS for 60 seconds

The scaffolding boots and the load test runs out of the box (see [Setup](#setup) below). The TODOs in the code are where we expect you to extend it.

What we want to see in the load-test results (capture these for the doc):

- Per-tenant p50 / p95 latency
- Per-tenant token spend
- Behavior when one tenant blows their budget — what happens to **that** tenant, and what happens to the other two

### 3. Scaling extrapolation (½ page, inside the doc)

> "To scale from 3 tenants to 50 tenants, here's what stays, what splits, what breaks."

Specifically:

- Where in-memory state becomes a bottleneck and what replaces it
- How the rate-limiter scales (Redis cluster sizing, hot-key avoidance)
- How cost attribution moves from sync to async batch (if at all)
- Where the gateway itself is the bottleneck

---

## What we evaluate

| Area | What to look for |
|------|------------------|
| Capacity math | Real numbers from Little's law / M/M/c, or hand-waving? |
| Tenant isolation | Specific isolation boundary, with the trade-off articulated |
| Failure modes | Concrete MTTR / detection / fallback, not "we'd add observability" |
| Cost attribution | Latency, granularity, accuracy trade-off explicitly chosen |
| Reference impl | Does the load test actually run? Is the rate-limiter correct under concurrent load? |
| Scaling write-up | Does the 3 → 50 extrapolation surface real bottlenecks, or just say "scale horizontally"? |

---

## Interview follow-up questions (after submission)

Be ready to defend your design under perturbation. Expect questions like:

1. **Walk me through your workload model.** Where did the per-tenant request rate come from? What's your tenant-distribution shape (Zipf, uniform, normal) and why?
2. **Your p95 calc shows _N_ ms. Show me the math.** (Tests Little's law fluency)
3. **Tenant Acme blows their budget mid-day. Walk me through what happens — to Acme, and to the other 49 tenants.**
4. **Your gateway is stateless but your rate-limiter has state.** How does that scale to 50 tenants × 1000 RPS? Where's the bottleneck?
5. **Cost attribution: real-time per-token, or daily batch? Why?**
6. **A tenant requires data residency in KSA only.** What changes in your design — components, deployment topology, contract terms?
7. **A new tenant signs up with 100x the traffic of the average.** Walk me through onboarding — does anything fail catastrophically?

---

## Setup

Python 3.11+ recommended.

```bash
# 1. Create venv and install deps
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 2. Configure tenants (the example file is gitignored once copied)
cp tenants.example.yaml tenants.yaml

# 3. Boot the gateway
uvicorn gateway.app:app --port 8000
# (or: python -m gateway.app)

# 4. Smoke test
curl -s -X POST http://localhost:8000/v1/chat \
    -H 'content-type: application/json' \
    -d '{"tenant_id":"acme","messages":[{"role":"user","content":"hi"}]}' | jq

# 5. Per-tenant usage snapshot
curl -s http://localhost:8000/admin/usage | jq

# 6. Load test (separate terminal)
mkdir -p loadtest/results
locust -f loadtest/locustfile.py --host http://localhost:8000 \
    --users 30 --spawn-rate 10 --run-time 60s --headless \
    --csv loadtest/results/run1
```

See [`loadtest/README.md`](loadtest/README.md) for what to capture from the load-test output and which numbers to put in the architecture doc.

---

## Repo layout

```
sap-cxii-tech-ex-03/
├── README.md                       <- this file
├── LICENSE                         <- Apache 2.0
├── requirements.txt
├── tenants.example.yaml            <- 3 fake tenants
├── gateway/
│   ├── app.py                      <- FastAPI entrypoint
│   ├── tenant_config.py            <- YAML loader + TenantConfig
│   ├── rate_limiter.py             <- abstract + in-memory impl (TODO: Redis)
│   ├── model_router.py             <- tenant -> adapter dispatch
│   ├── cost_attribution.py         <- per-tenant token + $ accounting
│   └── adapters/
│       └── stub.py                 <- fake model (sleep + canned response)
├── loadtest/
│   ├── locustfile.py               <- 3 tenant user classes, mixed traffic
│   └── README.md                   <- how to run + interpret
└── docs/
    └── architecture-template.md    <- 5-page skeleton for your doc
```

---

## Submission

Send a link to your fork / zip with:

- Your filled-in `docs/architecture.md` (5 pages max, diagrams welcome)
- Any extensions to the reference impl (Redis rate-limiter, real adapters, etc.) — clearly call them out in the README
- Your load-test output CSV + the per-tenant numbers you extracted from it

Good luck — and remember: we'd rather see one number with confidence than ten hand-waves.
