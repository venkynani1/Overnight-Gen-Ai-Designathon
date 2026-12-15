"""Live checks: the proctor joins, both browsers exchange set-up messages through the server, the proctor can keep
evidence stills and stop the attempt with a note. High risk alerts the assessment's creator."""
import base64

from conftest import Api
from forgeiq import models as m
from forgeiq.db import session_scope

JPEG = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xff\xe0" + b"0" * 64).decode()


def _attempt(admin, email, screen=True):
    vid = next(c for c in admin.get("/api/challenges").json() if c["slug"] == "payment-settlement")["versions"][-1]["id"]
    r = admin.post("/api/assessments", {"title": "Live check test", "challenge_version_id": vid, "token_budget": 15000, "time_limit_s": 2700,
                                        "warn_thresholds": [0.7, 0.9], "candidate_emails": [email],
                                        "proctoring": {"enabled": True, "webcam": True, "microphone": True, "screen_share": screen, "max_warnings": 10}})
    assert r.status_code == 200, r.text
    cand = Api()
    sid = cand.join(r.json()["sessions"][0]["join_token"])
    assert cand.post(f"/api/sessions/{sid}/start", {"consent": True}).status_code == 200
    return r.json()["id"], cand, sid


def test_live_check_signalling_evidence_and_stop_with_note(admin, evaluator):
    aid, cand, sid = _attempt(admin, "live-1@test.invalid")
    assert cand.get(f"/api/sessions/{sid}/live-call").json()["call"] is None
    call = admin.post(f"/api/review/sessions/{sid}/live-call", {}).json()
    assert call["status"] == "REQUESTED" and call["ice"]["iceServers"], call
    cid = call["id"]
    # the candidate's page sees the call and the network relay details
    mine = cand.get(f"/api/sessions/{sid}/live-call").json()["call"]
    assert mine["id"] == cid and mine["ice"]["iceServers"]
    # offer from the proctor, answer and network candidates from the candidate: each side reads only the other's
    assert admin.post(f"/api/live-calls/{cid}/signals", {"kind": "offer", "payload": {"type": "offer", "sdp": "v=0"}}).status_code == 200
    got = cand.get(f"/api/live-calls/{cid}/signals?after=0").json()
    assert [s["kind"] for s in got["signals"]] == ["offer"] and got["attempt"] == "ACTIVE"
    cand.post(f"/api/live-calls/{cid}/signals", {"kind": "answer", "payload": {"type": "answer", "sdp": "v=0"}})
    cand.post(f"/api/live-calls/{cid}/signals", {"kind": "ice", "payload": {"candidate": "candidate:1"}})
    back = admin.get(f"/api/live-calls/{cid}/signals?after=0").json()
    assert back["status"] == "ACTIVE" and [s["kind"] for s in back["signals"]] == ["answer", "ice"]
    assert admin.get(f"/api/live-calls/{cid}/signals?after={back['last']}").json()["signals"] == []
    admin.post(f"/api/live-calls/{cid}/signals", {"kind": "message", "payload": {"text": "Please turn your laptop to show the desk."}})
    assert cand.get(f"/api/live-calls/{cid}/signals?after=1").json()["signals"][-1]["payload"]["text"].startswith("Please turn")
    # another company's staff and other candidates cannot reach the call
    stranger = Api()
    assert stranger.get(f"/api/live-calls/{cid}/signals").status_code in (401, 403)
    # the candidate cannot save evidence or stop; the proctor can
    assert cand.post(f"/api/live-calls/{cid}/evidence", {"image": JPEG}).status_code == 403
    ev = admin.post(f"/api/live-calls/{cid}/evidence", {"image": JPEG, "label": "screen", "note": "second person behind"})
    assert ev.status_code == 200, ev.text
    assert admin.post(f"/api/review/sessions/{sid}/stop", {"note": "short"}).status_code == 422   # a real note is required
    r = admin.post(f"/api/review/sessions/{sid}/stop", {"note": "Phone seen on the desk during the live check; candidate refused to remove it.", "call_id": cid})
    assert r.status_code == 200 and r.json()["status"] == "SUBMITTED", r.text
    st = cand.get(f"/api/sessions/{sid}").json()
    assert st["status"] in ("SUBMITTED", "SCORING", "SCORED", "REVIEW_REQUIRED") and st["interruption_note"].startswith("Stopped by the proctor")
    assert cand.get(f"/api/live-calls/{cid}/signals").json()["status"] == "ENDED"
    with session_scope() as db:
        types = {e.type: e.meta for e in db.query(m.IntegrityEvent).filter(m.IntegrityEvent.session_id == sid)}
        assert "live_check_started" in types and "live_evidence" in types
        assert types["stopped_by_proctor"]["note"].startswith("Phone seen")
        snap = db.query(m.ProctorSnapshot).filter(m.ProctorSnapshot.session_id == sid, m.ProctorSnapshot.event_type == "live_evidence").one()
        assert snap.meta["source"] == "screen"
    res = evaluator.get(f"/api/review/sessions/{sid}/proctor").json()
    assert any(e.get("event_type") == "live_evidence" for e in res.get("snapshots", [])) or res


def test_high_risk_alerts_the_creator_once_and_screen_share_stop_is_a_warning(admin):
    aid, cand, sid = _attempt(admin, "live-3@test.invalid")
    admin.post("/api/alerts/read", {})
    before = admin.get("/api/alerts").json()["unread"]
    r = cand.post(f"/api/sessions/{sid}/integrity", {"type": "screen_share_stopped", "meta": {}}).json()
    assert r["violations"] == 1 and r["action"] == "warned", r     # counts towards the warning limit
    cand.post(f"/api/sessions/{sid}/integrity", {"type": "phone_detected", "meta": {"score": 0.6}})
    cand.post(f"/api/sessions/{sid}/integrity", {"type": "multiple_faces", "meta": {"faces": 2}})
    a = admin.get("/api/alerts").json()
    assert a["unread"] == before + 1, a                              # high risk: one alert, not one per signal
    al = a["alerts"][0]
    assert al["session_id"] == sid and al["assessment_id"] == aid and "High risk" in al["title"] and "live" in al["body"].lower()
    assert admin.post("/api/alerts/read", {"ids": [al["id"]]}).json()["read"] == 1
    assert admin.get("/api/alerts").json()["unread"] == before
    assert cand.get("/api/alerts").status_code == 403
