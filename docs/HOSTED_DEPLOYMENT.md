# Hosted deployment (Vercel + Supabase) — 27 November 2026

| Piece | Where |
|---|---|
| Web app | Vercel project `forgeiq-web` (root `apps/web`) → https://forgeiq-web.vercel.app |
| API | Vercel project `forgeiq-api` (root `services/api`, FastAPI preset, region `sin1` via `vercel.json`) |
| Database | Supabase project `hack` (Singapore), attached to `forgeiq-api` through Vercel's Supabase integration (`POSTGRES_URL`) |
| Code execution | Vercel Sandbox: a fresh non-persistent microVM per suite run; inside it each program runs in an empty network namespace as uid 65534 with CPU/memory/process/file limits (`RUNNER_KIND=vercel`) |
| Background jobs | Inline in the API (`TASKS_EAGER=true`); no Redis or Celery worker |

Both projects deploy from `venkynani1/Overnight-Gen-Ai-Designathon`, branch `main`. Redeploy from the Vercel dashboard
(Deployments → Redeploy) after pushing; keep each project's Root Directory setting.

## Verified on the live URL
`tools/hosted_smoke.py` (through the web origin's `/api` proxy): launch → join → start → prompt → apply → public run →
refine → check (6/6 hidden) → debug round (mutation of accepted code) → fix → check → submit → scorecard → evaluator
confirm → xlsx export. Timings in Singapore: AI reply ≈ 2 s (scripted), test runs ≈ 7–16 s, debug preparation ≈ 18 s.
Sandbox self-check: executes, non-root, no network, time limit — all true. All four challenges were validated in the
sandbox before publication; the five SYNTHETIC sessions are seeded.

## Not verified on the hosted deployment
- The browser UI was verified locally (Playwright) but not driven by an automated browser against the live URL.
- Live Claude: `AI_MODE=replay` until `ANTHROPIC_API_KEY` and `ANTHROPIC_MODEL` are added to `forgeiq-api` and `AI_MODE` is set to `live`.
- Server-sent events through Vercel were not measured; the workspace falls back to polling automatically.

## Operating notes
- Hobby plan: sandbox usage and function time count against the workspace's free quota. Each test run or check uses one short-lived sandbox.
- `POST /api/setup` (header `x-setup-token`) creates tables and seeds demo data; it is idempotent and disabled when `SETUP_TOKEN` is unset. Remove `SETUP_TOKEN` after the event.
- Within one suite run, tests execute as separate processes in the same microVM (public tests first); each run gets a new microVM.
