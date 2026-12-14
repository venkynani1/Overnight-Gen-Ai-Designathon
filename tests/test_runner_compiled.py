"""Self-hosted runner (Hexaware production path): compiled languages run through /v1/batch with the same commands as
the Vercel Sandbox path, real toolchains, and the isolation checks. Skipped where the toolchains or root are missing."""
import json
import os
import shutil
import socket
import subprocess
import sys
import time

import pytest
from conftest import ROOT
from forgeiq import languages
from forgeiq import runner as api_runner
from forgeiq.runner import ForgeRunner, run_batch

sys.path.insert(0, str(ROOT / "services" / "runner"))
import compiled  # noqa: E402

TOKEN = "t" * 40


def test_runner_table_matches_the_api_table():
    for k, spec in api_runner.COMPILED.items():
        mine = compiled.COMPILED[k]
        for key in ("file", "compile", "run", "prepare"):
            assert spec.get(key) == mine.get(key), (k, key)
    assert compiled.ENV.split("PATH=")[0] == api_runner.COMPILED_ENV.split("PATH=")[0]


@pytest.fixture(scope="module")
def runner_url(tmp_path_factory):
    if os.geteuid() != 0 or not shutil.which("unshare"):
        pytest.skip("needs root and unshare")
    jobs = tmp_path_factory.mktemp("jobs")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {**os.environ, "RUNNER_AUTH_TOKEN": TOKEN, "RUNNER_JOBS_DIR": str(jobs), "RUNNER_MAX_CONCURRENCY": "2",
           "RUNNER_HIDE_DIRS": "/home:/root:/mnt:/srv:/media:/var/log:/run:" + str(jobs.parent)}
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", "runner_app:app", "--port", str(port)],
                         cwd=ROOT / "services" / "runner", env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            break
        except OSError:
            time.sleep(0.2)
    yield url
    p.terminate()
    p.wait()


def _pairs():
    doc = json.loads((ROOT / "fixtures" / "challenges" / "payment-settlement.json").read_text())
    return [(t["input"], t["expected"]) for t in doc["tests"] if t.get("suite", "BUILD") == "BUILD"][:4]


@pytest.mark.parametrize("lang", ["c", "cpp", "java", "go"])
def test_reference_solution_passes_through_the_self_hosted_runner(runner_url, lang):
    if not compiled.available().get(lang):
        pytest.skip(f"{lang} toolchain not installed here")
    code = languages.REFERENCE[(lang, "payment-settlement")]
    res = run_batch(ForgeRunner(runner_url, TOKEN), code, _pairs(), lang)
    assert [r["outcome"] for r in res] == ["PASS"] * len(res), res[0]


def test_compiled_program_is_isolated(runner_url):
    if not compiled.available().get("c"):
        pytest.skip("gcc not installed here")
    src = r"""
#include <stdio.h>
#include <unistd.h>
#include <sys/socket.h>
#include <netinet/in.h>
#include <arpa/inet.h>
int main(void){
  FILE *f = fopen("/tmp/fq/main.c", "a"); printf("src_writable=%d\n", f != NULL);
  FILE *g = fopen("/tmp/fq/scratch/x", "w"); printf("scratch_writable=%d\n", g != NULL);
  printf("uid=%d\n", (int)getuid());
  int s = socket(AF_INET, SOCK_STREAM, 0); struct sockaddr_in a = {0}; a.sin_family = AF_INET; a.sin_port = htons(53);
  inet_pton(AF_INET, "1.1.1.1", &a.sin_addr); printf("net=%d\n", connect(s, (struct sockaddr*)&a, sizeof a) == 0);
  FILE *h = fopen("/opt/fq/poison", "w"); if (h) { fputs("x", h); fclose(h); }
  return 0; }
"""
    out = ForgeRunner(runner_url, TOKEN).run_many(src, [""], "c")[0]
    assert out.status == "OK", out.stderr
    assert "src_writable=0" in out.stdout and "scratch_writable=1" in out.stdout and "net=0" in out.stdout
    assert not os.path.exists(compiled.FQ_DIR + "/poison")   # shared caches are an overlay: a job's writes vanish
    uid = int(out.stdout.split("uid=")[1].split()[0])
    assert uid >= 20001


def test_compile_error_and_timeout(runner_url):
    if not compiled.available().get("c"):
        pytest.skip("gcc not installed here")
    r = ForgeRunner(runner_url, TOKEN)
    bad = r.run_many("int main(void){ return x; }", ["", ""], "c")
    assert [b.status for b in bad] == ["RUNTIME_ERROR"] * 2 and "Compilation failed" in bad[0].stderr
    spin = r.run_many("int main(void){ for(;;); }", [""], "c")
    assert spin[0].status == "TIMEOUT"
