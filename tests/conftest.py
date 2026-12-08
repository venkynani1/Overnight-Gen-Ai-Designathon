"""Test harness. Uses a dedicated PostgreSQL database, the REAL isolated runner service,
inline (eager) jobs and the visibly-labelled replay assistant. Requires the runner to be up."""
import os
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "api"))


def _dotenv():
    out = {}
    p = ROOT / "services" / "api" / ".env"
    if p.exists():
        for line in p.read_text().splitlines():
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                out[k] = v
    return out


_env = _dotenv()
os.environ.update({
    "DATABASE_URL": os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://forgeiq:forgeiq_dev@127.0.0.1:5433/forgeiq_test"),
    "TASKS_EAGER": "true", "AI_MODE": "replay", "DEMO_MODE": "true",
    "RUNNER_KIND": "forge", "RUNNER_URL": os.environ.get("RUNNER_URL", _env.get("RUNNER_URL", "http://127.0.0.1:8101")),
    "RUNNER_AUTH_TOKEN": os.environ.get("RUNNER_AUTH_TOKEN", _env.get("RUNNER_AUTH_TOKEN", "")),
    "SEED_ADMIN_PASSWORD": "test-admin-pw-1", "APP_SECRET": "test-app-secret-not-for-production", "ENABLE_EVALUATOR_ROLE": "true", "SEED_CANDIDATE_PASSWORD": "test-cand-pw-1", "SEED_EVALUATOR_PASSWORD": "test-eval-pw-1",
})

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from forgeiq import models as m  # noqa: E402
from forgeiq import providers, runner  # noqa: E402
from forgeiq.api import app  # noqa: E402
from forgeiq.db import Base, engine, session_scope  # noqa: E402
from forgeiq.seed import seed_core, seed_synthetic  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def database():
    ready = runner.get_runner().validate()
    if not ready.get("ready"):
        pytest.exit(f"The isolated runner must be running for this suite: {ready}", returncode=2)
    Base.metadata.drop_all(engine())
    Base.metadata.create_all(engine())
    with session_scope() as db:
        org = seed_core(db)
        seed_synthetic(db, org, "synthetic_cohort.json")
    yield


@pytest.fixture(autouse=True)
def clean_state():
    with session_scope() as db:
        db.execute(text("DELETE FROM rate_buckets"))
    providers.set_provider_override(None)
    runner.set_runner_override(None)
    yield
    providers.set_provider_override(None)
    runner.set_runner_override(None)


class Api:
    def __init__(self, email=None, password=None):
        self.c = TestClient(app)
        self.csrf = ""
        if email:
            r = self.c.post("/api/auth/login", json={"email": email, "password": password})
            assert r.status_code == 200, r.text
            self.csrf = r.json()["csrf_token"]

    def join(self, token):
        r = self.c.post("/api/auth/join", json={"token": token})
        assert r.status_code == 200, r.text
        self.csrf = r.json()["csrf_token"]
        return r.json()["session_id"]

    def get(self, url, **kw):
        return self.c.get(url, **kw)

    def post(self, url, json=None, **kw):
        return self.c.post(url, json=json if json is not None else {}, headers={"x-csrf-token": self.csrf}, **kw)

    def put(self, url, json=None):
        return self.c.put(url, json=json, headers={"x-csrf-token": self.csrf})

    def patch(self, url, json=None):
        return self.c.patch(url, json=json, headers={"x-csrf-token": self.csrf})

    def delete(self, url, json=None):
        return self.c.request("DELETE", url, json=json, headers={"x-csrf-token": self.csrf})


@pytest.fixture
def admin():
    return Api("admin@forgeiq.demo", "test-admin-pw-1")


@pytest.fixture
def evaluator():
    return Api("evaluator@forgeiq.demo", "test-eval-pw-1")


_n = [0]


def launch(admin, slug="payment-settlement", budget=15000, n=1, time_limit_s=2700, warn=(0.7, 0.9), prompts=50):
    """Admin launches an assessment; returns (assessment_id, [(Api, session_id)])."""
    vid = next(c for c in admin.get("/api/challenges").json() if c["slug"] == slug)["versions"][-1]["id"]
    _n[0] += 1
    emails = [f"cand{_n[0]}-{i}@test.invalid" for i in range(n)]
    r = admin.post("/api/assessments", {"title": f"Test assessment {_n[0]}", "challenge_version_id": vid, "token_budget": budget,
                                        "time_limit_s": time_limit_s, "warn_thresholds": list(warn), "candidate_emails": emails, "prompt_limit": prompts})
    assert r.status_code == 200, r.text
    out = []
    for s in sorted(r.json()["sessions"], key=lambda s: s["email"]):
        api = Api()
        sid = api.join(s["join_token"])
        assert sid == s["session_id"]
        out.append((api, sid))
    return r.json()["id"], out


def started(admin, **kw):
    aid, [(cand, sid)] = launch(admin, **kw)
    r = cand.post(f"/api/sessions/{sid}/start")
    assert r.status_code == 200, r.text
    return aid, cand, sid


def ask(cand, sid, text, key=None):
    _n[0] += 1
    return cand.post(f"/api/sessions/{sid}/ai/requests", {"text": text, "idempotency_key": key or f"key-{_n[0]:06d}"})


def apply_last(cand, sid):
    st = cand.get(f"/api/sessions/{sid}").json()
    msg = [x for x in cand.get(f"/api/sessions/{sid}/messages").json() if x["role"] == "assistant" and x["code_artifact"]][-1]
    r = cand.post(f"/api/sessions/{sid}/apply", {"message_id": msg["id"], "expected_revision": st["code_revision"]})
    assert r.status_code == 200, r.text
    return r.json()


class FixedCode(providers.ReplayProvider):
    """Labelled fake adapter for deterministic tests: the 'assistant' proposes exactly the given code."""

    def __init__(self, code):
        super().__init__()
        self.code = code

    def stream_completion(self, system, messages, max_tokens, meta=None):
        yield {"type": "delta", "text": "Fixture suggestion.\n\n```\n" + self.code + "\n```\n"}
        yield {"type": "final", "request_id": "fixture", "stop_reason": "end_turn", "usage": {"input_tokens": 50, "output_tokens": 50}}


class _Ok:
    status_code = 200


def save(cand, sid, code):
    """Put code into the session the way the v2 rules allow: BUILD = apply a generated artifact (uses one prompt);
    DEBUG = manual save."""
    st = cand.get(f"/api/sessions/{sid}").json()
    if st["stage"] == "DEBUG":
        return cand.put(f"/api/sessions/{sid}/code", {"content": code, "expected_revision": st["code_revision"]})
    prev = providers._override
    providers.set_provider_override(FixedCode(code))
    try:
        r = ask(cand, sid, "Use the fixture code.")
        assert r.status_code == 200 and r.json()["state"] == "COMPLETED", r.text
        apply_last(cand, sid)
    finally:
        providers.set_provider_override(prev)
    return _Ok()


def to_debug(cand, sid):
    save(cand, sid, reference())
    assert run(cand, sid, "CHECK")["all_passed"]
    st = cand.post(f"/api/sessions/{sid}/debug/start").json()
    assert st["stage"] == "DEBUG", st
    return st


def run(cand, sid, kind):
    r = cand.post(f"/api/sessions/{sid}/runs", {"kind": kind})
    assert r.status_code == 200, r.text
    return cand.get(f"/api/sessions/{sid}/runs/{r.json()['id']}").json()


def reference(slug="payment-settlement"):
    import json
    return json.loads((ROOT / "fixtures" / "challenges" / f"{slug}.json").read_text())["reference_code"]


VAGUE = "Write solve(payload) that sums settled events up to the cutoff and returns net_paise, count and transaction_ids."
REFINE = ("P1 fails: T1 is duplicated and counted twice. Count each transaction_id once and sort transaction_ids "
          "lexicographically; keep the cutoff rule unchanged. Verify against P1.")
DEBUG_FIX = ("D1 fails: the event settled exactly at the cutoff is excluded. Only fix the cutoff comparison so "
             "settled_at_s == cutoff_s is included; keep the dedup and sorting. Check D2 still passes.")
