"""Runner adapters. Candidate code is executed ONLY by an external, authenticated,
isolated execution service. There is deliberately no local-execution fallback."""
from __future__ import annotations

import logging
import base64
import json
import re
import secrets
import shlex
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
# A test that times out is run once more before it is reported, since a cold or busy sandbox can stall a fast
# program. Capped per batch, so a genuinely endless solution costs at most two extra waits.
TIMEOUT_RETRIES = 2

# ---- Compiled languages (Vercel Sandbox toolchain image) ----------------------------------------------------------
# The candidate writes solve(payload); the platform appends an entry point that reads the JSON input, calls solve and
# prints the marker line. The program is compiled once per run, as the unprivileged user with no network, then every
# test runs as its own process exactly like Python and JavaScript.
JAVA_WRAPPER = """

// ---- HexaIQ entry point (added by the platform) ----
class Main {
    public static void main(String[] args) throws Exception {
        String in = new String(System.in.readAllBytes(), java.nio.charset.StandardCharsets.UTF_8);
        Object r = Solution.solve(new org.json.JSONObject(in));
        System.out.print("\\n__MARK__" + (r == null ? "null" : r.toString()) + "\\n");
    }
}
"""
CPP_WRAPPER = """

// ---- HexaIQ entry point (added by the platform) ----
#include <iostream>
#include <iterator>
#include <string>
int main() {
    std::string in((std::istreambuf_iterator<char>(std::cin)), std::istreambuf_iterator<char>());
    nlohmann::json r = solve(nlohmann::json::parse(in));
    std::cout << "\\n__MARK__" << r.dump() << "\\n";
    return 0;
}
"""
C_WRAPPER = """

/* ---- HexaIQ entry point (added by the platform) ---- */
#include <stdio.h>
#include <stdlib.h>
int main(void) {
    size_t cap = 65536, n = 0; char *buf = malloc(cap); int ch;
    while ((ch = getchar()) != EOF) { if (n + 1 >= cap) { cap *= 2; buf = realloc(buf, cap); } buf[n++] = (char)ch; }
    buf[n] = 0;
    cJSON *r = solve(cJSON_Parse(buf));
    char *out = r ? cJSON_PrintUnformatted(r) : NULL;
    printf("\\n__MARK__%s\\n", out ? out : "null");
    return 0;
}
"""
CSHARP_WRAPPER = """

// ---- HexaIQ entry point (added by the platform) ----
public static class HexaIqEntry
{
    public static void Main()
    {
        var input = System.Console.In.ReadToEnd();
        var r = Solution.Solve(System.Text.Json.Nodes.JsonNode.Parse(input)!);
        System.Console.Write("\\n__MARK__" + (r == null ? "null" : r.ToJsonString()) + "\\n");
    }
}
"""
GO_WRAPPER = """package main

// ---- HexaIQ entry point (added by the platform) ----
import (
	_fqjson "encoding/json"
	_fqio "io"
	_fqos "os"
)

func main() {
	b, _ := _fqio.ReadAll(_fqos.Stdin)
	var p map[string]any
	if err := _fqjson.Unmarshal(b, &p); err != nil {
		panic(err)
	}
	out, err := _fqjson.Marshal(solve(p))
	if err != nil {
		panic(err)
	}
	_fqos.Stdout.WriteString("\\n__MARK__" + string(out) + "\\n")
}
"""
# file name, compile command (run in /tmp/fq), run command, extra limits
COMPILED = {
    "java": {"file": "Main.java", "wrapper": JAVA_WRAPPER,
             "compile": "javac -encoding UTF-8 -cp /opt/fq/java/json.jar -d out Main.java",
             "run": "java -Xshare:auto -XX:+UseSerialGC -XX:TieredStopAtLevel=1 -XX:ActiveProcessorCount=1 -Xss8m -Xmx192m -cp /tmp/fq/out:/opt/fq/java/json.jar Main"},
    "cpp": {"file": "main.cpp", "wrapper": CPP_WRAPPER, "compile": "g++ -O2 -std=c++17 -I/opt/fq/include main.cpp -o main", "run": "/tmp/fq/main"},
    "c": {"file": "main.c", "wrapper": C_WRAPPER, "compile": "gcc -O2 -std=c17 -I/opt/fq/cjson main.c /opt/fq/cjson/cJSON.o -lm -o main", "run": "/tmp/fq/main"},
    "csharp": {"file": "app/Program.cs", "wrapper": CSHARP_WRAPPER, "prepare": "cp -r /opt/fq/cs/app /tmp/fq/ && rm -rf /tmp/fq/app/Program.cs /tmp/fq/app/out /tmp/fq/app/obj/Release",
               "compile": "cd app && dotnet build -c Release -o out --no-restore -nologo -v q -p:UseAppHost=false -p:TreatWarningsAsErrors=false "
                          "> /tmp/fq/build.log 2>&1; rc=$?; grep -E ': error ' /tmp/fq/build.log | sed 's# \\[/tmp/fq/app/app.csproj\\]##' | sort -u >&2; "
                          "test $rc -eq 0 && test -f out/app.dll",
               "run": "dotnet /tmp/fq/app/out/app.dll"},
    "go": {"file": "solution.go", "wrapper": None, "extra": {"wrapper.go": GO_WRAPPER},
           "prepare": "cd /tmp/fq && printf 'module sol\\n\\ngo 1.21\\n' > go.mod",
           "compile": "go build -o main .", "run": "/tmp/fq/main"},
}
COMPILED_ENV = ("export HOME=/tmp/fq DOTNET_CLI_HOME=/opt/fq/dotnethome DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1 DOTNET_SKIP_FIRST_TIME_EXPERIENCE=1 "
                "DOTNET_SYSTEM_GLOBALIZATION_INVARIANT=1 GOCACHE=/opt/fq/gocache GOPATH=/opt/fq/gopath GOFLAGS=-mod=mod GOTOOLCHAIN=local "
                "ZIG_GLOBAL_CACHE_DIR=/opt/fq/zigcache ZIG_LOCAL_CACHE_DIR=/tmp/fq/.zig PATH=/opt/dotnet:/opt/jdk/bin:/opt/go/bin:/usr/local/bin:/usr/bin:/bin;")
for _k, _v in COMPILED.items():
    LANGUAGES[_k] = {"runtime": _k, "wrapper": None, "file": "src/" + _v["file"].split("/")[-1], "label": {
        "java": "Java 21", "cpp": "C++17 (g++)", "c": "C17 (gcc)", "csharp": "C# (.NET 8)", "go": "Go"}[_k]}

log = logging.getLogger("forgeiq.runner")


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


    def run_many(self, source: str, stdins: list[str], runtime: str = "python3") -> list[ExecResult]:
        """Python/Node: one call per input. Compiled languages: one /v1/batch call (compile once, run every input)."""
        if runtime not in COMPILED:
            return [self.execute(source, x, runtime) for x in stdins]
        try:
            r = httpx.post(f"{self.url}/v1/batch", headers=self._h(), timeout=90 + 40 * len(stdins),
                           json={"language": runtime, "files": compiled_files(source, runtime), "stdins": stdins, "limits": LIMITS})
        except httpx.HTTPError as e:
            raise RunnerUnavailable(f"{type(e).__name__}: {e}") from e
        if r.status_code == 429:
            raise RunnerBusy("runner at capacity")
        if r.status_code != 200:
            raise RunnerUnavailable(f"runner HTTP {r.status_code}: {r.text[:200]}")
        out = [ExecResult(d["status"], d["stdout"], d["stderr"], d["time_ms"]) for d in r.json()["results"]]
        bad = [x for x in out if x.status == "INFRA_ERROR"]
        if bad:
            raise RunnerUnavailable(bad[0].stderr[:300])
        return out


def compiled_files(source: str, language: str) -> dict[str, str]:
    """The files a compiled-language program is written as (Go keeps the platform's entry point in its own file)."""
    spec = COMPILED[language]
    if language == "go":
        mm = re.search(r"//__FQMARK__(\S+)", source)
        return {spec["file"]: source.split("\n//__FQMARK__")[0] + "\n", "wrapper.go": GO_WRAPPER.replace("__MARK__", mm.group(1) if mm else "")}
    return {spec["file"]: source}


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

    egress_applied: bool | None = None   # whether the last sandbox got the deny-all network policy

    def _box(self, toolchain: bool = False):
        from datetime import timedelta

        from vercel.sandbox import sync as sandbox
        from vercel.sandbox._internal.models import NetworkPolicy, SandboxResources
        st = get_settings()
        kw = {"persistent": False, "execution_time_limit": timedelta(minutes=5),
              "resources": SandboxResources(vcpus=st.sandbox_vcpus_compiled if toolchain else st.sandbox_vcpus)}
        if toolchain:
            if not st.toolchain_snapshot_id:
                raise RunnerUnavailable("The runner image for compiled languages is not configured (TOOLCHAIN_SNAPSHOT_ID).")
            kw.update(source=sandbox.SnapshotSource(snapshot_id=st.toolchain_snapshot_id), region=st.toolchain_region or None)
        if st.sandbox_egress == "deny-all":
            try:
                box = sandbox.create_sandbox(network_policy=NetworkPolicy(mode="deny-all", allow={}), **kw)
                VercelSandboxRunner.egress_applied = True
                return box
            except Exception as e:   # the in-VM empty network namespace still blocks programs; record and continue
                log.warning("sandbox deny-all network policy refused (%s); using the namespace block only", str(e)[:200])
        VercelSandboxRunner.egress_applied = False
        return sandbox.create_sandbox(**kw)

    def _run_compiled(self, source: str, stdins: list[str], language: str) -> list[ExecResult]:
        spec = COMPILED[language]
        cap = LIMITS["output_kb"] * 1024
        files = compiled_files(source, language)
        jail = "unshare --net -- setpriv --reuid=65534 --regid=65534 --clear-groups --no-new-privs"
        out: list[ExecResult] = []
        with self._box(toolchain=True) as box:
            box.run_command("bash", ["-c", "mkdir -p /tmp/fq && " + spec.get("prepare", "true") + " && chmod -R a+rwX /tmp/fq"], sudo=True, check=True, capture_output=True)
            for name, content in files.items():
                box.fs.write_text("/tmp/fq/" + name, content)
            box.run_command("chmod", ["-R", "a+rwX", "/tmp/fq"], sudo=True, check=True, capture_output=True)
            t0 = time.monotonic()
            comp = box.run_command("bash", ["-c", f"{COMPILED_ENV} cd /tmp/fq && {jail} timeout -s KILL 90 bash -c {shlex.quote(spec['compile'])}"],
                                   sudo=True, kill_after=100, capture_output=True)
            if comp.returncode != 0:
                err = ((comp.stderr or b"") + (comp.stdout or b"")).decode("utf-8", "replace")
                err = err.replace("/tmp/fq/", "")[:cap] or "Compilation failed."
                return [ExecResult("RUNTIME_ERROR", "", "Compilation failed:\n" + err, int((time.monotonic() - t0) * 1000)) for _ in stdins]
            # After compiling, the program cannot change its own source or binaries: everything under /tmp/fq becomes
            # read-only for uid 65534 except a scratch directory (used as TMPDIR, which .NET needs).
            box.run_command("bash", ["-c", "chown -R root:root /tmp/fq && chmod -R a-w,a+rX /tmp/fq && mkdir -m 1777 /tmp/fq/scratch"],
                            sudo=True, check=True, capture_output=True)
            heavy = language in ("java", "csharp", "go")
            # .NET maps executable memory through temporary files; give it room (and turn off W^X double mapping).
            extra = ("export DOTNET_EnableWriteXorExecute=0 DOTNET_TieredPGO=0 DOTNET_gcServer=0 TMPDIR=/tmp/fq/scratch "
                     "DOTNET_CLI_HOME=/tmp/fq/scratch;" if language == "csharp" else "export TMPDIR=/tmp/fq/scratch;")
            cmd = (f"{COMPILED_ENV} {extra} ulimit -t {LIMITS['cpu_s'] * (4 if heavy else 1)}; ulimit -u {512 if heavy else 96}; "
                   f"ulimit -f {262144 if language == 'csharp' else 512}; ulimit -c 0; "
                   f"exec {jail} timeout -s KILL {LIMITS['wall_s'] * (3 if heavy else 1)} {spec['run']}")
            retries = TIMEOUT_RETRIES
            for stdin in stdins:
              for attempt in (0, 1):
                t1 = time.monotonic()
                r = box.run_command("bash", ["-c", cmd], sudo=True, input=stdin.encode(), kill_after=LIMITS["wall_s"] * 3 + 10, capture_output=True)
                so, se, rc = (r.stdout or b"").decode("utf-8", "replace"), (r.stderr or b"").decode("utf-8", "replace"), r.returncode
                if rc != 0 and se.lstrip().startswith(("unshare:", "setpriv:", "bash:", "timeout:")):
                    raise RunnerUnavailable(f"sandbox setup failed: {se[:200]}")
                status = ("OK" if rc == 0 else "TIMEOUT" if rc in (124, 137, 152, -9, -24) else "OUTPUT_LIMIT" if rc in (153, -25) else "RUNTIME_ERROR")
                if status == "TIMEOUT" and attempt == 0 and retries > 0:
                    retries -= 1
                    continue
                if len(so) > cap or len(se) > cap:
                    status, so, se = "OUTPUT_LIMIT", so[:cap], se[:cap]
                out.append(ExecResult(status, so, se, int((time.monotonic() - t1) * 1000)))
                break
        return out

    def run_many(self, source: str, stdins: list[str], runtime: str = "python3") -> list[ExecResult]:
        if runtime in COMPILED:
            try:
                return self._run_compiled(source, stdins, runtime)
            except RunnerUnavailable:
                raise
            except Exception as e:
                msg = f"{type(e).__name__}: {str(e)[:300]}"
                if "429" in msg or "rate limit" in msg.lower() or "too many" in msg.lower() or "concurrency" in msg.lower():
                    raise RunnerBusy(msg) from e
                raise RunnerUnavailable(msg) from e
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
                retries = TIMEOUT_RETRIES
                for stdin in stdins:
                  for attempt in (0, 1):
                    t0 = time.monotonic()
                    r = box.run_command("bash", ["-c", cmd], sudo=True, input=stdin.encode(), kill_after=LIMITS["wall_s"] + 6,
                                        capture_output=True)
                    so, se = (r.stdout or b"").decode("utf-8", "replace"), (r.stderr or b"").decode("utf-8", "replace")
                    rc = r.returncode
                    if rc != 0 and se.lstrip().startswith(("unshare:", "setpriv:", "bash:", "timeout:")):
                        raise RunnerUnavailable(f"sandbox setup failed: {se[:200]}")
                    status = ("OK" if rc == 0 else "TIMEOUT" if rc in (124, 137, 152, -9, -24) else
                              "OUTPUT_LIMIT" if rc in (153, -25) else "RUNTIME_ERROR")
                    if status == "TIMEOUT" and attempt == 0 and retries > 0:
                        retries -= 1
                        continue
                    if len(so) > cap or len(se) > cap:
                        status, so, se = "OUTPUT_LIMIT", so[:cap], se[:cap]
                    out.append(ExecResult(status, so, se, int((time.monotonic() - t0) * 1000)))
                    break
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
                 "try:\n    open(__file__, 'a').write('#'); ro = 'WRITABLE'\nexcept OSError:\n    ro = 'READONLY'\n"
                 "mode = sys.stdin.read().strip()\n"
                 "if mode == 'loop':\n    while True: pass\n"
                 "print(os.getuid(), net, platform.python_version(), ro)\n")
        try:
            info, loop = self.run_many(probe, ["info", "loop"])
            uid, net, ver, ro = (info.stdout.split() + ["?", "?", "?", "?"])[:4]
            checks = {"executes": info.status == "OK", "non_root": uid == "65534", "no_network": net == "BLOCKED",
                      "time_limit": loop.status == "TIMEOUT", "source_read_only": ro == "READONLY", "fresh_microvm_per_run": True}
            rep = {"ready": all(checks.values()), "kind": self.name, "checks": checks, "runtime_label": f"Python {ver}",
                   "isolation": "vercel-sandbox microVM" + (" (egress deny-all)" if VercelSandboxRunner.egress_applied else "") + " + netns + uid 65534 + rlimits + read-only source",
                   "vcpus": get_settings().sandbox_vcpus,
                   "detail": {} if all(checks.values()) else {"info": info.stdout[:200] + info.stderr[:200], "loop": loop.status}}
        except RunnerUnavailable as e:
            rep = {"ready": False, "kind": self.name, "reason": str(e)}
        c["report"], c["at"] = rep, time.time()
        return rep


_override = None


def with_request_context(fn):
    """Wrap fn for a worker thread. On Vercel the sandbox signs in with the OIDC token from the current request's
    headers, which live in a context variable that new threads do not inherit; this hands them over."""
    try:
        from vercel.headers import get_headers, set_headers
    except ImportError:   # not on Vercel's SDK (local runner): nothing to carry
        return fn
    h = get_headers()

    def run(*a, **k):
        set_headers(h)
        return fn(*a, **k)
    return run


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


def strict_equal(a, b, numbers_by_value: bool = False) -> bool:
    """Strict JSON comparison: no type coercion, no prose, no substring matching. With numbers_by_value (used for C,
    whose JSON library prints large integers as 1e+15) a number matches any number of the same value; strings,
    booleans and numbers still never mix."""
    num = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool)
    if numbers_by_value and num(a) and num(b):
        return a == b
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(strict_equal(a[k], b[k], numbers_by_value) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(strict_equal(x, y, numbers_by_value) for x, y in zip(a, b))
    return a == b


def _program(code: str, marker: str, language: str) -> tuple[str, str]:
    if language in COMPILED:   # the runner adds the entry point (and Go's separate wrapper file) with this marker
        return code + (COMPILED[language]["wrapper"] or "").replace("__MARK__", marker) + f"\n//__FQMARK__{marker}\n" * (language == "go"), language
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
    return [_judge(res, marker, e, language) for res, (_, e) in zip(results, pairs)]


def run_one(runner, code: str, test_input, expected, language: str = "python") -> dict:
    """Execute one test. Only the candidate code, public wrapper and THIS input reach the sandbox.
    The expected value never leaves the trusted backend."""
    marker = f"<<FQ:{secrets.token_hex(8)}>>"
    src, runtime = _program(code, marker, language)
    res = runner.execute(src, json.dumps(test_input)) if runtime == "python3" else runner.execute(src, json.dumps(test_input), runtime)
    return _judge(res, marker, expected, language)


def _judge(res: ExecResult, marker: str, expected, language: str = "python") -> dict:
    user_out, actual, outcome = res.stdout, None, None
    if res.status == "OK":
        idx = res.stdout.rfind("\n" + marker)
        if idx < 0:
            outcome = "INVALID_OUTPUT"
        else:
            user_out = res.stdout[:idx]
            try:
                actual = json.loads(res.stdout[idx + 1 + len(marker):].strip())
                outcome = "PASS" if strict_equal(actual, expected, numbers_by_value=language == "c") else "FAIL"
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
