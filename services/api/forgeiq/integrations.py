"""Integrations: signed webhooks for applicant-tracking systems and other tools, and read-only share links for scorecards.

Webhook events: attempt.scored, candidate.decision, test. Each POST carries the JSON body, an `X-HexaIQ-Event` header and
`X-HexaIQ-Signature: sha256=<hex>`, the HMAC-SHA256 of the raw body with the company's webhook secret.

The body is {"id", "event", "sent_at", "data"}. `id` is the same on every retry of one event, so a receiver can ignore
duplicates; `sent_at` is signed, so a receiver can refuse old replays (we suggest a 5-minute window). A delivery that fails
(no answer or a non-2xx status) is retried after 1 min, 5 min, 30 min, 2 h and 12 h, then marked failed for good."""
from __future__ import annotations

import hashlib
import hmac
import re
import ipaddress
import json
import secrets
import socket
from datetime import timedelta
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from . import models as m
from .auth import Ctx, hash_token, role
from .config import get_settings
from .db import get_db
from .service import DomainError, utcnow

router = APIRouter()
EVENTS = ("attempt.scored", "candidate.decision")


def _settings(db, org_id: str) -> m.OrgSettings:
    s = db.get(m.OrgSettings, org_id)
    if s is None:
        s = m.OrgSettings(org_id=org_id, data={})
        db.add(s)
        db.flush()
    return s


def _safe_url(url: str) -> None:
    """Refuse addresses inside private networks, so a webhook cannot be used to reach internal services."""
    u = urlparse(url)
    local_dev = get_settings().public_url.startswith("http://localhost")
    if u.scheme != "https" and not (local_dev and u.scheme == "http"):
        raise DomainError(422, "bad_url", "Use an https:// address.")
    if not u.hostname:
        raise DomainError(422, "bad_url", "That is not a valid address.")
    if local_dev:
        return
    try:
        addrs = {ai[4][0] for ai in socket.getaddrinfo(u.hostname, u.port or 443)}
    except OSError:
        raise DomainError(422, "bad_url", "That address could not be found.")
    for ip in addrs:
        a = ipaddress.ip_address(ip)
        if a.is_private or a.is_loopback or a.is_link_local or a.is_reserved or a.is_multicast:
            raise DomainError(422, "bad_url", "Addresses inside private networks are not allowed.")


def _http_post(url: str, content: bytes, headers: dict):
    return httpx.post(url, content=content, timeout=6, headers=headers)


def sign(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


RETRY_AFTER = (timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=30), timedelta(hours=2), timedelta(hours=12))


def _send(d: m.WebhookDelivery, hook: dict) -> None:
    """One POST of this delivery's payload (re-signed with the current secret, same id and sent_at)."""
    body = json.dumps(d.payload, separators=(",", ":")).encode()
    d.last_attempt_at = utcnow()
    try:
        r = _http_post(d.url, body, {"content-type": "application/json", "user-agent": "HexaIQ-Webhooks/1",
                                     "x-hexaiq-event": d.event, "x-hexaiq-delivery": d.payload.get("id", d.id),
                                     "x-hexaiq-attempt": str(d.attempts), "x-hexaiq-signature": sign(hook["secret"], body)})
        d.status_code, d.ok = r.status_code, 200 <= r.status_code < 300
        d.error = None if d.ok else f"The receiver answered HTTP {r.status_code}."
    except httpx.HTTPError as e:
        d.status_code, d.ok, d.error = None, False, f"{type(e).__name__}: could not reach the address."
    if d.ok or d.event == "test":
        d.next_attempt_at = None
    elif d.attempts <= len(RETRY_AFTER):
        d.next_attempt_at = utcnow() + RETRY_AFTER[d.attempts - 1]
        d.error += f" Retry {d.attempts} of {len(RETRY_AFTER)} at {d.next_attempt_at.strftime('%H:%M UTC')}."
    else:
        d.next_attempt_at = None
        d.error += " No more automatic retries; use Resend."


def deliver(db, org_id: str, event: str, data: dict, hook: dict) -> m.WebhookDelivery:
    d = m.WebhookDelivery(org_id=org_id, event=event, url=hook["url"], attempts=1)
    d.id = m.uid()
    d.payload = {"id": d.id, "event": event, "sent_at": utcnow().isoformat(), "data": data}
    _send(d, hook)
    db.add(d)
    return d


def retry_due(db, org_id: str | None = None, limit: int = 50) -> int:
    """Send again every failed delivery whose retry time has come. Returns how many were tried."""
    q = select(m.WebhookDelivery).where(m.WebhookDelivery.next_attempt_at.is_not(None), m.WebhookDelivery.next_attempt_at <= utcnow())
    if org_id:
        q = q.where(m.WebhookDelivery.org_id == org_id)
    rows = db.execute(q.order_by(m.WebhookDelivery.next_attempt_at).limit(limit).with_for_update(skip_locked=True)).scalars().all()
    for d in rows:
        hook = (_settings(db, d.org_id).data or {}).get("webhook") or {}
        if not (hook.get("enabled") and hook.get("secret")):
            d.next_attempt_at, d.error = None, (d.error or "") + " Not retried: the webhook was switched off."
            continue
        d.attempts += 1
        _send(d, hook)
    db.commit()
    return len(rows)


def fire(db, org_id: str, event: str, data: dict) -> None:
    """Send an event if the company has a webhook for it. Never raises: the action that caused it has already happened."""
    try:
        hook = (_settings(db, org_id).data or {}).get("webhook") or {}
        if hook.get("enabled") and hook.get("url") and event in (hook.get("events") or EVENTS):
            deliver(db, org_id, event, data, hook)
            db.commit()
            retry_due(db, org_id, limit=10)   # a new event is a good moment to retry this company's waiting deliveries
    except Exception:
        db.rollback()


def scored_payload(db, sess: m.Session, card: m.Scorecard) -> dict:
    a = db.get(m.Assessment, sess.assessment_id)
    u = db.get(m.User, sess.candidate_id)
    parts: dict = {}
    for c in card.criteria:
        p = parts.setdefault(c.component.lower(), {"points": 0.0, "max": 0.0})
        p["points"] += c.points
        p["max"] += c.max_points
    return {"session_id": sess.id, "assessment": {"id": a.id, "title": a.title}, "candidate": {"name": u.display_name, "email": u.email},
            "attempt": sess.attempt, "problem_index": sess.problem_index, "problem_count": sess.problem_count,
            "total": round(card.total, 2), "pass_mark": a.pass_mark, "passed": card.total >= a.pass_mark, "review_status": card.status,
            "parts": {k: {"points": round(v["points"], 2), "max": round(v["max"], 2)} for k, v in parts.items()}}


class WebhookIn(BaseModel):
    url: str = Field(default="", max_length=500)
    enabled: bool = False
    events: list[str] = Field(default_factory=lambda: list(EVENTS))
    rotate_secret: bool = False


def _hook_view(hook: dict) -> dict:
    return {"url": hook.get("url", ""), "enabled": bool(hook.get("enabled")), "events": hook.get("events") or list(EVENTS),
            "secret": hook.get("secret", ""), "available_events": list(EVENTS)}


@router.get("/api/admin/integrations/webhook")
def get_webhook(ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    st = _settings(db, ctx.user.org_id)
    hook = (st.data or {}).get("webhook") or {}
    if not hook.get("secret"):
        hook = {**hook, "secret": "whsec_" + secrets.token_urlsafe(24)}
        st.data = {**(st.data or {}), "webhook": hook}
        db.commit()
    try:
        retry_due(db, ctx.user.org_id, limit=10)   # opening this page also sends any retries that are due
    except Exception:
        db.rollback()
    rows = db.execute(select(m.WebhookDelivery).where(m.WebhookDelivery.org_id == ctx.user.org_id)
                      .order_by(m.WebhookDelivery.created_at.desc()).limit(25)).scalars().all()
    return {**_hook_view(hook), "deliveries": [{"id": d.id, "event": d.event, "ok": d.ok, "status_code": d.status_code, "error": d.error,
                                                "at": d.created_at.isoformat(), "attempts": d.attempts,
                                                "next_attempt_at": d.next_attempt_at.isoformat() if d.next_attempt_at else None}
                                               for d in rows]}


@router.post("/api/admin/integrations/webhook/deliveries/{did}/resend")
def resend(did: str, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    """Send one delivery again now (same id, so the receiver can tell it is a repeat)."""
    d = db.get(m.WebhookDelivery, did)
    if d is None or d.org_id != ctx.user.org_id:
        raise DomainError(404, "not_found", "Delivery not found.")
    hook = (_settings(db, ctx.user.org_id).data or {}).get("webhook") or {}
    if not hook.get("enabled") or not hook.get("url"):
        raise DomainError(409, "no_webhook", "Switch the webhook on first.")
    _safe_url(hook["url"])
    d.url, d.attempts = hook["url"], d.attempts + 1
    _send(d, hook)
    if not d.ok:
        d.next_attempt_at = None   # a manual resend does not restart the automatic schedule
    db.commit()
    return {"ok": d.ok, "status_code": d.status_code, "error": d.error, "attempts": d.attempts}


@router.get("/api/cron/webhooks")
def cron_retry(request: Request, db=Depends(get_db)):
    """Scheduled retry sweep (Vercel Cron, or a Kubernetes CronJob). Needs CRON_SECRET as a bearer token."""
    secret = get_settings().cron_secret
    if not secret or not hmac.compare_digest(request.headers.get("authorization", "").encode(), f"Bearer {secret}".encode()):
        raise DomainError(404, "not_found", "Not found.")
    return {"retried": retry_due(db, limit=200)}


@router.put("/api/admin/integrations/webhook")
def put_webhook(body: WebhookIn, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    if body.url:
        _safe_url(body.url)
    if body.enabled and not body.url:
        raise DomainError(422, "bad_url", "Enter the address to send events to.")
    if any(e not in EVENTS for e in body.events):
        raise DomainError(422, "bad_event", f"Events: {', '.join(EVENTS)}.")
    st = _settings(db, ctx.user.org_id)
    old = (st.data or {}).get("webhook") or {}
    secret = "whsec_" + secrets.token_urlsafe(24) if body.rotate_secret or not old.get("secret") else old["secret"]
    hook = {"url": body.url.strip(), "enabled": body.enabled, "events": list(dict.fromkeys(body.events)), "secret": secret}
    st.data = {**(st.data or {}), "webhook": hook}
    db.commit()
    return _hook_view(hook)


@router.post("/api/admin/integrations/webhook/test")
def test_webhook(ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    hook = (_settings(db, ctx.user.org_id).data or {}).get("webhook") or {}
    if not hook.get("url"):
        raise DomainError(409, "no_webhook", "Save a webhook address first.")
    _safe_url(hook["url"])
    d = deliver(db, ctx.user.org_id, "test", {"message": "Test event from HexaIQ. If you can read this, the webhook works."}, hook)
    db.commit()
    return {"ok": d.ok, "status_code": d.status_code, "error": d.error}


# ------------------------------------------------------------------ share links

class ShareIn(BaseModel):
    days: int = Field(default=14, ge=1, le=90)


def _own_session(db, ctx: Ctx, sid: str) -> m.Session:
    s = db.get(m.Session, sid)
    if s is None or db.get(m.Assessment, s.assessment_id).org_id != ctx.user.org_id:
        raise DomainError(404, "not_found", "Attempt not found.")
    return s


@router.post("/api/sessions/{sid}/share")
def create_share(sid: str, body: ShareIn, ctx: Ctx = Depends(role("ADMIN", "EVALUATOR")), db=Depends(get_db)):
    s = _own_session(db, ctx, sid)
    tok = secrets.token_urlsafe(24)
    link = m.ShareLink(org_id=ctx.user.org_id, session_id=s.id, token_hash=hash_token(tok), expires_at=utcnow() + timedelta(days=body.days),
                       created_by=ctx.user.id)
    db.add(link)
    db.commit()
    return {"id": link.id, "url": f"{get_settings().public_url}/share/{tok}", "expires_at": link.expires_at.isoformat()}


@router.get("/api/sessions/{sid}/share-links")
def list_shares(sid: str, ctx: Ctx = Depends(role("ADMIN", "EVALUATOR")), db=Depends(get_db)):
    s = _own_session(db, ctx, sid)
    rows = db.execute(select(m.ShareLink).where(m.ShareLink.session_id == s.id).order_by(m.ShareLink.created_at.desc())).scalars().all()
    return [{"id": r.id, "expires_at": r.expires_at.isoformat(), "revoked": r.revoked_at is not None, "created_at": r.created_at.isoformat()} for r in rows]


@router.delete("/api/share-links/{lid}")
def revoke_share(lid: str, ctx: Ctx = Depends(role("ADMIN", "EVALUATOR")), db=Depends(get_db)):
    r = db.get(m.ShareLink, lid)
    if r is None or r.org_id != ctx.user.org_id:
        raise DomainError(404, "not_found", "Link not found.")
    r.revoked_at = utcnow()
    db.commit()
    return {"id": r.id, "revoked": True}


@router.get("/api/share/{token}")
def view_share(token: str, db=Depends(get_db)):
    """Public, read-only: the scorecard and how each mark was reached. No email address, prompts text, code or camera images."""
    r = db.execute(select(m.ShareLink).where(m.ShareLink.token_hash == hash_token(token))).scalar_one_or_none()
    if r is None or r.revoked_at is not None or r.expires_at < utcnow():
        raise DomainError(404, "link_expired", "This link has expired or was withdrawn. Ask the company for a new one.")
    s = db.get(m.Session, r.session_id)
    a = db.get(m.Assessment, s.assessment_id)
    org = db.get(m.Organization, a.org_id)
    group = db.execute(select(m.Session).where(m.Session.group_id == s.group_id).order_by(m.Session.problem_index)).scalars().all() if s.group_id else [s]
    problems = []
    for x in group:
        card = db.execute(select(m.Scorecard).where(m.Scorecard.session_id == x.id, m.Scorecard.is_current)).scalar_one_or_none()
        problems.append({"title": db.get(m.ChallengeVersion, x.challenge_version_id).challenge.title, "status": x.status,
                         "total": round(card.total, 2) if card else None, "review_status": card.status if card else None,
                         "criteria": [] if card is None else [{"component": c.component, "dimension": c.dimension, "points": round(c.points, 2),
                                                               "max": round(c.max_points, 2), "rationale": c.rationale} for c in card.criteria]})
    totals = [p["total"] for p in problems if p["total"] is not None]
    return {"company": org.name if org and not org.is_platform else "HexaIQ", "assessment": a.title,
            "candidate": db.get(m.User, s.candidate_id).display_name, "pass_mark": a.pass_mark, "decision": s.decision,
            "total": round(sum(totals) / len(totals), 2) if totals else None, "problems": problems, "expires_at": r.expires_at.isoformat()}


# ------------------------------------------------------------------ email: test the configured provider
class EmailTestIn(BaseModel):
    to: str = Field(min_length=3, max_length=254)


@router.post("/api/admin/email/test")
def email_test(body: EmailTestIn, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    """Send one short test message through the configured provider and report the exact outcome (nothing is stored)."""
    from . import auth, mailer
    auth.rate_limit(db, f"email-test:{ctx.user.id}", 5, 600)
    to = body.to.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", to):
        raise DomainError(422, "bad_email", "Enter a valid email address.")
    status = mailer.provider_status()
    probe = m.Invitation(email=to, candidate_name="test", status="NOT_SENT")   # never added to the session: not saved
    rendered = {"subject": "HexaIQ test email", "text": "This is a test from HexaIQ. If you can read it, invitation emails work.",
                "html": "<p>This is a test from HexaIQ. If you can read it, invitation emails work.</p>"}
    mailer.send(probe, rendered)
    db.rollback()
    return {"provider": status, "sent": probe.status == "SENT", "status": probe.status, "error": probe.error}
