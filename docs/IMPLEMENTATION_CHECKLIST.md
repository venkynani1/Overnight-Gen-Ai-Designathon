# Implementation checklist and hand-off

Last updated: 27 November 2026. Build environment: Linux sandbox with Python 3.13, Node 22, PostgreSQL 16, Redis,
Google Chrome. **No `ANTHROPIC_API_KEY`, no Docker daemon, no Judge0.**

## Assumptions recorded
1. Empty repository → initialised with the specified stack and layout.
2. No Judge0/Docker available → the “equivalent execution service” is `services/runner` (authenticated, separate
   process, Linux namespaces, ten self-verified controls). A Judge0 adapter is included but unverified.
3. No AI credentials → all end-to-end verification used `AI_MODE=replay` (scripted, always labelled). Claude Code's own
   development access was deliberately not used as the application's runtime credential.
4. In REPLAY mode qualitative scores come from a disclosed keyword heuristic and are always `REVIEW_REQUIRED`.
5. No HirePro workflow/rubric attachment was supplied; the 40/10/30/20 weights are preserved and the sub-rubric is ours.
6. shadcn/ui-style primitives are hand-authored; Monaco loads from its default CDN with a textarea fallback.
7. Proposed defaults: 45 min, 15,000 tokens, warnings 70 %/90 %, 60 public runs, 20 checks.

## Milestone 1 — Real working path
- [x] Repo layout, config, models, Alembic migration `0001`, seed identities
- [x] Payment task published after validation on the runner
- [x] Authenticated candidate session (login + single-use join token, CSRF)
- [x] Provider adapter (Anthropic + Replay), streamed generation via Celery, explicit Apply → immutable snapshot
- [x] Isolated public-test execution with strict JSON comparison
- **Verified:** runner self-check 10/10; pytest journey; browser journey (prompt → diff → apply → run → genuine failing/passing feedback).
- **Blocked:** real Claude generation (no API key). Gate met in REPLAY mode only.

## Milestone 2 — Resource control and resilience
- [x] Server deadline, start-once, autosave with revision conflicts, expiry freeze, late AI output ignored
- [x] Token reservation / settlement / release / adjustment; idempotency; one active generation per session
- [x] Context packer + counterfactual comparison + hints; meter, trend, warnings
- [x] Official checks with hidden-test protection; run quotas; SSE with persisted IDs + polling fallback
- **Verified:** `tests/test_accounting.py` (10), `tests/test_security.py` (7), `tests/test_sessions.py` timer/autosave/deadline tests; SSE “Live” state and reload in the browser journey.
- **Blocked:** exact provider token counts and real streamed usage (estimates used in REPLAY).

## Milestone 3 — Controlled debugging and score
- [x] Validated mutation, prepared-variant fallback, interruption + reviewed resume
- [x] Frozen build score, debug scoring, exact formulas, evidence validation, provisional/reviewed versions, overrides
- **Verified:** mutation replay hashes, fallback, frozen 30, not-reached labelling, override rules, malformed-grade handling (pytest); full session to scorecard in the browser.
- **Blocked:** model-assisted qualitative scoring against the real API (tested with a provider-shaped fake only).

## Milestone 4 — Complete demonstration
- [x] Four curated tasks (all validated on the runner at seed time)
- [x] Five SYNTHETIC histories; scores derived from persisted fixtures (96 / 94 / 85 / 76 / 46; 4,800 / 12,600 / 6,200 / 3,400 / 8,200 tokens)
- [x] Cohort analytics, evidence replay, genuine XLSX export (6 sheets), operational failure states
- [x] All ten routes; requirements matrix; demo runbook
- **Verified:** fixture outcomes re-executed on the real runner; workbook reopened with openpyxl and reconciled; browser journey incl. download; screenshots in `docs/screenshots/`.
- **Not done:** rehearsal with a live provider.

## Milestone 5 — Optional (not started)
Second provider/runtime, independent-debug variant, adaptive summarisation, measured concurrency, SSO.

## Checks actually run (all passing at hand-off)
| Check | Result |
|---|---|
| `python -m pytest tests -q` | 40 passed (≈105 s), real PostgreSQL + real runner, eager jobs, REPLAY assistant |
| `npx playwright test` (tests/e2e) | 2 passed — full stack: Next.js + FastAPI + Celery worker + Redis + PostgreSQL + runner, SSE |
| `npm run typecheck`, `next build` | pass |
| `alembic upgrade head` on an empty database | pass |
| `python -m forgeiq.seed all` | 4 challenges published after validation; 5 synthetic sessions seeded |
| Runner `/v1/health?force=true` | 10/10 controls |

## Acceptance checks (spec §19)
1 ✅ T · 2 ✅ (REPLAY; live unverified) · 3 ✅ · 4 ✅ · 5 ✅ · 6 ✅ (provider-shaped fixtures) · 7 ✅ · 8 ✅ · 9 ✅ · 10 ✅ · 11 ✅ · 12 ✅ · 13 ✅ (in the runner sandbox) ·
14 ✅ · 15 ✅ · 16 ✅ · 17 ✅ deterministic mode; live smoke script provided, **not run** · 18 ◑ desktop 1440×900 and 390-px result view checked by screenshot; keyboard pass not exhaustive.

## Integrations actually verified
PostgreSQL 16, Redis + Celery worker, bundled isolated runner, Next.js → FastAPI proxy including SSE, openpyxl export.

## Not verified / blocked — exact blockers
| Capability | Blocker | To unblock |
|---|---|---|
| Live Claude generation + evaluator | No `ANTHROPIC_API_KEY` / enabled model ID | Set `AI_MODE=live`, key and model; run `tools/live_smoke.py`, then the browser journey |
| Judge0 execution | No Judge0 deployment | Provide URL, auth token, Python language id; run the pytest suite with `RUNNER_KIND=judge0` |
| Docker Compose / HTTPS deployment | No Docker daemon; no host | Build and run `infra/*.yml`; set `PUBLIC_URL`, `ALLOWED_ORIGINS`, `COOKIE_SECURE=true` |
| Cost for live sessions | No dated rate table supplied | Insert a `pricing_versions` row for the chosen model |
| HirePro reconciliation | Reference not supplied | Provide the document |

## Next steps
1. Supply credentials and run the live smoke + journey; rehearse the demo in LIVE mode.
2. Stand up the runner on a separate host (or Judge0) and re-run the security tests there.
3. Add a scheduler sweep for expiry, UI for resume/reconcile/pricing, replay scripts or live runs for tasks 2–4.
4. Collect human-annotated traces to calibrate the model evaluator before any real use.
