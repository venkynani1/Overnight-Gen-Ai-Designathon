"""Audit log: every change staff make, recorded automatically by a middleware, plus sign-ins.
Only the action, the ids in the address and the outcome are kept. Request bodies (which can hold passwords or
candidate data) are never stored."""
from __future__ import annotations

import csv
import io
from types import SimpleNamespace

import anyio
from anyio.lowlevel import RunVar
from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from sqlalchemy import or_, select

from . import models as m
from .auth import COOKIE, Ctx, client_ip, hash_token, role
from .db import get_db, session_scope

router = APIRouter()
STAFF = {"ADMIN", "EVALUATOR", "SUPER_ADMIN"}
SKIP = ("/api/auth/me", "/api/builder/chat", "/api/email/opt-out", "/api/status", "/api/contact")

# Readable names for the common actions; anything else is shown as its method and route.
LABELS = {
    "POST /api/assessments": "Created an assessment",
    "PATCH /api/assessments/{aid}": "Edited an assessment",
    "DELETE /api/assessments/{aid}": "Deleted an assessment",
    "POST /api/assessments/{aid}/duplicate": "Duplicated an assessment",
    "POST /api/assessments/{aid}/archive": "Archived or restored an assessment",
    "POST /api/assessments/{aid}/candidates": "Invited candidates",
    "POST /api/invitations/{iid}/resend": "Re-sent an invitation",
    "POST /api/challenges": "Created a problem",
    "PATCH /api/challenges/{cid}": "Renamed a problem",
    "PUT /api/challenge-versions/{vid}": "Edited a problem draft",
    "DELETE /api/challenge-versions/{vid}": "Discarded a problem draft",
    "POST /api/challenge-versions/{vid}/publish": "Published a problem version",
    "POST /api/challenges/{cid}/versions": "Started a new problem version",
    "POST /api/problems/upload": "Uploaded a problem",
    "POST /api/review/sessions/{sid}/review": "Reviewed a scorecard",
    "POST /api/review/sessions/{sid}/integrity-review": "Recorded an integrity review",
    "POST /api/review/events/{eid}/label": "Labelled a detected signal",
    "POST /api/study/blind/{sid}": "Submitted a blind grade",
    "POST /api/admin/sessions/{sid}/resume": "Resumed an interrupted attempt",
    "PATCH /api/sessions/{sid}/decision": "Recorded a hiring decision",
    "POST /api/sessions/{sid}/share": "Created a share link",
    "DELETE /api/share-links/{lid}": "Revoked a share link",
    "POST /api/admin/privacy/requests": "Handled a candidate data request",
    "PUT /api/admin/integrations/webhook": "Changed webhook settings",
    "POST /api/admin/integrations/webhook/test": "Sent a test webhook",
    "POST /api/builder/approve": "Created an assessment with the AI builder",
    "POST /api/email-templates": "Created an email template",
    "PUT /api/email-templates/{tid}": "Edited an email template",
    "DELETE /api/email-templates/{tid}": "Deleted an email template",
    "POST /api/auth/logout": "Signed out",
    "PATCH /api/super/leads/{lid}": "Updated an enquiry",
    "POST /api/super/companies": "Created a company",
    "POST /api/auth/change-password": "Changed their password",
    "PATCH /api/super/companies/{oid}": "Edited a company",
    "DELETE /api/super/companies/{oid}": "Removed a company",
    "POST /api/super/companies/{oid}/staff": "Added a company user",
    "POST /api/super/users/{uid}/reset-password": "Reset a user's password",
    "POST /api/super/companies/{oid}/invoices": "Created an invoice",
    "POST /api/super/invoices/{iid}/{action}": "Updated an invoice",
    "POST /api/sessions/{sid}/rescore": "Scored an attempt again",
    "PATCH /api/challenges/{cid}/bank": "Changed a problem's question-bank details",
    "POST /api/challenge-versions/{vid}/validate": "Checked a problem draft",
    "POST /api/builder/draft": "Drafted a problem with the AI builder",
    "POST /api/admin/privacy/purge": "Ran the data clean-up",
    "POST /api/admin/provider/verify": "Checked the AI connection",
    "POST /api/admin/provider/live-test": "Tested the AI connection",
    "POST /api/admin/cost/refresh-prices": "Refreshed AI prices",
    "PUT /api/admin/cost/assumptions": "Changed cost assumptions",
    "POST /api/admin/cost/simulate": "Ran a cost estimate",
    "POST /api/admin/requests/{rid}/reconcile": "Settled an AI usage record",
    "POST /api/email-templates/preview": "Previewed an email",
    "PUT /api/admin/own-ai": "Connected the company's own AI key",
    "POST /api/admin/own-ai/verify": "Checked the company's own AI key",
    "DELETE /api/admin/own-ai": "Removed the company's own AI key",
}


def record(db, user: m.User | None, action: str, request: Request | None = None, target: dict | None = None, status: int = 200,
           org_id: str | None = None, email: str | None = None) -> None:
    """Adds an audit row inside a savepoint, so a problem with the audit table can never block the action itself (e.g. a sign-in)."""
    try:
        with db.begin_nested():
            db.add(m.AuditEvent(org_id=org_id or (user.org_id if user else None), actor_id=user.id if user else None,
                                actor_email=(user.email if user else email), actor_role=user.role if user else None, action=action[:120],
                                target=target or {}, status_code=status, ip_hash=client_ip(request) if request else None))
            db.flush()
    except Exception:
        pass


async def middleware(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if request.method in ("GET", "HEAD", "OPTIONS") or not path.startswith("/api/") or path.startswith(SKIP):
        return response
    tok = request.cookies.get(COOKIE)
    route = request.scope.get("route")
    if not tok or route is None:
        return response
    # Only staff actions are audited. Candidates (every exam request) are skipped without touching the database:
    # this runs before the request's own session is closed, so waiting here for a thread or a connection would hold
    # that session's connection and, under load, starve the pool.
    if getattr(request.state, "role", None) not in STAFF:
        return response
    await anyio.to_thread.run_sync(_record_staff_action, request, response, tok, route, limiter=_audit_limiter())
    return response


_limiter = RunVar("audit_limiter")


def _audit_limiter():
    """One small limiter per event loop, separate from the request threads, so audit can never block them."""
    try:
        return _limiter.get()
    except LookupError:
        lim = anyio.CapacityLimiter(4)
        _limiter.set(lim)
        return lim


def _record_staff_action(request: Request, response, tok: str, route) -> None:
    try:
        with session_scope() as db:
            a = db.execute(select(m.AuthSession).where(m.AuthSession.token_hash == hash_token(tok))).scalar_one_or_none()
            u = db.get(m.User, a.user_id) if a else None
            if u is None or u.role not in STAFF:
                return
            key = f"{request.method} {route.path}"
            label = LABELS.get(key, key)
            if response.status_code >= 400:
                label = f"Failed: {label}"
            record(db, u, label, request, dict(request.path_params), response.status_code)
    except Exception:   # the audit trail must never break the request it describes
        pass


def _rows(db, ctx: Ctx, action: str | None, actor: str | None, limit: int, q_: str | None = None):
    q = select(m.AuditEvent).order_by(m.AuditEvent.created_at.desc()).limit(limit)
    if ctx.user.role != "SUPER_ADMIN":
        q = q.where(m.AuditEvent.org_id == ctx.user.org_id)
    if action:
        q = q.where(m.AuditEvent.action.ilike(f"%{action}%"))
    if actor:
        q = q.where(m.AuditEvent.actor_email.ilike(f"%{actor}%"))
    if q_:   # one search box: who or what
        q = q.where(or_(m.AuditEvent.action.ilike(f"%{q_}%"), m.AuditEvent.actor_email.ilike(f"%{q_}%")))
    return db.execute(q).scalars().all()


def _about(db, target: dict | None, cache: dict) -> str:
    """What the action touched, in words (an assessment's title, a candidate's name), instead of record ids."""
    t = target or {}

    def look(kind, key, fn):
        if key not in cache:
            try:
                cache[key] = fn() or ""
            except Exception:
                cache[key] = ""
        return cache[key]
    if "sid" in t:
        def sess():
            s = db.get(m.Session, t["sid"])
            if s is None:
                return ""
            u, a = db.get(m.User, s.candidate_id), db.get(m.Assessment, s.assessment_id)
            return f"{u.display_name if u else 'a candidate'} on {a.title if a else 'an assessment'}"
        return look("s", "s:" + t["sid"], sess)
    if "aid" in t:
        return look("a", "a:" + t["aid"], lambda: (db.get(m.Assessment, t["aid"]) or SimpleNamespace(title="")).title)
    if "cid" in t:
        return look("c", "c:" + t["cid"], lambda: (db.get(m.Challenge, t["cid"]) or SimpleNamespace(title="")).title)
    if "vid" in t:
        def ver():
            v = db.get(m.ChallengeVersion, t["vid"])
            c = v and db.get(m.Challenge, v.challenge_id)
            return f"{c.title} (version {v.version})" if c else ""
        return look("v", "v:" + t["vid"], ver)
    if "iid" in t:
        return look("i", "i:" + t["iid"], lambda: (db.get(m.Invitation, t["iid"]) or SimpleNamespace(email="")).email)
    if "oid" in t:
        return look("o", "o:" + t["oid"], lambda: (db.get(m.Organization, t["oid"]) or SimpleNamespace(name="")).name)
    if "uid" in t:
        return look("u", "u:" + t["uid"], lambda: (db.get(m.User, t["uid"]) or SimpleNamespace(email="")).email)
    if "tid" in t:
        return look("t", "t:" + t["tid"], lambda: (db.get(m.EmailTemplate, t["tid"]) or SimpleNamespace(name="")).name)
    return ""


def _action(e: m.AuditEvent) -> str:
    a = e.action.removeprefix("Failed: ")   # a refusal is shown by its result, not in the wording
    if a.split(" ", 1)[0] in ("POST", "PUT", "PATCH", "DELETE"):   # a route with no friendly label yet
        return "Made a change"
    return a


def _view(e: m.AuditEvent, db=None, cache: dict | None = None) -> dict:
    return {"id": e.id, "at": e.created_at.isoformat(), "actor": e.actor_email, "role": e.actor_role, "action": _action(e),
            "about": _about(db, e.target, cache if cache is not None else {}) if db is not None else "",
            "target": e.target, "status": e.status_code, "ok": e.status_code < 400}


@router.get("/api/admin/audit")
def audit_log(action: str | None = None, actor: str | None = None, q: str | None = None, limit: int = 300,
              ctx: Ctx = Depends(role("ADMIN", "SUPER_ADMIN")), db=Depends(get_db)):
    cache: dict = {}
    return [_view(e, db, cache) for e in _rows(db, ctx, action, actor, max(1, min(limit, 2000)), q)]


@router.get("/api/admin/audit.csv")
def audit_csv(action: str | None = None, actor: str | None = None, q: str | None = None, ctx: Ctx = Depends(role("ADMIN", "SUPER_ADMIN")), db=Depends(get_db)):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Time (UTC)", "Who", "Role", "Action", "About", "Result"])
    cache: dict = {}
    safe = lambda x: ("'" + x) if x[:1] in "=+-@" else x   # spreadsheet formula injection
    for e in _rows(db, ctx, action, actor, 10000, q):
        w.writerow([e.created_at.isoformat(timespec="seconds"), e.actor_email or "", e.actor_role or "",
                    safe(_action(e)), safe(_about(db, e.target, cache)), "done" if e.status_code < 400 else f"refused ({e.status_code})"])
    return Response(buf.getvalue(), media_type="text/csv", headers={"content-disposition": 'attachment; filename="hexaiq-audit-log.csv"'})
