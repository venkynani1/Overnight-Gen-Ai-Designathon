# Demo runbook (7–8 minutes)

## Before the demo
1. Services up: runner, PostgreSQL, Redis, API, worker, web. Admin → **Overview**: every service shows *ready* and all
   ten runner checks are green.
2. `python -m forgeiq.seed all` has been run (four published challenges, five SYNTHETIC sessions).
3. Decide the mode and say it out loud:
   - **LIVE**: `AI_MODE=live` with `ANTHROPIC_API_KEY` / `ANTHROPIC_MODEL` set. Run `tools/live_smoke.py` first.
   - **REPLAY**: `AI_MODE=replay`. The workspace is badged “Replay — scripted assistant”. This is a labelled
     replay/checkpoint route and does **not** satisfy the live-integration gate.
4. To show a live warning without wasting calls, launch the demo assessment with a lower alert threshold
   (e.g. budget 6,000, warn at 25 % and 90 %). Normal defaults stay 70 % / 90 %.
5. Three browser profiles/windows: admin, candidate (incognito), evaluator.

## Script
| Time | Do | Say |
|---|---|---|
| 0:00–0:35 | Admin → Overview | Four scored skills (40/10/30/20). Token usage is a separate analytic, never part of the score. |
| 0:35–1:15 | Challenges → Payment Settlement v1 (statement, 10 BUILD + 5 DEBUG tests, validation report). Assessments → title, Payment task, 45 min, budget, thresholds, candidate email → **Launch**; copy the join link | Published versions are immutable and were validated on the real runner. Settings are locked onto the session. |
| 1:15–2:30 | Candidate: open join link → preflight → Start. Prompt: *“Write solve(payload) that sums settled events up to the cutoff and returns net_paise, count and transaction_ids.”* → Send → **Review diff & apply** → **Run public tests** | Tokens are reserved on send and settled on arrival. Nothing changes until I apply. Tests run in an isolated sandbox. |
| 2:30–3:20 | Refine: *“P1 fails: T1 is duplicated and counted twice. Count each transaction_id once and sort transaction_ids lexicographically; keep the cutoff rule unchanged. Verify against P1.”* → apply → **Check submission** | Evidence-linked refinement. Hidden tests show only an aggregate. (If the first answer already passes, skip to the debug round — do not fake a failure.) |
| 3:20–4:20 | Token meter: used / reserved / available, per-request chart, the warning. Type a new request → **Show context** | Context comparison is a counterfactual input estimate; the full-history request is never sent. Hints are deterministic and free. |
| 4:20–5:30 | **Enter the debug round** → run public tests (D1 fails) → *“D1 fails: the event settled exactly at the cutoff is excluded. Only fix the cutoff comparison so settled_at_s == cutoff_s is included; keep the dedup and sorting. Check D2 still passes.”* → apply → Check submission → **Submit** | The defect is a stored, validated, replayable mutation of the candidate's own accepted code. Build score is frozen at 30. |
| 5:30–6:30 | Evaluator → cohort → candidate. Click a Prompt Quality dimension → click its evidence (jumps to the prompt). Click Debug Test Cases → final run. Adjust one qualitative score with a reason → Confirm | Every score links to prompts, code versions and runs. Overrides keep the original. |
| 6:30–7:30 | Evaluator → Synthetic cohort: table, score breakdown, correctness vs usage (SYN-A vs SYN-B; SYN-D) → **Export scorecards (.xlsx)** → open the workbook | Synthetic fixtures are labelled everywhere. Six sheets; totals reconcile with the ledger. |

## If something is unavailable
- Runner not ready: sessions cannot start and runs report an infrastructure error (never failed tests). Use the
  synthetic cohort and the evaluator pages; do not present them as a live run.
- No AI credentials in LIVE mode: launching an assessment returns a setup error. Switch to `AI_MODE=replay` and say so.
- Reset an isolated demo database: `python -m forgeiq.seed reset && alembic upgrade head && python -m forgeiq.seed all`.
