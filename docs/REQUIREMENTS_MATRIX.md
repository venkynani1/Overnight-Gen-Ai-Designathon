# Requirements matrix

Evidence key: **T** = pytest (`tests/…`), **E** = Playwright browser journey (`tests/e2e/journey.spec.ts`), both run and passing
in REPLAY mode against the real runner. “Unverified” = implemented but not exercised (see `LIMITATIONS.md`).

| # | Organizer requirement | Screen / API / module | Verification evidence |
|---|---|---|---|
| 1 | Admin setup: statements, languages, tests, time limits, rubrics, token budgets | `/admin/challenges/[vid]`, `/admin/assessments`; `PUT /api/challenge-versions/{id}`, `/validate`, `/publish`, `POST /api/assessments`; `validation.py` | T `test_sessions::test_admin_can_author_validate_and_publish_a_new_version`, `test_start_once…settings_are_locked`; E (launch) |
| 2 | Candidate workspace: AI chat, generated code, execution feedback, revision history | `/session/[id]`; `service.py`, `api.py` | E full journey; T `test_journey::test_full_assessment_journey` |
| 3 | Workflow: prompt generation, test execution, iterative improvement, bug injection, debugging | `tasks.py` (`generate`, `execute_run`, `prepare_debug`), `mutation.py` | T `test_full_assessment_journey`, `test_mutation_is_minimal_deterministic_and_replayable`, `test_unmutatable_solution_gets_disclosed_prepared_variant`; E |
| 4 | Public/hidden evaluation | `runner.py`, `service.run_view` | T `test_security::test_hidden_inputs_and_answers_never_reach_the_candidate`, `test_strict_json_comparison` |
| 5 | Explainable score: PQ 40, PI 10, Tests 30, Debug 20 | `scoring.py`; `/review/session/[sid]` | T `test_build_incomplete…`, `test_debug_failure_cannot_overwrite…`, `test_evaluator_output_is_schema_and_evidence_validated`, `test_prompt_injection…`, `test_malformed_model_grade…`; E (evidence click-through, override) |
| 6 | Token engine: per-request and per-candidate usage | `ledger.py`, `token_ledger` table | T `test_accounting::test_same_idempotency_key…`, `test_simultaneous_sends…`, `test_cumulative_streaming_and_cache…`, `test_unknown_usage_is_pending…`, `test_overrun…` |
| 7 | Context reduction: concise history, summaries, reusable system instructions | `context.py` | T `test_context_packer_reduces…`, `test_zero_and_negative_savings…` |
| 8 | Visual token meter: remaining, trend, warnings, hints | `token-meter.tsx`, workspace header/panel; `service.budget_view`, `context.hints` | T `test_warning_fires_at_threshold…`, `test_hints_are_deterministic…`, `test_insufficient_budget…`; E (warning visible, context preview); screenshots `docs/screenshots/05`, `06` |
| 9 | Timed sessions, autosave | `service.py` | T `test_start_once_timer_survives_reload…`, `test_autosave_conflict…`, `test_deadline_freezes…`; E (timer after reload) |
| 10 | Isolated code execution | `services/runner`, `runner.py` | Runner self-check (10 controls); T `test_abusive_programs_are_contained…`, `test_runner_outage_is_an_infra_error…` |
| 11 | Integrity logs | `integrity_events`, `/api/sessions/{id}/integrity`; review “Events & integrity” tab | T `test_restore_is_a_legitimate_recorded_repair`, `test_runner_outage…` (admin_resume) |
| 12 | Evaluator review | `/review/session/[sid]`; `POST /api/review/sessions/{id}/review` | T `test_full_assessment_journey` (override rules, versions); E |
| 13 | Exportable scorecards with token analytics (Excel) | `export.py`; `GET /api/assessments/{id}/export.xlsx` | T `test_fixtures::test_synthetic_workbook_reconciles…`, `test_user_controlled_formula_text…`; E (download); `docs/sample-export-synthetic.xlsx` |
| 14 | Minimum scope 1: configure + launch one challenge; generation, execution, refinement | as above | E; T — **REPLAY mode only. Live Claude: unverified** |
| 15 | Minimum scope 2: predefined tests, one reproducible bug after success, debug + resubmit | as above | E; T |
| 16 | Minimum scope 3: explainable score /100 | as above | E; T |
| 17 | Minimum scope 4: token tracking, context reduction, live meter, warning, guidance; five synthetic scorecards; Excel export | `fixtures/sessions/synthetic_cohort.json`, `seed.py`, `/review/[aid]` | T `test_synthetic_scorecards_match_the_specified_table_and_are_derived`, `test_declared_fixture_outcomes_match_real_execution`; E |
| B1 | Bonus: configurable budgets, cost analytics vs correctness | Assessment form; cohort scatter; `pricing_versions` | T (synthetic cost); cost for LIVE needs a pricing row |
| B2 | Bonus: adaptive context window, compression suggestions, multiple providers | Not implemented (deterministic packer + hints only; single live provider) | — |
| B3 | Bonus: calibrated rubric checks, concurrency testing, queue-based execution, recovery | Celery queue + idempotent jobs + interruption/resume implemented; calibration and load testing not done | T (resume, idempotency) |
| Sec | Authorization boundaries, CSRF, single-use join tokens | `auth.py` | T `test_candidate_cannot_reach_another_candidates_data`, `test_join_tokens_are_single_use_and_bound` |
| Data | 3–5 tasks with tests, references, known bugs, rubrics | `fixtures/challenges/*.json` (4 tasks) | Seed-time validation on runner; T `test_reference_solutions_and_known_bugs_behave_as_declared` |
