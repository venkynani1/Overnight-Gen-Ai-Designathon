"""Change password, forgot/reset password, automatic recovery of stuck runs, rubric calibration check."""
from datetime import timedelta

from conftest import Api, started
from forgeiq import accounts, auth, tasks
from forgeiq import models as m
from forgeiq.db import session_scope


def _user(email, pw="Start-pass-1"):
    with session_scope() as db:
        org = db.query(m.Organization).first()
        u = db.query(m.User).filter_by(email=email).one_or_none()
        if u is None:
            u = m.User(org_id=org.id, email=email, display_name="Account Test", role="ADMIN")
            db.add(u)
        u.password_hash = auth.hash_password(pw)
        db.flush()
        return u.id


def test_change_password_signs_out_other_devices():
    _user("acct-change@test.invalid")
    a, b = Api("acct-change@test.invalid", "Start-pass-1"), Api("acct-change@test.invalid", "Start-pass-1")
    assert a.post("/api/auth/change-password", {"current_password": "wrong", "new_password": "Better-pass-2"}).status_code == 400
    assert a.post("/api/auth/change-password", {"current_password": "Start-pass-1", "new_password": "weak"}).status_code == 422
    r = a.post("/api/auth/change-password", {"current_password": "Start-pass-1", "new_password": "Better-pass-2"})
    assert r.status_code == 200, r.text
    assert a.get("/api/auth/me").status_code == 200          # this device stays signed in
    assert b.get("/api/auth/me").status_code == 401          # the other device is signed out
    assert Api().c.post("/api/auth/login", json={"email": "acct-change@test.invalid", "password": "Start-pass-1"}).status_code == 401
    Api("acct-change@test.invalid", "Better-pass-2")


def test_forgot_and_reset_link_is_single_use_and_does_not_reveal_accounts():
    uid = _user("acct-reset@test.invalid")
    anon = Api()
    known = anon.c.post("/api/auth/forgot-password", json={"email": "acct-reset@test.invalid"})
    unknown = anon.c.post("/api/auth/forgot-password", json={"email": "nobody@test.invalid"})
    assert known.status_code == unknown.status_code == 200 and known.json() == unknown.json()
    with session_scope() as db:
        tok = accounts.make_token(db.get(m.User, uid))
    assert anon.c.post("/api/auth/reset-password", json={"token": tok + "x", "new_password": "Reset-pass-3"}).status_code == 400
    assert anon.c.post("/api/auth/reset-password", json={"token": tok, "new_password": "Reset-pass-3"}).status_code == 200
    assert anon.c.post("/api/auth/reset-password", json={"token": tok, "new_password": "Again-pass-4"}).status_code == 400  # used
    Api("acct-reset@test.invalid", "Reset-pass-3")
    with session_scope() as db:
        old = accounts.make_token(db.get(m.User, uid), now=0)   # expired long ago
    assert anon.c.post("/api/auth/reset-password", json={"token": old, "new_password": "Reset-pass-5"}).status_code == 400


def test_stuck_run_is_recovered_automatically(admin):
    _, cand, sid = started(admin)
    r = cand.post(f"/api/sessions/{sid}/runs", {"kind": "PUBLIC"})
    rid = r.json()["id"]
    with session_scope() as db:   # simulate a worker that died mid-run
        run = db.get(m.ExecutionRun, rid)
        run.status, run.created_at, run.attempts, run.completed_at = "RUNNING", m.now() - timedelta(minutes=10), 1, None
    runs = cand.get(f"/api/sessions/{sid}/runs").json()
    assert next(x for x in runs if x["id"] == rid)["status"] == "COMPLETED"
    with session_scope() as db:
        run = db.get(m.ExecutionRun, rid)
        run.status, run.created_at, run.attempts = "RUNNING", m.now() - timedelta(minutes=10), tasks.INFRA_RETRIES
    runs = cand.get(f"/api/sessions/{sid}/runs").json()
    assert next(x for x in runs if x["id"] == rid)["status"] == "INFRA_ERROR"


def test_calibration_report(admin):
    r = admin.get("/api/admin/calibration")
    assert r.status_code == 200, r.text
    s = r.json()["sets"][0]
    assert s["challenge"] == "payment-settlement" and s["count"] == 8 and 0 <= s["agreement"] <= 1
    assert all(len(i["dimensions"]) == 4 for i in s["items"])


def test_runner_self_check_is_shared_across_instances():
    from sqlalchemy import text
    from forgeiq import runner as r

    class Probe:
        name = "probe-runner"
        calls, ready = 0, True
        def validate(self):
            Probe.calls += 1
            return {"ready": Probe.ready, "kind": self.name, "reason": None if Probe.ready else "busy"}
    r.set_runner_override(Probe())
    try:
        assert r.shared_validate()["ready"] and Probe.calls == 1
        assert r.shared_validate()["ready"] and Probe.calls == 1          # another instance reuses the passing check
        Probe.ready = False
        with session_scope() as db:
            db.execute(text("UPDATE platform_state SET updated_at = now() - interval '20 minutes' WHERE key = 'runner_ready:probe-runner'"))
        out = r.shared_validate()
        assert out["ready"] and out["recheck_failed"] and Probe.calls == 2  # a failed re-check in a burst keeps the last pass
        with session_scope() as db:
            db.execute(text("UPDATE platform_state SET updated_at = now() - interval '2 hours' WHERE key = 'runner_ready:probe-runner'"))
        assert not r.shared_validate()["ready"]                            # but not forever
    finally:
        r.set_runner_override(None)


def test_guided_demo_start_and_return(admin):
    r = admin.post("/api/demo/start")
    assert r.status_code == 200, r.text
    d = r.json()
    cand = Api()
    assert cand.join(d["join_token"]) == d["session_id"]
    assert cand.get(f"/api/sessions/{d['session_id']}").json()["mode"] == "REPLAY"     # always the free scripted assistant
    back = Api()
    r = back.c.post("/api/demo/return", json={"token": d["return_token"]})
    assert r.status_code == 200 and r.json()["user"]["role"] == "ADMIN"
    assert Api().c.post("/api/demo/return", json={"token": d["return_token"]}).status_code == 401   # single use
    assert admin.post("/api/demo/start").json()["assessment_id"] == d["assessment_id"]               # one demo assessment, reused


def test_assessment_list_never_scores_expired_attempts_inline(admin):
    aid, cand, sid = started(admin)
    with session_scope() as db:
        db.get(m.Session, sid).deadline_at = m.now() - timedelta(minutes=1)
    assert admin.get("/api/assessments").status_code == 200
    with session_scope() as db:
        assert db.get(m.Session, sid).status == "EXPIRED"                       # expiry recorded by the list...
        assert not db.query(m.ExecutionRun).filter_by(session_id=sid, kind="FINAL").count()   # ...but no scoring work in it
    assert cand.get(f"/api/sessions/{sid}/result").status_code == 200          # opening the attempt scores it
    with session_scope() as db:
        assert db.get(m.Session, sid).status not in ("EXPIRED", "ACTIVE")


def test_debug_round_falls_back_to_a_validated_defect_when_the_problem_rule_does_not_fit(admin, evaluator):
    """An uploaded problem's rule names variables from its reference solution; the candidate's AI code uses others.
    The platform must still plant one validated defect in the candidate's own code instead of pausing the session."""
    from conftest import apply_last, ask, run
    from test_enterprise import BASE
    r = admin.post("/api/assessments", BASE(admin, candidates=[{"email": "fallback1@test.invalid"}])).json()
    cand = Api()
    sid = cand.join(r["sessions"][0]["join_token"])
    with session_scope() as db:
        cv = db.get(m.ChallengeVersion, db.get(m.Session, sid).challenge_version_id)
        saved = [(b.id, dict(b.params)) for b in cv.bug_recipes]
        for b in cv.bug_recipes:
            b.params = {**b.params, "involves": ["no_such_variable"]}
    try:
        cand.post(f"/api/sessions/{sid}/start")
        ask(cand, sid, "Write solve(payload) that sums settled events up to the cutoff, counts each transaction_id once and returns net_paise, count and sorted transaction_ids.")
        apply_last(cand, sid)
        assert run(cand, sid, "CHECK")["all_passed"]
        st = cand.get(f"/api/sessions/{sid}").json()
        assert st["status"] == "ACTIVE" and st["stage"] == "DEBUG" and st["code_origin"] == "MUTATED"
        ev = evaluator.get(f"/api/review/sessions/{sid}").json()
        assert ev["mutation"]["recipe"].get("auto") is True and ev["mutation"]["fallback_type"] == "NONE"
    finally:
        with session_scope() as db:
            for bid, params in saved:
                db.get(m.BugRecipe, bid).params = params
