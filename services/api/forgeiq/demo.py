"""Demo access for prospective companies.

The super admin creates a demo company with one admin login that can be shared, valid for a set number of days. The
company gets two ready-made assessments (one single problem, one two-problem with camera proctoring) to try straight
away, and can create its own. When the demo ends, its logins stop working; the super admin can extend or end it early.
"""
from __future__ import annotations

import re
import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from . import auth
from . import models as m
from .auth import Ctx, role
from .db import get_db
from .service import DomainError

router = APIRouter()

DEFAULTS = [
    {"title": "Sample: Payment settlement (1 problem)", "slugs": ["payment-settlement"], "minutes": 45,
     "proctoring": {"enabled": True, "tab_switch": True, "paste": True, "fullscreen": False, "max_warnings": 5, "policy": "flag"}},
    {"title": "Sample: Inventory and rate limiting (2 problems, camera proctored)", "slugs": ["inventory-ledger", "rate-limiter"], "minutes": 90,
     "proctoring": {"enabled": True, "tab_switch": True, "paste": True, "fullscreen": True, "webcam": True, "microphone": True, "screen_share": True,
                    "identity": True, "max_warnings": 5, "policy": "flag"}},
]


def _password() -> str:
    words = ["River", "Falcon", "Cedar", "Orbit", "Maple", "Harbor", "Comet", "Summit", "Lotus", "Pixel"]
    return f"{secrets.choice(words)}-{secrets.choice(words)}-{secrets.randbelow(9000) + 1000}"


def _latest(db, slug: str) -> str | None:
    ch = db.execute(select(m.Challenge).where(m.Challenge.slug == slug)).scalars().first()
    if ch is None:
        return None
    v = db.execute(select(m.ChallengeVersion).where(m.ChallengeVersion.challenge_id == ch.id, m.ChallengeVersion.status == "PUBLISHED")
                   .order_by(m.ChallengeVersion.version.desc())).scalars().first()
    return v.id if v else None


def default_assessments(db, admin: m.User) -> list[str]:
    """The two sample assessments, created as the demo admin so they belong to the demo company."""
    from .api import AssessmentIn, ProctoringIn, create_assessment
    made = []
    ctx = auth.Ctx(admin, None)
    for d in DEFAULTS:
        vids = [v for v in (_latest(db, s) for s in d["slugs"]) if v]
        if not vids:
            continue
        body = AssessmentIn(title=d["title"], challenge_version_id=vids[0], problem_version_ids=vids if len(vids) > 1 else None,
                            token_budget=60000, time_limit_s=d["minutes"] * 60, warn_thresholds=[0.7, 0.9], prompt_limit=40,
                            proctoring=ProctoringIn(**d["proctoring"]), invite_valid_hours=24 * 14)
        try:
            with db.begin_nested():   # a sample that cannot launch here (for example no live AI) is skipped, not fatal
                made.append(create_assessment(body, ctx, db)["id"])
        except DomainError:
            continue
    return made


def _view(db, o: m.Organization) -> dict:
    p = o.plan or {}
    admins = db.execute(select(m.User).where(m.User.org_id == o.id, m.User.role == "ADMIN")).scalars().all()
    n_ass = db.execute(select(func.count()).select_from(m.Assessment).where(m.Assessment.org_id == o.id)).scalar()
    n_att = db.execute(select(func.count()).select_from(m.Session).join(m.Assessment, m.Assessment.id == m.Session.assessment_id)
                       .where(m.Assessment.org_id == o.id, m.Session.started_at.is_not(None))).scalar()
    ends = p.get("demo_expires_at")
    state = "ENDED" if o.status == "SUSPENDED" or (ends and ends < m.now().isoformat()) else "ACTIVE"
    return {"id": o.id, "company": o.name, "contact_name": o.contact_name, "contact_email": o.contact_email, "logins": [u.email for u in admins],
            "expires_at": ends, "state": state, "assessments": n_ass, "attempts": n_att, "created_at": o.created_at.isoformat() if o.created_at else None}


class DemoIn(BaseModel):
    company: str = Field(min_length=2, max_length=120)
    contact_name: str | None = Field(default=None, max_length=120)
    contact_email: str | None = Field(default=None, max_length=200)
    login_email: str | None = Field(default=None, max_length=200)   # default: a generated demo address
    days: int = Field(default=14, ge=1, le=60)
    send_email: bool = False


@router.post("/api/super/demo-access")
def create_demo(body: DemoIn, ctx: Ctx = Depends(role("SUPER_ADMIN")), db=Depends(get_db)):
    from .billing import _credentials_email
    from .billing import email_in_use
    name = f"{body.company.strip()} (demo)"
    if db.execute(select(m.Organization).where(func.lower(m.Organization.name) == name.lower())).first():
        raise DomainError(409, "company_exists", f"A demo for {body.company.strip()} already exists. Extend it instead.")
    slug = re.sub(r"[^a-z0-9]+", "-", body.company.lower()).strip("-")[:30] or "company"
    email = (body.login_email or f"demo-{slug}-{secrets.token_hex(2)}@hexaiq.demo").lower().strip()
    if "@" not in email:
        raise DomainError(422, "bad_email", "Enter a valid email address for the login.")
    why = email_in_use(db, email)
    if why:
        raise DomainError(409, "email_taken", f"{why}. Leave the login email empty to use a generated demo address.")
    ends = (m.now() + timedelta(days=body.days)).isoformat()
    o = m.Organization(name=name, status="ACTIVE", contact_name=body.contact_name, contact_email=(body.contact_email or "").strip() or None,
                       notes=f"Demo access created by {ctx.user.email} for {body.days} days.",
                       plan={"demo": True, "demo_expires_at": ends, "model": "per_attempt", "per_attempt": 0, "note": "Demo: not billed"})
    db.add(o)
    db.flush()
    pw = _password()
    u = m.User(org_id=o.id, email=email, display_name=f"{body.company.strip()} demo admin", role="ADMIN",
               password_hash=auth.hash_password(pw), must_change_password=False)
    db.add(u)
    db.flush()
    made = default_assessments(db, u)
    mail = _credentials_email(db, u, o, pw) if body.send_email and body.contact_email else {"email_status": "NOT_SENT", "email_error": None}
    db.commit()
    return {"demo": _view(db, o), "login": {"email": email, "password": pw}, "assessments": len(made), **mail,
            "note": "Shown once. Anyone with this login can use the demo until it ends, so share it only with the company's contact."}


@router.get("/api/super/demo-access")
def list_demos(ctx: Ctx = Depends(role("SUPER_ADMIN")), db=Depends(get_db)):
    orgs = db.execute(select(m.Organization).order_by(m.Organization.created_at.desc())).scalars().all()
    return {"demos": [_view(db, o) for o in orgs if (o.plan or {}).get("demo")]}


class ExtendIn(BaseModel):
    days: int = Field(ge=1, le=60)


@router.post("/api/super/demo-access/{oid}/extend")
def extend_demo(oid: str, body: ExtendIn, ctx: Ctx = Depends(role("SUPER_ADMIN")), db=Depends(get_db)):
    o = db.get(m.Organization, oid)
    if o is None or not (o.plan or {}).get("demo"):
        raise DomainError(404, "not_found", "Demo not found.")
    start = max(m.now().isoformat(), (o.plan or {}).get("demo_expires_at") or "")
    from datetime import datetime
    o.plan = {**(o.plan or {}), "demo_expires_at": (datetime.fromisoformat(start) + timedelta(days=body.days)).isoformat()}
    o.status = "ACTIVE"
    db.commit()
    return _view(db, o)


@router.post("/api/super/demo-access/{oid}/end")
def end_demo(oid: str, ctx: Ctx = Depends(role("SUPER_ADMIN")), db=Depends(get_db)):
    o = db.get(m.Organization, oid)
    if o is None or not (o.plan or {}).get("demo"):
        raise DomainError(404, "not_found", "Demo not found.")
    o.plan = {**(o.plan or {}), "demo_expires_at": m.now().isoformat()}
    db.commit()
    return _view(db, o)


@router.post("/api/super/demo-access/{oid}/password")
def new_password(oid: str, ctx: Ctx = Depends(role("SUPER_ADMIN")), db=Depends(get_db)):
    """A new password for the demo login (the old one stops working)."""
    o = db.get(m.Organization, oid)
    if o is None or not (o.plan or {}).get("demo"):
        raise DomainError(404, "not_found", "Demo not found.")
    u = db.execute(select(m.User).where(m.User.org_id == o.id, m.User.role == "ADMIN").order_by(m.User.created_at)).scalars().first()
    pw = _password()
    u.password_hash = auth.hash_password(pw)
    db.execute(m.AuthSession.__table__.delete().where(m.AuthSession.user_id == u.id))
    db.commit()
    return {"login": {"email": u.email, "password": pw}}
