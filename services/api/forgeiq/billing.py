"""Companies (tenants), the super admin console and billing.

The platform owner (SUPER_ADMIN) creates companies, gives each one its own HexaIQ admin login and a billing plan, and
bills every company monthly from metered usage. A company admin sees only its own assessments, candidates and results.

Billable unit: one candidate attempt that was STARTED in the month (a person pressing Start on an assessment), on a live
AI assessment. Guided demos, replay and synthetic sample data are never billed. AI cost is the platform's own metered
model cost for those attempts (every assistant, grading and debug-preparation call), in INR.
"""
from __future__ import annotations

import html
import re
import secrets
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from . import auth, mailer
from . import models as m
from .auth import Ctx, role
from .config import get_settings
from .db import get_db
from .service import DomainError, utcnow

router = APIRouter()
IST = ZoneInfo("Asia/Kolkata")
BILLING_MODELS = {
    "per_attempt": "Per attempt: a fixed price for every candidate attempt started (per person, per assessment).",
    "usage": "Usage-based: the AI cost of the attempts plus a markup.",
    "hybrid": "Hybrid: a platform fee per attempt plus the AI cost with a markup.",
    "own_key": "Own AI key (licence): a monthly licence fee plus a platform fee per attempt. The company connects its own AI "
               "account and pays its AI provider directly, so no AI cost appears on HexaIQ's invoice.",
}
DEFAULT_PLAN = {"model": "per_attempt", "price_per_attempt": 250.0, "platform_fee_per_attempt": 100.0, "ai_markup_pct": 30.0, "licence_fee": 0.0,
                "included_attempts": 0, "monthly_minimum": 0.0, "tax_pct": 18.0, "attempt_cap": None, "payment_terms_days": 15,
                "currency": "INR"}
BILLABLE_MODES = ("LIVE",)


def D(x) -> Decimal:
    return Decimal(str(x or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def plan_of(org: m.Organization) -> dict:
    return {**DEFAULT_PLAN, **(org.plan or {})}


# ------------------------------------------------------------------ usage metering

def month_bounds(month: str | None) -> tuple[str, datetime, datetime]:
    """'YYYY-MM' in India time -> (label, start, end) as aware datetimes. Default: the current month."""
    now = utcnow().astimezone(IST)
    if not month:
        month = now.strftime("%Y-%m")
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month):
        raise DomainError(422, "bad_month", "Month must look like 2026-12.")
    y, mo = int(month[:4]), int(month[5:])
    start = datetime(y, mo, 1, tzinfo=IST)
    end = datetime(y + (mo == 12), 1 if mo == 12 else mo + 1, 1, tzinfo=IST)
    return month, start, end


def usage(db, org_id: str, month: str | None = None) -> dict:
    label, start, end = month_bounds(month)
    rows = db.execute(select(m.Session, m.Assessment).join(m.Assessment, m.Assessment.id == m.Session.assessment_id)
                      .where(m.Assessment.org_id == org_id, m.Assessment.is_synthetic.is_(False), m.Session.mode.in_(BILLABLE_MODES),
                             m.Session.started_at.is_not(None), m.Session.started_at >= start, m.Session.started_at < end)).all()
    sids = [s.id for s, _ in rows]
    cost = {sid: (float(c or 0), int(t or 0)) for sid, c, t in db.execute(
        select(m.TokenLedger.session_id, func.sum(m.TokenLedger.estimated_cost), func.sum(m.TokenLedger.consumed_delta))
        .where(m.TokenLedger.session_id.in_(sids or [""]), m.TokenLedger.entry_type.in_(["SETTLE", "ADJUST"]))
        .group_by(m.TokenLedger.session_id)).all()}
    by_asm: dict[str, dict] = {}
    for s, a in rows:
        b = by_asm.setdefault(a.id, {"assessment_id": a.id, "title": a.title, "attempts": 0, "candidates": set(), "completed": 0,
                                     "ai_cost": 0.0, "tokens": 0})
        first = s.problem_index == 0   # a multi-problem attempt is one billable attempt; its AI cost is summed over all problems
        b["attempts"] += first
        b["candidates"].add(s.candidate_id)
        b["completed"] += first and s.status in ("SUBMITTED", "SCORING", "REVIEW_REQUIRED", "COMPLETED", "EXPIRED")
        b["ai_cost"] += cost.get(s.id, (0, 0))[0]
        b["tokens"] += cost.get(s.id, (0, 0))[1]
    lines = sorted(({**b, "candidates": len(b["candidates"]), "ai_cost": float(D(b["ai_cost"]))} for b in by_asm.values()),
                   key=lambda x: -x["attempts"])
    invited = db.execute(select(func.count(m.Session.id)).join(m.Assessment, m.Assessment.id == m.Session.assessment_id)
                         .where(m.Assessment.org_id == org_id, m.Assessment.is_synthetic.is_(False), m.Session.status == "READY", m.Session.problem_index == 0)).scalar()
    return {"month": label, "from": start.isoformat(), "to": end.isoformat(),
            "attempts": sum(1 for s, _ in rows if s.problem_index == 0), "candidates": len({s.candidate_id for s, _ in rows}),
            "completed": sum(b["completed"] for b in lines), "ai_cost": float(D(sum(b["ai_cost"] for b in lines))),
            "tokens": sum(b["tokens"] for b in lines), "waiting_to_start": invited, "by_assessment": lines,
            "definition": "Billable attempts are live-AI attempts a candidate started in this month (India time). Guided demos, replay and sample data are free."}


def bill(plan: dict, u: dict) -> dict:
    """Price one month of usage under a plan. Every number is rounded to paise; nothing is estimated beyond the metered AI cost."""
    p = {**DEFAULT_PLAN, **plan}
    lines = []
    attempts, free = int(u["attempts"]), int(p.get("included_attempts") or 0)
    billable = max(0, attempts - free)
    ai = D(u["ai_cost"])
    markup = D(p.get("ai_markup_pct") or 0)
    if p["model"] == "own_key":   # option 1: the company pays its AI provider itself
        if D(p.get("licence_fee")):
            lines.append({"description": "Platform licence (monthly)", "quantity": 1, "unit_price": float(D(p["licence_fee"])), "amount": float(D(p["licence_fee"]))})
        lines.append({"description": f"Platform fee per attempt ({attempts} started" + (f", {free} included in plan" if free else "") + "; AI paid to your own provider)",
                      "quantity": billable, "unit_price": float(D(p["platform_fee_per_attempt"])),
                      "amount": float(D(billable * D(p["platform_fee_per_attempt"])))})
    elif p["model"] == "per_attempt":
        lines.append({"description": f"Candidate attempts ({attempts} started" + (f", {free} included in plan" if free else "") + ")",
                      "quantity": billable, "unit_price": float(D(p["price_per_attempt"])), "amount": float(D(billable * D(p["price_per_attempt"])))})
    else:
        if p["model"] == "hybrid":
            lines.append({"description": f"Platform fee per attempt ({attempts} started" + (f", {free} included in plan" if free else "") + ")",
                          "quantity": billable, "unit_price": float(D(p["platform_fee_per_attempt"])),
                          "amount": float(D(billable * D(p["platform_fee_per_attempt"])))})
        lines.append({"description": f"AI usage at cost ({u.get('tokens', 0):,} tokens)", "quantity": 1, "unit_price": float(ai), "amount": float(ai)})
        if markup:
            lines.append({"description": f"AI service margin ({markup}%)", "quantity": 1, "unit_price": float(D(ai * markup / 100)),
                          "amount": float(D(ai * markup / 100))})
    sub = D(sum(D(x["amount"]) for x in lines))
    minimum = D(p.get("monthly_minimum") or 0)
    if minimum and sub < minimum:
        lines.append({"description": f"Monthly minimum commitment (₹{minimum:,.2f})", "quantity": 1, "unit_price": float(minimum - sub),
                      "amount": float(minimum - sub)})
        sub = minimum
    tax_pct = D(p.get("tax_pct") or 0)
    tax = D(sub * tax_pct / 100)
    return {"lines": lines, "subtotal": float(sub), "tax_pct": float(tax_pct), "tax": float(tax), "total": float(D(sub + tax)),
            "currency": p.get("currency", "INR"), "model": p["model"]}


def check_quota(db, org: m.Organization, adding: int):
    """A company's optional monthly attempt cap: attempts started this month plus invitations still waiting."""
    cap = plan_of(org).get("attempt_cap")
    if not cap:
        return
    u = usage(db, org.id)
    if u["attempts"] + u["waiting_to_start"] + adding > int(cap):
        raise DomainError(402, "attempt_cap", f"This would exceed your plan's limit of {int(cap)} attempts this month "
                          f"({u['attempts']} started, {u['waiting_to_start']} invited and not started). Contact HexaIQ to raise it.")


def org_active(db, org_id: str) -> bool:
    org = db.get(m.Organization, org_id)
    return org is None or org.status != "SUSPENDED"


# ------------------------------------------------------------------ super admin: companies

def _temp_password() -> str:
    return "Hx-" + secrets.token_urlsafe(9).replace("-", "a").replace("_", "b") + "7"


def _company(db, oid: str) -> m.Organization:
    o = db.get(m.Organization, oid)
    if o is None:
        raise DomainError(404, "not_found", "Company not found.")
    return o


def _company_view(db, o: m.Organization, month: str | None = None, detail: bool = False) -> dict:
    u = usage(db, o.id, month)
    p = plan_of(o)
    staff = db.execute(select(m.User).where(m.User.org_id == o.id, m.User.role.in_(["ADMIN", "EVALUATOR"])).order_by(m.User.created_at)).scalars().all()
    out = {"id": o.id, "name": o.name, "status": o.status, "is_platform": o.is_platform, "contact_name": o.contact_name,
           "contact_email": o.contact_email, "gstin": o.gstin, "billing_address": o.billing_address, "notes": o.notes,
           "created_at": o.created_at.isoformat() if o.created_at else None, "plan": p, "plan_label": BILLING_MODELS[p["model"]].split(":")[0],
           "usage": {k: u[k] for k in ("month", "attempts", "candidates", "completed", "ai_cost", "tokens", "waiting_to_start")},
           "estimate": bill(p, u), "admins": len(staff),
           "own_ai": {"connected": bool((o.ai_settings or {}).get("key_sealed")), "key_hint": (o.ai_settings or {}).get("key_hint"),
                      "model": (o.ai_settings or {}).get("model"), "verified_at": (o.ai_settings or {}).get("verified_at")},
           "assessments": db.execute(select(func.count(m.Assessment.id)).where(m.Assessment.org_id == o.id, m.Assessment.is_synthetic.is_(False))).scalar()}
    if detail:
        out["usage"] = u
        out["staff"] = [{"id": s.id, "name": s.display_name, "email": s.email, "role": s.role, "must_change_password": s.must_change_password,
                         "created_at": s.created_at.isoformat()} for s in staff]
        out["invoices"] = [_invoice_view(i) for i in db.execute(select(m.Invoice).where(m.Invoice.org_id == o.id)
                                                                 .order_by(m.Invoice.created_at.desc())).scalars()]
    return out


class PlanIn(BaseModel):
    model: str = Field(pattern="^(per_attempt|usage|hybrid|own_key)$")
    licence_fee: float = Field(default=0, ge=0, le=100_000_000)
    price_per_attempt: float = Field(default=250, ge=0, le=1_000_000)
    platform_fee_per_attempt: float = Field(default=100, ge=0, le=1_000_000)
    ai_markup_pct: float = Field(default=30, ge=0, le=1000)
    included_attempts: int = Field(default=0, ge=0, le=1_000_000)
    monthly_minimum: float = Field(default=0, ge=0, le=100_000_000)
    tax_pct: float = Field(default=18, ge=0, le=50)
    attempt_cap: int | None = Field(default=None, ge=1, le=10_000_000)
    payment_terms_days: int = Field(default=15, ge=0, le=180)


class CompanyIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    contact_name: str | None = Field(default=None, max_length=200)
    contact_email: str | None = Field(default=None, max_length=200)
    gstin: str | None = Field(default=None, max_length=20)
    billing_address: str | None = Field(default=None, max_length=1000)
    notes: str | None = Field(default=None, max_length=2000)
    plan: PlanIn
    admin_name: str = Field(min_length=2, max_length=200)
    admin_email: str = Field(min_length=5, max_length=200)
    send_email: bool = False
    lead_id: str | None = Field(default=None, max_length=32)   # the sales enquiry this company came from


class CompanyPatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    contact_name: str | None = Field(default=None, max_length=200)
    contact_email: str | None = Field(default=None, max_length=200)
    gstin: str | None = Field(default=None, max_length=20)
    billing_address: str | None = Field(default=None, max_length=1000)
    notes: str | None = Field(default=None, max_length=2000)
    status: str | None = Field(default=None, pattern="^(ACTIVE|SUSPENDED)$")
    plan: PlanIn | None = None


class StaffIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    email: str = Field(min_length=5, max_length=200)
    role: str = Field(default="ADMIN", pattern="^(ADMIN|EVALUATOR)$")
    send_email: bool = False


def _credentials_email(db, u: m.User, org: m.Organization, password: str) -> dict:
    """Optionally email the login details. The temporary password must be changed at first sign-in."""
    url = get_settings().public_url.rstrip("/") + "/login"
    name = html.escape(u.display_name)
    rendered = {
        "subject": f"Your HexaIQ admin access for {org.name}",
        "text": f"Hi {u.display_name},\n\nHexaIQ is ready for {org.name}.\n\nSign in: {url}\nEmail: {u.email}\nTemporary password: {password}\n\n"
                "You will be asked to choose your own password when you first sign in.\n",
        "html": f"<p>Hi {name},</p><p>HexaIQ is ready for <b>{html.escape(org.name)}</b>.</p><p>Email: <b>{html.escape(u.email)}</b><br>"
                f"Temporary password: <b style=\"font-family:monospace\">{html.escape(password)}</b></p>"
                f'<p><a href="{html.escape(url)}" style="background:#0d2af2;color:#fff;padding:10px 18px;border-radius:8px;text-decoration:none">Sign in to HexaIQ</a></p>'
                "<p style=\"color:#64748b;font-size:13px\">You will be asked to choose your own password when you first sign in.</p>",
    }
    out = SimpleNamespace(email=u.email, attempts=0, status=None, error=None, provider=None, provider_message_id=None, sent_at=None)
    mailer.send(out, rendered)
    return {"email_status": out.status, "email_error": out.error}


def email_in_use(db, email: str) -> str | None:
    """Why this email cannot become a new staff login (each email is one HexaIQ account), in plain words; None if free."""
    u = db.execute(select(m.User).where(m.User.email == email.lower().strip())).scalar_one_or_none()
    if u is None:
        return None
    if u.role == "CANDIDATE":
        return f"{u.email} is already used by a candidate who took a HexaIQ assessment"
    org = db.get(m.Organization, u.org_id) if u.org_id else None
    who = {"SUPER_ADMIN": "HexaIQ super admin", "ADMIN": "an admin", "EVALUATOR": "a reviewer"}.get(u.role, "a user")
    return f"{u.email} is already {who}" + (f" at {org.name}" if org and u.role != "SUPER_ADMIN" else "")


@router.get("/api/super/email-check")
def email_check(email: str, ctx: Ctx = Depends(role("SUPER_ADMIN")), db=Depends(get_db)):
    why = email_in_use(db, email)
    return {"free": why is None, "reason": why}


def _new_staff(db, org: m.Organization, name: str, email: str, role_: str, send: bool) -> dict:
    email = email.lower().strip()
    if "@" not in email:
        raise DomainError(422, "bad_email", "Enter a valid email address.")
    why = email_in_use(db, email)
    if why:
        raise DomainError(409, "email_taken", f"{why}. Each email can be one HexaIQ login, so use a different email for this company's admin "
                                              "(for example their work address).")
    pw = _temp_password()
    u = m.User(org_id=org.id, email=email, display_name=name.strip(), role=role_, password_hash=auth.hash_password(pw), must_change_password=True)
    db.add(u)
    db.flush()
    mail = _credentials_email(db, u, org, pw) if send else {"email_status": "NOT_SENT", "email_error": None}
    return {"user_id": u.id, "email": email, "role": role_, "temporary_password": pw, **mail,
            "note": "Shown once. Share it securely; the admin must choose a new password at first sign-in."}


@router.get("/api/super/overview")
def overview(month: str | None = None, ctx: Ctx = Depends(role("SUPER_ADMIN")), db=Depends(get_db)):
    orgs = db.execute(select(m.Organization).where(m.Organization.is_platform.is_(False)).order_by(m.Organization.name)).scalars().all()
    views = [_company_view(db, o, month) for o in orgs]
    inv = db.execute(select(m.Invoice).order_by(m.Invoice.created_at.desc()).limit(10)).scalars().all()
    outstanding = db.execute(select(func.coalesce(func.sum(m.Invoice.total), 0)).where(m.Invoice.status == "ISSUED")).scalar()
    collected = db.execute(select(func.coalesce(func.sum(m.Invoice.total), 0)).where(m.Invoice.status == "PAID")).scalar()
    label = month_bounds(month)[0]
    return {"month": label, "companies": len(views), "active": sum(v["status"] == "ACTIVE" for v in views),
            "attempts": sum(v["usage"]["attempts"] for v in views), "candidates": sum(v["usage"]["candidates"] for v in views),
            "ai_cost": float(D(sum(v["usage"]["ai_cost"] for v in views))),
            "estimated_revenue": float(D(sum(v["estimate"]["subtotal"] for v in views))),
            "outstanding": float(D(outstanding)), "collected": float(D(collected)),
            "top": sorted(views, key=lambda v: -v["estimate"]["subtotal"])[:5],
            "recent_invoices": [_invoice_view(i, db) for i in inv]}


@router.get("/api/super/companies")
def companies(month: str | None = None, ctx: Ctx = Depends(role("SUPER_ADMIN")), db=Depends(get_db)):
    orgs = db.execute(select(m.Organization).where(m.Organization.is_platform.is_(False)).order_by(m.Organization.name)).scalars().all()
    return {"month": month_bounds(month)[0], "models": BILLING_MODELS, "default_plan": DEFAULT_PLAN, "companies": [_company_view(db, o, month) for o in orgs]}


@router.post("/api/super/companies")
def create_company(body: CompanyIn, ctx: Ctx = Depends(role("SUPER_ADMIN")), db=Depends(get_db)):
    name = body.name.strip()
    if db.execute(select(m.Organization).where(func.lower(m.Organization.name) == name.lower())).scalar_one_or_none():
        raise DomainError(409, "company_exists", f"A company named {name} already exists.")
    o = m.Organization(name=name, status="ACTIVE", contact_name=body.contact_name, contact_email=(body.contact_email or "").strip() or None,
                       gstin=body.gstin, billing_address=body.billing_address, notes=body.notes, plan=body.plan.model_dump())
    db.add(o)
    db.flush()
    admin = _new_staff(db, o, body.admin_name, body.admin_email, "ADMIN", body.send_email)
    from .leads import mark_won
    mark_won(db, body.lead_id, o, ctx.user.email)
    db.commit()
    return {"company": _company_view(db, o), "admin": admin}


@router.get("/api/super/companies/{oid}")
def company(oid: str, month: str | None = None, ctx: Ctx = Depends(role("SUPER_ADMIN")), db=Depends(get_db)):
    return {**_company_view(db, _company(db, oid), month, detail=True), "models": BILLING_MODELS}


@router.patch("/api/super/companies/{oid}")
def edit_company(oid: str, body: CompanyPatch, ctx: Ctx = Depends(role("SUPER_ADMIN")), db=Depends(get_db)):
    o = _company(db, oid)
    if o.is_platform and body.status == "SUSPENDED":
        raise DomainError(409, "platform", "The platform's own organisation cannot be suspended.")
    d = body.model_dump(exclude_unset=True)
    for k in ("name", "contact_name", "contact_email", "gstin", "billing_address", "notes", "status"):
        if k in d and d[k] is not None:
            setattr(o, k, d[k].strip() if isinstance(d[k], str) else d[k])
    if body.plan is not None:
        was_own = (o.plan or {}).get("model") == "own_key"
        o.plan = body.plan.model_dump()
        if was_own and o.plan["model"] != "own_key":   # back on HexaIQ's AI: open assessments and waiting invitations follow
            from sqlalchemy import update

            from .providers import ProviderConfigError, default_provider_for_new_assessment
            try:
                prov, model, _ = default_provider_for_new_assessment()
            except ProviderConfigError:
                prov = None
            if prov:
                ids = [a for (a,) in db.execute(select(m.Assessment.id).where(m.Assessment.org_id == o.id, m.Assessment.provider == "own_key")).all()]
                if ids:
                    db.execute(update(m.Assessment).where(m.Assessment.id.in_(ids)).values(provider=prov, model_id=model))
                    db.execute(update(m.Session).where(m.Session.assessment_id.in_(ids), m.Session.status == "READY").values(provider=prov, model_id=model))
    if body.status == "SUSPENDED":   # sign out the company's staff at once
        ids = [u.id for u in db.execute(select(m.User).where(m.User.org_id == o.id, m.User.role.in_(["ADMIN", "EVALUATOR"]))).scalars()]
        for a in db.execute(select(m.AuthSession).where(m.AuthSession.user_id.in_(ids or [""]))).scalars():
            db.delete(a)
    db.commit()
    return _company_view(db, o)


class RemoveIn(BaseModel):
    confirm_name: str = Field(max_length=200)


@router.delete("/api/super/companies/{oid}")
def remove_company(oid: str, body: RemoveIn, ctx: Ctx = Depends(role("SUPER_ADMIN")), db=Depends(get_db)):
    """Remove a company and everything it holds: staff, assessments, attempts, problems it wrote, invoices.
    Kept: candidates who also took another company's assessment (moved to the platform). Refused if any invoice was paid,
    because paid invoices are tax records; suspend the company instead."""
    from .privacy import delete_tree
    o = _company(db, oid)
    if o.is_platform:
        raise DomainError(409, "platform", "The platform's own organisation cannot be removed.")
    if body.confirm_name.strip().lower() != o.name.lower():
        raise DomainError(422, "confirm_name", f"Type the company name exactly ({o.name}) to confirm.")
    if db.execute(select(m.Invoice.id).where(m.Invoice.org_id == o.id, m.Invoice.status == "PAID")).first():
        raise DomainError(409, "paid_invoices", "This company has paid invoices, which must be kept as tax records. Suspend the company instead.")
    platform = db.execute(select(m.Organization).where(m.Organization.is_platform.is_(True))).scalars().first()
    own = {a.id for a in db.execute(select(m.Assessment).where(m.Assessment.org_id == o.id)).scalars()}
    moved = 0
    for u in db.execute(select(m.User).where(m.User.org_id == o.id, m.User.role == "CANDIDATE")).scalars():
        elsewhere = db.execute(select(m.Session.id).where(m.Session.candidate_id == u.id, m.Session.assessment_id.not_in(own or {""}))).first()
        if elsewhere and platform is not None:
            u.org_id = platform.id
            moved += 1
    db.flush()
    name = o.name
    from .privacy import _delete_objects   # the company's stored photos go before the rows that point at them
    _delete_objects(db, list(db.execute(select(m.Session.id).where(m.Session.assessment_id.in_(own or {""}))).scalars()))
    removed = delete_tree(db, "organizations", {o.id})
    db.commit()
    return {"removed": name, "candidates_kept": moved,
            "counts": {k: len(v) for k, v in removed.items() if k in ("users", "assessments", "sessions", "challenges", "invoices")}}


@router.post("/api/super/companies/{oid}/staff")
def add_staff(oid: str, body: StaffIn, ctx: Ctx = Depends(role("SUPER_ADMIN")), db=Depends(get_db)):
    o = _company(db, oid)
    out = _new_staff(db, o, body.name, body.email, body.role, body.send_email)
    db.commit()
    return out


@router.post("/api/super/users/{uid}/reset-password")
def reset_staff_password(uid: str, ctx: Ctx = Depends(role("SUPER_ADMIN")), db=Depends(get_db)):
    u = db.get(m.User, uid)
    if u is None or u.role not in ("ADMIN", "EVALUATOR"):
        raise DomainError(404, "not_found", "Company user not found.")
    pw = _temp_password()
    u.password_hash, u.must_change_password = auth.hash_password(pw), True
    for a in db.execute(select(m.AuthSession).where(m.AuthSession.user_id == u.id)).scalars():
        db.delete(a)
    db.commit()
    return {"email": u.email, "temporary_password": pw, "note": "Shown once. The user must choose a new password at next sign-in."}


# ------------------------------------------------------------------ invoices

def _invoice_view(i: m.Invoice, db=None) -> dict:
    out = {"id": i.id, "number": i.number, "org_id": i.org_id, "period": i.period, "status": i.status, "currency": i.currency,
           "subtotal": i.subtotal, "tax": i.tax, "total": i.total, "created_at": i.created_at.isoformat() if i.created_at else None,
           "issued_at": i.issued_at.isoformat() if i.issued_at else None, "due_at": i.due_at.isoformat() if i.due_at else None,
           "paid_at": i.paid_at.isoformat() if i.paid_at else None, "payment_ref": i.payment_ref}
    if db is not None:
        o = db.get(m.Organization, i.org_id)
        out["company"] = o.name if o else None
    return out


class InvoiceIn(BaseModel):
    month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")


@router.post("/api/super/companies/{oid}/invoices")
def generate_invoice(oid: str, body: InvoiceIn, ctx: Ctx = Depends(role("SUPER_ADMIN")), db=Depends(get_db)):
    """Create (or refresh) the month's DRAFT invoice from metered usage. Issued invoices are never changed."""
    o = _company(db, oid)
    done = db.execute(select(m.Invoice).where(m.Invoice.org_id == o.id, m.Invoice.period == body.month,
                                              m.Invoice.status.in_(["ISSUED", "PAID"]))).scalars().first()
    if done:
        raise DomainError(409, "already_invoiced", f"{body.month} is already invoiced ({done.number}). Void it first to bill the month again.")
    u = usage(db, o.id, body.month)
    p = plan_of(o)
    b = bill(p, u)
    inv = db.execute(select(m.Invoice).where(m.Invoice.org_id == o.id, m.Invoice.period == body.month, m.Invoice.status == "DRAFT")).scalars().first()
    if inv is None:
        seq = db.execute(select(func.count(m.Invoice.id))).scalar() + 1
        inv = m.Invoice(org_id=o.id, number=f"HIQ-{body.month.replace('-', '')}-{seq:04d}", period=body.month, created_by=ctx.user.id)
        db.add(inv)
    inv.status, inv.currency, inv.plan, inv.usage, inv.lines = "DRAFT", b["currency"], p, u, b["lines"]
    inv.subtotal, inv.tax, inv.total = b["subtotal"], b["tax"], b["total"]
    inv.usage = {**u, "tax_pct": b["tax_pct"]}
    db.commit()
    return invoice_document(db, inv)


def _invoice_for(db, ctx: Ctx, iid: str) -> m.Invoice:
    i = db.get(m.Invoice, iid)
    if i is None or (ctx.user.role != "SUPER_ADMIN" and (i.org_id != ctx.user.org_id or i.status == "DRAFT")):
        raise DomainError(404, "not_found", "Invoice not found.")
    return i


class PaidIn(BaseModel):
    payment_ref: str | None = Field(default=None, max_length=120)


@router.post("/api/super/invoices/{iid}/{action}")
def invoice_action(iid: str, action: str, body: PaidIn | None = None, ctx: Ctx = Depends(role("SUPER_ADMIN")), db=Depends(get_db)):
    i = _invoice_for(db, ctx, iid)
    now = utcnow()
    if action == "issue":
        if i.status != "DRAFT":
            raise DomainError(409, "bad_state", "Only a draft can be issued.")
        i.status, i.issued_at = "ISSUED", now
        i.due_at = now + timedelta(days=int((i.plan or {}).get("payment_terms_days", 15)))
    elif action == "paid":
        if i.status != "ISSUED":
            raise DomainError(409, "bad_state", "Only an issued invoice can be marked paid.")
        i.status, i.paid_at, i.payment_ref = "PAID", now, (body.payment_ref if body else None)
    elif action == "void":
        if i.status == "PAID":
            raise DomainError(409, "bad_state", "A paid invoice cannot be voided.")
        i.status = "VOID"
    else:
        raise DomainError(404, "not_found", "Unknown action.")
    db.commit()
    return invoice_document(db, i)


@router.get("/api/super/invoices")
def all_invoices(ctx: Ctx = Depends(role("SUPER_ADMIN")), db=Depends(get_db)):
    return [_invoice_view(i, db) for i in db.execute(select(m.Invoice).order_by(m.Invoice.created_at.desc())).scalars()]


def invoice_document(db, i: m.Invoice) -> dict:
    o = db.get(m.Organization, i.org_id)
    return {**_invoice_view(i), "lines": i.lines, "plan": i.plan, "usage": i.usage, "tax_pct": (i.usage or {}).get("tax_pct", (i.plan or {}).get("tax_pct")),
            "plan_label": BILLING_MODELS.get((i.plan or {}).get("model", ""), ""),
            "bill_to": {"name": o.name, "contact_name": o.contact_name, "contact_email": o.contact_email, "gstin": o.gstin, "address": o.billing_address},
            "issuer": {"name": "HexaIQ (Hexaware Technologies)", "note": "AI-assisted coding assessments"}}


@router.get("/api/invoices/{iid}")
def get_invoice(iid: str, ctx: Ctx = Depends(role("SUPER_ADMIN", "ADMIN")), db=Depends(get_db)):
    return invoice_document(db, _invoice_for(db, ctx, iid))


# ------------------------------------------------------------------ company admin: plan & billing

@router.get("/api/billing")
def my_billing(month: str | None = None, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    o = db.get(m.Organization, ctx.user.org_id)
    p = plan_of(o)
    u = usage(db, o.id, month)
    return {"company": o.name, "is_platform": o.is_platform, "plan": p, "plan_label": BILLING_MODELS[p["model"]], "usage": u, "estimate": bill(p, u),
            "invoices": [_invoice_view(i) for i in db.execute(select(m.Invoice).where(m.Invoice.org_id == o.id, m.Invoice.status != "DRAFT")
                                                               .order_by(m.Invoice.created_at.desc())).scalars()]}
