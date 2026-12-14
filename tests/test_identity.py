"""Face matching: sealed enrolment descriptor, server-side comparison, liveness and re-check enforcement."""
import base64
import math
import random
from datetime import timedelta

from conftest import Api
from forgeiq import models as m
from forgeiq.db import session_scope
from forgeiq.service import utcnow

JPEG = "data:image/jpeg;base64," + base64.b64encode(bytes.fromhex("ffd8ffe0") + b"\x00" * 400).decode()
PROCTOR = {"enabled": True, "tab_switch": True, "fullscreen": False, "paste": True, "webcam": True, "microphone": False,
           "identity": True, "max_warnings": 50, "policy": "flag"}


def _vec(seed, scale=1.0):
    r = random.Random(seed)
    v = [r.gauss(0, 1) for _ in range(128)]
    n = math.sqrt(sum(x * x for x in v))
    return [x / n * scale for x in v]


def _near(v, d):
    """A vector at Euclidean distance d from v."""
    u = _vec(99)
    dot = sum(a * b for a, b in zip(u, v)) / sum(a * a for a in v)
    w = [a - dot * b for a, b in zip(u, v)]
    n = math.sqrt(sum(x * x for x in w))
    return [a + d * b / n for a, b in zip(v, w)]


def _attempt(admin, email):
    vid = next(c for c in admin.get("/api/challenges").json() if c["slug"] == "payment-settlement")["versions"][-1]["id"]
    r = admin.post("/api/assessments", {"title": "Identity test", "challenge_version_id": vid, "token_budget": 15000, "time_limit_s": 2700,
                                        "warn_thresholds": [0.7, 0.9], "candidate_emails": [email], "proctoring": PROCTOR})
    assert r.status_code == 200, r.text
    cand = Api()
    return cand, cand.join(r.json()["sessions"][0]["join_token"])


def _types(sid):
    with session_scope() as db:
        return [e.type for e in db.query(m.IntegrityEvent).filter(m.IntegrityEvent.session_id == sid).all()]


def test_enrolment_is_sealed_and_mismatch_is_flagged(admin, evaluator):
    cand, sid = _attempt(admin, "face-1@test.invalid")
    me = _vec(1)
    r = cand.post(f"/api/sessions/{sid}/start", {"consent": True, "identity_name": "Asha Rao", "identity_photo": JPEG,
                                                  "identity_embedding": me, "liveness": {"required": ["blink", "turn"], "passed": ["blink", "turn"]}})
    assert r.status_code == 200, r.text
    with session_scope() as db:
        s = db.get(m.Session, sid)
        assert s.identity_embedding.startswith("v1:") and "0." not in s.identity_embedding[:40]   # sealed, not plain numbers
    # the descriptor is never returned, to the candidate or to staff
    assert "identity_embedding" not in cand.get(f"/api/sessions/{sid}").text
    ev = evaluator.get(f"/api/review/sessions/{sid}/proctor").json()
    assert ev["identity"]["face_enrolled"] is True and ev["identity"]["liveness"]["passed"] == ["blink", "turn"]
    assert "v1:" not in evaluator.get(f"/api/review/sessions/{sid}/proctor").text

    same = cand.post(f"/api/sessions/{sid}/identity/verify", {"embedding": _near(me, 0.3)}).json()
    assert same["match"] is True and abs(same["distance"] - 0.3) < 0.01
    other = cand.post(f"/api/sessions/{sid}/identity/verify", {"embedding": _near(me, 0.9), "reason": "face_returned"}).json()
    assert other["match"] is False
    assert "identity_mismatch" in _types(sid) and "liveness_failed" not in _types(sid)
    with session_scope() as db:
        assert db.get(m.Session, sid).integrity_high == 1
    assert cand.post(f"/api/sessions/{sid}/identity/verify", {"embedding": [0.0] * 128}).status_code == 422
    assert cand.post(f"/api/sessions/{sid}/identity/verify", {"embedding": me[:64]}).status_code == 422


def test_missing_liveness_or_descriptor_and_stopped_rechecks_are_flagged(admin):
    cand, sid = _attempt(admin, "face-2@test.invalid")
    r = cand.post(f"/api/sessions/{sid}/start", {"consent": True, "identity_name": "Ravi K", "identity_photo": JPEG,
                                                  "identity_embedding": _vec(2), "liveness": {"required": ["blink", "turn"], "passed": ["blink"]}})
    assert r.status_code == 200, r.text
    assert "liveness_failed" in _types(sid)
    with session_scope() as db:   # the page has not re-checked the face for 20 minutes
        s = db.get(m.Session, sid)
        s.last_identity_check_at = utcnow() - timedelta(minutes=20)
        db.commit()
    assert cand.post(f"/api/sessions/{sid}/heartbeat", {"visible": True, "fullscreen": False}).status_code == 200
    assert "identity_unverified" in _types(sid)

    cand2, sid2 = _attempt(admin, "face-3@test.invalid")
    r = cand2.post(f"/api/sessions/{sid2}/start", {"consent": True, "identity_name": "No Model", "identity_photo": JPEG})
    assert r.status_code == 200, r.text
    assert "identity_unverified" in _types(sid2)
    assert cand2.post(f"/api/sessions/{sid2}/identity/verify", {"embedding": _vec(3)}).json() == {"enrolled": False}
