# ForgeIQ v2 specification — gap matrix (28 November 2026)

Source: `docs/SPEC_V2_PROMPT_COUNT.md`. Assessed against `main` at the time of writing.

## Progress (updated 28 November 2026, commit after `b5b1b22`)

**Slice 1 + 2 are live** on https://forgeiq-web.vercel.app (verified: 52 pytest, 3 Playwright locally; `tools/hosted_smoke.py` passed on the hosted site in REPLAY mode).

Done:
- Prompt-count allowance (default 50; presets 40/45/50; custom 1-200). Prompt N+1 rejected server-side with no provider call; last slot cannot be reserved twice; same key + different prompt rejected. Token use never blocks a candidate.
- BUILD editor read-only; code changes only through Apply of a stored suggestion. Manual save and restore rejected server-side.
- DEBUG manual: generation, apply and restore rejected server-side (403 `ai_disabled` / `restore_disabled`); prompt box disabled with an explanation.
- No test-run quota. Paste and drop blocked in the prompt box (event type only is recorded).
- One optional unsent verification note in BUILD, replaced on re-save, frozen once BUILD passes.
- No substitute exercise for Python when no mutation validates (session goes to technical review). Clock extended by the debug-preparation time.
- Screens: prompts meter, preflight rules, assessment form, cohort and review views, result page.

Still open:
- Separate "Submit BUILD" / "Finish assessment" actions (today: Check submission freezes BUILD, then "Enter the debug round", then Submit).
- JavaScript debug round still uses the prepared variant (v2 forbids a substitute exercise) - needs a decision.
- INR cost profile, simulator and cost view (Decimal money, ESTIMATED/UNKNOWN labels).
- Payment edge-case tests; three renamed tasks; five new synthetic profiles; new workbook sheet set.
- Origin renames (AI_APPLIED / SYSTEM_MUTATION / MANUAL_DEBUG), response envelope validation, prompt-caching flags, new Prompt Quality dimension names.
- Requirements matrix and demo runbook rewrite.
- Not verified: live Claude (no API key on forgeiq-api), invitation email (SMTP_PASSWORD missing on forgeiq-api), camera/microphone UI in a real browser.

## Rule changes that reverse current behaviour
| v2 rule | Current behaviour on `main` | Impact |
|---|---|---|
| Candidate limit is a **prompt count** (default 50; presets 40/45/50). No token quota. | Token budget with reservation; candidates see a credit percentage. | Replace budget gate in `service.submit_ai`; new prompt ledger; replace the credits meter with "prompts used / allowed". Token ledger stays for cost only. |
| **BUILD editor is read-only**; code changes only by applying a stored generated artifact. | Manual edits, autosave and restore allowed in BUILD. | Reject `PUT /code` and `/restore` in BUILD server-side; editor read-only in UI. About half of the pytest suite seeds code with manual saves and must be rewritten. |
| **DEBUG is manual; all AI paths disabled server-side.** | AI allowed in DEBUG; demo script uses an AI prompt to fix the bug. | Reject generate/preview/apply in DEBUG; hide chat; rewrite demo runbook and e2e. |
| No one-click restore of the passing solution in DEBUG. | Restore allowed and recorded. | Remove restore/reset in DEBUG. |
| Test runs have **no count quota**. | 60 public runs / 20 checks. | Remove quotas; keep rate limiting only. |
| Submit BUILD is an explicit official action; a separate **Finish assessment** finalises. | "Check submission" freezes on pass; "Enter debug round" is a second click; one Submit. | Rename/reshape endpoints and buttons; clock **pauses** during mutation preparation. |
| Paste and drag/drop **blocked** in the prompt field (event type/time only). | Paste allowed; large pastes logged. | UI block + disclosed event. |
| One optional **unsent reflection note** in BUILD, frozen at BUILD pass, eligible for all 10 improvement marks. | "Save as draft" exists in any stage, unlimited. | Restrict to one BUILD note; freeze; rubric text change. |
| If no mutation validates → technical review, **never** a different exercise. | Falls back to a prepared variant. | Remove prepared-variant fallback for Python (and reconsider the JavaScript debug round, which relies on it). |

## Status by v2 section
| § | Topic | Status |
|---|---|---|
| 2 | Stack | Implemented. Judge0 adapter unverified; bundled runner and Vercel Sandbox verified. |
| 4–5 | Prompt accounting, states, deadlines | **Missing**: prompt ledger, 51st-prompt rejection, key+payload fingerprint, reconciliation timeout/pause. Partial: idempotency keys, one active generation, server deadline, expiry freeze. |
| 6 | Artifacts, revisions | Partial: immutable revisions with origin and hash; Apply takes a stored message id. Missing: response envelope validation, structured patches, origin names (`AI_APPLIED`, `SYSTEM_MUTATION`, `MANUAL_DEBUG`). |
| 7 | Deterministic debug round | Partial: seeded AST operator, stored recipe/hashes/diff, validation runs. Missing: clock pause, no-fallback policy. |
| 8 | Execution and isolation | Implemented and tested (hidden-data protection, strict type comparison, outage ≠ failed test). Missing: removal of run quotas. |
| 9 | Context, caching | Partial: deterministic packer, full-history comparison, stored outbound context. Missing: prompt caching capability flags. |
| 10 | Usage and cost | Partial: per-call usage, purposes, rate table, unknown ≠ zero. **Missing**: Decimal money, INR planning profile and the four arithmetic scenarios, cost simulator, provenance labels ESTIMATED/UNKNOWN. |
| 11 | Scoring | Partial: 40/10/30/20, deterministic test scores, evidence validation, review versions. Changes: new Prompt Quality dimension names, reflection-note route, "Pending technical review" state. |
| 12 | Roles, security, audit | Implemented and tested. |
| 13 | Screens | Partial: all screens exist. Changes: prompts meter, read-only BUILD, manual DEBUG, Apply/Discard, BUILD→DEBUG replay view, cost view. |
| 15 | Challenges | Payment task implemented; add tests for negative times, 10,000 events, >2^53 totals and exact-text display. **Rename/replace** three tasks: Inventory Ledger Reconciliation, API Usage Log Analysis, Support Ticket Prioritization. |
| 16 | Synthetic data, XLSX | Partial: five synthetic histories and a 6-sheet workbook exist. Changes: the five profiles differ (e.g. prompt exhaustion), and sheet names/contents differ. |
| 17 | Acceptance checks | 51 pytest + 3 Playwright tests exist for the v1 rules; roughly half need rewriting for v2. |

## Conflicts with work delivered on 27–28 November at the user's request
- Credit-percentage display (replaced by prompt counts in v2).
- JavaScript language (v2 says Python first; its debug round depends on the prepared-variant fallback v2 removes).
- Camera/microphone/identity proctoring (v2 says avoid unnecessary surveillance).
- Hosted deployment on Vercel + Supabase (v2 says do not deploy publicly unless authorised).

## Suggested order
1. Prompt ledger + limits, read-only BUILD, manual DEBUG, quota removal (backend + tests).
2. Workspace UI for the new rules, reflection note, paste block; e2e rewrite.
3. INR cost profile, simulator and cost view.
4. Payment edge-case tests, three renamed tasks, five new synthetic profiles, workbook sheets.
5. Requirements matrix, runbook, hand-off.
