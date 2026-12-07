"""Option 1: a company connects its own AI account (OpenAI-compatible) and pays its AI provider directly.

The key is checked before it is saved (free calls only), sealed with AES-GCM, and never returned by any API: screens
show only a hint such as "sk-live…6c62". Assessments then run the candidate assistant, the prompt scoring, the debug
round and the AI builder on the company's own account.
"""
from __future__ import annotations


from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select, update

from . import models as m
from .auth import Ctx, role
from .db import get_db
from .providers import OWN_KEY_PRESETS, OwnKeyProvider, uses_own_key
from .secretbox import hint, open_, seal
from .service import DomainError, utcnow

router = APIRouter()
MOVABLE = ("aicredits", "anthropic")   # assessments on HexaIQ's AI move to the company's key


class OwnAiIn(BaseModel):
    preset: str = Field(pattern="^(aicredits|openai|openrouter|custom)$")
    base_url: str | None = Field(default=None, max_length=300)
    api_key: str | None = Field(default=None, max_length=500)   # empty: keep the key already saved
    model: str = Field(min_length=2, max_length=120)
    eval_model: str | None = Field(default=None, max_length=120)


def _org(db, ctx: Ctx) -> m.Organization:
    return db.get(m.Organization, ctx.user.org_id)


def view(db, o: m.Organization) -> dict:
    c = o.ai_settings or {}
    using = db.execute(select(m.Assessment.id).where(m.Assessment.org_id == o.id, m.Assessment.provider == "own_key",
                                                     m.Assessment.archived_at.is_(None))).all()
    return {"applies": uses_own_key(o), "plan_model": (o.plan or {}).get("model", "per_attempt"),
            "presets": [{"id": k, **v} for k, v in OWN_KEY_PRESETS.items()],
            "connected": bool(c.get("key_sealed")), "preset": c.get("preset"), "base_url": c.get("base_url"),
            "model": c.get("model"), "eval_model": c.get("eval_model"), "key_hint": c.get("key_hint"),
            "verified_at": c.get("verified_at"), "check": c.get("check"), "assessments_using": len(using)}


@router.get("/api/admin/own-ai")
def get_own_ai(ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    return view(db, _org(db, ctx))


@router.put("/api/admin/own-ai")
def save_own_ai(body: OwnAiIn, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    from .integrations import _safe_url
    o = _org(db, ctx)
    if not uses_own_key(o):
        raise DomainError(409, "not_own_key_plan", "Your plan uses HexaIQ's AI. To use your own AI key, ask HexaIQ to move you to the Own AI key plan.")
    old = dict(o.ai_settings or {})
    base = (OWN_KEY_PRESETS[body.preset]["base_url"] or (body.base_url or "")).strip().rstrip("/")
    if not base:
        raise DomainError(422, "bad_url", "Enter the address of your AI service (it ends in /v1 for most services).")
    _safe_url(base)
    key = (body.api_key or "").strip()
    if not key:
        if not old.get("key_sealed"):
            raise DomainError(422, "no_key", "Paste your API key.")
        key = open_(old["key_sealed"], f"org:{o.id}")
    cfg = {"base_url": base, "key": key, "model": body.model.strip(), "eval_model": (body.eval_model or "").strip() or body.model.strip()}
    check = OwnKeyProvider(cfg["model"], o.id, cfg).verify_connection()   # free: no generation, nothing charged
    if not check["ok"]:
        raise DomainError(422, "key_check_failed", "The key was not saved: " + "; ".join(c["detail"] for c in check["checks"] if not c["ok"]),
                          {"checks": check["checks"]})
    now = utcnow().isoformat()
    o.ai_settings = {"preset": body.preset, "base_url": base, "model": cfg["model"], "eval_model": cfg["eval_model"],
                     "key_sealed": seal(key, f"org:{o.id}"), "key_hint": hint(key), "verified_at": now, "check": check["checks"],
                     "updated_by": ctx.user.email, "updated_at": now}
    # Assessments that were on HexaIQ's AI, and invited candidates who have not started, move to the company's key.
    ids = [a for (a,) in db.execute(select(m.Assessment.id).where(m.Assessment.org_id == o.id, m.Assessment.provider.in_(MOVABLE + ("own_key",)),
                                                                  m.Assessment.archived_at.is_(None))).all()]
    if ids:
        db.execute(update(m.Assessment).where(m.Assessment.id.in_(ids)).values(provider="own_key", model_id=cfg["model"]))
        db.execute(update(m.Session).where(m.Session.assessment_id.in_(ids), m.Session.status == "READY")
                   .values(provider="own_key", model_id=cfg["model"]))
    db.commit()
    return {**view(db, o), "moved_assessments": len(ids)}


@router.post("/api/admin/own-ai/verify")
def verify_own_ai(ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    o = _org(db, ctx)
    c = dict(o.ai_settings or {})
    if not c.get("key_sealed"):
        raise DomainError(409, "no_key", "No AI key is connected.")
    cfg = {**c, "key": open_(c["key_sealed"], f"org:{o.id}")}
    check = OwnKeyProvider(c["model"], o.id, cfg).verify_connection()
    c["check"] = check["checks"]
    if check["ok"]:
        c["verified_at"] = utcnow().isoformat()
    o.ai_settings = c
    db.commit()
    return {**view(db, o), "ok": check["ok"]}


@router.delete("/api/admin/own-ai")
def remove_own_ai(ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    o = _org(db, ctx)
    o.ai_settings = {}
    db.commit()
    return view(db, o)
