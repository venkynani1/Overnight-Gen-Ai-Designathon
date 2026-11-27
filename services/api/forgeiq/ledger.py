"""Token ledger: append-only reservations and settlements.

available = max(0, budget - settled_consumption - outstanding_reservations)

Only purpose=WORKSPACE entries count against the candidate budget. Grading and
validation calls are recorded with their own purpose for platform cost analytics.
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from . import models as m
from .providers import estimate_cost


def balance(db, session_id: str, budget: int) -> dict:
    consumed, reserved = db.execute(
        select(func.coalesce(func.sum(m.TokenLedger.consumed_delta), 0),
               func.coalesce(func.sum(m.TokenLedger.reserved_delta), 0))
        .where(m.TokenLedger.session_id == session_id, m.TokenLedger.purpose == "WORKSPACE")).one()
    consumed, reserved = int(consumed), int(reserved)
    return {"budget": budget, "consumed": consumed, "reserved": reserved,
            "available": max(0, budget - consumed - reserved),
            "overrun": max(0, consumed + reserved - budget)}


def pricing_for(db, provider: str, model: str):
    return db.execute(select(m.PricingVersion).where(m.PricingVersion.provider == provider,
                                                     m.PricingVersion.model == model)
                      .order_by(m.PricingVersion.effective_date.desc())).scalars().first()


def reserve(db, req: m.ModelRequest, amount: int):
    """Caller MUST hold the session row lock (SELECT ... FOR UPDATE)."""
    db.add(m.TokenLedger(session_id=req.session_id, model_request_id=req.id, entry_type="RESERVE",
                         purpose=req.purpose, reserved_delta=amount, reconciliation_status="reserved"))
    req.reserved_tokens = amount


def _has(db, req_id: str, entry_type: str) -> bool:
    return db.execute(select(m.TokenLedger.id).where(m.TokenLedger.model_request_id == req_id,
                                                     m.TokenLedger.entry_type == entry_type)).first() is not None


def settle(db, req: m.ModelRequest, raw_usage: dict, norm: dict, usage_source: str) -> bool:
    """Idempotent: atomically replaces the reservation with final consumption exactly once.
    Returns False when the request was already settled/released (duplicate callback or retry)."""
    if _has(db, req.id, "SETTLE") or _has(db, req.id, "RELEASE"):
        return False
    pricing = pricing_for(db, req.provider, req.model)
    entry = m.TokenLedger(
        session_id=req.session_id, model_request_id=req.id, entry_type="SETTLE", purpose=req.purpose,
        reserved_delta=-req.reserved_tokens, consumed_delta=norm["processed_tokens"], raw_usage=raw_usage,
        uncached_input_tokens=norm["uncached_input_tokens"], cache_write_input_tokens=norm["cache_write_input_tokens"],
        cache_read_input_tokens=norm["cache_read_input_tokens"], output_tokens=norm["output_tokens"],
        processed_tokens=norm["processed_tokens"], usage_source=usage_source,
        pricing_version=pricing.id if pricing else None, estimated_cost=estimate_cost(norm, pricing),
        reconciliation_status="final" if usage_source == "provider_final" else "estimate")
    try:
        with db.begin_nested():
            db.add(entry)
    except IntegrityError:
        return False
    req.raw_usage, req.processed_tokens, req.usage_source = raw_usage, norm["processed_tokens"], usage_source
    return True


def release(db, req: m.ModelRequest, reason: str) -> bool:
    """Only for requests KNOWN not to have reached the provider."""
    if _has(db, req.id, "SETTLE") or _has(db, req.id, "RELEASE"):
        return False
    try:
        with db.begin_nested():
            db.add(m.TokenLedger(session_id=req.session_id, model_request_id=req.id, entry_type="RELEASE",
                                 purpose=req.purpose, reserved_delta=-req.reserved_tokens, reason=reason,
                                 reconciliation_status="released"))
    except IntegrityError:
        return False
    return True


def adjust(db, req: m.ModelRequest, consumed_delta: int, reserved_delta: int, reason: str):
    """Explicit, reasoned correction (e.g. resolving a pending reconciliation)."""
    db.add(m.TokenLedger(session_id=req.session_id, model_request_id=req.id, entry_type="ADJUST",
                         purpose=req.purpose, reserved_delta=reserved_delta, consumed_delta=consumed_delta,
                         processed_tokens=max(0, consumed_delta), reason=reason, usage_source="manual_adjustment",
                         reconciliation_status="adjusted"))


def record_platform_usage(db, session_id: str, req: m.ModelRequest, raw: dict, norm: dict, usage_source: str):
    """Grading/validation usage: recorded for cost analytics, never charged to the candidate."""
    pricing = pricing_for(db, req.provider, req.model)
    db.add(m.TokenLedger(session_id=session_id, model_request_id=req.id, entry_type="SETTLE", purpose=req.purpose,
                         consumed_delta=norm["processed_tokens"], raw_usage=raw,
                         uncached_input_tokens=norm["uncached_input_tokens"],
                         cache_write_input_tokens=norm["cache_write_input_tokens"],
                         cache_read_input_tokens=norm["cache_read_input_tokens"], output_tokens=norm["output_tokens"],
                         processed_tokens=norm["processed_tokens"], usage_source=usage_source,
                         pricing_version=pricing.id if pricing else None, estimated_cost=estimate_cost(norm, pricing),
                         reconciliation_status="final" if usage_source == "provider_final" else "estimate"))
