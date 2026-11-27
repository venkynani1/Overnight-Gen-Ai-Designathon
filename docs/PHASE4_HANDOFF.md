# Phase 4 hand-off (28 November 2026)

Live: https://forgeiq-web.vercel.app (web) · https://forgeiq-api.vercel.app (API) · commit `main` after `79b9d5b`.
AI mode on the live site: **REPLAY**. No AI provider key is configured, so nothing in this phase was verified against a live model.

## Audit summary
| Area | State |
|---|---|
| Assessment workflow (Run Tests / Submit BUILD / Finish Assessment, automatic BUILD→DEBUG, read-only BUILD, manual DEBUG) | Implemented and verified (pytest, Playwright, hosted journey) |
| Prompt allowance (default 50, configurable), concurrency, idempotency | Implemented and verified |
| Deterministic bug injection, no substitute exercise, technical review | Implemented and verified |
| AICredits adapter, LIVE/REPLAY/TEST modes, provider page, connection check | Implemented, verified with fixtures; **live blocked only by credentials** |
| Context engine (stable prefix, versioned policy, adaptive patches), inspector | Implemented and verified in replay/test modes; caching **implemented, not verified** |
| Usage ledger, decimal cost engine, simulator, analytics | Implemented and verified (arithmetic, reconciliation) |
| Advisory Token Intelligence | Implemented and verified |
| Four challenges (20 / 15 / 15 / 15 tests) | Implemented, validated on the local runner and on Vercel Sandbox |
| Five synthetic histories, ten-sheet workbook, Evidence Replay | Implemented and verified |
| Benchmark laboratory | Harness and report implemented; only a labelled fixture run executed |
| Invitations | Link copy works; email **blocked only by credentials** (SMTP password not on the API service) |
| JavaScript | Preserved behind `ENABLE_JAVASCRIPT=false` |
| Camera / microphone proctoring UI | Implemented, **not verified** in a real browser with devices |

## What changed
- Backend (`services/api/forgeiq`): `providers.py` (AICredits, fixtures, provider state), `config.py`, `tasks.py` (automatic transition, patches, latency), `service.py` (token intelligence), `context.py` (policy, response mode),
  new `patching.py`, `cost.py`, `intel.py`, `benchlab.py`; `export.py` (ten sheets); `seed.py` (new versions, synthetic v2); `api.py`, `extras.py`, `languages.py`, `models.py`, `schema_updates.py`.
- Runner: data-size ceilings raised (input 2 MB, output 256 KB) so the published 10,000-event contract can actually be tested. Isolation controls are unchanged.
- Web (`apps/web/src`): workspace (three actions, Apply/Discard, Token Intelligence), `/admin/provider`, `/admin/cost`, `/review/session/[sid]/context`, Evidence Replay tab, assessment form.
- Migrations: `0004_prompt_allowance`, `0005_phase4` (TEST mode, advisory token target, request latency and response mode, `org_settings`). Applied on the live database through `/api/setup?step=schema`.
- Fixtures and tools: `tools/author_fixtures.py`, `tools/author_synthetic.py`, `tools/benchmark_lab.py`, `tools/hosted_smoke.py`.

## Tests actually run
- `python -m pytest tests -q` → **79 passed** (local Postgres + real bundled runner; AI in REPLAY and TEST-fixture modes).
- `npx playwright test` (tests/e2e) → **4 passed** (full journey, mobile layout, typing regression, provider + cost pages).
- `tools/hosted_smoke.py` against the live site → **passed** (launch, join, prompt, apply, run, Submit BUILD with 15 official tests, automatic DEBUG, AI rejected in DEBUG, manual repair, finish, review, export).
- Live checks: schema applied (28 statements); four challenge versions validated and published on Vercel Sandbox; synthetic cohort seeded; provider page, cost analytics, simulator and fixture benchmark answered correctly.
- Failures found and fixed on the way: runner input limit too small for the published contract; request body limit blocked the challenge editor; synthetic account e-mail collision during upgrade;
  replay launch of a challenge without replay responses failed mid-session (now refused at launch with a clear message); a race in the browser test's challenge picker.

## Not verified / limitations
- Live provider: streaming, usage in stream, caching, model quality, billing reconciliation, model evaluator for Prompt Quality (replay uses a heuristic scorer that always asks for human review).
- Replay responses exist only for Payment Settlement Reconciliation. The other three challenges are validated but can be launched only in LIVE mode.
- Submit BUILD on the hosted site takes about 40 seconds (official run plus mutation validation in fresh sandboxes).
- No retry or internal repair calls exist, so those cost lines are reported as zero with an explanation.
- Mutation catalogues and pricing profiles beyond the default are edited through the API/JSON, not a dedicated form.
- Paste blocking is a browser control and can be bypassed; it is recorded as a review signal only.
- Browser-device proctoring, e-mail delivery and load behaviour are untested.
- Default cost assumptions are placeholders to be replaced with real figures.

## Environment variables (forgeiq-api)
`AI_MODE`, `AI_PROVIDER`, `AICREDITS_API_KEY`, `AICREDITS_BASE_URL`, `AICREDITS_MODEL`, `AI_PROMPT_CACHING`, `AI_STREAM_USAGE`, `ENABLE_JAVASCRIPT`,
`SMTP_USER`, `SMTP_PASSWORD`, `EMAIL_FROM` — see `.env.example` and `docs/PROVIDER_READINESS.md`.
