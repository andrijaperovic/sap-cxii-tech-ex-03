# Load test

Tenant-aware load generator for the gateway. Three Locust user classes — one
per fake tenant in `tenants.example.yaml` — generate mixed traffic so you can
observe per-tenant latency, rate-limiting, and budget-exhaustion behaviour
independently.

## Run

```bash
# 1. Start the gateway in one terminal
cp tenants.example.yaml tenants.yaml
uvicorn gateway.app:app --port 8000

# 2. Run the load test in another
mkdir -p loadtest/results
locust -f loadtest/locustfile.py --host http://localhost:8000 \
    --users 30 --spawn-rate 10 --run-time 60s --headless \
    --csv loadtest/results/run1
```

Targets ~100 RPS aggregate for 60s. Tune `--users` if your laptop can't push
that — the per-tenant ratios (3:5:2 for acme:globex:initech) stay the same.

## What to capture for the architecture doc

| Metric | Where to read it | Why we care |
|---|---|---|
| Per-tenant p50 / p95 / p99 latency | `loadtest/results/run1_stats.csv` (rows named `/v1/chat[<tenant>]`) | SLA tier validation (Gold p95 ≤ 1500ms) |
| Per-tenant total requests + failures | same CSV | Isolation check — did initech's budget exhaustion impact acme or globex? |
| Per-tenant token spend at end-of-run | `curl http://localhost:8000/admin/usage` | Cost attribution validation |
| Failure-rate timeline | `loadtest/results/run1_stats_history.csv` | When did initech's 402 (budget exceeded) start? |

## Expected behaviour

- `acme` and `globex` should stay well below their rate limits and budgets — almost no 429/402.
- `initech` should hit `402 daily_budget_exceeded` partway through the run (budget is intentionally tight at 10k tokens; at ~150 tokens/request that's ~67 requests before exhaustion).
- Once `initech` is locked out, `acme` and `globex` latencies should not change. This is the tenant-isolation property the load test is here to demonstrate.

## Knobs worth changing in your write-up

- Replace `InMemoryRateLimiter` with the Redis-backed one (your TODO) and re-run. Compare added latency.
- Increase one tenant's `rate_limit_rpm` to 10x the others and observe noisy-neighbour effects.
- Spawn a 4th tenant with 100x the traffic — does anything in the gateway fail catastrophically (Q7 in the interview probes)?
