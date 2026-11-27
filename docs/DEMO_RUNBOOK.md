# Demo runbook (7–8 minutes)

Two versions. Use **A (REPLAY)** today. Use **B (LIVE)** only after `docs/PROVIDER_READINESS.md` has been completed.
Say out loud which one you are showing: in REPLAY the assistant's answers are authored and labelled; the code execution, bug injection, scoring and reports are real.

Site: https://forgeiq-web.vercel.app · sign-ins are in the hand-off message (not stored in the repository).

## A. REPLAY runbook (no API key)
| Min | Who | Do | Say |
|---|---|---|---|
| 0:00 | Admin | **Assessments** → name it, choose *Payment Settlement Reconciliation* (latest version) | One application for the whole lifecycle |
| 0:30 | Admin | *Time, scoring and prompt allowance*: keep **50 prompts**, set an advisory token target (e.g. 4000) | Hard limit is a prompt count; the token target is advice only |
| 1:00 | Admin | Add a candidate, **Launch**, copy the join link | Works without email credentials; status shows "not configured" honestly |
| 1:20 | Candidate | Open the link, read the rules, **Start** | Amber badge: "Replay — scripted assistant" |
| 1:40 | Candidate | Point at the header: *BUILD*, *Prompts 0 / 50*, *Read-only* editor; try to paste into the prompt box | Paste is blocked and recorded as a review signal, not as cheating |
| 2:00 | Candidate | Type: `Write solve(payload) that sums settled events up to the cutoff and returns net_paise, count and transaction_ids.` → **Review diff & apply** | Code changes only through an explicit Apply |
| 2:30 | Candidate | **Run Tests** → P1 fails | Real isolated runner; public tests show detail |
| 2:50 | Candidate | Type: `P1 fails: T1 is duplicated and counted twice. Count each transaction_id once and sort transaction_ids lexicographically; keep the cutoff rule unchanged. Verify against P1.` → apply | A refinement that cites evidence |
| 3:20 | Candidate | **Show Token Intelligence (advisory)** | Past the target, still not blocked; prompts unchanged |
| 3:40 | Candidate | Type a short verification note → **Save verification note (not sent)** | Uses no prompt; keeps first-pass candidates eligible for improvement marks |
| 4:00 | Candidate | **Submit BUILD** → confirm | All 15 official tests pass → BUILD frozen → defect injected and validated → DEBUG opens by itself |
| 4:30 | Candidate | Show: assistant off, editor editable, **Run Tests** → D1 fails; change `>= cutoff` to `> cutoff`; **Run Tests** → pass | Independent manual debugging |
| 5:10 | Candidate | **Finish Assessment…** → result page | 30 + 20 for tests; prompt marks await review in replay |
| 5:30 | Evaluator | **Review & analytics** → cohort → candidate → **Evidence Replay** | Every step from stored records; click a score to open its evidence |
| 6:10 | Evaluator | **Open the Context Optimisation Inspector** | Full history vs optimised request; estimates; zero or negative shown as-is |
| 6:40 | Admin | **Cost intelligence**: change average prompts; point at the ₹300/350/400 comparison and the four arithmetic checks | Planning estimate; no live spend exists yet |
| 7:10 | Evaluator | *Synthetic cohort v2* → five candidates → **Export scorecards (.xlsx)** | Ten sheets; synthetic data labelled |
| 7:40 | Admin | **AI provider** page | Exactly what is verified and what waits for the key |

## B. LIVE runbook (after the key is connected)
Same steps, with these differences:
- Before the demo: **AI provider** → *Test connection* must pass; run one authorised live generation.
- The badge reads **Live AI**. Answers vary, so do not promise a particular first-attempt failure; if the first answer already passes, go straight to the verification note and Submit BUILD.
- In **Cost intelligence** the LIVE card appears with measured tokens; say that cost is calculated from tokens with the configured rate and must be reconciled with the provider's bill.
- If the provider is unavailable the candidate sees an honest interruption message and keeps their prompt; do not switch to replay mid-demo without saying so.

## If something goes wrong
- Debug stage does not open: the session shows "paused by the platform" (technical review). BUILD marks are kept. Launch a new candidate.
- Runner outage: test runs show an infrastructure error, never failed tests.
