"""ForgeIQ isolated runner service.

A small, authenticated HTTP service that executes ONE untrusted Python program
per request inside fresh Linux namespaces. It is deployed on a host separate
from the application and holds no application secrets.

Controls applied per execution (verified by the /v1/health self-check):
  * new network namespace with no interfaces  -> no network egress
  * new PID / IPC / UTS / mount namespaces
  * tmpfs mounted over host data directories, read-only job directory
  * non-root uid/gid (65534), no-new-privs, empty capability bounding set
  * RLIMIT_CPU, RLIMIT_AS, RLIMIT_NPROC, RLIMIT_FSIZE, RLIMIT_NOFILE
  * wall-clock timeout with kill of the whole PID namespace
  * stdout/stderr bounded by size

This is a namespace sandbox, not a VM. It is NOT a claim of production-grade
multi-tenant isolation; see docs/LIMITATIONS.md. If the sandbox cannot be set
up, the service reports itself unready and refuses to execute (it never falls
back to unsandboxed execution).
"""
from __future__ import annotations

import hmac
import os
import resource
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import uuid

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

AUTH_TOKEN = os.environ.get("RUNNER_AUTH_TOKEN", "")
JOBS_DIR = os.environ.get("RUNNER_JOBS_DIR", "/var/lib/forgeiq-runner/jobs")
SANDBOX_MOUNT = "/sandbox"
NODE_BIN = os.environ.get("RUNNER_NODE") or shutil.which("node", path="/usr/local/bin:/usr/bin:/bin:/opt/node22/bin") or ""
PYTHON_BIN = os.environ.get("RUNNER_PYTHON") or shutil.which("python3", path="/usr/local/bin:/usr/bin:/bin") or "/usr/bin/python3"
MAX_CONCURRENCY = int(os.environ.get("RUNNER_MAX_CONCURRENCY", "4"))
HIDE_DIRS = [d for d in os.environ.get(
    "RUNNER_HIDE_DIRS", "/home:/root:/mnt:/srv:/media:/var/lib:/var/log:/run:/tmp"
).split(":") if d]

# Hard ceilings. Callers may request lower limits, never higher.
MAX_LIMITS = {"cpu_s": 5, "wall_s": 8, "memory_mb": 512, "nproc": 32,
              "fsize_kb": 256, "output_kb": 256, "source_kb": 128, "stdin_kb": 2048}   # data-size ceilings sized for the largest published contract (10,000 events)
DEFAULT_LIMITS = {"cpu_s": 2, "wall_s": 4, "memory_mb": 256, "nproc": 16,
                  "fsize_kb": 128, "output_kb": 32}

app = FastAPI(title="ForgeIQ Runner", version="1.0.0")
_sem = threading.BoundedSemaphore(MAX_CONCURRENCY)
_health_cache: dict = {"at": 0.0, "report": None}


class Limits(BaseModel):
    cpu_s: int | None = None
    wall_s: int | None = None
    memory_mb: int | None = None
    output_kb: int | None = None


class ExecuteRequest(BaseModel):
    runtime: str = "python3"
    source: str = Field(max_length=MAX_LIMITS["source_kb"] * 1024)
    stdin: str = Field(default="", max_length=MAX_LIMITS["stdin_kb"] * 1024)
    limits: Limits | None = None


def require_auth(authorization: str | None = Header(default=None)) -> None:
    if not AUTH_TOKEN:
        raise HTTPException(503, "Runner has no RUNNER_AUTH_TOKEN configured; refusing to run.")
    supplied = (authorization or "").removeprefix("Bearer ").strip()
    if not hmac.compare_digest(supplied.encode(), AUTH_TOKEN.encode()):
        raise HTTPException(401, "Invalid runner credentials.")


def _effective_limits(req: Limits | None) -> dict:
    lim = dict(DEFAULT_LIMITS)
    if req:
        for k, v in req.model_dump(exclude_none=True).items():
            lim[k] = max(1, min(int(v), MAX_LIMITS[k]))
    return lim


SANDBOX_SH = r"""
set -e
mount --make-rprivate /
mount --bind "$JOB" "$SBX"
mount -o remount,ro,bind,nosuid,nodev "$SBX"
for d in $HIDE; do [ -d "$d" ] && mount -t tmpfs -o size=1m,mode=755,nosuid,nodev tmpfs "$d"; done
mount -t tmpfs -o size=8m,mode=1777,nosuid,nodev tmpfs /tmp 2>/dev/null || true
mount -t proc proc /proc
printf READY >&3
exec 3>&-
cd /tmp
set +e
setpriv --reuid=65534 --regid=65534 --clear-groups --no-new-privs --bounding-set=-all --inh-caps=-all \
  $RUNCMD
exit $?
"""


def _run_sandboxed(source: str, stdin: str, lim: dict, runtime: str = "python3") -> dict:
    job_id = uuid.uuid4().hex
    job = os.path.join(JOBS_DIR, job_id)
    os.makedirs(job, mode=0o755)
    out_path = tempfile.mktemp(prefix=f"out-{job_id}-", dir=JOBS_DIR)
    err_path = tempfile.mktemp(prefix=f"err-{job_id}-", dir=JOBS_DIR)
    try:
        node = runtime == "node"
        main = "main.js" if node else "main.py"
        with open(os.path.join(job, main), "w") as f:
            f.write(source)
        os.chmod(os.path.join(job, main), 0o644)
        ready_r, ready_w = os.pipe()
        out_cap = lim["output_kb"] * 1024

        def preexec() -> None:
            os.dup2(ready_w, 3)
            resource.setrlimit(resource.RLIMIT_CPU, (lim["cpu_s"], lim["cpu_s"] + 1))
            mem = lim["memory_mb"] * 1024 * 1024
            if not node:  # V8 reserves a large virtual address space; Node is bounded with --max-old-space-size instead
                resource.setrlimit(resource.RLIMIT_AS, (mem, mem))
            nproc = max(lim["nproc"], 48) if node else lim["nproc"]   # Node starts worker threads
            resource.setrlimit(resource.RLIMIT_NPROC, (nproc, nproc))
            fs = max(lim["fsize_kb"] * 1024, out_cap + 1024)
            resource.setrlimit(resource.RLIMIT_FSIZE, (fs, fs))
            resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

        env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "JOB": job, "SBX": SANDBOX_MOUNT,
               "HIDE": " ".join(HIDE_DIRS), "LANG": "C.UTF-8",
               "RUNCMD": (f"{NODE_BIN} --max-old-space-size={max(64, lim['memory_mb'] - 64)} {SANDBOX_MOUNT}/main.js" if node
                          else f"{PYTHON_BIN} -I -B {SANDBOX_MOUNT}/main.py"),
               "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
        started = time.monotonic()
        with open(out_path, "wb") as fo, open(err_path, "wb") as fe:
            proc = subprocess.Popen(
                ["unshare", "--net", "--pid", "--fork", "--mount", "--ipc", "--uts", "--kill-child",
                 "/bin/sh", "-c", SANDBOX_SH],
                stdin=subprocess.PIPE, stdout=fo, stderr=fe, env=env, preexec_fn=preexec,
                start_new_session=True, close_fds=False,
            )
            os.close(ready_w)
            timed_out = False
            try:
                proc.communicate(input=stdin.encode(), timeout=lim["wall_s"])
            except subprocess.TimeoutExpired:
                timed_out = True
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()
        elapsed_ms = int((time.monotonic() - started) * 1000)
        ready = os.read(ready_r, 16) == b"READY"
        os.close(ready_r)

        def _read(path: str) -> tuple[str, bool]:
            size = os.path.getsize(path)
            with open(path, "rb") as f:
                data = f.read(out_cap)
            return data.decode("utf-8", "replace"), size > out_cap

        stdout, out_trunc = _read(out_path)
        stderr, err_trunc = _read(err_path)
        rc = proc.returncode
        if not ready:
            status = "INFRA_ERROR"
            stderr = "sandbox setup failed: " + stderr[-2000:]
            stdout = ""
        elif timed_out:
            status = "TIMEOUT"
        elif rc in (-signal.SIGXCPU, 128 + signal.SIGXCPU, -signal.SIGKILL, 128 + signal.SIGKILL) :
            status = "TIMEOUT"
        elif out_trunc or err_trunc or rc in (-signal.SIGXFSZ, 128 + signal.SIGXFSZ):
            status = "OUTPUT_LIMIT"
        elif rc == 0:
            status = "OK"
        else:
            status = "RUNTIME_ERROR"
        return {"status": status, "exit_code": rc, "stdout": stdout, "stderr": stderr,
                "time_ms": elapsed_ms, "limits": lim, "job_id": job_id}
    finally:
        shutil.rmtree(job, ignore_errors=True)
        for p in (out_path, err_path):
            try:
                os.remove(p)
            except FileNotFoundError:
                pass


def _self_check() -> dict:
    """Actively verify the isolation controls with probe programs."""
    os.makedirs(JOBS_DIR, exist_ok=True)
    os.makedirs(SANDBOX_MOUNT, exist_ok=True)
    canary = os.path.join(JOBS_DIR, "canary.txt")
    with open(canary, "w") as f:
        f.write("host-canary")
    lim = _effective_limits(None)
    checks: dict[str, bool] = {}
    detail: dict[str, str] = {}

    def probe(name: str, src: str, expect_status: str, expect_out: str | None = None, l: dict | None = None):
        try:
            r = _run_sandboxed(src, "", l or lim)
            ok = r["status"] == expect_status and (expect_out is None or expect_out in r["stdout"])
            checks[name] = ok
            if not ok:
                detail[name] = f"status={r['status']} out={r['stdout'][:120]!r} err={r['stderr'][-200:]!r}"
        except Exception as e:  # pragma: no cover - defensive
            checks[name] = False
            detail[name] = repr(e)

    probe("executes", "print('hello')", "OK", "hello")
    probe("non_root", "import os;print('uid', os.getuid())", "OK", "uid 65534")
    probe("no_network", (
        "import socket\n"
        "try:\n s=socket.create_connection(('1.1.1.1',53),timeout=1);print('CONNECTED')\n"
        "except OSError as e:\n print('BLOCKED')\n"), "OK", "BLOCKED")
    probe("host_files_hidden", (
        f"import os\nprint('HIDDEN' if not os.path.exists({canary!r}) else 'VISIBLE')"), "OK", "HIDDEN")
    probe("job_dir_read_only", (
        "try:\n open('/sandbox/x','w').write('x');print('WROTE')\nexcept OSError:\n print('READONLY')"), "OK", "READONLY")
    probe("wall_timeout", "import time\ntime.sleep(30)", "TIMEOUT", l={**lim, "wall_s": 1})
    probe("cpu_limit", "while True: pass", "TIMEOUT", l={**lim, "cpu_s": 1, "wall_s": 5})
    probe("output_bounded", "import sys\nfor _ in range(200000): sys.stdout.write('x'*100)", "OUTPUT_LIMIT")
    probe("memory_limit", "x = bytearray(900*1024*1024)\nprint('ALLOCATED')", "RUNTIME_ERROR")
    probe("process_limit", (
        "import os\nn=0\ntry:\n for _ in range(200):\n  if os.fork()==0:\n   import time;time.sleep(2);os._exit(0)\n  n+=1\n"
        "except OSError:\n pass\nprint('FORKS_CAPPED' if n < 64 else 'UNCAPPED')"), "OK", "FORKS_CAPPED")
    return {"ready": all(checks.values()), "checks": checks, "detail": detail,
            "isolation": "linux-namespaces", "checked_at": time.time()}


_health_lock = threading.Lock()


def health_report(force: bool = False) -> dict:
    if force or _health_cache["report"] is None or time.time() - _health_cache["at"] > 300:
        with _health_lock:   # one self-check at a time, even when many requests arrive as the cache expires
            if force or _health_cache["report"] is None or time.time() - _health_cache["at"] > 300:
                _health_cache["report"] = _self_check()
                _health_cache["at"] = time.time()
    return _health_cache["report"]


@app.get("/v1/health")
def health(force: bool = False, _: None = Depends(require_auth)) -> dict:
    return health_report(force)


@app.get("/v1/runtimes")
def runtimes(_: None = Depends(require_auth)) -> list[dict]:
    v = subprocess.run([PYTHON_BIN, "-c", "import platform;print(platform.python_version())"],
                       capture_output=True, text=True).stdout.strip()
    out = [{"id": "python3", "name": f"Python {v}", "version": v}]
    import compiled
    out += [{"id": k, "name": k, "version": ""} for k, ok in compiled.available().items() if ok]
    if NODE_BIN:
        nv = subprocess.run([NODE_BIN, "--version"], capture_output=True, text=True).stdout.strip().lstrip("v")
        out.append({"id": "node", "name": f"Node.js {nv}", "version": nv})
    return out


class BatchRequest(BaseModel):
    language: str
    files: dict[str, str]
    stdins: list[str] = Field(max_length=200)
    limits: Limits | None = None


_uids = list(range(20001, 20001 + MAX_CONCURRENCY))   # one unprivileged uid per slot, so process limits are per job
_uid_lock = threading.Lock()


@app.post("/v1/batch")
def batch(req: BatchRequest, _: None = Depends(require_auth)) -> dict:
    """Compiled languages: compile once, run every test input. See compiled.py."""
    import compiled
    if req.language not in compiled.COMPILED or not compiled.available().get(req.language):
        raise HTTPException(422, f"Language {req.language!r} is not installed on this runner.")
    if sum(len(v) for v in req.files.values()) > MAX_LIMITS["source_kb"] * 1024 * 2:
        raise HTTPException(413, "Source too large.")
    if not health_report()["ready"]:
        raise HTTPException(503, "Sandbox self-check failed; refusing to execute untrusted code.")
    if not _sem.acquire(timeout=20):
        raise HTTPException(429, "Runner busy.")
    with _uid_lock:
        uid = _uids.pop()
    try:
        return {"results": compiled.run_batch(req.language, req.files, req.stdins, _effective_limits(req.limits),
                                              JOBS_DIR, HIDE_DIRS, uid)}
    finally:
        with _uid_lock:
            _uids.append(uid)
        _sem.release()


@app.post("/v1/execute")
def execute(req: ExecuteRequest, _: None = Depends(require_auth)) -> dict:
    if req.runtime not in ("python3", "node") or (req.runtime == "node" and not NODE_BIN):
        raise HTTPException(422, "Unsupported runtime.")
    if not health_report()["ready"]:
        raise HTTPException(503, "Sandbox self-check failed; refusing to execute untrusted code.")
    if not _sem.acquire(timeout=20):
        raise HTTPException(429, "Runner busy.")
    try:
        return _run_sandboxed(req.source, req.stdin, _effective_limits(req.limits), req.runtime)
    finally:
        _sem.release()
