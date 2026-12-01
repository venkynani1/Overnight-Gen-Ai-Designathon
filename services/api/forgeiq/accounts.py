"""Account self-service: change password (signed in) and forgot/reset password (signed, single-use email link)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import html
import logging
import time
from types import SimpleNamespace

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from . import auth, mailer
from . import models as m
from .auth import Ctx, current
from .config import get_settings
from .db import get_db
from .service import DomainError

router = APIRouter()
log = logging.getLogger("forgeiq.accounts")
RESET_MINUTES = 30
GENERIC = "If an account exists for that email, a reset link is on its way. It works once and expires in 30 minutes."


def _check_new(pw: str):
    if len(pw) < 8:
        raise DomainError(422, "weak_password", "Use at least 8 characters.")
    if pw.lower() == pw or pw.upper() == pw or not any(c.isdigit() for c in pw):
        raise DomainError(422, "weak_password", "Use upper- and lower-case letters and at least one number.")


def _key() -> bytes:
    s = get_settings().app_secret
    if not s:
        raise DomainError(503, "not_configured", "Password reset is not configured on this server.")
    return hashlib.sha256(("reset:" + s).encode()).digest()


def _sign(uid: str, exp: int, pw_hash: str) -> str:
    # Bound to the current password hash: the link stops working as soon as the password changes (single use).
    return hmac.new(_key(), f"{uid}|{exp}|{pw_hash}".encode(), hashlib.sha256).hexdigest()[:40]


def make_token(u: m.User, now: float | None = None) -> str:
    exp = int((time.time() if now is None else now) + RESET_MINUTES * 60)
    raw = f"{u.id}.{exp}.{_sign(u.id, exp, u.password_hash or '')}"
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def read_token(db, token: str) -> m.User:
    bad = DomainError(400, "bad_reset_link", "This reset link is invalid, expired or already used. Request a new one.")
    try:
        raw = base64.urlsafe_b64decode(token.strip() + "=" * (-len(token.strip()) % 4)).decode()
        uid, exp_s, sig = raw.split(".")
        exp = int(exp_s)
    except Exception:
        raise bad from None
    u = db.get(m.User, uid)
    if u is None or u.is_synthetic or not u.password_hash or exp < time.time():
        raise bad
    if not hmac.compare_digest(sig, _sign(uid, exp, u.password_hash)):
        raise bad
    return u


def _set_password(db, u: m.User, pw: str, keep: str | None = None):
    u.password_hash = auth.hash_password(pw)
    u.must_change_password = False
    q = delete(m.AuthSession).where(m.AuthSession.user_id == u.id)
    if keep:
        q = q.where(m.AuthSession.id != keep)
    db.execute(q)   # sign out every other device


class ChangeIn(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: str = Field(max_length=200)


class ForgotIn(BaseModel):
    email: str = Field(max_length=200)


class ResetIn(BaseModel):
    token: str = Field(max_length=400)
    new_password: str = Field(max_length=200)


@router.post("/api/auth/change-password")
def change_password(body: ChangeIn, ctx: Ctx = Depends(current), db=Depends(get_db)):
    auth.rate_limit(db, f"pwchange:{ctx.user.id}", 10, 300)
    u = db.get(m.User, ctx.user.id)
    if not u.password_hash:
        raise DomainError(409, "no_password", "This account signs in with an invitation link and has no password.")
    if not auth.verify_password(u.password_hash, body.current_password):
        raise DomainError(400, "bad_current_password", "Your current password is incorrect.")
    if body.new_password == body.current_password:
        raise DomainError(422, "same_password", "Choose a password different from your current one.")
    _check_new(body.new_password)
    _set_password(db, u, body.new_password, keep=ctx.auth.id)
    db.commit()
    return {"ok": True, "message": "Password changed. Other devices have been signed out."}


@router.post("/api/auth/forgot-password")
def forgot_password(body: ForgotIn, request: Request, db=Depends(get_db)):
    auth.rate_limit(db, f"forgot:{auth.client_ip(request)}", 5, 300)
    email = body.email.lower().strip()
    auth.rate_limit(db, f"forgot-email:{email}", 3, 900)
    u = db.execute(select(m.User).where(m.User.email == email)).scalar_one_or_none()
    if u is None or u.is_synthetic or not u.password_hash:
        return {"ok": True, "message": GENERIC}
    s = get_settings()
    if not s.app_secret:
        log.error("password reset requested but APP_SECRET is not set; no email sent")
        return {"ok": True, "message": GENERIC}
    link = f"{s.public_url.rstrip('/')}/reset-password?token={make_token(u)}"
    name = html.escape(u.display_name or "there")
    rendered = {
        "subject": "Reset your HexaIQ password",
        "text": f"Hi {u.display_name or 'there'},\n\nUse this link to choose a new HexaIQ password. It works once and expires in "
                f"{RESET_MINUTES} minutes:\n{link}\n\nIf you did not ask for this, ignore this email; your password stays the same.\n",
        "html": f"<p>Hi {name},</p><p>Use the button below to choose a new HexaIQ password. It works once and expires in {RESET_MINUTES} minutes.</p>"
                f'<p><a href="{html.escape(link)}" style="background:#0d2af2;color:#fff;padding:10px 18px;border-radius:8px;text-decoration:none">Reset password</a></p>'
                "<p style=\"color:#64748b;font-size:13px\">If you did not ask for this, ignore this email; your password stays the same.</p>",
    }
    out = SimpleNamespace(email=u.email, attempts=0, status=None, error=None, provider=None, provider_message_id=None, sent_at=None)
    mailer.send(out, rendered)
    log.info("password reset email for user %s: %s %s", u.id, out.status, out.error or "")
    return {"ok": True, "message": GENERIC}


@router.post("/api/auth/reset-password")
def reset_password(body: ResetIn, request: Request, db=Depends(get_db)):
    auth.rate_limit(db, f"reset:{auth.client_ip(request)}", 10, 300)
    u = read_token(db, body.token)
    _check_new(body.new_password)
    _set_password(db, u, body.new_password)
    db.commit()
    return {"ok": True, "message": "Password updated. Sign in with your new password."}
