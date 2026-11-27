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

LIMITS = {"cpu_s": 2, "wall_s": 4, "memory_mb": 256, "output_kb": 32}


class RunnerUnavailable(Exception):
    """Infrastructure failure. Never converted into a failed test."""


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

    def validate(self) -> dict:
        if not self.url or not self.token:
            return {"ready": False, "reason": "RUNNER_URL / RUNNER_AUTH_TOKEN are not configured."}
        try:
            h = httpx.get(f"{self.url}/v1/health", headers=self._h(), timeout=60).raise_for_status().json()
            rt = httpx.get(f"{self.url}/v1/runtimes", headers=self._h(), timeout=20).raise_for_status().json()
        except Exception as e:
            return {"ready": False, "reason": f"Runner unreachable: {type(e).__name__}: {e}"}
        return {"ready": bool(h.get("ready")), "kind": self.name, "checks": h.get("checks"),
                "detail": h.get("detail"), "runtimes": rt, "runtime_label": rt[0]["name"] if rt else None,
                "isolation": h.get("isolation")}

    def execute(self, source: str, stdin: str) -> ExecResult:
        try:
            r = httpx.post(f"{self.url}/v1/execute", headers=self._h(), timeout=30,
                           json={"runtime": "python3", "source": source, "stdin": stdin, "limits": LIMITS})
        except httpx.HTTPError as e:
            raise RunnerUnavailable(f"{type(e).__name__}: {e}") from e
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


_override = None


def set_runner_override(r):
    global _override
    _override = r


def get_runner():
    if _override is not None:
        return _override
    s = get_settings()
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


def run_one(runner, code: str, test_input, expected) -> dict:
    """Execute one test. Only the candidate code, public wrapper and THIS input reach the sandbox.
    The expected value never leaves the trusted backend."""
    marker = f"<<FQ:{secrets.token_hex(8)}>>"
    res = runner.execute(code + WRAPPER.replace("__MARK__", marker), json.dumps(test_input))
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
