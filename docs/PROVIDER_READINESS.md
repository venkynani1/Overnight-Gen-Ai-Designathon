# AI provider readiness (AICredits) — what is done and what waits for the key

Adapter: `services/api/forgeiq/providers.py` (`AICreditsProvider`). Built from the public documentation at https://aicredits.in/docs on 28 November 2026.
**No request has been sent to AICredits with a key. Everything in the "live" column is unverified.**

## What the documentation states (and the adapter relies on)
| Topic | Documented | Used as |
|---|---|---|
| Endpoint | `POST https://api.aicredits.in/v1/chat/completions` (OpenAI-compatible) | generation |
| Auth | `Authorization: Bearer sk-…` | header, backend only |
| Models | `provider/model-name`, e.g. `anthropic/claude-sonnet-5.5`; catalogue at `GET /api/models` (public) | `AICREDITS_MODEL`; model check |
| Streaming | `stream: true`, server-sent events | parsed chunk by chunk |
| Usage | `prompt_tokens`, `completion_tokens`, `total_tokens` | normalised into the ledger |
| Caching | top-level `cache: true` for Claude models | sent only when `AI_PROMPT_CACHING=true` |
| Errors | 400/401/402/403/413 not retryable; 429/500/502/504 retryable; 503 switch model | structured rejection, prompt returned to the candidate |
| Wallet | `GET /v1/credits` (INR balance) | free credential check |

## Not documented — handled defensively
- **Usage inside a stream.** The adapter sends `stream_options.include_usage` (OpenAI convention, switch off with `AI_STREAM_USAGE=false`). If no usage arrives, the request is recorded with usage source `unknown_estimated`, never zero.
- **Cached-token fields.** If `prompt_tokens_details.cached_tokens` appears it is treated as a subset of `prompt_tokens`. No cache hit is ever reported unless the provider returns one.
- **Idempotency header.** None is documented. The platform never re-sends a paid request; an interrupted stream is held for reconciliation.
- **Rate-limit headers and timeouts.** Not documented; our timeout is `AI_TIMEOUT_S` (90 s).

## Activation (environment only, no code change expected)
1. On the **forgeiq-api** Vercel project set `AI_MODE=live`, `AI_PROVIDER=aicredits`, `AICREDITS_API_KEY` (Sensitive), `AICREDITS_MODEL`.
2. Redeploy forgeiq-api.
3. Sign in as administrator → **AI provider** → **Test connection (free)**: gateway health, model listed, key accepted.
4. Tick the authorisation box → **Run one live generation** (one request, 40 output tokens at most).
5. Read the result: `stream_chunks` > 1 means streaming works; `usage_reported_by_provider` tells whether usage came back in the stream.
6. Set `AI_PROMPT_CACHING=true`, redeploy, run the live generation twice and check `cached_token_fields_present`.
7. Launch a Payment Settlement Reconciliation assessment and complete it end to end.
8. Compare **Cost intelligence** (calculated) with the AICredits dashboard, then replace the planning pricing profile with the real rate.

## Checklist
| Item | Now | After the key |
|---|---|---|
| Request building, headers, SSE parsing, usage normalisation, error mapping | Verified with fixtures (`tests/test_provider.py`, 15 tests) | Verify against the gateway |
| Missing key → "not configured", no silent replay | Verified | — |
| Launch refused when the connection check fails | Verified with fixtures | Verify |
| Streaming, usage in stream | Implemented | **Unverified** |
| Prompt caching and cached-token accounting | Implemented behind a flag; fixture tests for write/read/miss | **Unverified** |
| Real model quality on the four challenges | — | **Unverified** |
| Calculated cost vs provider billing | Decimal arithmetic verified | **Unverified** |
| Model evaluator for Prompt Quality | Heuristic scorer in replay (always "review required") | **Unverified** with the gateway |
