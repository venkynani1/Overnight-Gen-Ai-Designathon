# Assessment, scoring and token-accounting policy

Rubric version `forgeiq-rubric-1`. The four weights are the organizer's. The sub-rubric below is ForgeIQ's own
proposal; no separate HirePro workflow/rubric attachment was supplied, so nothing here claims to reproduce
HirePro's scoring. If one is supplied, reconcile and record differences here.

## Total = PQ (0–40) + PI (0–10) + T (0–30) + D (0–20)

- **Test Cases** `T = 30 × Σ weights(passed BUILD) / Σ weights(all BUILD)`. Frozen at 30 when a submission check passes
  every BUILD test. Otherwise computed on the final snapshot; debug is “not reached”.
- **Debug Test Cases** `D = 20 × Σ weights(passed DEBUG) / Σ weights(all DEBUG)` on the final debug snapshot. States:
  *Debug attempted*, *Debug not reached* (defined zero), *Debug unavailable (platform error)* (review/resume, never a fabricated zero).
  Restoring the earlier passing version is allowed and recorded; D measures restored correctness, not independent diagnosis.
- **Prompt Quality** four dimensions × 10 (anchors 0 absent / 2 weak / 5 partial / 8 good / 10 complete): task/output clarity,
  constraints/edge cases, appropriate guidance, verification awareness. Evidence policy for everyone: the initial
  substantive BUILD prompt and the final evidence-linked refinement (sent, or saved as “Draft, not sent”), averaged
  per dimension. One prompt only → scored once, marked limited evidence. No prompt → *Not demonstrated*.
- **Prompt Improvement** identify failure 0–3, address cause 0–3, focused change 0–2, verification check 0–2. A first-pass
  correct build is not forced to fail; the debug round gives everyone a refinement opportunity; a manual fix can be
  accompanied by an unsent draft.

Qualitative proposals come from a fixed evaluator prompt (LIVE: Claude, no tools, candidate text quoted as untrusted)
or, in REPLAY mode, a disclosed keyword heuristic that is **always** flagged `REVIEW_REQUIRED`. Every proposal is
validated in code: known dimension, anchor value, cited message exists, excerpt is a verbatim substring, improvement
points within criterion maxima. Anything else → *Review required — not scored*. Evaluators can adjust only
qualitative criteria, with a reason; the original value, reviewer and time are retained in a new scorecard version.

Not scored: token usage, model cost, integrity signals, reflection answers.

## Token budget

Candidate budget = cumulative **processed input + output tokens of workspace generation requests**, including repeated
and cached input. For Anthropic: `processed = input_tokens + cache_creation_input_tokens + cache_read_input_tokens + output_tokens`
(nested cache-duration breakdowns are ignored to avoid double counting). Grading and validation calls are recorded with
purpose `GRADING`/`VALIDATION` and are never charged to the candidate.

`available = max(0, budget − settled consumption − outstanding reservations)`

- Reservation = counted input + safety margin (2 % for provider counts, 10 % for estimates) + maximum output.
- Streamed usage is cumulative and replaces the provisional figure shown inside *Reserved*; it is never added to consumption.
- Settlement is idempotent (unique ledger entry per request). Known pre-provider failure → reservation released.
  Unknown usage → reservation retained, *Pending reconciliation*, resolved only by an explicit reasoned adjustment.
- If actual usage exceeds the reservation the actual amount is recorded, new AI calls stop and the exception is shown.
  The cap is not mathematically guaranteed when the counter is an estimate.
- At zero budget, editing and test runs continue. Test runs have their own quotas (60 public runs, 20 checks).
- Prompt caching and extended thinking are not enabled in this build.

Defaults (proposed, configurable per challenge/assessment): 45 minutes, 15,000 tokens, warnings at 70 % and 90 %, AI on in both stages.

## Context reduction (packer `packer-1.1`)

Each request carries, once: reusable system instructions + public contract; current code; latest public feedback
(grouped by outcome, bounded); the last two exchanges with assistant code elided; a compact state built from session
events (bounded excerpts of earlier requests, applied changes, unresolved public failures); the request unchanged.
Full history stays in the database. The preview shows a counterfactual comparison
(`avoided = full_history_estimate − optimized_estimate`), counted with the same method, labelled as an input estimate,
and reported as-is when zero or negative.

## Time, saving, expiry

The server owns time; reload never resets it. Autosave uses revision numbers; a stale save returns a conflict with the
server copy. At expiry the last server-accepted snapshot is frozen and evaluated; later saves are rejected; a late AI
answer is kept for audit and usage but cannot be applied. Expiry is detected on the next access to the session.

## Integrity and privacy

Recorded: session start, stage changes, restores, applied AI code, focus lost/gained, large-paste **sizes**, reconnects.
These are review signals only and never subtract points. No webcam, microphone or clipboard capture. Retention is
configurable per assessment (default 90 days; automatic deletion is not implemented).
