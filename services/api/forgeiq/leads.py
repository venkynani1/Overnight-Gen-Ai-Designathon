"""Contact form and the platform owner's enquiry pipeline.

Anyone can write in (sales, support, partnerships, privacy). Signed-in company staff are linked to their company, so
support knows who is asking. The platform owner moves each enquiry through a pipeline and turns a won sales enquiry into
a company account (Companies → New company, prefilled), where onboarding begins."""
from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from . import auth
from . import models as m
from .auth import COOKIE, Ctx, hash_token, role
from .config import get_settings
from .db import get_db
from .service import DomainError, utcnow

router = APIRouter()
KINDS = {"SALES": "Sales or a demo", "SUPPORT": "Customer support", "PARTNERSHIP": "Partnerships", "PRIVACY": "Data and privacy"}
STATUSES = {"SALES": ["NEW", "CONTACTED", "DEMO", "PILOT", "WON", "LOST"], "PARTNERSHIP": ["NEW", "CONTACTED", "WON", "LOST"],
            "SUPPORT": ["NEW", "CONTACTED", "RESOLVED"], "PRIVACY": ["NEW", "CONTACTED", "RESOLVED"]}
NEXT_STEPS = {
    "SALES": ["We reply within one business day to understand the roles you hire for.",
              "A 30-minute demo with your own problem, if you have one.",
              "A free pilot: your company account with a few included attempts to try with real candidates.",
              "Choose a plan. Your admin login arrives by email and you can invite candidates the same day."],
    "SUPPORT": ["We reply within one business day (within two business hours if HexaIQ is unavailable).",
                "If a candidate was affected by a fault on our side, the attempt is not billed and can be re-sent."],
    "PARTNERSHIP": ["We reply within two business days."],
    "PRIVACY": ["If you are a candidate, the company that invited you holds your assessment data; we will pass your request to them and help them answer it.",
                "We reply within seven days, and act on a deletion or access request within the time the law requires."],
}


class ContactIn(BaseModel):
    kind: str = Field(pattern="^(SALES|SUPPORT|PARTNERSHIP|PRIVACY)$")
    name: str = Field(min_length=2, max_length=200)
    email: str = Field(min_length=5, max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    company: str = Field(default="", max_length=200)
    phone: str = Field(default="", max_length=40)
    team_size: str = Field(default="", max_length=20)
    message: str = Field(min_length=10, max_length=4000)
    consent: bool
    website: str = Field(default="", max_length=200)      # honeypot: people never fill it


def _viewer(db, request: Request) -> m.User | None:
    tok = request.cookies.get(COOKIE)
    if not tok:
        return None
    a = db.execute(select(m.AuthSession).where(m.AuthSession.token_hash == hash_token(tok))).scalar_one_or_none()
    return db.get(m.User, a.user_id) if a and a.expires_at > utcnow() else None


def _notify(lead: m.Lead) -> str:
    """Tell the team by email when a provider is configured; otherwise the enquiry waits in the super admin's inbox."""
    from . import mailer
    s = get_settings()
    to = s.sales_email if lead.kind in ("SALES", "PARTNERSHIP") else s.support_email
    if not to or not mailer.provider_status()["ready"]:
        return "inbox only"
    inv = m.Invitation(session_id="", assessment_id="", email=to, candidate_name="HexaIQ team", status="NOT_SENT")
    body = (f"New {KINDS[lead.kind].lower()} enquiry {lead.ref}\n\nFrom: {lead.name} <{lead.email}>\nCompany: {lead.company or '-'}\n"
            f"Phone: {lead.phone or '-'}\nTeam size: {lead.team_size or '-'}\n\n{lead.message}\n\nOpen it in HexaIQ: {s.public_url}/super/leads")
    mailer.send(inv, {"subject": f"[HexaIQ {lead.ref}] {KINDS[lead.kind]}: {lead.company or lead.name}", "text": body, "html": "<pre>" + body + "</pre>"})
    return inv.status


@router.post("/api/contact")
def contact(body: ContactIn, request: Request, db=Depends(get_db)):
    auth.rate_limit(db, f"contact:{auth.client_ip(request)}", 6, 600)
    if not body.consent:
        raise DomainError(422, "consent", "Please agree to be contacted about your message.")
    ref = "HXQ-" + "".join(secrets.choice("ABCDEFGHJKMNPQRSTUVWXYZ23456789") for _ in range(6))
    if body.website:   # a bot filled the hidden field: answer as usual, keep nothing
        return {"ref": ref, "next_steps": NEXT_STEPS[body.kind]}
    u = _viewer(db, request)
    lead = m.Lead(ref=ref, kind=body.kind, name=body.name.strip(), email=body.email.strip().lower(), company=body.company.strip() or None,
                  phone=body.phone.strip() or None, team_size=body.team_size or None, message=body.message.strip(),
                  org_id=u.org_id if u and u.role in ("ADMIN", "EVALUATOR") else None, user_id=u.id if u else None, notes=[])
    db.add(lead)
    db.commit()
    _notify(lead)
    return {"ref": ref, "next_steps": NEXT_STEPS[body.kind]}


def _view(db, x: m.Lead) -> dict:
    org = db.get(m.Organization, x.org_id) if x.org_id else None
    return {"id": x.id, "ref": x.ref, "kind": x.kind, "kind_label": KINDS[x.kind], "status": x.status, "statuses": STATUSES[x.kind],
            "name": x.name, "email": x.email, "company": x.company, "phone": x.phone, "team_size": x.team_size, "message": x.message,
            "customer": {"id": org.id, "name": org.name} if org else None, "notes": x.notes or [],
            "created_at": x.created_at.isoformat(), "updated_at": x.updated_at.isoformat()}


@router.get("/api/super/leads/new-count")
def new_count(ctx: Ctx = Depends(role("SUPER_ADMIN")), db=Depends(get_db)):
    """Enquiries nobody has picked up yet (status NEW), for the number on the Enquiries menu item."""
    from sqlalchemy import func
    return {"new": db.execute(select(func.count(m.Lead.id)).where(m.Lead.status == "NEW")).scalar() or 0}


@router.get("/api/super/leads")
def leads(kind: str | None = None, status: str | None = None, ctx: Ctx = Depends(role("SUPER_ADMIN")), db=Depends(get_db)):
    q = select(m.Lead).order_by(m.Lead.created_at.desc())
    if kind:
        q = q.where(m.Lead.kind == kind)
    if status:
        q = q.where(m.Lead.status == status)
    rows = db.execute(q).scalars().all()
    counts: dict = {}
    for x in db.execute(select(m.Lead.kind, m.Lead.status)).all():
        counts.setdefault(x[0], {}).setdefault(x[1], 0)
        counts[x[0]][x[1]] += 1
    return {"leads": [_view(db, x) for x in rows], "counts": counts, "kinds": KINDS}


class LeadPatch(BaseModel):
    status: str | None = Field(default=None, max_length=16)
    note: str = Field(default="", max_length=2000)


@router.patch("/api/super/leads/{lid}")
def update_lead(lid: str, body: LeadPatch, ctx: Ctx = Depends(role("SUPER_ADMIN")), db=Depends(get_db)):
    x = db.get(m.Lead, lid)
    if x is None:
        raise DomainError(404, "not_found", "Enquiry not found.")
    if body.status:
        if body.status not in STATUSES[x.kind]:
            raise DomainError(422, "bad_status", f"Choose one of: {', '.join(STATUSES[x.kind])}.")
        if body.status != x.status:
            x.notes = [*(x.notes or []), {"at": utcnow().isoformat(), "by": ctx.user.email, "text": f"Status: {x.status} → {body.status}"}]
            x.status = body.status
    if body.note.strip():
        x.notes = [*(x.notes or []), {"at": utcnow().isoformat(), "by": ctx.user.email, "text": body.note.strip()}]
    x.updated_at = utcnow()
    db.commit()
    return _view(db, x)


def mark_won(db, lead_id: str | None, org: m.Organization, by: str) -> None:
    """Called when a company is created from an enquiry: the enquiry is won and linked to the new company."""
    if not lead_id:
        return
    x = db.get(m.Lead, lead_id)
    if x is None:
        return
    x.status, x.org_id, x.updated_at = "WON", org.id, utcnow()
    x.notes = [*(x.notes or []), {"at": utcnow().isoformat(), "by": by, "text": f"Company account created: {org.name}"}]


@router.get("/api/support/my-requests")
def my_requests(ctx: Ctx = Depends(role("ADMIN", "EVALUATOR")), db=Depends(get_db)):
    rows = db.execute(select(m.Lead).where(m.Lead.org_id == ctx.user.org_id, m.Lead.kind.in_(["SUPPORT", "PRIVACY"]))
                      .order_by(m.Lead.created_at.desc())).scalars().all()
    return [{"ref": x.ref, "kind_label": KINDS[x.kind], "status": x.status, "message": x.message[:300], "created_at": x.created_at.isoformat(),
             "updated_at": x.updated_at.isoformat()} for x in rows]
