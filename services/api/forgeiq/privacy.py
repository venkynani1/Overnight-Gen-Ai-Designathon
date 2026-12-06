"""Privacy operations: invitation unsubscribe and automatic deletion of proctoring images after the retention period."""
from __future__ import annotations

import base64
import hmac
import time
from datetime import timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from . import mailer
from . import models as m
from .auth import Ctx, role
from .db import get_db
from .service import DomainError, utcnow

router = APIRouter()


class OptOutIn(BaseModel):
    e: str = Field(min_length=2, max_length=400)
    t: str = Field(min_length=8, max_length=64)
    subscribe: bool = False


def _email(body: OptOutIn) -> str:
    try:
        email = base64.urlsafe_b64decode(body.e + "=" * (-len(body.e) % 4)).decode()
    except (ValueError, UnicodeDecodeError):
        raise DomainError(422, "bad_link", "This unsubscribe link is not valid.")
    if "@" not in email or not hmac.compare_digest(mailer.optout_token(email), body.t):
        raise DomainError(422, "bad_link", "This unsubscribe link is not valid.")
    return email


@router.post("/api/email/opt-out")
def opt_out(body: OptOutIn, db=Depends(get_db)):
    """Public (the signed link is the proof). Unsubscribing stops invitation emails from every company on HexaIQ;
    an assessment link someone already has keeps working."""
    email = _email(body)
    row = db.get(m.EmailOptOut, mailer.email_hash(email))
    if body.subscribe:
        if row is not None:
            db.delete(row)
    elif row is None:
        db.add(m.EmailOptOut(email_hash=mailer.email_hash(email)))
    db.commit()
    masked = email[0] + "•••" + email[email.index("@"):]
    return {"email": masked, "unsubscribed": not body.subscribe}


# ------------------------------------------------------------------ retention

_last_run = 0.0


def purge(db) -> dict:
    """Delete proctoring stills and identity photos of attempts that finished more than the assessment's retention
    period ago (90 days by default), and sign-in sessions that expired over a day ago. Scores, prompts and code stay
    with the hiring company until it deletes the assessment."""
    now = utcnow()
    photos = stills = 0
    rows = db.execute(select(m.Session, m.Assessment.retention_days).join(m.Assessment, m.Assessment.id == m.Session.assessment_id)
                      .where(m.Session.started_at.is_not(None))).all()
    for s, days in rows:
        ended = s.submitted_at or (s.started_at + timedelta(seconds=(s.time_limit_s or 0) + 86400))
        if ended > now - timedelta(days=days or 90):
            continue
        if s.identity_photo:
            s.identity_photo = None
            photos += 1
        stills += db.execute(delete(m.ProctorSnapshot).where(m.ProctorSnapshot.session_id == s.id)).rowcount or 0
    signins = db.execute(delete(m.AuthSession).where(m.AuthSession.expires_at < now - timedelta(days=1))).rowcount or 0
    db.commit()
    return {"identity_photos_deleted": photos, "camera_stills_deleted": stills, "expired_signins_deleted": signins}


def purge_now_and_then(db) -> None:
    """Called from busy admin pages: runs the retention clean-up at most once an hour per server instance."""
    global _last_run
    if time.time() - _last_run < 3600:
        return
    _last_run = time.time()
    try:
        purge(db)
    except Exception:   # never break the page that triggered it
        db.rollback()


@router.post("/api/admin/privacy/purge")
def run_purge(ctx: Ctx = Depends(role("SUPER_ADMIN")), db=Depends(get_db)):
    return purge(db)
