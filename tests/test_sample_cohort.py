"""The five SYNTHETIC sample histories for Support Ticket Routing: every stored outcome is what the real runner
produces, the planted defect is the platform's own, and when attached to a real assessment they stay out of every
real figure (counts, dashboard, analytics, similarity, hiring decisions)."""
import json

from sqlalchemy import select

from conftest import ROOT
from forgeiq import models as m
from forgeiq import mutation
from forgeiq.db import session_scope
from forgeiq.runner import get_runner, run_one
from forgeiq.seed import SYNTHETIC_FIXTURE, seed_synthetic

DOC = json.loads((ROOT / "services" / "api" / "fixtures" / "sessions" / SYNTHETIC_FIXTURE).read_text())
CH = json.loads((ROOT / "services" / "api" / "fixtures" / "challenges" / "ticket-routing.json").read_text())


def _fails(code, suite, public_only=False):
    r = get_runner()
    return [t["key"] for t in CH["tests"] if t["suite"] == suite and (not public_only or t["visibility"] == "PUBLIC")
            and run_one(r, code, t["input"], t["expected"])["outcome"] != "PASS"]


def test_sample_histories_match_real_execution_and_the_real_bug_planter():
    assert DOC["challenge_slug"] == "ticket-routing" and len(DOC["candidates"]) == 5
    offered = [mu for _, _, mu in mutation.auto_candidates(DOC["code"]["V_FULL"], 7)]
    assert DOC["mutation"]["code"] in offered and _fails(DOC["mutation"]["code"], "DEBUG") == DOC["mutated_fails"]
    assert "D1" in _fails(DOC["mutation"]["code"], "DEBUG", True)
    cache = {}
    for c in DOC["candidates"]:
        code, stage = CH["starter_code"], "BUILD"
        for st in c["steps"]:
            if (st["type"] == "prompt" and st["apply"]) or st["type"] == "manual":
                code = DOC["code"][st["code"]]
            elif st["type"] == "debug_start":
                code, stage = DOC["mutation"]["code"], "DEBUG"
            elif st["type"] == "run":
                key = (code, stage, st["kind"] == "PUBLIC")
                cache[key] = cache.get(key) or _fails(code, stage, st["kind"] == "PUBLIC") or ["<none>"]
                assert cache[key] == (st["fails"] or ["<none>"]), (c["id"], st)
            elif st["type"] in ("submit", "expire"):
                assert _fails(code, stage) == st["final_fails"], c["id"]


def test_sample_histories_attach_to_a_real_assessment_and_stay_out_of_real_figures(admin):
    with session_scope() as db:   # a real (LIVE) assessment on the same problem, as on the hosted platform
        org = db.execute(select(m.Organization).where(m.Organization.name == "ForgeIQ Demo Org")).scalar_one()
        ch = db.execute(select(m.Challenge).where(m.Challenge.slug == "ticket-routing")).scalar_one()
        cv = [v for v in ch.versions if v.status == "PUBLISHED"][-1]
        a = m.Assessment(org_id=org.id, challenge_version_id=cv.id, title="Support Ticket Routing", provider="aicredits", model_id="x",
                         mode="LIVE", token_budget=60000, time_limit_s=2700, warn_thresholds=[0.7, 0.9], prompt_limit=50)
        db.add(a)
        db.flush()
        aid = a.id
    before = admin.get("/api/admin/overview").json()["stats"]
    with session_scope() as db:
        org = db.execute(select(m.Organization).where(m.Organization.name == "ForgeIQ Demo Org")).scalar_one()
        got = seed_synthetic(db, org)
        assert got is not None and got.id == aid and not got.is_synthetic
    with session_scope() as db:
        org = db.execute(select(m.Organization).where(m.Organization.name == "ForgeIQ Demo Org")).scalar_one()
        assert seed_synthetic(db, org) is None, "running it twice adds nothing"
        sample = db.execute(select(m.Session).where(m.Session.assessment_id == aid, m.Session.mode == "SYNTHETIC")).scalars().all()
        assert len(sample) == 5 and all(s.status == "COMPLETED" for s in sample)
    row = next(x for x in admin.get("/api/assessments").json() if x["id"] == aid)
    assert row["sessions"] == 0 and row["sample_sessions"] == 5 and row["status_counts"] == {}
    d = admin.get(f"/api/assessments/{aid}").json()
    samples = [r for r in d["rows"] if r["is_synthetic"]]
    assert len(samples) == 5 and all(r["total"] is not None for r in samples)
    by = {r["candidate"].split(" ")[0]: r for r in samples}
    assert by["SYN-A"]["scores"]["PROMPT_IMPROVEMENT"] == 10 and by["SYN-A"]["scores"]["TEST_CASES"] == 30   # first pass + note
    assert by["SYN-C"]["scores"]["DEBUG_TEST_CASES"] == 0 and by["SYN-C"]["scores"]["TEST_CASES"] < 30         # never reached debug
    assert 0 < by["SYN-D"]["scores"]["DEBUG_TEST_CASES"] < 20                                                  # hid the defect only
    r = admin.patch(f"/api/sessions/{samples[0]['session_id']}/decision", {"decision": "HIRED"})
    assert r.status_code == 409
    after = admin.get("/api/admin/overview").json()["stats"]
    assert after["candidates_scored"] == before["candidates_scored"] and after["candidates_invited"] == before["candidates_invited"]
    sim = admin.get(f"/api/assessments/{aid}/similarity").json()
    assert "SYN-" not in json.dumps(sim)
