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
    from conftest import ask, VAGUE
    ask(cand, sid, VAGUE)                                   # tests can only be run after the first prompt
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


def test_model_prices_are_checked_against_the_catalogue_and_models_are_selectable(admin, monkeypatch):
    from forgeiq import cost
    a = admin.get("/api/admin/cost/assumptions").json()
    cat = [p for p in a["pricing_profiles"] if p["id"].startswith("aicredits-")]
    assert len(cat) >= 10 and all(p["verified"] and p["verified_on"] for p in cat)
    fake = [dict(p, verified_on="2026-12-01") for p in cost.CATALOGUE_PROFILES]
    monkeypatch.setattr(cost, "fetch_catalogue_profiles", lambda: (fake, {"checked_on": "2026-12-01", "models": len(fake), "changes": [], "source": cost.CATALOGUE_URL}))
    r = admin.post("/api/admin/cost/refresh-prices").json()
    assert r["price_check"]["live"] and r["price_check"]["checked_on"] == "2026-12-01"
    def boom(): raise RuntimeError("offline")
    monkeypatch.setattr(cost, "fetch_catalogue_profiles", boom)
    assert admin.post("/api/admin/cost/refresh-prices").status_code == 502          # a failed check never pretends to succeed
    ms = admin.get("/api/admin/models").json()["models"]
    assert len(ms) == len(cost.SELECTABLE_MODELS) and all(x["input_per_mtok"] for x in ms)


def test_camera_snapshots_and_detection_signals_are_recorded_for_review(admin, evaluator):
    from test_enterprise import BASE
    proc = {"enabled": True, "webcam": True, "microphone": True, "tab_switch": True, "max_warnings": 2, "policy": "flag"}
    r = admin.post("/api/assessments", BASE(admin, candidates=[{"email": "proctor-snap@test.invalid"}], proctoring=proc)).json()
    cand = Api()
    sid = cand.join(r["sessions"][0]["join_token"])
    jpeg = "data:image/jpeg;base64," + "A" * 400
    assert cand.post(f"/api/sessions/{sid}/proctor/snapshot", {"kind": "periodic", "image": jpeg}).status_code == 409   # not started yet
    assert cand.post(f"/api/sessions/{sid}/start", {"consent": True}).status_code == 200
    assert cand.post(f"/api/sessions/{sid}/proctor/snapshot", {"kind": "periodic", "image": "data:image/png;base64," + "A" * 400}).status_code == 422
    assert cand.post(f"/api/sessions/{sid}/proctor/snapshot", {"kind": "periodic", "image": "x" * 200_000}).status_code == 422   # video-sized uploads refused
    snap = cand.post(f"/api/sessions/{sid}/proctor/snapshot", {"kind": "event", "event_type": "phone_detected", "image": jpeg, "meta": {"phone": 0.8, "evil": "<script>"}}).json()
    assert snap["stored"]
    w = cand.post(f"/api/sessions/{sid}/integrity", {"type": "phone_detected", "meta": {"score": 0.8, "snapshot_id": snap["id"]}}).json()
    assert w["violations"] == 1 and w["action"] == "warned"
    cand.post(f"/api/sessions/{sid}/integrity", {"type": "looking_away", "meta": {"seconds": 9}})
    w = cand.post(f"/api/sessions/{sid}/integrity", {"type": "multiple_faces", "meta": {"faces": 2}}).json()
    assert w["violations"] == 2                                   # looking away is noted but not counted
    assert cand.get(f"/api/review/sessions/{sid}/proctor").status_code == 403   # candidates never see the evidence view
    ev = evaluator.get(f"/api/review/sessions/{sid}/proctor").json()
    assert ev["violations"] == 2 and ev["counts"]["looking_away"] == 1 and ev["counts"]["phone_detected"] == 1
    flagged = [s for s in ev["snapshots"] if s["kind"] == "event"]
    assert flagged[0]["event_type"] == "phone_detected" and "evil" not in flagged[0]["meta"]
    assert "Camera snapshots are taken" in cand.get(f"/api/sessions/{sid}").json()["policy"]["recorded"]


def test_language_check_runs_reference_solutions_through_the_runner(admin):
    r = admin.post("/api/admin/runner/language-check").json()
    got = {l["language"]: l for l in r["languages"]}
    assert got["python"]["passed"] == got["python"]["total"] > 0
    assert got["javascript"]["passed"] == got["javascript"]["total"]


def test_sort_key_solutions_get_an_ordering_bug():
    from forgeiq import mutation
    code = ('def solve(payload):\n    rank = {"P1": 1, "P2": 2}\n    ordered = sorted(payload["tickets"], key=lambda t: (rank[t["severity"]], t["deadline_s"], t["created_s"], t["id"]))\n'
            '    return {"order": [t["id"] for t in ordered]}\n')
    muts = [m for _, r, m in mutation.auto_candidates(code, 5) if r["operator"] == "order_swap"]
    assert any('-t["created_s"]' in m for m in muts)                       # one criterion reversed
    assert any('t["created_s"], t["deadline_s"]' in m for m in muts)       # two criteria in the wrong priority
    js = "function solve(p){ return {order: p.t.sort((a, b) => a.deadline_s - b.deadline_s || a.id.localeCompare(b.id)).map(t => t.id)}; }"
    jm = [m for _, r, m in mutation.auto_candidates(js, 1, "javascript") if r["operator"] == "order_swap"]
    assert any("b.deadline_s - a.deadline_s" in m for m in jm) and any("b.id.localeCompare(a.id)" in m for m in jm)
    cs = 'var o = t.OrderBy(x => (int)x["deadline_s"]).ThenBy(x => (string)x["id"]);'
    assert any("ThenByDescending" in m for _, r, m in mutation.auto_candidates(cs, 1, "csharp"))


def test_demo_buttons_sign_in_only_fixed_demo_accounts_and_only_in_demo_mode(admin, monkeypatch):
    from forgeiq import api as api_mod
    from forgeiq.config import get_settings
    em = admin.get("/api/auth/me").json()["user"]["email"]
    monkeypatch.setattr(api_mod, "DEMO_BUTTONS", [("HexaIQ admin", em)])
    monkeypatch.setattr(get_settings(), "demo_mode", True)
    d = Api().get("/api/auth/demo-accounts").json()
    assert d["buttons"] == [{"label": "HexaIQ admin", "email": em}] and "password" not in str(d).lower()
    c = Api()
    r = c.c.post("/api/auth/demo-login", json={"email": em.upper()})
    assert r.status_code == 200 and r.json()["user"]["role"] == "ADMIN"
    assert Api().c.post("/api/auth/demo-login", json={"email": "someone@else.test"}).status_code == 403   # not a demo account
    monkeypatch.setattr(get_settings(), "demo_mode", False)
    assert Api().c.post("/api/auth/demo-login", json={"email": em}).status_code == 404            # switched off with DEMO_MODE
    assert Api().get("/api/auth/demo-accounts").json() == {"demo_mode": False, "accounts": []}
