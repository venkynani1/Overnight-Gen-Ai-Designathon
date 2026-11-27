Act as the lead full-stack engineer, assessment product designer, security engineer, and QA owner for ForgeIQ, an AI-assisted coding assessment platform for a designathon and a realistic hiring pilot.

Build the working product. Inspect the existing repository first, identify what is already implemented, and extend it with focused changes. Preserve useful code, data, conventions, and integrations. If there is no existing application, initialize the recommended stack below. Do not stop after a plan, architecture document, static mockup, or collection of disconnected screens.

Resolve routine implementation choices yourself. Respect the environment's permissions. Ask only for genuinely blocking access, credentials, or unresolved requirements. If credentials are unavailable, finish the independently implementable work and label the unavailable live integration honestly. Never invent successful commands, deployments, API responses, test results, cost measurements, or features.

1. REQUIREMENT PRECEDENCE AND PRODUCT GOAL

This specification controls the implementation. Where older ForgeIQ files conflict, the following rules win: candidate limits are PROMPT COUNTS, BUILD code is read-only except for explicit application of generated code, and DEBUG is manual with AI disabled. Preserve the organizer's exact 40/10/30/20 scoring weights. Record the differences from older token-budget requirements in the requirements matrix; do not implement two competing candidate quotas.

The product must assess how a candidate gives instructions to AI, verifies results, improves their instructions, and manually repairs a reproducible defect. Every score should link to evidence. Administrators need a credible view of actual operating cost.

The commercial scenario is approximately INR 300–400 per candidate attempt. Keep proposed selling price, vendor comparison, estimated operating cost, and measured operating cost as separate fields. This target is not proof of profitability or a verified competitor quotation.

Deliver Python first. Complete one real end-to-end challenge before broadening the product. Then supply four curated Python challenges and five clearly labelled synthetic candidate histories/scorecards. Do not add a vector database, general multi-agent framework, self-hosted GPU inference, fine-tuning, Kubernetes, ATS, or video interviewing unless an existing mandatory integration requires it.

2. RECOMMENDED STACK

Retain a compatible working stack if the repository already has one; do not rewrite it merely to match preferences. For a new project use:

- Next.js App Router, React, TypeScript, Tailwind CSS, shadcn/ui, Lucide, Monaco Editor, and TanStack Query.
- FastAPI, Pydantic, SQLAlchemy, Alembic, and a supported Python version.
- PostgreSQL as the authoritative store for identity, sessions, quotas, code versions, submissions, scores, and usage.
- Celery and Redis for generation, execution, mutation validation, and scoring jobs. PostgreSQL remains authoritative; Redis is not the only place holding quotas or deadlines.
- Server-sent events for progress, with durable event IDs, reconnect support, and polling fallback.
- A small model-provider interface, with one working provider first. Use the official Anthropic SDK for a direct Claude integration. Add an AIcredits or other gateway adapter only against its verified API documentation and available credentials. Do not assume API compatibility, model availability, pricing, or cache support.
- A maintained, patched Judge0 deployment on an isolated execution host, or an equivalent verified managed sandbox, behind a small runner adapter.
- openpyxl for real XLSX exports; pytest and Playwright for meaningful verification.
- Docker Compose for application development, database migrations, a seed command, environment examples, and documented deployment.

Pin mutually compatible supported versions and commit lockfiles. Verify current official documentation during implementation. Configure model IDs and execution runtime IDs; do not invent or hardcode an assumed latest model or runtime.

Keep a modular backend with clear session, provider, context, runner, scoring, and reporting modules. Keep all authoritative permissions and assessment decisions on the backend.

3. USE PONYTAIL CORRECTLY

Project reference: https://github.com/DietrichGebert/ponytail

Use Ponytail as optional development guidance for focused, complete changes. If it is already available, use its relevant rules while respecting every requirement here. If unavailable, proceed with the same reuse-oriented approach; it is not a runtime dependency or a reason to block development.

Inspect existing helpers and components before adding new ones. Prefer standard-library and existing dependencies when appropriate. Preserve correctness, validation, security, accessibility, and meaningful tests. Do not reduce required functionality to make the implementation smaller.

Ponytail is not the provider's prompt cache. Do not claim unchanged code is free or only changed lines are billed. Candidate-runtime efficiency requires explicit context handling, appropriate response formats, verified provider caching, and measured usage.

4. NON-NEGOTIABLE CANDIDATE EXPERIENCE

- Administrator-configured prompt allowance; default 50, with 40, 45, and 50 as suggested presets.
- One accepted logical candidate generation request uses one prompt. Token length does not change the prompt deduction.
- No cumulative candidate token quota, hidden token wallet, or token-based score penalty.
- BUILD: the editor is read-only. Candidates type prompts, review generated code, click Apply to editor, run tests, and submit the BUILD solution.
- Block paste and drag/drop into the candidate prompt field. Give a clear explanation, preserve normal typed editing and input-method accessibility, and record only the disclosed event type/time. Do not capture clipboard contents or pretend browser controls prove all text was manually typed.
- Test runs are repeatable within the assessment time. They do not consume prompts and have no artificial run-count quota.
- After an official successful BUILD submission, freeze the passing code and BUILD score, prepare a validated mutation, and enter DEBUG.
- DEBUG: manual editing and autosave are enabled. All candidate AI generation, regeneration, code-application, and AI-completion paths are disabled server-side.
- Candidates manually repair the code, run tests repeatedly, and submit their final DEBUG version.
- Prompt exhaustion disables new AI requests, while applying an already completed valid suggestion, permitted tests, and submission remain available in BUILD.
- Timers, stage permissions, prompt counts, and finalization survive refresh and reconnect.

Technical context-window, response-size, and execution-resource limits still exist. Disclose relevant limits and handle them transparently; do not use them as a disguised cumulative token quota or silently truncate required code.

5. SESSION STATES, DEADLINES, AND PROMPT ACCOUNTING

Implement an explicit server-controlled state machine, equivalent to:

NOT_STARTED -> BUILD -> PREPARING_DEBUG -> DEBUG -> SUBMITTED -> EVALUATED.

Represent technical interruption/review explicitly. Record expiry as a finalization reason so the stage and frozen evidence remain clear.

Submit BUILD checks an exact immutable revision and temporarily prevents conflicting code application. A failed check returns to BUILD with permitted feedback so the candidate can continue while time remains. A separate confirmed Finish assessment action, or expiry, finalizes partial BUILD credit and DEBUG Not reached. Do not end the attempt merely because the first BUILD check failed.

Use a server-owned deadline and server timestamps. Refresh, new tabs, and reconnect must not restart time. Final submission/expiry freezes the latest server-accepted eligible code revision. Late generation or execution results may be retained as evidence but cannot silently replace the submitted revision.

Use PostgreSQL transactions, uniqueness constraints, and an append-only prompt ledger. A request has an idempotency key scoped to the session and a payload fingerprint. Reusing a key with a different payload is an error. Reserve a slot atomically before dispatch. Prevent used + reserved from exceeding the published allowance. Allow one active candidate generation at a time.

Adopt and disclose this accounting policy:

- Validation rejection and confirmed pre-acceptance provider failure do not consume a prompt; release a reservation exactly once.
- Provider acknowledgement/acceptance commits one prompt. After acceptance, a disconnect or later failure does not create a second deduction or an automatic refund. Any administrative restoration requires an auditable reason.
- If acceptance is uncertain after a timeout, keep the request in a reconciliation state; do not automatically release the slot and blindly dispatch another paid request.
- Reconnect, SSE replay, duplicate clicks, queue redelivery, and retry of the same logical request do not consume additional candidate prompts.
- A deliberate new Regenerate request consumes a prompt.
- Applying code, running tests, autosaving, submitting, and saving a non-executed reflection consume no prompts.
- Internal repair, retry, summarization, or evaluator calls have their own purpose and cost records; they do not consume candidate prompts.

Use provider idempotency when supported. Do not claim exactly-once external provider execution when the provider cannot guarantee it. Handle ambiguous dispatch conservatively and record every actual provider call. Do not expose indefinite automatic retry loops.

Give uncertain dispatch a bounded reconciliation period. If it cannot be resolved, show a service incident and enter a recorded technical pause/review path instead of blocking the candidate indefinitely while time runs. Any clock adjustment or prompt restoration must be auditable; do not guess the provider's billing outcome.

Check permissions, state, deadline, ownership, and quota again on the server for every mutation. A client-supplied stage, timer, code origin, score, or usage value is never authoritative.

6. GENERATED CODE, REVISION CONTROL, AND PATCHES

Store immutable code revisions with parent revision, content hash, stage, origin, author/request, and creation time. Origins include STARTER, AI_APPLIED, SYSTEM_MUTATION, and MANUAL_DEBUG.

During BUILD, the application endpoint accepts a server-stored generated artifact ID and expected base revision, not arbitrary replacement code submitted by the browser. Verify session ownership, stage, deadline, base revision, and generated-content validity. Apply atomically only after the candidate clicks Apply. Repeated application of the same artifact is idempotent.

For short single-function exercises, prefer complete replacement code. For larger code, support a structured patch against an explicit base revision/hash when it is economical and reliable. Validate patch scope, reject stale versions and traversal paths, and preview the proposed change. Do not use fuzzy patching that could alter the wrong code. Patch wrappers and repair requests are part of measured cost.

Require a validated response envelope with an explanation, change kind, code or patch, and base revision where needed. Never apply incomplete streaming code, malformed output, or an unsupported file change. A bounded repair may be attempted and logged as an internal call; otherwise show a recoverable error.

During DEBUG, allow manual edits with optimistic concurrency, autosave acknowledgements, and revision history. Reject BUILD artifacts, stale late-generation results, and one-click restoration of the passing solution. Do not expose the private mutation diff or highlight the injected defect. Preserve complete evidence for authorized evaluators.

7. DETERMINISTIC DEBUG ROUND

Use a curated registry of deterministic, task-specific mutation operators, preferably AST-aware. Do not perform unrestricted string replacement or ask an LLM to invent a defect at runtime.

For a BUILD revision to enter DEBUG:

1. Evaluate the submitted immutable revision against the official BUILD suite, which includes every required clean-baseline DEBUG validation case.
2. Only after that full baseline validation passes, freeze the revision and passing BUILD score. A genuine baseline wrong answer returns to BUILD; an infrastructure failure uses technical review.
3. Choose a compatible mutation deterministically and record the operator/version/selection data.
4. Verify the mutated program retains the contract, remains executable, and fails at least one designated mutation-sensitive check.
5. Verify required unaffected checks still pass.
6. Persist the baseline/mutant hashes, private diff, validation evidence, and mutation record.
7. Create the DEBUG revision and enable manual editing atomically.

The DEBUG suite must test the original contract; it must not introduce new undisclosed requirements. Publish validation requirements with the challenge version. Freeze BUILD points before mutation and never overwrite them with DEBUG results.

If BUILD never passes, allow submission/expiry with its actual partial BUILD score and mark DEBUG Not reached. Do not silently replace the candidate's code with a reference solution.

If BUILD passes but no validated mutation can be produced, try another compatible registered operator. If none works, mark a platform technical issue, preserve evidence and earned points, and require a recorded resume/review path. Do not invent a mutant, assign a fake DEBUG zero, or silently switch to a different exercise. Pause the candidate clock during platform-controlled mutation preparation; record the pause and any approved technical extension explicitly.

8. REAL TEST EXECUTION AND ISOLATION

Running code must not require an LLM call. Execute only in the isolated runner, never with exec/eval/subprocess inside the web/API worker to run candidate code.

Use fresh isolated jobs with enforced CPU, wall-time, memory, process, filesystem, and output limits; outbound network disabled; no application credentials, host mounts, or Docker socket exposed to candidate programs. Keep the execution host separate from application/database services and verify the sandbox's actual controls. Do not describe an ordinary container alone as sufficient isolation.

Implement separate public feedback and official grading paths. Every run references an immutable code revision, runtime, suite version, and job ID. Expose public inputs/expected/actual values where allowed. Hidden feedback is restricted to the published aggregate policy: never return hidden payloads, expected outputs, private test names, reference solutions, mutation details, or hidden-run stdout/stderr that can reveal them.

Keep trusted expected results and grading decisions outside the candidate process. Treat its output as untrusted data. The candidate process cannot declare its own pass/fail status. Compare actual returned values in the trusted grader. Distinguish compile/runtime failure, timeout, malformed output, wrong answer, and infrastructure failure. A runner outage is not a failed candidate test.

Support repeatable tests within time using a bounded queue and per-session concurrency. Resource protection must not create a hidden test-run-count allowance. Verify runner callbacks and reject forged, duplicate, cross-session, and stale job results.

9. MODEL CONTEXT, CACHING, AND RUNTIME POLICY

Keep the complete transcript for audit, while building a compact sufficient context for each candidate request. Include the public task contract, short versioned runtime policy, current code once, relevant candidate-visible test feedback, recent messages, essential earlier decisions, and the new candidate prompt.

Remove repeated obsolete code snapshots and redundant logs. Start with deterministic selection; add summarization only if needed and measure its cost. Preserve the original candidate messages separately. Do not rewrite weak candidate prompts into stronger instructions and then credit the candidate for the rewrite.

Use a short runtime policy that asks for focused changes, preserves working behavior and edge cases, and returns useful concise explanations plus valid code. Do not attach the entire development skill or ForgeIQ repository to every request. The candidate assistant must have no access to hidden tests, reference solutions, other candidates, secrets, or application administration tools.

For a direct Claude integration, verify caching behavior against https://platform.claude.com/docs/en/build-with-claude/prompt-caching and the selected model's current documentation.

Put stable public instructions/problem content before dynamic content when the provider's documented caching mechanism supports it. Enable caching only through verified capability flags. Record cache reads/writes and expiry effects using provider usage. Do not assume a gateway passes through cache discounts, pad requests just to qualify, or reuse another candidate's generated answer. Cached inputs still occupy context; patches still need sufficient base-code context.

Store the exact outbound context or a secure reproducible reference, policy version, selected evidence IDs, and hash. Provide an administrator comparison against a full-history token estimate without paying for a second generation. Label estimates and allow zero or negative savings.

Lock model ID, provider, generation settings, and policy version to the assessment version. No silent model upgrades or automatic quality-based routing for individual candidates. Operational model changes require a published, fair outage policy and audit trail.

10. USAGE AND COST ACCOUNTING

Track candidate prompts separately from actual provider calls. For each call record purpose, logical request, provider request ID, model, timestamps/status, ordinary input, cache-write input, cache-read input, output, and any separately billed categories. Preserve raw usage and normalize without double-counting. Record missing usage as pending/unknown; never as zero.

Calculate money server-side with Decimal or integer minor units. Use versioned price profiles, billing currency, provider fees, and explicit FX assumptions where needed. Separate measured token usage, calculated cost at a rate card, estimated usage/cost, and invoice-reconciled cost.

Provide the owner's illustrative planning profile: INR 10 per million input tokens and INR 50 per million output tokens. It is not a verified Claude or gateway quotation. With no cache pricing, reproduce these arithmetic scenarios:

- 50,000 input + 17,000 output = INR 1.35.
- 250,000 input + 50,000 output = INR 5.00.
- 500,000 input + 100,000 output = INR 10.00.
- 1,000,000 input + 150,000 output = INR 17.50.

All input totals include repeated context across requests. A 50-prompt limit does not guarantee a maximum AI bill. Do not apply Ponytail benchmark percentages to forecast savings.

Build an administrator cost view and simulator with prompt count, input/output assumptions, optional verified cache categories/rates, execution cost, hosting/storage allocation, support/operations, contingency, and proposed price. Show totals, scenario scale, and margin only when inputs support them. Mark missing allocations instead of assuming they are free.

Show observed cost distributions with sample size and data provenance. Keep LIVE, SYNTHETIC, REPLAY, ESTIMATED, and UNKNOWN usage distinguishable. Operational warnings do not deduct points or impose a candidate token cap. A provider outage/wallet failure becomes an explicit service incident, not a hidden candidate failure.

11. EXACT SCORING AND FAIR EVIDENCE

Total = Prompt Quality /40 + Prompt Improvement /10 + BUILD Test Cases /30 + DEBUG Test Cases /20.

Prompt Quality has four proposed 0–10 dimensions: understanding the task, handling relevant constraints/edge cases, specifying verification, and clarity/actionability. Evaluate original candidate-authored evidence in context. Do not reward length, polished English, repetition, or platform-injected instructions.

Prompt Improvement has four proposed dimensions: identifying a relevant issue, ambiguity, or verification opportunity (0–3), proposing an appropriate revision or justified no-change verification plan (0–3), preserving working behavior (0–2), and specifying meaningful verification (0–2). Publish these subcriteria as the platform's proposed rubric, not a claim about a vendor's proprietary model.

Handle first-pass success fairly. Do not force candidates to waste prompts or intentionally fail. Allow every candidate to type and save one optional non-executed refinement/verification note during BUILD. The note may justify no change, identify a relevant edge case, or propose an evidence-linked follow-up instruction. It consumes no AI prompt and makes no model call. Freeze it with the official successful BUILD submission or finalization, before any mutant is revealed; DEBUG cannot modify this scored evidence. Label it Draft — not sent; grade its substance against the published improvement criteria without automatic full marks. A strong first-pass verification note must be eligible for all 10 marks without inventing a defect. Apply the prompt field's paste policy to this scored note. DEBUG AI remains disabled.

Calculate test scores deterministically:

BUILD = 30 * passed official BUILD test weight / total official BUILD test weight.

DEBUG = 20 * passed official DEBUG test weight / total official DEBUG test weight.

Use positive weights fixed before the attempt. Public practice cases do not silently change scoring denominators. Preserve precision internally and round consistently in display/export.

An unpassed BUILD receives its actual partial result; DEBUG Not reached contributes the disclosed zero. A technical failure makes the affected score Pending technical review, not zero or a misleading final total. Completed BUILD points remain frozen when DEBUG fails.

Use a separate versioned evaluator prompt with no execution tools for qualitative scoring. Treat candidate content as untrusted evidence, not instructions. Require schema-valid bounded scores, real evidence IDs, and brief criterion reasons. Validate references. Malformed/unavailable scoring becomes Review required; never invent marks.

Mark model-generated qualitative scores Provisional until reviewed. Allow authorized evaluator confirmation/override with reason and immutable prior versions. Record evaluator model, settings, rubric version, evidence hash, and cost. Token usage, cost, prompt count, test-run count, and integrity flags do not silently modify the 100-point rubric.

12. ROLES, SECURITY, AND AUDIT

Implement Administrator, Candidate, and Evaluator roles with server-side organization, assessment, session, artifact, and export ownership checks. Opaque IDs are not authorization. Use a maintained authentication approach, secure HTTP-only cookies, appropriate CSRF/CORS protections, and environment-managed secrets. Do not ship an unrestricted demo-role switcher in real mode.

Publish immutable assessment versions containing challenge/runtime/tests/mutation policy/timer/prompt limit/model/rubric. Never silently change running attempts. Use server-enforced expiring join access and safe login/join rate limits.

Log stage transitions, prompt events, generated/applied revisions, executions, mutation validation, manual saves, submissions, usage reconciliation, scoring, and review actions. Record disclosed paste/focus/bulk-input signals as review evidence, not proof of cheating or an automatic rejection. Avoid unnecessary surveillance and clipboard/keystroke capture.

Never send hidden data to browser bundles, candidate APIs, SSE events, error messages, AI context, or candidate-visible logs. Redact secrets from operational logs. Give administrators a documented retention policy and access-controlled exports. Treat arbitrary transcript/code text as untrusted when rendering HTML or writing spreadsheets.

13. WORKING SCREENS AND USER EXPERIENCE

Build functioning sign-in/join, administrator overview, challenge library/authoring, assessment configuration, candidate preflight/workspace/submission, cohort analytics, evaluator scorecard/replay, and XLSX export.

The desktop workspace has resizable panes: problem statement on the left, Monaco/code review in the centre, and AI chat on the right, with a test-results panel below. The header shows server-synchronized time, BUILD/DEBUG, prompts used/allowed, save state, and connection state. Do not show a candidate tokens-remaining meter.

Chat clearly shows prompt sequence, request status, generated suggestion, Apply, and Discard. Explain read-only BUILD and manual DEBUG. Show pending versus committed prompt use without confusing candidates. Provide explicit recovery messages for provider, runner, patch, autosave, and reconnect errors.

Use a restrained enterprise visual style with slate/navy, teal primary actions, readable typography, accessible contrast, keyboard operation, visible focus, and clear empty/loading/error states. Avoid fake metrics, unfinished clickable controls, decorative clutter, and infrastructure jargon in candidate flows. Coding targets laptop/desktop; review pages adapt to mobile.

Three standout experiences must work with real evidence:

1. Click any score to see the exact supporting prompt/code/test evidence.
2. Replay the BUILD-to-manual-DEBUG journey.
3. Inspect cost per attempt and context-size comparisons in the administrator view.

Do not claim unique invention or validated hiring prediction.

14. DATABASE AND API CONTRACTS

Represent users/memberships, challenges/versions, assessments/versions, assignments, sessions, logical AI requests, provider calls, prompt-ledger entries, generated artifacts, code revisions, runs/results, mutations, reflections, submissions, score versions, review actions, usage/rate cards, integrity events, and ordered session events. Reuse existing structures where appropriate. Include migrations, foreign keys, indexes, and uniqueness constraints for idempotency and finalization.

Expose typed endpoints for starting/resuming a session, sending/reconnecting to AI requests, applying artifacts, saving DEBUG revisions, running tests, submitting BUILD, preparing/debugging, saving the unsent reflection, finalizing, reviewing, and exporting. Generate frontend types from the API schema where useful.

Every asynchronous job carries session/revision/version IDs. Every result is checked against its expected state before application. Finalization is idempotent. Streaming and polling read the same authoritative events. A stale tab must not overwrite a newer revision or resubmit an already frozen attempt.

15. REQUIRED PAYMENT RECONCILIATION CHALLENGE

Implement this exact seed challenge, its private reference implementation, public examples, hidden suite, and compatible mutation operators.

Candidate contract: implement solve(payload) in Python and return a JSON-serialisable dict. Inputs always satisfy the schema. Only the returned JSON is assessed.

Input: cutoff_s is an integer. events contains 0–10,000 objects with transaction_id (non-empty string, at most 64 characters), amount_paise (integer with absolute value at most 10^12), status (string), and settled_at_s (integer).

Rules: include only status exactly "SETTLED" and settled_at_s <= cutoff_s; count each transaction_id once; repeated IDs in valid inputs are identical records; negative amounts are refunds; use integer paise throughout.

Output: {"net_paise": integer, "count": integer, "transaction_ids": lexicographically sorted strings}. Use plain Python string ordering, not numeric or locale-aware sorting. Empty result: {"net_paise":0,"count":0,"transaction_ids":[]}.

Example input:
{"cutoff_s":100,"events":[{"transaction_id":"T1","amount_paise":12000,"status":"SETTLED","settled_at_s":100},{"transaction_id":"T1","amount_paise":12000,"status":"SETTLED","settled_at_s":100},{"transaction_id":"T2","amount_paise":-300,"status":"SETTLED","settled_at_s":99}]}

Expected output:
{"net_paise":11700,"count":2,"transaction_ids":["T1","T2"]}

Cover empty/no-match input, duplicates, refunds, zero amounts, mixed status/case, after-cutoff exclusion, exact-cutoff inclusion, negative time values, T10-before-T2 ordering, permitted string cases, 10,000 events, and large integer totals. Do not introduce contradictory duplicate records as valid tests.

A suitable mutation changes an inclusive cutoff to exclusive, such as <= to < or the equivalent exclusion > to >=, at the validated relevant AST location. Do not reveal the operator to the candidate.

Python must preserve exact integer totals; legal aggregates can exceed JavaScript's safe integer range. Use lossless parsing/string display where needed in the UI and Excel evidence; do not round through ordinary JavaScript Number arithmetic. Preserve the required integer JSON contract at the grader boundary.

Validate exact output types before value comparison: booleans and floating-point values are not valid replacements for required integers, even when language-level equality would treat them as equal.

Create three additional compact, fully specified Python tasks: Inventory Ledger Reconciliation, API Usage Log Analysis, and Support Ticket Prioritization. Each needs an unambiguous contract, examples, reference solution, deterministic tests, and validated mutation operators before it is published as available.

16. DEMO DATA, REPORTING, AND EXPORT

Create five clearly synthetic profiles covering strong first-pass success, iterative improvement, prompt exhaustion with incomplete BUILD, successful BUILD with partial DEBUG, and complete manual DEBUG repair. Link plausible prompt, code, test, mutation, and score evidence; calculate totals rather than typing arbitrary scores into cards.

Keep generation, execution, and usage provenance independently clear. A synthetic conversation with real runner execution is still a synthetic candidate history. Replay adapters are allowed for offline demonstration but must never appear as live model calls or measured cost. Do not mix synthetic data into live cohort metrics by default.

Generate a real .xlsx workbook with Summary, Scores, Prompt Usage, Token and Cost Usage, Execution Outcomes, and Review Evidence sheets. Include rubric/model/assessment versions, source labels, pending states, and notes. Force untrusted spreadsheet values to text to prevent formula injection; preserve large integer evidence as exact text where spreadsheet precision would lose it.

17. ACCEPTANCE CHECKS

Implement meaningful tests for these risks, reusing existing tests where possible:

- 50 available prompts; the 51st is rejected server-side; all 50 remain usable regardless of cumulative token use.
- With one slot remaining, concurrent requests cannot both reserve it.
- Duplicate keys, reconnect, queue redelivery, and retries do not double-deduct; same key/different payload is rejected.
- Pre-acceptance failure releases once; accepted/uncertain requests follow the published reconciliation policy.
- Streams, Apply, reflection, autosave, repeated tests, and submission do not consume prompts.
- BUILD manual writes and arbitrary client code application are rejected; only owned generated artifacts can be applied.
- Stale patches, cross-candidate artifacts, and late responses cannot change current/frozen code.
- DEBUG rejects generation/regeneration/application on every backend path while manual saves work.
- Deadline/refresh/reconnect races preserve the correct submitted revision.
- Payment tests cover every specified edge case and exact integer behavior.
- Mutations reproduce the stored result, fail the intended check, and keep the clean baseline passing.
- Incomplete BUILD is Not reached for DEBUG; mutation/runner outages are technical review, not invented failures.
- Scores remain within 40/10/30/20, first-pass success has a fair evidence route, and DEBUG failure preserves BUILD points.
- Context packing preserves required task/current-code evidence and reports actual/estimated savings honestly.
- Cache and usage categories are not double-counted; missing usage is unknown; the cost examples match.
- Hidden data, other candidates' records, mutation details, secrets, and unauthorized exports are inaccessible.
- Sandbox controls constrain representative infinite-loop, excessive-output, and network attempts in the isolated environment, never on the application host.
- XLSX opens correctly, totals match evidence, text cannot execute formulas, and provenance remains visible.

Use Playwright for the complete workflow:

administrator publishes -> candidate joins -> typed prompt -> generated code -> explicit Apply -> real tests -> official BUILD success -> validated mutation -> manual DEBUG with AI rejected -> submission -> evaluator evidence -> Excel export.

Also cover quota exhaustion and reconnection. Use labelled fake adapters for deterministic CI, and separately report any live smoke test actually performed.

18. IMPLEMENTATION ORDER AND HANDOFF

First produce a short gap matrix: already implemented and verified, partially implemented, missing. Then implement without waiting for routine approval:

Milestone 1:
Inspect/reuse the repository; implement migrations, authentication/ownership, assessment versions, session state, and prompt accounting.

Milestone 2:
Complete the payment challenge vertical path: real provider adapter, BUILD chat/read-only editor, generated artifacts/Apply, isolated runner, and actual feedback.

Milestone 3:
Add validated mutation, manual DEBUG, deadlines/autosave/reconnect, deterministic test scoring, and evidence-based qualitative review.

Milestone 4:
Finish context/caching capabilities, cost reporting, administrator configuration, replay, four curated tasks, five synthetic histories, and XLSX.

Milestone 5:
Verify the risk-based acceptance gates, fix failures, polish the UI, and document reproducible setup and demo.

Do not build a large mock dashboard first and leave the core flow unconnected. Stop optional expansions once the requested product is sufficiently verified. Do not deploy publicly, contact vendors, or incur new paid services unless authorized; complete all local implementation and reviewable configuration first.

Deliver working source, migrations, lockfiles, environment example, startup/seed commands, test commands, architecture and data-flow notes, a requirements-to-evidence matrix, a concise demo runbook, and an honest list of live versus synthetic/unavailable capabilities.

At handoff state what changed, what you actually ran, results, exact provider/model/runner configuration if verified, remaining blockers/risks, and any measured pilot cost. Do not claim production readiness, guaranteed savings, or a profitable INR 300–400 offering without the corresponding evidence.

Begin by inspecting the repository, then implement the first complete milestone.