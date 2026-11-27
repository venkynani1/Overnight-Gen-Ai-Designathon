# Architecture and data flow

```
Browser ──HTTPS──> Next.js (apps/web) ──/api proxy──> FastAPI (services/api) ──> PostgreSQL (authoritative)
                                                         │   ▲                    sessions, immutable versions,
                                                         │   └── SSE: persisted    ledger, scores, events
                                                         ▼        session_events
                                                   Redis (broker) ──> Celery worker (same forgeiq package)
                                                                         │              │
                                                         Anthropic API <─┘              └─> Isolated runner (separate host)
                                                         (server-side key)                  one program + one input per run
```

Business rules live only in FastAPI (`forgeiq/`): deadlines, ownership checks, budgets, stage transitions, scores.

| Module | Responsibility |
|---|---|
| `api.py` | Routes, role + resource-ownership checks, error shape, SSE/polling |
| `auth.py` | Argon2id passwords, opaque server-side sessions (HTTP-only SameSite cookie), CSRF header, hashed single-use join tokens, PostgreSQL rate limiter |
| `service.py` | Session lifecycle, autosave with optimistic concurrency, AI request preparation/reservation, runs, submit |
| `context.py` | Deterministic context packer, counterfactual comparison, efficiency hints |
| `ledger.py` | Append-only token ledger: reserve / settle / release / adjust |
| `providers.py` | Provider adapter: `validate_configuration`, `count_input`, `stream_completion`, `normalize_usage`, `estimate_cost`; Anthropic + Replay |
| `runner.py` | Runner adapters (bundled namespace runner, Judge0), public wrapper, strict JSON comparison |
| `mutation.py` | Reproducible AST-located comparison mutation + prepared-variant fallback |
| `tasks.py` | Celery jobs: `execute_run`, `generate`, `prepare_debug`, `finalize` (all idempotent on DB row state) |
| `scoring.py` | Deterministic test scores, evaluator prompt, evidence validation, review versions |
| `validation.py` | Publication validation on the real runner |
| `export.py` | openpyxl workbook |
| `seed.py` | Demo org/accounts, fixtures, synthetic cohort, guarded reset |

## Key flows

**AI request** — lock session row → claim idempotency key → pack context → count input (+ margin) → reserve
`input + margin + max_output` in the ledger → commit → worker claims the request (`RESERVED → STREAMING`, so a retry
can never start a second generation) → stream deltas as persisted events → settle once against final usage →
candidate reviews a diff and explicitly applies → new immutable code snapshot labelled `GENERATED`.

**Test run** — flush autosave → `ExecutionRun` bound to an immutable snapshot → for each test: candidate code +
public wrapper + that one input go to the sandbox; the expected value stays in the backend, which compares strictly.
Public tests return full detail; hidden tests are stored privately and only an aggregate is returned.

**Build → debug** — a submission check passing every BUILD test freezes the snapshot (T = 30). `prepare_debug`
(status `TRANSITIONING`) verifies the clean baseline on the DEBUG suite, applies the first applicable catalog
mutation with a stored seed, verifies the mutant fails a `defect` test and keeps `stable` tests passing, stores
recipe/hashes/diff/validation, then enters `ACTIVE/DEBUG`. No valid mutation → disclosed prepared variant.
Runner outage → `INTERRUPTED` and an explicit admin resume that returns the lost time.

**Submit / expiry** — freeze final snapshot → one `FINAL` run (unique per session) → scorecard v1
(`PROVISIONAL` or `REVIEW_REQUIRED`) → evaluator confirmation creates a new `REVIEWED` version.

## Sandbox (services/runner)

Per execution: new network (no interfaces), PID, IPC, UTS and mount namespaces; tmpfs over host data directories;
read-only job directory; uid/gid 65534, no-new-privs, empty capability bounding set; RLIMIT CPU/AS/NPROC/FSIZE/NOFILE;
wall-clock kill; bounded stdout/stderr. `GET /v1/health` actively probes ten controls and the service refuses to
execute if any fails. It never falls back to unsandboxed execution.
