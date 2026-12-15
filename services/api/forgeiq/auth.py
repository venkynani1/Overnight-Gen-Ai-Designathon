"""Authentication: Argon2id password hashing (argon2-cffi), opaque server-side sessions in
HTTP-only SameSite cookies, CSRF header for mutations, hashed single-use join tokens."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, Request
from sqlalchemy import select, text

from . import models as m
from .config import get_settings
from .db import get_db
from .service import DomainError, utcnow

COOKIE = "fq_session"
ph = PasswordHasher()
SESSION_HOURS = 12


def hash_token(tok: str) -> str:
    return hashlib.sha256(tok.encode()).hexdigest()


def hash_password(pw: str) -> str:
    return ph.hash(pw)


def verify_password(hash_: str | None, pw: str) -> bool:
    if not hash_:
        return False
    try:
        return ph.verify(hash_, pw)
    except (VerifyMismatchError, Exception):
        return False


def client_ip(request) -> str:
    """Real client address. Behind Vercel's edge the socket peer is the platform, so use the header the edge sets
    (it overwrites any client-supplied value); fall back to the socket peer locally."""
    h = request.headers
    ip = h.get("x-real-ip") or (h.get("x-forwarded-for") or "").split(",")[0].strip()
    ip = (ip or (request.client.host if request.client else "?"))[:64]
    # Only used as a rate-limit key: store a keyed hash, never the address itself.
    return hashlib.sha256(((get_settings().app_secret or "hexaiq") + "|" + ip).encode()).hexdigest()[:24]


def rate_limit(db, key: str, limit: int, window_s: int):
    win = int(time.time()) // window_s
    n = db.execute(text("INSERT INTO rate_buckets (key, window_start, count) VALUES (:k, :w, 1) "
                        "ON CONFLICT (key, window_start) DO UPDATE SET count = rate_buckets.count + 1 RETURNING count"),
                   {"k": key[:200], "w": win}).scalar_one()
    db.commit()
    if n > limit:
        raise DomainError(429, "rate_limited", "Too many requests. Please wait a moment and try again.")


def create_auth_session(db, user: m.User) -> tuple[str, m.AuthSession]:
    tok = secrets.token_urlsafe(32)
    a = m.AuthSession(user_id=user.id, token_hash=hash_token(tok), csrf_token=secrets.token_urlsafe(24),
                      expires_at=utcnow() + timedelta(hours=SESSION_HOURS))
    db.add(a)
    return tok, a


def set_cookie(response, tok: str):
    s = get_settings()
    response.set_cookie(COOKIE, tok, httponly=True, samesite="lax", secure=s.cookie_secure,
                        max_age=SESSION_HOURS * 3600, path="/")


def new_join_token(db, session_id: str, hours: int = 72) -> str:
    tok = secrets.token_urlsafe(24)
    db.add(m.JoinToken(token_hash=hash_token(tok), session_id=session_id, expires_at=utcnow() + timedelta(hours=hours)))
    return tok


class Ctx:
    def __init__(self, user: m.User, auth: m.AuthSession):
        self.user, self.auth = user, auth


def current(request: Request, db=Depends(get_db)) -> Ctx:
    tok = request.cookies.get(COOKIE)
    if not tok:
        raise DomainError(401, "unauthenticated", "Please sign in.")
    a = db.execute(select(m.AuthSession).where(m.AuthSession.token_hash == hash_token(tok))).scalar_one_or_none()
    if a is None or a.expires_at < utcnow():
        raise DomainError(401, "unauthenticated", "Your sign-in has expired. Please sign in again.")
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        supplied = request.headers.get("x-csrf-token", "")
        if not hmac.compare_digest(supplied.encode(), a.csrf_token.encode()):
            raise DomainError(403, "csrf", "Security token missing or invalid. Reload the page and try again.")
    user = db.get(m.User, a.user_id)
    request.state.role = user.role if user else None   # lets the audit middleware skip candidates without a query
    # End the read-only transaction now so the pooled connection goes back to the pool while this request waits for
    # a worker thread. Loaded objects stay usable (expire_on_commit=False); the handler opens a new transaction.
    db.commit()
    return Ctx(user, a)


def role(*roles: str):
    def dep(ctx: Ctx = Depends(current), db=Depends(get_db)) -> Ctx:
        if ctx.user.role not in roles:
            raise DomainError(403, "forbidden", "You do not have access to this resource.")
        if ctx.user.role in ("ADMIN", "EVALUATOR"):
            org = db.get(m.Organization, ctx.user.org_id)
            if org is not None and org.status == "SUSPENDED":
                raise DomainError(403, "company_suspended", "Your company's HexaIQ account is suspended. Contact HexaIQ to restore access.")
            demo_end = (org.plan or {}).get("demo_expires_at") if org is not None and (org.plan or {}).get("demo") else None
            if demo_end and demo_end < m.now().isoformat():
                raise DomainError(403, "demo_ended", "This demo access has ended. Contact HexaIQ to extend it or to set up your company account.")
            db.commit()
        return ctx
    return dep


def authorize_session(db, ctx: Ctx, session_id: str, staff_ok: bool = True) -> m.Session:
    """Resource ownership check used by every session route and the event stream. An opaque ID is not authorization."""
    sess = db.get(m.Session, session_id)
    if sess is not None:
        if ctx.user.role == "CANDIDATE":
            if sess.candidate_id == ctx.user.id:
                from .seb import enforce
                enforce(db, sess)   # Safe Exam Browser assessments: only requests from the configured SEB
                return sess
        elif staff_ok and db.get(m.Assessment, sess.assessment_id).org_id == ctx.user.org_id:
            return sess
    raise DomainError(404, "not_found", "Session not found.")
