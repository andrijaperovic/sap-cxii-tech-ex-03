# Multi-tenant LLM Gateway — Architecture Doc

**Author:** _<your name>_
**Date:** _<YYYY-MM-DD>_
**Length target:** 5 pages, diagrams welcome.

> This is the skeleton for the doc deliverable. Replace every italicised
> placeholder with your actual content. Keep section headings as-is so the
> reviewer can find each required section quickly.

---

## 1. Component diagram

_Insert a diagram (mermaid, draw.io, hand-drawn — all fine). Required components:_

- _Edge / ingress (auth, TLS termination)_
- _Gateway (stateless request handler)_
- _Tenant config / control plane_
- _Rate limiter (which store?)_
- _Cost-attribution service_
- _Model router_
- _Model adapters per upstream (OpenAI, Anthropic, private Llama, SAP AI Core, ...)_
- _Observability stack (metrics, logs, traces)_

_One paragraph below the diagram: which arrows are sync vs async, where state
lives, and which boxes are replicated per region._

---

## 2. Tenant isolation strategy

_Pick **one** primary isolation boundary and justify it. Examples:_

- _Logical (shared process, tenant-scoped data structures)_
- _Process (one gateway process per tenant tier)_
- _Network / namespace (one Kubernetes namespace per tenant)_
- _Cluster (one cluster per data-residency region; tenants pinned by region)_

_State: what isolation buys you (blast radius, regulatory boundary, cost
attribution clarity) vs what it costs (operational complexity, idle capacity).
Tie this back to the failure-mode table in section 6._

---

## 3. Workload model

_Defend your per-tenant assumptions with explicit numbers. Suggested format:_

| Tenant tier | Avg req rate | Peak req rate | Avg input tokens | Avg output tokens | Notes |
|---|---|---|---|---|---|
| _Gold_ | _X req/s_ | _Y req/s_ | _N_ | _M_ | _e.g. customer-facing chat_ |
| _Silver_ | _..._ | _..._ | _..._ | _..._ | _..._ |

_Then describe the **tenant-distribution shape** across the 50 tenants — Zipf,
uniform, normal, bimodal — and why. Interview Q1 lives here._

---

## 4. Capacity-planning math

_Do the math, don't hand-wave. Show your work._

### 4.1 Steady-state throughput (Little's law)

```
L = λW
```

_Where:_
- _L = concurrent requests in flight_
- _λ = arrival rate (req/s)_
- _W = avg time in system (s)_

_Plug in your numbers from §3. Derive how many model-serving workers you need
per upstream to keep the queue empty at steady state._

### 4.2 p95 under burst (M/M/c approximation)

_Pick a burst multiplier (e.g. 3x steady state for 30s). Compute p95 wait time
using M/M/c. State your assumptions: arrival Poisson? service-time exponential?
If not, say why the approximation is still useful._

### 4.3 Headroom & autoscaling triggers

_What utilisation do you target steady-state (50%? 70%?) and why? What's the
HPA metric — concurrency, CPU, queue depth?_

---

## 5. Cost model

_Choose one and defend it:_

| Option | Latency added per request | Granularity | Accuracy |
|---|---|---|---|
| Real-time per-token in the hot path | _~1ms_ | _per request_ | _exact_ |
| Async via message bus + batch settle | _~0ms_ | _per minute_ | _eventual_ |
| Hourly batch from upstream API bills | _0ms_ | _per hour_ | _delayed_ |

_State the choice, the trade-off, and one number that backs it._

_Then show one tenant's monthly invoice line: tokens × $-per-1k × tier markup
= $invoice. How are markups encoded — in the config file, the billing system,
or the price-list service?_

---

## 6. Failure-mode table

_Required at minimum: model API down, tenant exceeds budget, rate-limiter down,
downstream rate-limited. Add more if relevant._

| Failure | Detection | Fallback | MTTR (estimate) |
|---|---|---|---|
| _Upstream model API down_ | _adapter 5xx rate > 10%/min_ | _Route to backup model (gpt-4o → gpt-4o-mini); flag tenant SLA_ | _2 min auto, 30 min if manual_ |
| _Tenant exceeds daily budget_ | _pre-flight check in budget service_ | _HTTP 402 with retry-at-midnight-UTC header_ | _instant — by design_ |
| _Rate-limiter (Redis) down_ | _Redis ping fails / connection refused_ | _Fail-open vs fail-closed — pick one and explain_ | _<5 min (HA failover)_ |
| _Downstream rate-limited (HTTP 429)_ | _adapter sees 429_ | _Exponential backoff + queue; if queue > N, return 503 to caller_ | _seconds — auto-recovery_ |
| _One tenant is noisy neighbour_ | _per-tenant concurrency metric > limit_ | _Eject from shared pool to a dedicated worker_ | _minutes_ |

_For each row, justify the MTTR — what auto-recovery vs human action is needed._

---

## 7. Observability metric tree

_What gets measured **per tenant** vs **aggregate**, and what triggers an alert._

```
gateway/
  requests_total          {tenant, model, status}     <-- per tenant
  request_duration_seconds {tenant, model}            <-- per tenant, histogram
  tokens_used_total       {tenant, model}             <-- per tenant
  rate_limit_rejections_total {tenant}                <-- per tenant
  budget_rejections_total {tenant}                    <-- per tenant
  upstream_errors_total   {model, error_class}        <-- aggregate (per upstream)
  gateway_concurrency     -                           <-- aggregate
```

_For each metric, state:_
- _Alert threshold (if any) and who pages_
- _SLO this metric backs (e.g. `request_duration_seconds` for Gold tenants backs the 1500ms p95 SLO)_
- _Retention (1 day full-resolution, 90 days downsampled, etc.)_

---

## 8. Scaling 3 → 50

_~½ page. The reference impl runs at 3 tenants. What changes at 50?_

| Concern | 3 tenants (today) | 50 tenants (target) | What changes |
|---|---|---|---|
| Rate-limiter state | _in-memory dict_ | _Redis cluster_ | _Hot-key per tenant — shard by tenant_id hash; expect bursty tenants_ |
| Cost attribution | _sync, in-process_ | _async, Kafka -> warehouse_ | _Hot-path latency budget breaks at scale_ |
| Tenant config | _YAML file on disk_ | _control-plane service + cache_ | _Reload without redeploy_ |
| Gateway process | _single replica_ | _N replicas behind LB_ | _Sticky tenant routing? Probably not — keep stateless_ |
| Bottleneck candidate #1 | _laptop CPU_ | _rate-limiter Redis throughput_ | _Pre-shard; measure key cardinality_ |
| Bottleneck candidate #2 | _N/A_ | _per-tenant connection pool to upstream_ | _Pool size × N tenants × M models → FD exhaustion risk_ |

_Then call out the **one thing that breaks first** as you go from 3 → 50 and
what you'd do about it. (Don't say "we'd scale horizontally" — say which
component, at what RPS, and what its replacement is.)_

---

## Appendix — assumptions & out-of-scope

- _List anything you assumed without proving (e.g. "all upstreams are us-east")._
- _List anything you explicitly punted on (e.g. "PII redaction is a separate doc")._
