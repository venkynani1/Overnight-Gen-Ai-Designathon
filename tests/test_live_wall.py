"""Pre-aggregated integrity counters, the live proctoring wall and staff integrity reviews."""
from conftest import Api
from forgeiq import models as m
from forgeiq.db import session_scope
from forgeiq.integrity_guard import backfill_sql
from sqlalchemy import text

from test_integrity_guard import _proctored


def test_counters_follow_the_log_and_drive_the_wall(admin, evaluator):
    cand, sid = _proctored(admin)
    for typ in ("tab_hidden", "tab_hidden", "second_screen", "focus_lost", "fullscreen_return"):
        assert cand.post(f"/api/sessions/{sid}/integrity", {"type": typ, "meta": {}}).status_code in (200, 201)
    with session_scope() as db:
        s = db.get(m.Session, sid)
        aid = s.assessment_id
        assert (s.integrity_high, s.integrity_medium, s.integrity_low) == (1, 2, 1)   # fullscreen_return is not a signal
        assert s.last_signal_type == "focus_lost"
        # the schema step's recount from the log gives the same numbers
        s.integrity_high = s.integrity_medium = s.integrity_low = 0
        db.commit()
        for stmt in backfill_sql():
            db.execute(text(stmt))
        db.commit()
        db.refresh(s)
        assert (s.integrity_high, s.integrity_medium, s.integrity_low) == (1, 2, 1)

    wall = evaluator.get(f"/api/assessments/{aid}/live").json()
    tile = next(t for t in wall["tiles"] if t["session_id"] == sid)
    assert tile["risk_level"] == "medium" and tile["risk_score"] == 17 and tile["high"] == 1
    assert wall["summary"]["unreviewed_high"] == 0 and wall["summary"]["medium"] >= 1
    rows = admin.get(f"/api/assessments/{aid}").json()["rows"]
    assert next(r for r in rows if r["session_id"] == sid)["integrity"]["risk_score"] == 17

    # staff decisions are kept as history and shown on the tile; candidates cannot make them
    assert cand.post(f"/api/review/sessions/{sid}/integrity-review", {"action": "dismissed"}).status_code in (401, 403)
    assert evaluator.post(f"/api/review/sessions/{sid}/integrity-review", {"action": "escalated", "note": "Second screen at 12 min"}).status_code == 200
    assert evaluator.post(f"/api/review/sessions/{sid}/integrity-review", {"action": "maybe"}).status_code == 422
    tile = next(t for t in evaluator.get(f"/api/assessments/{aid}/live").json()["tiles"] if t["session_id"] == sid)
    assert tile["review"] == "escalated"
    hist = evaluator.get(f"/api/review/sessions/{sid}/integrity-review").json()
    assert hist[0]["action"] == "escalated" and hist[0]["note"] == "Second screen at 12 min"


def test_wall_is_private_to_the_company(admin):
    cand, sid = _proctored(admin)
    with session_scope() as db:
        aid = db.get(m.Session, sid).assessment_id
    assert cand.get(f"/api/assessments/{aid}/live").status_code in (401, 403)
    assert Api().get(f"/api/assessments/{aid}/live").status_code in (401, 403)
