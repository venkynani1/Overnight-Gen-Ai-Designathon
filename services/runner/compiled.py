"""Compiled languages for the self-hosted runner: Java 21, C17, C++17, C# (.NET 8), Go.

Same commands, limits and controls as the Vercel Sandbox path in services/api/forgeiq/runner.py (a test keeps the two
tables identical). Each request is one solution and many test inputs: compile once, then run every input.

Per step, in fresh namespaces (mount, net, pid, ipc, uts):
  * the job directory is bind-mounted at /tmp/fq, the path the commands expect
  * /opt/fq (shared caches) is an overlay, so a job's writes there are thrown away with the job
  * host directories (including other jobs) are hidden under empty tmpfs; there are no network interfaces
  * the program runs as a per-slot unprivileged uid with no-new-privs and no capabilities
  * after compiling, the job directory is made read-only except a scratch directory
  * CPU, process, file-size and wall-clock limits; output read up to a cap
"""
from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import time
import uuid

TOOLCHAIN_PATH = os.environ.get("RUNNER_TOOLCHAIN_PATH",
                                "/opt/dotnet:/opt/jdk/bin:/opt/go/bin:/usr/local/go/bin:/usr/local/bin:/usr/bin:/bin")
FQ_DIR = os.environ.get("RUNNER_FQ_DIR", "/opt/fq")

# Keep identical to COMPILED in services/api/forgeiq/runner.py (tests/test_runner_compiled.py checks this).
COMPILED = {
    "java": {"file": "Main.java",
             "compile": "javac -encoding UTF-8 -cp /opt/fq/java/json.jar -d out Main.java",
             "run": "java -Xshare:auto -XX:+UseSerialGC -XX:TieredStopAtLevel=1 -XX:ActiveProcessorCount=1 -Xss8m -Xmx192m -cp /tmp/fq/out:/opt/fq/java/json.jar Main"},
    "cpp": {"file": "main.cpp", "compile": "g++ -O2 -std=c++17 -I/opt/fq/include main.cpp -o main", "run": "/tmp/fq/main"},
    "c": {"file": "main.c", "compile": "gcc -O2 -std=c17 -I/opt/fq/cjson main.c /opt/fq/cjson/cJSON.o -lm -o main", "run": "/tmp/fq/main"},
    "csharp": {"file": "app/Program.cs", "prepare": "cp -r /opt/fq/cs/app /tmp/fq/ && rm -rf /tmp/fq/app/Program.cs /tmp/fq/app/out /tmp/fq/app/obj/Release",
               "compile": "cd app && dotnet build -c Release -o out --no-restore -nologo -v q -p:UseAppHost=false -p:TreatWarningsAsErrors=false "
                          "> /tmp/fq/build.log 2>&1; rc=$?; grep -E ': error ' /tmp/fq/build.log | sed 's# \\[/tmp/fq/app/app.csproj\\]##' | sort -u >&2; "
                          "test $rc -eq 0 && test -f out/app.dll",
               "run": "dotnet /tmp/fq/app/out/app.dll"},
    "go": {"file": "solution.go", "prepare": "cd /tmp/fq && printf 'module sol\\n\\ngo 1.21\\n' > go.mod",
           "compile": "go build -o main .", "run": "/tmp/fq/main"},
}
HEAVY = {"java", "csharp", "go"}
ENV = ("export HOME=/tmp/fq DOTNET_CLI_HOME=/opt/fq/dotnethome DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1 DOTNET_SKIP_FIRST_TIME_EXPERIENCE=1 "
       "DOTNET_SYSTEM_GLOBALIZATION_INVARIANT=1 GOCACHE=/opt/fq/gocache GOPATH=/opt/fq/gopath GOFLAGS=-mod=mod GOTOOLCHAIN=local "
       f"ZIG_GLOBAL_CACHE_DIR=/opt/fq/zigcache ZIG_LOCAL_CACHE_DIR=/tmp/fq/.zig PATH={TOOLCHAIN_PATH};")

# Runs as root inside the new namespaces, sets up the view of the filesystem, then drops to the unprivileged uid.
STEP_SH = r"""
set -e
mount --make-rprivate /
mkdir -p "$WORK/up" "$WORK/wk"
if [ -d "$FQ" ] && mount -t overlay overlay -o "lowerdir=$FQ,upperdir=$WORK/up,workdir=$WORK/wk" "$FQ" 2>/dev/null; then :;
elif [ -d "$FQ" ]; then mount --bind "$FQ" "$FQ" && mount -o remount,ro,bind "$FQ"; fi
mkdir -p "$WORK/t"
mount -t tmpfs -o size=64m,mode=1777,nosuid,nodev tmpfs "$WORK/t"
mkdir -p "$WORK/t/fq"
mount --bind "$JOB" "$WORK/t/fq"
mount --move "$WORK/t" /tmp
for d in $HIDE; do [ -d "$d" ] && [ "$d" != /tmp ] && mount -t tmpfs -o size=1m,mode=755,nosuid,nodev tmpfs "$d"; done
mount -t proc proc /proc
cd /tmp/fq
set +e
eval "$LIMITS"
exec setpriv --reuid="$RUID" --regid="$RUID" --clear-groups --no-new-privs --bounding-set=-all --inh-caps=-all \
  timeout -s KILL "$WALL" bash -c "$CMD"
"""


def _step(job: str, work: str, cmd: str, limits: str, wall: int, uid: int, hide: list[str], stdin: str, cap: int) -> tuple[int, str, str, int]:
    out_p, err_p = os.path.join(work, "out-" + uuid.uuid4().hex), os.path.join(work, "err-" + uuid.uuid4().hex)
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8", "JOB": job, "WORK": work, "FQ": FQ_DIR,
           "HIDE": " ".join(hide), "LIMITS": limits, "RUID": str(uid), "WALL": str(wall), "CMD": f"{ENV} {cmd}"}
    t0 = time.monotonic()
    with open(out_p, "wb") as fo, open(err_p, "wb") as fe:
        p = subprocess.Popen(["unshare", "--net", "--pid", "--fork", "--mount", "--ipc", "--uts", "--kill-child", "/bin/sh", "-c", STEP_SH],
                             stdin=subprocess.PIPE, stdout=fo, stderr=fe, env=env, start_new_session=True)
        try:
            p.communicate(input=stdin.encode(), timeout=wall + 15)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
    ms = int((time.monotonic() - t0) * 1000)

    def read(path):
        with open(path, "rb") as f:
            data = f.read(cap + 1)
        os.remove(path)
        return data.decode("utf-8", "replace")
    return p.returncode, read(out_p), read(err_p), ms


def run_batch(language: str, files: dict[str, str], stdins: list[str], lim: dict, jobs_dir: str, hide: list[str], uid: int) -> list[dict]:
    spec = COMPILED[language]
    cap = lim["output_kb"] * 1024
    jid = uuid.uuid4().hex
    job, work = os.path.join(jobs_dir, jid), os.path.join(jobs_dir, jid + "-w")
    os.makedirs(job, mode=0o777)
    os.makedirs(work, mode=0o700)
    os.chmod(job, 0o777)
    try:
        for name, content in files.items():
            if name.startswith("/") or ".." in name.split("/"):
                raise ValueError("bad file name")
        if spec.get("prepare"):
            rc, so, se, _ = _step(job, work, spec["prepare"], "", 60, uid, hide, "", cap)
            if rc != 0:
                return [{"status": "INFRA_ERROR", "stdout": "", "stderr": "prepare failed: " + se[-300:], "time_ms": 0} for _ in stdins]
        for name, content in files.items():
            path = os.path.join(job, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as f:
                f.write(content)
        subprocess.run(["chmod", "-R", "a+rwX", job], check=True)
        rc, so, se, ms = _step(job, work, spec["compile"], "ulimit -u 4096; ulimit -c 0;", 90, uid, hide, "", cap)
        if rc != 0:
            err = (se + so).replace("/tmp/fq/", "")[:cap] or "Compilation failed."
            return [{"status": "RUNTIME_ERROR", "stdout": "", "stderr": "Compilation failed:\n" + err, "time_ms": ms} for _ in stdins]
        # The program cannot change its own source or binaries: read-only except a scratch directory (TMPDIR).
        subprocess.run(["chown", "-R", "0:0", job], check=True)
        subprocess.run(["chmod", "-R", "a-w,a+rX", job], check=True)
        os.mkdir(os.path.join(job, "scratch"))
        os.chmod(os.path.join(job, "scratch"), 0o1777)
        heavy = language in HEAVY
        extra = ("export DOTNET_EnableWriteXorExecute=0 DOTNET_TieredPGO=0 DOTNET_gcServer=0 TMPDIR=/tmp/fq/scratch "
                 "DOTNET_CLI_HOME=/tmp/fq/scratch;" if language == "csharp" else "export TMPDIR=/tmp/fq/scratch;")
        limits = (f"ulimit -t {lim['cpu_s'] * (4 if heavy else 1)}; ulimit -u {512 if heavy else 96}; "
                  f"ulimit -f {262144 if language == 'csharp' else 512}; ulimit -c 0;")
        wall = lim["wall_s"] * (3 if heavy else 1)
        out, retries = [], 2
        for stdin in stdins:
            for attempt in (0, 1):
                rc, so, se, ms = _step(job, work, f"{extra} exec {spec['run']}", limits, wall, uid, hide, stdin, cap)
                if rc != 0 and se.lstrip().startswith(("unshare:", "setpriv:", "mount:", "sh:")):
                    return [{"status": "INFRA_ERROR", "stdout": "", "stderr": "sandbox setup failed: " + se[:300], "time_ms": 0} for _ in stdins]
                status = ("OK" if rc == 0 else "TIMEOUT" if rc in (124, 137, 152, -9, -24) else
                          "OUTPUT_LIMIT" if rc in (153, -25) else "RUNTIME_ERROR")
                if status == "TIMEOUT" and attempt == 0 and retries > 0:
                    retries -= 1
                    continue
                if len(so) > cap or len(se) > cap:
                    status, so, se = "OUTPUT_LIMIT", so[:cap], se[:cap]
                out.append({"status": status, "stdout": so, "stderr": se, "time_ms": ms})
                break
        return out
    finally:
        subprocess.run(["chmod", "-R", "u+w", job], check=False)
        shutil.rmtree(job, ignore_errors=True)
        shutil.rmtree(work, ignore_errors=True)


def available() -> dict:
    """Which compiled languages this runner image has toolchains for."""
    def has(*paths):
        return all(os.path.exists(p) for p in paths)
    path = TOOLCHAIN_PATH.split(":")
    def which(b):
        return shutil.which(b, path=":".join(path)) is not None
    return {"java": which("javac") and has(f"{FQ_DIR}/java/json.jar"),
            "cpp": which("g++") and has(f"{FQ_DIR}/include/nlohmann/json.hpp"),
            "c": which("gcc") and has(f"{FQ_DIR}/cjson/cJSON.o"),
            "csharp": which("dotnet") and has(f"{FQ_DIR}/cs/app/obj"),
            "go": which("go")}


def shlex_join(parts):   # small helper kept for callers that log the command
    return " ".join(shlex.quote(p) for p in parts)
