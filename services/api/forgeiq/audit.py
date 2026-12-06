"""Audit log: every change staff make, recorded automatically by a middleware, plus sign-ins.
Only the action, the ids in the address and the outcome are kept. Request bodies (which can hold passwords or
candidate data) are never stored."""
from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from sqlalchemy import select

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
    "POST /api/challenge-versions/{vid}/publish": "Published a problem version",
    "POST /api/challenges/{cid}/versions": "Started a new problem version",
    "POST /api/problems/upload": "Uploaded a problem",
    "POST /api/review/sessions/{sid}/review": "Reviewed a scorecard",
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
    try:
        with session_scope() as db:
            a = db.execute(select(m.AuthSession).where(m.AuthSession.token_hash == hash_token(tok))).scalar_one_or_none()
            u = db.get(m.User, a.user_id) if a else None
            if u is None or u.role not in STAFF:
                return response
            key = f"{request.method} {route.path}"
            label = LABELS.get(key, key)
            if response.status_code >= 400:
                label = f"Failed: {label}"
            record(db, u, label, request, dict(request.path_params), response.status_code)
    except Exception:   # the audit trail must never break the request it describes
        pass
    return response


def _rows(db, ctx: Ctx, action: str | None, actor: str | None, limit: int):
    q = select(m.AuditEvent).order_by(m.AuditEvent.created_at.desc()).limit(limit)
    if ctx.user.role != "SUPER_ADMIN":
        q = q.where(m.AuditEvent.org_id == ctx.user.org_id)
    if action:
        q = q.where(m.AuditEvent.action.ilike(f"%{action}%"))
    if actor:
        q = q.where(m.AuditEvent.actor_email.ilike(f"%{actor}%"))
    return db.execute(q).scalars().all()


def _view(e: m.AuditEvent) -> dict:
    return {"id": e.id, "at": e.created_at.isoformat(), "actor": e.actor_email, "role": e.actor_role, "action": e.action,
            "target": e.target, "status": e.status_code}


@router.get("/api/admin/audit")
def audit_log(action: str | None = None, actor: str | None = None, limit: int = 300, ctx: Ctx = Depends(role("ADMIN", "SUPER_ADMIN")), db=Depends(get_db)):
    return [_view(e) for e in _rows(db, ctx, action, actor, max(1, min(limit, 2000)))]


@router.get("/api/admin/audit.csv")
def audit_csv(action: str | None = None, actor: str | None = None, ctx: Ctx = Depends(role("ADMIN", "SUPER_ADMIN")), db=Depends(get_db)):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Time (UTC)", "Who", "Role", "Action", "Target", "Result"])
    for e in _rows(db, ctx, action, actor, 10000):
        w.writerow([e.created_at.isoformat(timespec="seconds"), e.actor_email or "", e.actor_role or "",
                    ("'" + e.action) if e.action[:1] in "=+-@" else e.action, " ".join(f"{k}={v}" for k, v in (e.target or {}).items()), e.status_code])
    return Response(buf.getvalue(), media_type="text/csv", headers={"content-disposition": 'attachment; filename="hexaiq-audit-log.csv"'})
