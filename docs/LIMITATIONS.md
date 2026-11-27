# Known limitations and unverified capabilities

**Not verified (blocked by missing credentials/services in the build environment)**
- Live Claude generation, `count_tokens`, streaming usage and the model evaluator against the real API (no `ANTHROPIC_API_KEY`).
  The adapter follows the current streaming documentation and is covered by provider-shaped fakes only.
- Judge0 adapter (no Judge0 deployment; no Docker daemon).
- Docker Compose files and Dockerfiles (authored, never built or run).
- HTTPS deployment.

**Scope decisions**
- Python only. Other languages appear as “not implemented”, never as selectable.
- One live provider (Claude). REPLAY has a script for the payment task only; the other three tasks need a live provider for
  AI help (their tests, validation and debug mutation work without it).
- The bundled runner is a Linux-namespace sandbox, not a VM/gVisor. It needs root/CAP_SYS_ADMIN on its own host. It is a
  reasonable demo/isolated-host control set, not a claim of production multi-tenant security.
- A candidate program can print anything; forging the result marker gains nothing without the correct answer, but there is
  no cryptographic separation between candidate output and the wrapper inside one process.
- UI primitives are hand-authored in the shadcn/ui style (the registry CLI was not used). Monaco assets load from the
  package's default CDN; a plain textarea fallback is used if they cannot load.
- Expiry is processed lazily on next access (no scheduler sweeps idle sessions).
- No request-cancel endpoint, no SSO, no demo role switcher, no automatic retention deletion, no prompt caching.
- Admin *resume* and *reconcile* exist as API endpoints only; pricing rows are inserted in the database (no UI).
- Challenge authoring edits tests and bug recipes as JSON.
- SSE is served by polling the events table every 0.4 s per connection; fine for a demo, not tuned for scale.
- Concurrency: only the reservation race (6 simultaneous sends) is tested. No load measurement was taken; no scale claim.
- The REPLAY-mode qualitative heuristic matches keywords and is therefore always `REVIEW_REQUIRED`.
- No human-annotated calibration set for the model evaluator; no claim of hiring validity or bias-free scoring.
- No organizer HirePro workflow/rubric reference was available to reconcile against.
