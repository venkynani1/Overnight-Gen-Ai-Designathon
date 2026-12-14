"""Live proctoring wall: every attempt in an assessment, sorted by risk, updating without a page refresh.

Built on the pre-aggregated counters on `sessions` (one indexed query per refresh, whatever the cohort size) and a
server-sent event stream that sends only the tiles that changed. High-severity signals become alerts, at most one per
attempt and signal type every five minutes. Staff mark an attempt reviewed, dismissed or escalated; every decision is
kept in integrity_reviews and the audit log.
"""
from __future__ import annotations

import asyncio
import json
import time
from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from . import auth
from .config import get_settings
from . import integrity_guard as guard
from . import models as m
from .auth import Ctx, role
from .db import get_db, session_scope
from .service import DomainError, utcnow

router = APIRouter()
REFRESH_S = 3
ALERT_DEDUP_S = 300
ONLINE_S = guard.SILENT_AFTER_S
HIGH = sorted(k for k, v in guard.SEVERITY.items() if v == "high")


def _own(db, ctx: Ctx, aid: str) -> m.Assessment:
    a = db.get(m.Assessment, aid)
    if a is None or a.org_id != ctx.user.org_id:
        raise DomainError(404, "not_found", "Assessment not found.")
    return a


def _tiles(db, aid: str) -> list[dict]:
    now = utcnow()
    rows = db.execute(select(m.Session, m.User.display_name, m.User.email).join(m.User, m.User.id == m.Session.candidate_id)
                      .where(m.Session.assessment_id == aid)).all()
    out = []
    for s, name, email in rows:
        r = guard.session_risk(s)
        hb = s.last_heartbeat_at
        out.append({"session_id": s.id, "candidate": name or (email or "").split("@")[0], "status": s.status, "stage": s.stage,
                    "online": bool(hb and (now - hb).total_seconds() <= ONLINE_S and s.status == "ACTIVE"),
                    "last_seen": hb.isoformat() if hb else None, **r,
                    "last_signal": s.last_signal_type, "last_signal_at": s.last_signal_at.isoformat() if s.last_signal_at else None,
                    "review": s.integrity_review})
    order = {"high": 0, "medium": 1, "low": 2}
    return sorted(out, key=lambda t: (t["review"] in ("dismissed", "reviewed"), order[t["risk_level"]], -t["risk_score"], t["candidate"]))


def _summary(tiles: list[dict]) -> dict:
    return {"total": len(tiles), "active": sum(t["status"] == "ACTIVE" for t in tiles), "online": sum(t["online"] for t in tiles),
            "high": sum(t["risk_level"] == "high" for t in tiles), "medium": sum(t["risk_level"] == "medium" for t in tiles),
            "unreviewed_high": sum(t["risk_level"] == "high" and not t["review"] for t in tiles)}


@router.get("/api/assessments/{aid}/live")
def live(aid: str, ctx: Ctx = Depends(role("ADMIN", "EVALUATOR")), db=Depends(get_db)):
    _own(db, ctx, aid)
    tiles = _tiles(db, aid)
    return {"tiles": tiles, "summary": _summary(tiles), "refresh_s": REFRESH_S}


def _high_since(db, aid: str, since) -> list[dict]:
    rows = db.execute(select(m.IntegrityEvent, m.Session.id).join(m.Session, m.Session.id == m.IntegrityEvent.session_id)
                      .where(m.Session.assessment_id == aid, m.IntegrityEvent.type.in_(HIGH), m.IntegrityEvent.created_at > since)
                      .order_by(m.IntegrityEvent.created_at)).all()
    return [{"session_id": sid, "type": e.type, "at": e.created_at.isoformat(), "created": e.created_at} for e, sid in rows]


@router.get("/api/assessments/{aid}/live/stream")
async def live_stream(aid: str, request: Request, ctx: Ctx = Depends(role("ADMIN", "EVALUATOR")), db=Depends(get_db)):
    def _check():
        try:
            _own(db, ctx, aid)
        finally:
            db.close()   # never hold a pooled connection for the life of a stream

    await run_in_threadpool(_check)

    def _read(since):
        with session_scope() as s:
            tiles = _tiles(s, aid)
            return tiles, _high_since(s, aid, since)

    async def gen():
        sent: dict[str, str] = {}
        alerted: dict[tuple, object] = {}
        since = utcnow() - timedelta(seconds=REFRESH_S)
        yield "retry: 3000\n\n"
        first = True
        cap = get_settings().stream_max_s
        ends = time.monotonic() + cap if cap else float("inf")
        while not await request.is_disconnected() and time.monotonic() < ends:
            started = utcnow()
            tiles, highs = await run_in_threadpool(_read, since)
            since = started - timedelta(seconds=1)   # small overlap; duplicates are removed by the dedup below
            changed = []
            for t in tiles:
                key = json.dumps(t, sort_keys=True)
                if sent.get(t["session_id"]) != key:
                    sent[t["session_id"]] = key
                    changed.append(t)
            alerts = []
            for h in highs:
                k = (h["session_id"], h["type"])
                last = alerted.get(k)
                if last is None or (h["created"] - last).total_seconds() >= ALERT_DEDUP_S:
                    alerted[k] = h["created"]
                    if not first:
                        alerts.append({k2: v for k2, v in h.items() if k2 != "created"})
            if first or changed or alerts:
                payload = {"tiles": tiles if first else changed, "full": first, "summary": _summary(tiles), "alerts": alerts}
                yield f"event: wall\ndata: {json.dumps(payload)}\n\n"
            else:
                yield ": keep-alive\n\n"
            first = False
            await asyncio.sleep(REFRESH_S)

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


class ReviewIn(BaseModel):
    action: str = Field(pattern="^(reviewed|dismissed|escalated|reopened)$")
    note: str | None = Field(default=None, max_length=1000)


@router.post("/api/review/sessions/{sid}/integrity-review")
def integrity_review(sid: str, body: ReviewIn, ctx: Ctx = Depends(role("ADMIN", "EVALUATOR")), db=Depends(get_db)):
    sess = auth.authorize_session(db, ctx, sid)
    db.add(m.IntegrityReview(session_id=sid, user_id=ctx.user.id, action=body.action, note=(body.note or "").strip() or None))
    sess.integrity_review = None if body.action == "reopened" else body.action
    db.commit()
    return {"ok": True, "review": sess.integrity_review}


@router.get("/api/review/sessions/{sid}/integrity-review")
def integrity_review_history(sid: str, ctx: Ctx = Depends(role("ADMIN", "EVALUATOR")), db=Depends(get_db)):
    auth.authorize_session(db, ctx, sid)
    rows = db.execute(select(m.IntegrityReview, m.User.display_name, m.User.email).join(m.User, m.User.id == m.IntegrityReview.user_id)
                      .where(m.IntegrityReview.session_id == sid).order_by(m.IntegrityReview.created_at.desc())).all()
    return [{"action": r.action, "note": r.note, "by": n or e, "at": r.created_at.isoformat()} for r, n, e in rows]
