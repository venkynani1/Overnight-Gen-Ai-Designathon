"""Runs last: the clean-up removes every assessment and attempt, then creates three ready assessments for the demo candidate."""
from sqlalchemy import func, select

from forgeiq import models as m
from forgeiq.db import session_scope
from forgeiq.seed import CLEAN_ASSESSMENTS, clean_platform


def test_clean_platform_leaves_three_ready_assessments_and_only_configured_accounts(admin):
    with session_scope() as db:
        before = db.execute(select(func.count()).select_from(m.Assessment)).scalar_one()
        log = clean_platform(db)
    assert before > 3 and any("removed" in x for x in log)
    a = admin.get("/api/assessments").json()
    assert sorted(x["title"] for x in a) == sorted(t for _, t, *_ in CLEAN_ASSESSMENTS)
    assert all(x["sessions"] == 1 and x["status_counts"] == {"READY": 1} and not x["is_synthetic"] and x["prompt_limit"] == 50 for x in a)
    with session_scope() as db:
        emails = sorted(u.email for u in db.execute(select(m.User)).scalars())
        assert db.execute(select(func.count()).select_from(m.Session)).scalar_one() == 3
        assert db.execute(select(func.count()).select_from(m.TokenLedger)).scalar_one() == 0
    assert emails == sorted(["admin@forgeiq.demo", "candidate@forgeiq.demo", "evaluator@forgeiq.demo"])
