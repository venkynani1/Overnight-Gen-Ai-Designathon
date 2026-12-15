"""Demo results portal: a stand-in for a company's HR system, to try the webhook integration end to end.

An admin creates it from Integrations. HexaIQ then sends the company's webhook events to the portal's receiving
address, exactly as it would to a real system. The portal checks each delivery's signature with the shared webhook
secret and stores what arrived. The portal has its own sign-in (a username and password shown once), separate from
HexaIQ logins, so it can be handed to whoever owns the HR side.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from . import auth
from . import models as m
from .auth import Ctx, role
from .config import get_settings
from .db import get_db
from .service import DomainError

router = APIRouter()
KEEP = 500


def receive_url(pid: str) -> str:
    return f"{get_settings().public_url.rstrip('/')}/api/demo-portal/{pid}/receive"


@router.post("/api/admin/integrations/demo-portal")
def create_portal(ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    """Create (or replace) the company's demo portal and point the webhook at it, with every event."""
    from .integrations import EVENTS, _settings
    for old in db.execute(select(m.DemoPortal).where(m.DemoPortal.org_id == ctx.user.org_id)).scalars():
        db.execute(m.PortalEvent.__table__.delete().where(m.PortalEvent.portal_id == old.id))
        db.delete(old)
    db.flush()
    username = f"hr-{secrets.token_hex(3)}"
    pw = secrets.token_urlsafe(9)
    p = m.DemoPortal(org_id=ctx.user.org_id, username=username, password_hash=auth.hash_password(pw))
    db.add(p)
    db.flush()
    st = _settings(db, ctx.user.org_id)
    old_hook = (st.data or {}).get("webhook") or {}
    hook = {"url": receive_url(p.id), "enabled": True, "events": list(EVENTS),
            "secret": old_hook.get("secret") or "whsec_" + secrets.token_urlsafe(24), "demo_portal": p.id}
    st.data = {**(st.data or {}), "webhook": hook}
    db.commit()
    return {"portal": {"id": p.id, "url": f"{get_settings().public_url.rstrip('/')}/portal", "username": username, "password": pw,
                       "receives_at": hook["url"]},
            "note": "The password is shown once. The company's webhook now sends every event to this portal; change the webhook address to stop."}


@router.get("/api/admin/integrations/demo-portal")
def portal_status(ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    p = db.execute(select(m.DemoPortal).where(m.DemoPortal.org_id == ctx.user.org_id)).scalars().first()
    if p is None:
        return {"portal": None}
    n = db.execute(select(func.count()).select_from(m.PortalEvent).where(m.PortalEvent.portal_id == p.id)).scalar()
    from .integrations import _settings
    hook = (_settings(db, ctx.user.org_id).data or {}).get("webhook") or {}
    return {"portal": {"id": p.id, "url": f"{get_settings().public_url.rstrip('/')}/portal", "username": p.username, "events": n,
                       "connected": hook.get("url") == receive_url(p.id) and bool(hook.get("enabled"))}}


@router.post("/api/demo-portal/{pid}/receive")
async def receive(pid: str, request: Request, db=Depends(get_db)):
    """The portal's receiving address. Like a real receiver, it verifies the signature on the raw body."""
    from .integrations import _settings, sign
    body = await request.body()
    if len(body) > 200_000:
        raise DomainError(413, "too_large", "Too large.")
    p = db.get(m.DemoPortal, pid)
    if p is None:
        raise DomainError(404, "not_found", "No such portal.")
    auth.rate_limit(db, f"portal-recv:{pid}", 300, 60)
    secret = ((_settings(db, p.org_id).data or {}).get("webhook") or {}).get("secret") or ""
    ok = bool(secret) and hmac.compare_digest(request.headers.get("x-hexaiq-signature", ""), sign(secret, body))
    try:
        data = json.loads(body or b"{}")
    except ValueError:
        data = {"raw": body[:2000].decode("utf-8", "replace")}
    db.add(m.PortalEvent(portal_id=pid, event=(request.headers.get("x-hexaiq-event") or str(data.get("event") or "unknown"))[:40],
                         delivery_id=(request.headers.get("x-hexaiq-delivery") or "")[:64] or None, signature_ok=ok, body=data if isinstance(data, dict) else {"value": data}))
    db.flush()
    extra = db.execute(select(m.PortalEvent.id).where(m.PortalEvent.portal_id == pid).order_by(m.PortalEvent.received_at.desc()).offset(KEEP)).scalars().all()
    if extra:
        db.execute(m.PortalEvent.__table__.delete().where(m.PortalEvent.id.in_(extra)))
    db.commit()
    if not ok:   # a real receiver must refuse unsigned data; the portal still keeps it so the admin can see why
        raise DomainError(401, "bad_signature", "Signature did not match the webhook secret.")
    return {"received": True}


class LoginIn(BaseModel):
    username: str = Field(max_length=80)
    password: str = Field(max_length=200)


def _portal(db, request: Request) -> m.DemoPortal:
    tok = request.headers.get("x-portal-token") or ""
    if not tok:
        raise DomainError(401, "unauthenticated", "Sign in to the portal.")
    h = hashlib.sha256(tok.encode()).hexdigest()
    p = db.execute(select(m.DemoPortal).where(m.DemoPortal.session_hash == h)).scalars().first()
    if p is None or not p.session_expires or p.session_expires < m.now():
        raise DomainError(401, "unauthenticated", "Your portal sign-in has ended. Sign in again.")
    return p


@router.post("/api/demo-portal/login")
def portal_login(body: LoginIn, request: Request, db=Depends(get_db)):
    auth.rate_limit(db, f"portal-login:{auth.client_ip(request)}", 20, 600)
    p = db.execute(select(m.DemoPortal).where(m.DemoPortal.username == body.username.strip().lower())).scalars().first()
    if p is None or not auth.verify_password(p.password_hash, body.password):
        raise DomainError(401, "bad_login", "Username or password is not right.")
    tok = secrets.token_urlsafe(32)
    p.session_hash, p.session_expires = hashlib.sha256(tok.encode()).hexdigest(), m.now() + timedelta(hours=12)
    org = db.get(m.Organization, p.org_id)
    db.commit()
    return {"token": tok, "company": org.name if org else "", "username": p.username}


@router.get("/api/demo-portal/results")
def portal_results(request: Request, db=Depends(get_db)):
    p = _portal(db, request)
    org = db.get(m.Organization, p.org_id)
    rows = db.execute(select(m.PortalEvent).where(m.PortalEvent.portal_id == p.id).order_by(m.PortalEvent.received_at.desc()).limit(200)).scalars().all()
    return {"company": org.name if org else "", "username": p.username, "receives_at": receive_url(p.id),
            "events": [{"id": r.id, "event": r.event, "delivery_id": r.delivery_id, "signature_ok": r.signature_ok, "received_at": r.received_at.isoformat(),
                        "body": r.body} for r in rows]}


@router.post("/api/demo-portal/logout")
def portal_logout(request: Request, db=Depends(get_db)):
    try:
        p = _portal(db, request)
        p.session_hash, p.session_expires = None, None
        db.commit()
    except DomainError:
        pass
    return {"ok": True}


DEMO_PORTAL_ADMIN = "hexaiqadmin@hexaware.com"   # the demo company whose results portal the sign-in page opens


def _demo_portal(db) -> m.DemoPortal | None:
    u = db.execute(select(m.User).where(m.User.email == DEMO_PORTAL_ADMIN)).scalar_one_or_none()
    if u is None:
        return None
    return db.execute(select(m.DemoPortal).where(m.DemoPortal.org_id == u.org_id).order_by(m.DemoPortal.created_at.desc())).scalars().first()


@router.get("/api/demo-portal/demo")
def demo_portal_info(db=Depends(get_db)):
    """For the sign-in page's demo buttons: whether a demo results portal exists (never its password)."""
    if not get_settings().demo_mode:
        return {"available": False}
    p = _demo_portal(db)
    return {"available": p is not None, "username": p.username if p else None}


@router.post("/api/demo-portal/demo-login")
def demo_portal_login(request: Request, db=Depends(get_db)):
    """One-click sign-in to the demo results portal, only while DEMO_MODE is on. No password goes to the browser."""
    if not get_settings().demo_mode:
        raise DomainError(404, "not_found", "Not found.")
    auth.rate_limit(db, f"portal-demo:{auth.client_ip(request)}", 30, 60)
    p = _demo_portal(db)
    if p is None:
        raise DomainError(404, "no_portal", "No demo results portal yet. Create one on the Integrations page as the HexaIQ admin.")
    tok = secrets.token_urlsafe(32)
    p.session_hash, p.session_expires = hashlib.sha256(tok.encode()).hexdigest(), m.now() + timedelta(hours=12)
    org = db.get(m.Organization, p.org_id)
    db.commit()
    return {"token": tok, "company": org.name if org else "", "username": p.username}
