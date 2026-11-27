# Requirements matrix (Phase 4)

Evidence key: **T** = pytest in `tests/` (79 tests), **E** = Playwright in `tests/e2e/journey.spec.ts` (4 tests). Both pass locally in REPLAY and TEST-fixture modes against the real isolated runner.
**Live AI is not verified anywhere in this table** (no API key yet); see `PROVIDER_READINESS.md`.

## Design decision to state up front
The organizer asks for token budgets, a live meter, warnings and guidance. ForgeIQ uses a **hard prompt allowance** (default 50, administrator-configurable) and a **non-blocking advisory token target**.
Reason: a token quota punishes candidates for context the platform itself re-sends and is hard for a candidate to reason about; a prompt count is predictable and fair. Token analytics are still measured per request,
shown live to the candidate (Token Intelligence) and reported to administrators (Cost intelligence, Excel). Exceeding the advisory target never blocks, never costs prompts and never changes marks (T `test_advisory_token_target_never_blocks_or_scores`).

| # | Organizer requirement | Feature / screen | Verification |
|---|---|---|---|
| 1 | Admin setup: statements, languages, tests, time limits, rubrics, budgets | Challenges editor (validate → publish, immutable versions); Assessments form (duration, prompt allowance, advisory token target, candidates, proctoring) | T `test_admin_can_author_validate_and_publish_a_new_version`, `test_start_once_timer…`; E |
| 2 | Candidate workspace: AI chat, generated code, execution feedback, revision history | `/session/[id]`: resizable panels, read-only BUILD editor, diff, Apply/Discard, test results, revision history | E full journey; T `test_full_assessment_journey` |
| 3 | Workflow: prompt → tests → iterate → bug injection → debugging | Run Tests / Submit BUILD / Finish Assessment; automatic BUILD→DEBUG | E; T `test_full_assessment_journey`, `test_mutation_is_minimal_deterministic_and_replayable` |
| 4 | Public and hidden evaluation | Hidden tests show an aggregate only | T `test_hidden_inputs_and_answers_never_reach_the_candidate`, `test_strict_json_comparison` |
| 5 | Explainable score 40 / 10 / 30 / 20 | Scorecard with evidence links; evaluator adjustments with reasons | T `test_build_incomplete…`, `test_first_pass_success_earns_improvement_through_the_unsent_build_note`, grader validation tests; E |
| 6 | Token engine: per-request and per-candidate usage | Append-only ledger; usage source on every entry; unknown ≠ zero | T `test_accounting.py` (idempotency, concurrency, cumulative streaming, cache categories, unknown usage) |
| 7 | Context reduction | Deterministic packer, stable prefix, versioned assistant policy, adaptive patch/full response; **Context Optimisation Inspector** | T `test_context_packer_reduces…`, `test_context_inspector_shows_construction_without_private_data`, `test_patch_rules`; E |
| 8 | Visual meter, trend, warnings, hints | Prompts used/allowed in the header; **Token Intelligence** panel (per-request bars, advisory target, guidance) | T `test_advisory_token_target…`, `test_hints_are_deterministic…`; E |
| 9 | Timed sessions, autosave | Server deadline; clock extended during debug preparation; autosave with conflict handling | T `test_start_once_timer…`, `test_autosave_conflict…`, `test_deadline_freezes…`; E (reload) |
| 10 | Isolated execution | Bundled namespace sandbox / Vercel Sandbox; never on the API server | T `test_abusive_programs_are_contained…`, `test_runner_outage…` |
| 11 | Integrity logs | Paste/drop blocked events, focus, optional proctoring; review signals only | E (paste blocked); T security tests |
| 12 | Evaluator review | **Evidence Replay** timeline, evidence detail, adjustments | E; T `test_full_assessment_journey` |
| 13 | Exportable scorecards with token analytics | Ten-sheet workbook | T `test_synthetic_workbook_has_ten_sheets_reconciles_and_neutralises_formulas`, `test_user_controlled_formula_text…`; E (download) |
| 14 | Five synthetic scorecards | Synthetic cohort v2 (A–E), labelled, scores derived at seed time | T `test_five_synthetic_histories…`, `test_declared_fixture_outcomes_match_real_execution` |
| B1 | Bonus: cost analytics | **Cost intelligence**: INR analytics by data source, simulator, ₹300/350/400 comparison, model pricing comparison | T `test_cost_examples_are_exact…`, `test_cost_analytics_separates_modes…`; E |
| B2 | Bonus: multiple providers / adaptive context | AICredits and Anthropic adapters, LIVE/REPLAY/TEST modes, adaptive patches | T `tests/test_provider.py` (fixtures). **Live: unverified** |
| B3 | Bonus: concurrency, queue, recovery | Row locks, idempotency keys with payload fingerprint, Celery or inline jobs, technical-review state | T `test_last_prompt_cannot_be_reserved_twice…`, `test_fifty_prompts_then_the_fifty_first_is_rejected` |
| Data | Realistic tasks | Payment Settlement Reconciliation (20 tests incl. 10,000 events and totals above 2^53), Inventory Ledger Reconciliation, API Usage Log Analysis, Support Ticket Prioritisation | Seed-time validation on the runner; T `test_reference_solutions_and_known_bugs_behave_as_declared` |

## Not done or not verified
- Live provider behaviour, caching, real model quality, billing reconciliation (credentials).
- Email delivery (SMTP password not yet set on the API service). Copy-link invitations work.
- Optimisation benchmark laboratory: harness and report exist (`benchlab.py`, Cost intelligence page, `tools/benchmark_lab.py`); only a labelled FIXTURE run has been executed. No live benchmark has been run.
- Mutation catalogue editing in the admin UI is JSON-level; JavaScript is parked behind `ENABLE_JAVASCRIPT`.
- Calibration of the rubric against human graders; load testing.
