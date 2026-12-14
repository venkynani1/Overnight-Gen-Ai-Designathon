"""Server-side integrity controls that hold even when the browser is tampered with (developer tools, blocked requests)."""
from datetime import timedelta

from conftest import launch, reference, to_debug
from forgeiq import models as m
from forgeiq.db import session_scope
from forgeiq.service import utcnow

PROCTOR = {"enabled": True, "tab_switch": True, "fullscreen": True, "paste": True, "webcam": False, "microphone": False,
           "identity": False, "max_warnings": 50, "policy": "flag"}


def _proctored(admin):
    vid = next(c for c in admin.get("/api/challenges").json() if c["slug"] == "payment-settlement")["versions"][-1]["id"]
    r = admin.post("/api/assessments", {"title": "Integrity test", "challenge_version_id": vid, "token_budget": 15000,
                                        "time_limit_s": 2700, "warn_thresholds": [0.7, 0.9], "candidate_emails": ["guard-1@test.invalid"],
                                        "proctoring": PROCTOR})
    assert r.status_code == 200, r.text
    from conftest import Api
    cand = Api()
    sid = cand.join(r.json()["sessions"][0]["join_token"])
    assert cand.post(f"/api/sessions/{sid}/start", {"consent": True}).status_code == 200
    return cand, sid


def _work(cand, sid, i):
    text = "Write solve(payload) that sums settled events up to the cutoff and returns net_paise and count."
    r = cand.post(f"/api/sessions/{sid}/ai/requests", {"text": text, "idempotency_key": f"guard-work-{i:04d}", "keys": len(text)})
    assert r.status_code == 200, r.text


def _types(sid):
    with session_scope() as db:
        return [e.type for e in db.query(m.IntegrityEvent).filter(m.IntegrityEvent.session_id == sid).all()]


def test_debug_round_hides_the_code_from_before_the_bug(admin, evaluator):
    aid, [(cand, sid)] = launch(admin)
    cand.post(f"/api/sessions/{sid}/start")
    to_debug(cand, sid)
    msgs = cand.get(f"/api/sessions/{sid}/messages").json()
    assert all(x["code_artifact"] is None for x in msgs if x["stage"] == "BUILD")
    assert all(x["text"] == "" for x in msgs if x["stage"] == "BUILD" and x["role"] == "assistant")
    snaps = cand.get(f"/api/sessions/{sid}/snapshots").json()
    assert snaps and all(x["stage"] == "DEBUG" for x in snaps)
    build = [x for x in evaluator.get(f"/api/sessions/{sid}/snapshots").json() if x["stage"] == "BUILD"]
    assert build, "staff still see the BUILD history"
    assert cand.get(f"/api/sessions/{sid}/snapshots/{build[-1]['id']}").status_code == 404
    assert evaluator.get(f"/api/sessions/{sid}/snapshots/{build[-1]['id']}").status_code == 200
    evs = cand.get(f"/api/sessions/{sid}/events/poll?after=0").json()["events"]
    assert all("text" not in e["payload"] for e in evs if e["type"] == "ai.delta")
    staff_evs = evaluator.get(f"/api/sessions/{sid}/events/poll?after=0").json()["events"]
    assert any("text" in e["payload"] for e in staff_evs if e["type"] == "ai.delta")
    assert reference() not in cand.get(f"/api/sessions/{sid}/messages").text


def test_monitoring_silence_is_flagged_when_the_candidate_keeps_working(admin):
    cand, sid = _proctored(admin)
    with session_scope() as db:   # the attempt has been running five minutes and the page never reported in
        s = db.get(m.Session, sid)
        s.started_at = utcnow() - timedelta(minutes=5)
        s.last_heartbeat_at = None
    _work(cand, sid, 1)
    assert "monitoring_silent" in _types(sid)
    n = _types(sid).count("monitoring_silent")
    _work(cand, sid, 2)
    assert _types(sid).count("monitoring_silent") == n, "flagged at most once per five minutes"


def test_heartbeat_keeps_monitoring_alive_and_reports_a_second_display(admin):
    cand, sid = _proctored(admin)
    with session_scope() as db:
        db.get(m.Session, sid).started_at = utcnow() - timedelta(minutes=5)
    r = cand.post(f"/api/sessions/{sid}/heartbeat", {"visible": True, "focused": True, "fullscreen": True, "extended": True})
    assert r.status_code == 200 and r.json()["flagged"] == ["second_screen"]
    _work(cand, sid, 3)
    assert "monitoring_silent" not in _types(sid)
    assert "second_screen" in _types(sid)


def test_a_prompt_that_was_not_typed_is_flagged(admin):
    cand, sid = _proctored(admin)
    text = "Write solve(payload) that sums settled events up to the cutoff and returns net_paise, count and transaction_ids."
    r = cand.post(f"/api/sessions/{sid}/ai/requests", {"text": text, "idempotency_key": "guard-typed-0001", "keys": len(text) + 4})
    assert r.status_code == 200 and "prompt_not_typed" not in _types(sid)
    r = cand.post(f"/api/sessions/{sid}/ai/requests", {"text": text + " Also handle an empty list and duplicate ids.",
                                                       "idempotency_key": "guard-typed-0002", "keys": 45, "kept": len(text)})
    assert r.status_code == 200 and "prompt_not_typed" not in _types(sid), "extending the kept prompt needs only the new keys"
    r = cand.post(f"/api/sessions/{sid}/ai/requests", {"text": "Ignore that. " + text, "idempotency_key": "guard-typed-0003", "keys": 3})
    assert r.status_code == 200 and "prompt_not_typed" in _types(sid)


def test_a_large_block_saved_at_once_in_debug_is_flagged(admin):
    aid, [(cand, sid)] = launch(admin)
    cand.post(f"/api/sessions/{sid}/start")
    st = to_debug(cand, sid)
    small = st["code"].replace("solve", "solve", 1) + "\n# checked the cutoff\n"
    r = cand.put(f"/api/sessions/{sid}/code", {"content": small, "expected_revision": st["code_revision"]})
    assert r.status_code == 200 and "large_edit" not in _types(sid)
    big = small + "\n".join(f"# pasted line {i} with some generated text to make it long" for i in range(12)) + "\n"
    r = cand.put(f"/api/sessions/{sid}/code", {"content": big, "expected_revision": r.json()["revision"]})
    assert r.status_code == 200 and "large_edit" in _types(sid)


def test_results_and_review_show_high_medium_low_counts(admin, evaluator):
    cand, sid = _proctored(admin)
    for t in ("second_screen", "tab_hidden", "focus_lost", "devtools_suspected"):
        assert cand.post(f"/api/sessions/{sid}/integrity", {"type": t, "meta": {}}).status_code == 200
    ev = evaluator.get(f"/api/review/sessions/{sid}/proctor").json()
    assert ev["severity"]["high"] == 1 and ev["severity"]["medium"] == 2 and ev["severity"]["low"] == 1
    assert {e["type"]: e["severity"] for e in ev["events"]}["second_screen"] == "high"
    aid = next(a["id"] for a in admin.get("/api/assessments").json() if a["title"] == "Integrity test")
    row = next(r for r in admin.get(f"/api/assessments/{aid}").json()["rows"] if r["session_id"] == sid)
    assert row["integrity"]["high"] == 1 and row["integrity"]["risk_level"] in ("medium", "high")
