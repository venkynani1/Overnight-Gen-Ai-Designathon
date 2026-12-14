# HexaIQ on Hexaware's own cloud (internal production)

Vercel hosts the pilot and the demo. For internal production HexaIQ runs on a Kubernetes cluster in an India region
(Azure Central India / AWS Mumbai ap-south-1 / GCP Mumbai asia-south1), so candidate data, camera evidence and code stay
in India and inside Hexaware's network and identity controls.

## What runs where

| Part | Runs as | Notes |
|---|---|---|
| Web (Next.js) | `web` Deployment, 2–8 pods | The only public entry. Proxies `/api/*` to the API. |
| API (FastAPI) | `api` Deployment, 3–12 pods x 4 workers | Stateless. Live updates use server-sent events. |
| Worker (Celery) | `worker` Deployment, 3–10 pods | Code checks, AI answers, scoring, debug rounds. `TASKS_EAGER=false`. |
| Code runner | `runner` Deployment in its own namespace, 12–40 pods under gVisor | Python, JavaScript, Java 21, C, C++, C#, Go. No secrets, no network. |
| Database | Managed PostgreSQL 16 (Azure Flexible Server / RDS) | Zone-redundant, PITR backups, private endpoint. |
| Queue | Managed Redis 7 (Azure Cache / ElastiCache), TLS | Celery broker. Admission control can use it through Upstash-compatible REST or falls back to Postgres. |
| Evidence images | S3-compatible bucket in India, private | Short-lived signed links (5 min) for reviewers only. |
| Sign-in | Microsoft Entra ID (`MICROSOFT_CLIENT_ID/SECRET`) | Hexaware accounts; candidates by invitation link. |

## Sizing for 600 candidates at once

* Runner: each code check holds one slot for 1–6 s (compiled languages up to ~15 s). 12 pods x 4 = 48 slots covered
  the end-of-exam burst in the load test model; the HPA adds pods to 40. `MAX_CONCURRENT_SANDBOXES` must equal
  pods x `RUNNER_MAX_CONCURRENCY`; extra checks wait their turn instead of failing.
* API: 3 pods x 4 workers handled the measured 600-user API test pattern with headroom; HPA to 12.
* Postgres: pods x workers x (`DB_POOL_SIZE` + `DB_MAX_OVERFLOW`) must stay under `max_connections`
  (12 x 4 x 20 = 960 at full scale-out: use a 4 vCPU / 16 GB server with `max_connections=1000`, or PgBouncer).

## Release steps

1. Build and push three images with the release tag:
   `docker build -f infra/Dockerfile.api -t REGISTRY/hexaiq-api:TAG .` (same for `web` with
   `--build-arg API_INTERNAL_URL=http://api.hexaiq.svc.cluster.local:8100`, and `runner`).
2. Replace `REGISTRY` and `TAG` in the manifests (or use Kustomize `images:`).
3. Create the secrets from Hexaware's vault with the keys in `secrets.example.yaml`. Never commit them.
4. `kubectl apply -f 00-namespaces.yaml -f 10-config.yaml`, then the secrets, then `20-app.yaml` (the migrate Job runs
   `python -m forgeiq.migrate` first), then `30-runner.yaml`.
5. Verify:
   * `kubectl -n hexaiq-runner exec deploy/runner -- curl -s -H "Authorization: Bearer $TOKEN" localhost:8101/v1/health?force=true`
     → `ready: true` with every isolation check true.
   * Admin → System status: database, Redis, runner ready; capacity shows the slot limits.
   * Admin → Runner → Language check: every language passes its reference solution.
   * One practice assessment end to end with a camera on a Hexaware laptop.

## Isolation of candidate code

Layered, from outside in: dedicated tainted node pool → gVisor user-space kernel per pod → NetworkPolicy with no
egress → per-job Linux namespaces (no network interfaces, private mounts, hidden host paths) → unprivileged per-slot uid
with no capabilities and no-new-privs → read-only source after compiling → CPU, process, file-size, output and
wall-clock limits. The per-job controls are covered by `tests/test_runner_compiled.py` with real toolchains.

## Status of this kit

The manifests and images are written for Hexaware's platform team to apply. They have been checked for valid YAML and
the runner code is tested, but they have **not** been applied to a Hexaware cluster yet; the first apply should be on a
staging namespace with the verification steps above.
