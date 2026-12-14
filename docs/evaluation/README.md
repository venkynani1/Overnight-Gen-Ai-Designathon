# Evaluation evidence: 600 concurrent students

Numbers in the technical evaluation deck (14 Dec 2026) come from these files.

## Load test (`lt.json`)

Run on one 2-vCPU, 8 GB container that also hosted Postgres, the namespace runner, the API (uvicorn, 4 workers, `TASKS_EAGER=true`, `OBJECT_STORE=local`) and Locust. AI answers are replayed, so no paid calls are made.

```bash
python tests/load/prepare.py --base http://127.0.0.1:8100 --admin ADMIN_EMAIL --password PASSWORD --n 600 --out /tmp/lt_tokens.json
locust -f tests/load/locustfile.py --headless -u 600 -r 10 -t 9m --host http://127.0.0.1:8100 --csv /tmp/run/lt --csv-full-history
LT_RUN_EVERY=0 locust ...   # API tier only: code execution runs on separate microVMs in production
python docs/evaluation/lt_analyze.py /tmp/run_mix/lt /tmp/run_api/lt <tests_passed>
```

| Run | Code | Users | Requests | Errors | p95 |
|---|---|---|---|---|---|
| First (baseline) | before the fixes | stalled at ~340 | 4,448 | 977 (22%) | 94 s |
| Full mix, with test runs | after | 600 | 22,664 | 13 (0.06%) | 27 s (CPU saturated by student code on 2 vCPUs) |
| API tier, no test runs | after | 600 | 26,599 | 6 (0.02%) | 54 ms steady state, 2.6 s overall incl. join surge |

Fixes made because of the test: shared event poller for SSE (`event_hub.py`), stream authorisation off the event loop, audit middleware skips candidates and has its own thread limit, auth releases its pooled connection early, bounded configurable pool.

## Browser benchmark (`bench.json`)

`tests/web/vision-bench/`: headless Chrome 153, 2 vCPU, no GPU, fake camera fed a 640x480 face video. Face landmarks 41 ms, phone detector 97 ms, full check 140 ms (p50); one check per 1.2 s = 12% of one core.

## Cost model (`cost_model.py` → `cost.json`)

Prices from vendor pages checked in Dec 2026 (Vercel Sandbox and Fluid compute, Supabase, Cloudflare R2, E2B, Google Cloud Vision) and Hetzner CCX33 at $0.2233/h (Jul 2026); ₹95 per USD. AI cost is measured live (₹0.064 per prompt on Claude Haiku 5.5 via AICredits). Workload assumptions are at the top of the file.
