"""Guided auto-demo: an administrator presses one button and the platform demonstrates itself.

Start: a fresh candidate attempt on a dedicated, visibly labelled demo assessment that always uses the scripted
replay assistant (free and identical every time, whatever the live AI settings), plus a single-use token that
brings the presenter back to their administrator session at the end. The tour itself runs in the browser.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import time
from types import SimpleNamespace

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select, text

from . import auth
from . import models as m
from .auth import Ctx, role
from .db import get_db
from .runner import _read_state
from .service import DomainError

router = APIRouter()
DEMO_TITLE = "Guided demo · Payment Settlement"
DEMO_SLUG = "payment-settlement"
RETURN_TTL_S = 45 * 60


def _demo_assessment(db, ctx: Ctx) -> m.Assessment:
    a = db.execute(select(m.Assessment).where(m.Assessment.org_id == ctx.user.org_id, m.Assessment.title == DEMO_TITLE,
                                              m.Assessment.archived_at.is_(None))).scalars().first()
    if a:
        return a
    ch = db.execute(select(m.Challenge).where(m.Challenge.slug == DEMO_SLUG)).scalar_one_or_none()
    cv = ch and next((v for v in sorted(ch.versions, key=lambda v: -v.version) if v.status == "PUBLISHED"), None)
    if cv is None:
        raise DomainError(409, "no_demo_problem", "The demo problem is not available on this server.")
    a = m.Assessment(org_id=ctx.user.org_id, challenge_version_id=cv.id, title=DEMO_TITLE, provider="replay", model_id="replay-script-1",
                     mode="REPLAY", token_budget=60000, time_limit_s=45 * 60, warn_thresholds=[0.7, 0.9], created_by=ctx.user.id, pass_mark=60,
                     difficulty="medium", skill_tags=["guided demo"], proctoring={"enabled": False}, invite_valid_hours=2,
                     languages=["python"], prompt_limit=40, token_target=2500)
    db.add(a)
    db.flush()
    return a


class ReturnIn(BaseModel):
    token: str = Field(max_length=200)


@router.post("/api/demo/start")
def start_demo(ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    from .extras import add_candidates
    auth.rate_limit(db, f"demo:{ctx.user.id}", 6, 300)
    _read_state(db, "probe")   # creates the state table if needed; it may roll back, so it runs before any other write
    a = _demo_assessment(db, ctx)
    stamp = time.strftime("%H%M%S")
    links = add_candidates(db, SimpleNamespace(user=ctx.user), a,
                           [{"email": f"guided-demo-{stamp}-{secrets.token_hex(2)}@hexaiq.demo", "name": f"Demo Candidate {stamp}"}], False, None)
    tok = secrets.token_urlsafe(32)
    db.execute(text("INSERT INTO platform_state (key, data, updated_at) VALUES (:k, CAST(:d AS JSONB), now())"),
               {"k": "demo_return:" + hashlib.sha256(tok.encode()).hexdigest()[:48], "d": json.dumps({"user_id": ctx.user.id, "exp": time.time() + RETURN_TTL_S})})
    db.commit()
    link = links[0]
    return {"assessment_id": a.id, "title": a.title, "session_id": link["session_id"], "join_token": link["join_token"], "return_token": tok,
            "candidate": f"Demo Candidate {stamp}"}


@router.post("/api/demo/return")
def return_from_demo(body: ReturnIn, request: Request, response: Response, db=Depends(get_db)):
    """Single use, 45-minute lifetime, issued only to a signed-in administrator who started a demo."""
    from .api import _me
    auth.rate_limit(db, f"demo-return:{auth.client_ip(request)}", 20, 300)
    key = "demo_return:" + hashlib.sha256(body.token.strip().encode()).hexdigest()[:48]
    row = db.execute(text("DELETE FROM platform_state WHERE key = :k RETURNING data"), {"k": key}).first()
    data = row[0] if row else None
    if not data or data.get("exp", 0) < time.time():
        db.commit()
        raise DomainError(401, "bad_return_token", "The demo has expired. Sign in again.")
    u = db.get(m.User, data["user_id"])
    if u is None or u.role != "ADMIN":
        raise DomainError(401, "bad_return_token", "The demo has expired. Sign in again.")
    tok, a = auth.create_auth_session(db, u)
    db.commit()
    auth.set_cookie(response, tok)
    return _me(Ctx(u, a), db)
