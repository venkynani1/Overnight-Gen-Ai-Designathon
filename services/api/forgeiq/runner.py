"""Runner adapters. Candidate code is executed ONLY by an external, authenticated,
isolated execution service. There is deliberately no local-execution fallback."""
from __future__ import annotations

import base64
import json
import secrets
import time
from dataclasses import dataclass

import httpx

from .config import get_settings

WRAPPER = '''

# ---- ForgeIQ public wrapper (appended by the platform; identical for every test) ----
if __name__ == "__main__":
    import json as _fq_json, sys as _fq_sys
    _fq_payload = _fq_json.loads(_fq_sys.stdin.read())
    _fq_result = solve(_fq_payload)
    _fq_sys.stdout.write("\\n__MARK__" + _fq_json.dumps(_fq_result, separators=(",", ":"), allow_nan=False) + "\\n")
'''

JS_WRAPPER = '''

// ---- ForgeIQ public wrapper (appended by the platform; identical for every test) ----
{
  const _fqData = require("fs").readFileSync(0, "utf8");
  const _fqResult = solve(JSON.parse(_fqData));
  const _fqOut = JSON.stringify(_fqResult);
  if (_fqOut === undefined) throw new Error("solve() must return a JSON-serialisable value");
  process.stdout.write("\\n__MARK__" + _fqOut + "\\n");
}
'''
LANGUAGES = {"python": {"runtime": "python3", "wrapper": None, "file": "src/solution.py", "label": "Python"},
             "javascript": {"runtime": "node", "wrapper": JS_WRAPPER, "file": "src/solution.js", "label": "JavaScript (Node.js)"}}

LIMITS = {"cpu_s": 2, "wall_s": 4, "memory_mb": 256, "output_kb": 192}


class RunnerUnavailable(Exception):
    """Infrastructure failure. Never converted into a failed test."""


class RunnerBusy(RunnerUnavailable):
    """Capacity, not failure: the job waits and retries without using up its infrastructure retries."""


@dataclass
class ExecResult:
    status: str  # OK | RUNTIME_ERROR | TIMEOUT | OUTPUT_LIMIT | COMPILE_ERROR
    stdout: str
    stderr: str
    time_ms: int


class ForgeRunner:
    name = "forge-namespace-runner"

    def __init__(self, url: str, token: str):
        self.url, self.token = url.rstrip("/"), token

    def _h(self):
        return {"Authorization": f"Bearer {self.token}"}

    _cache = {"report": None, "at": 0.0}

    def validate(self) -> dict:
        if not self.url or not self.token:
            return {"ready": False, "reason": "RUNNER_URL / RUNNER_AUTH_TOKEN are not configured."}
        c = ForgeRunner._cache
        if c["report"] and c["report"].get("ready") and time.time() - c["at"] < 60:
            return c["report"]   # many candidates start at once: do not re-probe the runner for each of them
        try:
            h = httpx.get(f"{self.url}/v1/health", headers=self._h(), timeout=60).raise_for_status().json()
            rt = httpx.get(f"{self.url}/v1/runtimes", headers=self._h(), timeout=20).raise_for_status().json()
        except Exception as e:
            return {"ready": False, "reason": f"Runner unreachable: {type(e).__name__}: {e}"}
        rep = {"ready": bool(h.get("ready")), "kind": self.name, "checks": h.get("checks"),
               "detail": h.get("detail"), "runtimes": rt, "runtime_label": rt[0]["name"] if rt else None,
               "isolation": h.get("isolation")}
        ForgeRunner._cache = {"report": rep, "at": time.time()}
        return rep

    def execute(self, source: str, stdin: str, runtime: str = "python3") -> ExecResult:
        try:
            r = httpx.post(f"{self.url}/v1/execute", headers=self._h(), timeout=30,
                           json={"runtime": runtime, "source": source, "stdin": stdin, "limits": LIMITS})
        except httpx.HTTPError as e:
            raise RunnerUnavailable(f"{type(e).__name__}: {e}") from e
        if r.status_code == 429:
            raise RunnerBusy("runner at capacity")
        if r.status_code != 200:
            raise RunnerUnavailable(f"runner HTTP {r.status_code}: {r.text[:200]}")
        d = r.json()
        if d["status"] == "INFRA_ERROR":
            raise RunnerUnavailable(d.get("stderr", "sandbox setup failed")[:300])
        return ExecResult(d["status"], d["stdout"], d["stderr"], d["time_ms"])


class Judge0Runner:
    """Adapter for an authenticated, self-hosted Judge0 CE deployment.
    Limits are always set by the platform; candidates cannot override any of them."""
    name = "judge0"

    def __init__(self, url: str, token: str, language_id: int):
        self.url, self.token, self.language_id = url.rstrip("/"), token, language_id

    def _h(self):
        return {"X-Auth-Token": self.token}

    def validate(self) -> dict:
        if not self.url or not self.token or not self.language_id:
            return {"ready": False, "reason": "RUNNER_URL, RUNNER_AUTH_TOKEN and JUDGE0_LANGUAGE_ID are required."}
        try:
            langs = httpx.get(f"{self.url}/languages", headers=self._h(), timeout=20).raise_for_status().json()
        except Exception as e:
            return {"ready": False, "reason": f"Judge0 unreachable: {type(e).__name__}: {e}"}
        match = [l for l in langs if l["id"] == self.language_id]
        if not match or "python" not in match[0]["name"].lower():
            return {"ready": False, "reason": f"Language id {self.language_id} is not a Python runtime on this Judge0."}
        return {"ready": True, "kind": self.name, "runtime_label": match[0]["name"], "runtimes": match,
                "isolation": "judge0/isolate", "checks": {"runtime_listed": True},
                "detail": {"note": "Network/limit controls are requested per submission; verify the deployment's config."}}

    def execute(self, source: str, stdin: str) -> ExecResult:
        b64 = lambda s: base64.b64encode(s.encode()).decode()
        body = {"language_id": self.language_id, "source_code": b64(source), "stdin": b64(stdin),
                "cpu_time_limit": LIMITS["cpu_s"], "wall_time_limit": LIMITS["wall_s"],
                "memory_limit": LIMITS["memory_mb"] * 1024, "enable_network": False,
                "max_processes_and_or_threads": 16, "max_file_size": 256, "redirect_stderr_to_stdout": False}
        try:
            r = httpx.post(f"{self.url}/submissions?base64_encoded=true&wait=false", headers=self._h(), json=body, timeout=20)
            r.raise_for_status()
            token = r.json()["token"]
            for _ in range(60):
                s = httpx.get(f"{self.url}/submissions/{token}?base64_encoded=true", headers=self._h(), timeout=20)
                s.raise_for_status()
                d = s.json()
                sid = d["status"]["id"]
                if sid > 2:
                    break
                time.sleep(0.25)
            else:
                raise RunnerUnavailable("Judge0 submission did not finish in time.")
        except httpx.HTTPError as e:
            raise RunnerUnavailable(f"{type(e).__name__}: {e}") from e
        dec = lambda v: base64.b64decode(v).decode("utf-8", "replace") if v else ""
        out, err = dec(d.get("stdout")), dec(d.get("stderr")) or dec(d.get("compile_output"))
        cap = LIMITS["output_kb"] * 1024
        if sid == 13:
            raise RunnerUnavailable("Judge0 internal error.")
        status = ("OK" if sid in (3, 4) else "TIMEOUT" if sid == 5 else "COMPILE_ERROR" if sid == 6 else "RUNTIME_ERROR")
        if len(out) > cap or len(err) > cap:
            status, out, err = "OUTPUT_LIMIT", out[:cap], err[:cap]
        return ExecResult(status, out, err, int(float(d.get("time") or 0) * 1000))


SANDBOX_CMD = (
    "ulimit -t {cpu}; {vmem} ulimit -u 96; ulimit -f 512; ulimit -c 0; "
    "exec unshare --net -- setpriv --reuid=65534 --regid=65534 --clear-groups --no-new-privs "
    "timeout -s KILL {wall} {run}"
)


class VercelSandboxRunner:
    """Managed execution service: each suite run gets a fresh, non-persistent Vercel Sandbox (Firecracker microVM)
    that is destroyed afterwards. Inside it every program additionally runs in an empty network namespace as
    uid 65534 with CPU/memory/process/file limits and a wall-clock kill. Authenticates with the deployment's
    OIDC token; no long-lived credentials are stored."""
    name = "vercel-sandbox"
    _cache: dict = {"at": 0.0, "report": None}

    def _box(self):
        from datetime import timedelta

        from vercel.sandbox import sync as sandbox
        return sandbox.create_sandbox(persistent=False, execution_time_limit=timedelta(minutes=5))

    def run_many(self, source: str, stdins: list[str], runtime: str = "python3") -> list[ExecResult]:
        cap = LIMITS["output_kb"] * 1024
        node = runtime == "node"
        main = "/tmp/fq/main.js" if node else "/tmp/fq/main.py"
        cmd = SANDBOX_CMD.format(cpu=LIMITS["cpu_s"], wall=LIMITS["wall_s"], vmem="" if node else f"ulimit -v {LIMITS['memory_mb'] * 1024};",
                                 run=f"node --max-old-space-size=192 {main}" if node else f"python3 -I -B {main}")
        out: list[ExecResult] = []
        try:
            with self._box() as box:
                box.run_command("mkdir", ["-p", "/tmp/fq"], check=True, capture_output=True)
                box.fs.write_text(main, source)
                box.run_command("chmod", ["-R", "a+rX", "/tmp/fq"], check=True, capture_output=True)
                for stdin in stdins:
                    t0 = time.monotonic()
                    r = box.run_command("bash", ["-c", cmd], sudo=True, input=stdin.encode(), kill_after=LIMITS["wall_s"] + 6,
                                        capture_output=True)
                    so, se = (r.stdout or b"").decode("utf-8", "replace"), (r.stderr or b"").decode("utf-8", "replace")
                    rc = r.returncode
                    if rc != 0 and se.lstrip().startswith(("unshare:", "setpriv:", "bash:", "timeout:")):
                        raise RunnerUnavailable(f"sandbox setup failed: {se[:200]}")
                    status = ("OK" if rc == 0 else "TIMEOUT" if rc in (124, 137, 152, -9, -24) else
                              "OUTPUT_LIMIT" if rc in (153, -25) else "RUNTIME_ERROR")
                    if len(so) > cap or len(se) > cap:
                        status, so, se = "OUTPUT_LIMIT", so[:cap], se[:cap]
                    out.append(ExecResult(status, so, se, int((time.monotonic() - t0) * 1000)))
        except RunnerUnavailable:
            raise
        except Exception as e:
            msg = f"{type(e).__name__}: {str(e)[:300]}"
            if "429" in msg or "rate limit" in msg.lower() or "too many" in msg.lower() or "concurrency" in msg.lower():
                raise RunnerBusy(msg) from e
            raise RunnerUnavailable(msg) from e
        return out

    def execute(self, source: str, stdin: str, runtime: str = "python3") -> ExecResult:
        return self.run_many(source, [stdin], runtime)[0]

    def validate(self) -> dict:
        c = VercelSandboxRunner._cache
        if c["report"] and c["report"].get("ready") and time.time() - c["at"] < 900:
            return c["report"]
        probe = ("import os, socket, sys, platform\n"
                 "try:\n    socket.create_connection(('1.1.1.1', 53), timeout=1); net = 'OPEN'\nexcept OSError:\n    net = 'BLOCKED'\n"
                 "mode = sys.stdin.read().strip()\n"
                 "if mode == 'loop':\n    while True: pass\n"
                 "print(os.getuid(), net, platform.python_version())\n")
        try:
            info, loop = self.run_many(probe, ["info", "loop"])
            uid, net, ver = (info.stdout.split() + ["?", "?", "?"])[:3]
            checks = {"executes": info.status == "OK", "non_root": uid == "65534", "no_network": net == "BLOCKED",
                      "time_limit": loop.status == "TIMEOUT", "fresh_microvm_per_run": True}
            rep = {"ready": all(checks.values()), "kind": self.name, "checks": checks, "runtime_label": f"Python {ver}",
                   "isolation": "vercel-sandbox microVM + netns + uid 65534 + rlimits",
                   "detail": {} if all(checks.values()) else {"info": info.stdout[:200] + info.stderr[:200], "loop": loop.status}}
        except RunnerUnavailable as e:
            rep = {"ready": False, "kind": self.name, "reason": str(e)}
        c["report"], c["at"] = rep, time.time()
        return rep


_override = None


def set_runner_override(r):
    global _override
    _override = r


def get_runner():
    if _override is not None:
        return _override
    s = get_settings()
    if s.runner_kind == "vercel":
        return VercelSandboxRunner()
    if s.runner_kind == "judge0":
        return Judge0Runner(s.runner_url, s.runner_auth_token, s.judge0_language_id)
    return ForgeRunner(s.runner_url, s.runner_auth_token)


def strict_equal(a, b) -> bool:
    """Strict JSON comparison: no type coercion, no prose, no substring matching."""
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(strict_equal(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(strict_equal(x, y) for x, y in zip(a, b))
    return a == b


def _program(code: str, marker: str, language: str) -> tuple[str, str]:
    lang = LANGUAGES[language]
    return code + (lang["wrapper"] or WRAPPER).replace("__MARK__", marker), lang["runtime"]


def run_batch(runner, code: str, pairs: list[tuple], language: str = "python") -> list[dict]:
    """Run several (input, expected) tests. Runners with `run_many` execute them as separate processes inside
    one fresh sandbox; others get one sandbox call per test. Expected values never leave the backend."""
    if not hasattr(runner, "run_many"):
        return [run_one(runner, code, i, e, language) for i, e in pairs]
    marker = f"<<FQ:{secrets.token_hex(8)}>>"
    src, runtime = _program(code, marker, language)
    results = runner.run_many(src, [json.dumps(i) for i, _ in pairs], runtime)
    return [_judge(res, marker, e) for res, (_, e) in zip(results, pairs)]


def run_one(runner, code: str, test_input, expected, language: str = "python") -> dict:
    """Execute one test. Only the candidate code, public wrapper and THIS input reach the sandbox.
    The expected value never leaves the trusted backend."""
    marker = f"<<FQ:{secrets.token_hex(8)}>>"
    src, runtime = _program(code, marker, language)
    res = runner.execute(src, json.dumps(test_input)) if runtime == "python3" else runner.execute(src, json.dumps(test_input), runtime)
    return _judge(res, marker, expected)


def _judge(res: ExecResult, marker: str, expected) -> dict:
    user_out, actual, outcome = res.stdout, None, None
    if res.status == "OK":
        idx = res.stdout.rfind("\n" + marker)
        if idx < 0:
            outcome = "INVALID_OUTPUT"
        else:
            user_out = res.stdout[:idx]
            try:
                actual = json.loads(res.stdout[idx + 1 + len(marker):].strip())
                outcome = "PASS" if strict_equal(actual, expected) else "FAIL"
            except ValueError:
                outcome = "INVALID_OUTPUT"
    else:
        outcome = {"COMPILE_ERROR": "RUNTIME_ERROR"}.get(res.status, res.status)
    return {"outcome": outcome, "actual": actual, "stdout": user_out[-4000:], "stderr": res.stderr[-4000:],
            "duration_ms": res.time_ms}


# ---- Shared readiness: one security self-check serves every server instance ---------------------------------------
# On serverless hosting each new instance starts with an empty in-process cache. Without this, a room of candidates
# pressing Start together would trigger one sandbox self-check each and exhaust the sandbox concurrency allowance.
READY_FRESH_S, READY_GRACE_S = 900, 3600
_STATE_DDL = ("CREATE TABLE IF NOT EXISTS platform_state (key VARCHAR(64) PRIMARY KEY, data JSONB NOT NULL, "
              "updated_at TIMESTAMPTZ NOT NULL DEFAULT now())")


def _read_state(db, key: str):
    from sqlalchemy import text
    try:
        return db.execute(text("SELECT data, EXTRACT(EPOCH FROM (now() - updated_at)) AS age FROM platform_state WHERE key = :k"), {"k": key}).first()
    except Exception:
        db.rollback()
        db.execute(text(_STATE_DDL))
        db.commit()
        return None


def shared_validate(_db=None) -> dict:
    """Uses its own short transaction so it never commits (or releases locks held by) the caller's transaction."""
    from .db import session_scope
    with session_scope() as db:
        return _shared_validate(db)


def _shared_validate(db) -> dict:
    from sqlalchemy import text
    runner = get_runner()
    key = f"runner_ready:{getattr(runner, 'name', type(runner).__name__)}"
    row = _read_state(db, key)
    if row and row.data.get("ready") and row.age < READY_FRESH_S:
        return row.data
    rv = runner.validate()
    if rv.get("ready"):
        db.execute(text("INSERT INTO platform_state (key, data, updated_at) VALUES (:k, CAST(:d AS JSONB), now()) "
                        "ON CONFLICT (key) DO UPDATE SET data = EXCLUDED.data, updated_at = now()"), {"k": key, "d": json.dumps(rv)})
        db.commit()
        return rv
    if row and row.data.get("ready") and row.age < READY_GRACE_S:
        # A failed re-check during a burst is usually capacity, not a broken sandbox: keep the last passing check.
        # Runs still have their own retries, and a genuinely broken runner surfaces as an infrastructure error on the run.
        return {**row.data, "recheck_failed": rv.get("reason") or "self-check did not pass"}
    return rv
