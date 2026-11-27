# ForgeIQ — AI-Assisted Coding Challenge Assessment Platform

Designathon Track 7. Candidates direct an integrated AI assistant to write code, run real tests in an
isolated sandbox, refine their prompts, then repair a reproducible injected bug — within a finite token
budget. Every score is explainable and evidence-linked.

**Score (exactly 100):** Prompt Quality 40 · Prompt Improvement 10 · Test Cases 30 · Debug Test Cases 20.
Token usage, cost, integrity signals and reflections are separate analytics and never change the total.

> Status: working software, verified locally in deterministic integration mode (visibly labelled **REPLAY**
> assistant + the real isolated runner). The **live Claude path has not been exercised** because no API key was
> available at build time. See `docs/IMPLEMENTATION_CHECKLIST.md` for exactly what was and was not verified.

## Repository layout

| Path | Contents |
|---|---|
| `apps/web` | Next.js (App Router) + React + TypeScript + Tailwind + Monaco + TanStack Query + Recharts |
| `services/api` | FastAPI, SQLAlchemy, Alembic migrations, domain modules (`forgeiq/`) |
| `services/worker` | Celery worker entrypoint (shares `services/api/forgeiq/tasks.py`) |
| `services/runner` | Isolated execution service (separate host; no application secrets) |
| `packages/contracts` | Generated `openapi.json` |
| `fixtures` | Four versioned challenges, five SYNTHETIC candidate histories |
| `tests` | pytest suites + Playwright browser journey (`tests/e2e`) |
| `infra` | Dockerfiles and Compose files |
| `docs` | Architecture, policies, checklist, requirements matrix, demo runbook, limitations |
| `tools` | Fixture authoring scripts, live smoke check |

## Runtime configuration

Copy `.env.example` to `services/api/.env` and fill it in.

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL (authoritative store) |
| `REDIS_URL` | Celery broker |
| `APP_SECRET` | Application secret (reserved for signing; sessions are opaque server-side tokens) |
| `AI_MODE` | `live` (Anthropic) or `replay` (scripted assistant, always labelled REPLAY) |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` | Server-side only. Required for `AI_MODE=live`; missing values are a setup error, never silent fixture output |
| `RUNNER_KIND`, `RUNNER_URL`, `RUNNER_AUTH_TOKEN` | Isolated execution service (`forge` = `services/runner`, `judge0` = self-hosted Judge0 CE) |
| `JUDGE0_LANGUAGE_ID` | Python language id from your Judge0 `GET /languages` (only for `judge0`) |
| `PUBLIC_URL`, `ALLOWED_ORIGINS`, `COOKIE_SECURE` | Deployment URL, CORS origins, secure cookies behind HTTPS |
| `DEMO_MODE` | Marks an isolated demo environment (shows seeded account emails, enables `seed reset`) |
| `SEED_*_PASSWORD` | Passwords for the three seeded accounts (≥ 10 chars) |
| `API_INTERNAL_URL` | Where the Next.js server proxies `/api` (web only) |

## Run locally (the commands used during development)

Requirements: Python 3.13, Node 22, PostgreSQL 16, Redis, Linux with `unshare`/`setpriv` (util-linux) and root for the runner.

```bash
# 1. dependencies
python -m venv .venv && . .venv/bin/activate && pip install -r services/api/requirements.lock
(cd apps/web && npm ci) && (cd tests/e2e && npm ci)

# 2. isolated runner (in production: a separate host)
cd services/runner && RUNNER_AUTH_TOKEN=<token> uvicorn runner_app:app --host 127.0.0.1 --port 8101
curl -H "Authorization: Bearer <token>" "http://127.0.0.1:8101/v1/health?force=true"   # all ten checks must be true

# 3. database, migrations, seed (publishes challenges only after real validation on the runner)
cd services/api && alembic upgrade head
python -m forgeiq.seed all          # core + five SYNTHETIC sessions   (core | synthetic | all | reset)

# 4. API, worker, web
cd services/api && uvicorn forgeiq.api:app --host 127.0.0.1 --port 8100
sh services/worker/run.sh
cd apps/web && npm run build && npm run start          # http://localhost:3000
```

Sign in with `admin@forgeiq.demo`, `evaluator@forgeiq.demo`, `candidate@forgeiq.demo` and the `SEED_*_PASSWORD` values.
Candidates normally arrive through the single-use join link shown when an assessment is launched.

`python -m forgeiq.seed reset` drops everything; it refuses unless `DEMO_MODE=true` and the database contains only the demo organisation.

### Docker Compose

`infra/docker-compose.yml` (app stack) and `infra/docker-compose.runner.yml` (runner, separate host) are provided.
They were **authored but not executed** here (no Docker daemon in the build environment). Deploy behind HTTPS
(reverse proxy terminating TLS → `web:3000`), set `COOKIE_SECURE=true`, `PUBLIC_URL`, `ALLOWED_ORIGINS`.

### Using Judge0 instead of the bundled runner

Set `RUNNER_KIND=judge0`, `RUNNER_URL`, `RUNNER_AUTH_TOKEN` (sent as `X-Auth-Token`) and `JUDGE0_LANGUAGE_ID`.
The adapter (`services/api/forgeiq/runner.py`) is implemented from the Judge0 CE API documentation and is
**unverified** against a real deployment. Admin → Overview shows runner readiness before any session can start.

### Pricing

No vendor prices are embedded. Cost shows “Cost unavailable” until a dated row exists in `pricing_versions`
for the provider/model (currency, effective date, input/output/cache-read/cache-write per million tokens).
The synthetic cohort uses a clearly labelled synthetic rate table.

## Verification

```bash
python -m pytest tests -q                    # 40 tests; needs PostgreSQL (forgeiq_test) and the runner running
cd tests/e2e && npx playwright test          # browser journey against the running stack (system Chrome)
cd apps/web && npm run typecheck && npm run build
cd services/api && AI_MODE=live python ../../tools/live_smoke.py   # only with real credentials (not run here)
```

Regenerate fixtures: `python tools/author_fixtures.py && python tools/author_synthetic.py`.
Regenerate the OpenAPI contract: `cd services/api && python -c "import json;from forgeiq.api import app;json.dump(app.openapi(),open('../../packages/contracts/openapi.json','w'),indent=1)"`.

## Documents

- `docs/IMPLEMENTATION_CHECKLIST.md` — per-milestone: implemented / verified / blocked, and the hand-off summary
- `docs/REQUIREMENTS_MATRIX.md` — every organizer requirement → screen / API / module / evidence
- `docs/DEMO_RUNBOOK.md` — 7–8 minute demo script
- `docs/ARCHITECTURE.md`, `docs/ASSESSMENT_POLICY.md`, `docs/LIMITATIONS.md`
