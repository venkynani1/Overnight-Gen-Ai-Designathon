"""Phase 4 administrator intelligence: provider readiness, Context Optimisation Inspector, Cost Intelligence."""
from __future__ import annotations

import logging
import math
from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select

from . import cost as costmod
from . import models as m
from .auth import Ctx, authorize_session, role
from .config import get_settings, serverless
from .db import get_db
from .providers import ProviderConfigError, ProviderRejected, live_provider, provider_state
from .service import DomainError

router = APIRouter()
log = logging.getLogger("forgeiq.admin")


def audit(db, user, action: str, kind: str, ref: str, meta: dict):
    log.info("admin action=%s by=%s %s=%s %s", action, user.id, kind, ref, meta)

ENV_VARS = [("AI_MODE", "live | replay | test"), ("AI_PROVIDER", "aicredits (default) or anthropic"), ("AICREDITS_API_KEY", "secret; set on the API service only"),
            ("AICREDITS_BASE_URL", "default https://api.aicredits.in/v1"), ("AICREDITS_MODEL", "candidate assistant model, e.g. anthropic/claude-haiku-5.5"), ("AICREDITS_EVAL_MODEL", "prompt-quality evaluator model, e.g. openai/gpt-6-luna (optional)"),
            ("AI_PROMPT_CACHING", "true to send the documented cache option; default false")]


def _mask_ready() -> dict:
    s = get_settings()
    return {"AI_MODE": s.ai_mode, "AI_PROVIDER": s.ai_provider, "AICREDITS_API_KEY": "set" if s.aicredits_api_key else "missing",
            "AICREDITS_BASE_URL": s.aicredits_base_url, "AICREDITS_MODEL": s.aicredits_model or "missing", "AICREDITS_EVAL_MODEL": s.aicredits_eval_model or "not set (the assistant model also scores prompts)", "AI_PROMPT_CACHING": s.ai_prompt_caching}


@router.get("/api/admin/provider")
def provider_page(ctx: Ctx = Depends(role("ADMIN"))):
    s, st = get_settings(), provider_state()
    p = live_provider()
    key = bool(s.aicredits_api_key) if p.name == "aicredits" else bool(s.anthropic_api_key)
    blocked = "Blocked only by credentials"
    checklist = [
        {"item": "Adapter request, authentication header, streaming parser, usage normalisation, error mapping", "status": "Verified with fixtures", "live": "Not verified against the live gateway"},
        {"item": "API key configured on the backend", "status": "Done" if key else blocked, "live": "—"},
        {"item": "Connection check (gateway health, model catalogue, wallet read)", "status": "Implemented" if key else blocked, "live": "Run “Test connection” after adding the key"},
        {"item": "One authorised live generation and streaming", "status": "Implemented" if key else blocked, "live": "Not verified"},
        {"item": "Usage returned in the final stream chunk", "status": "Requested (OpenAI convention)", "live": "Not documented by the provider; if absent, usage is labelled unknown/estimated"},
        {"item": "Prompt caching (`cache: true`) and cached-token fields", "status": "Implemented behind AI_PROMPT_CACHING", "live": "Not verified; cached-token fields are not documented"},
        {"item": "Calculated cost reconciled with provider billing", "status": blocked, "live": "Not verified"},
        {"item": "Payment Settlement Reconciliation end to end with the live model", "status": blocked, "live": "Not verified"},
    ]
    return {"state": st, "configured_provider": p.name, "model": p.model or None, "environment": _mask_ready(),
            "environment_help": [{"name": n, "help": h} for n, h in ENV_VARS],
            "capabilities": p.capabilities() if hasattr(p, "capabilities") else {},
            "modes": {"LIVE": "Real provider. Needs credentials and a passing connection check. Never falls back to replay.",
                      "REPLAY": "Authored deterministic responses, labelled as replay everywhere. Code still runs on the real isolated runner.",
                      "TEST": "Failure and usage fixtures for automated tests. Refused on hosted deployments."},
            "checklist": checklist,
            "activation_steps": ["Set AICREDITS_API_KEY and AICREDITS_MODEL (and AI_MODE=live) on the forgeiq-api service.", "Redeploy the API service.",
                                 "Open this page and press “Test connection”.", "Confirm the model is listed.", "Press “Run one live generation” and inspect the returned usage.",
                                 "Check that text arrived in several stream chunks.", "Set AI_PROMPT_CACHING=true, redeploy and repeat the live generation twice to look for cached-token fields.",
                                 "Run the Payment Settlement Reconciliation assessment end to end.", "Compare the calculated cost with the AICredits dashboard.", "Launch live assessments."]}


@router.post("/api/admin/provider/verify")
def provider_verify(ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    """Free checks only (no generation, no charge)."""
    p = live_provider()
    if not hasattr(p, "verify_connection"):
        return {"provider": p.name, **p.validate_configuration(probe=True)}
    v = p.verify_connection()
    audit(db, ctx.user, "provider.verify", "provider", p.name, {"ok": v["ok"]})
    db.commit()
    return {"provider": p.name, "model": p.model or None, **v, "note": "No generation was requested and nothing was charged."}


class LiveTestIn(BaseModel):
    confirm: bool = False


@router.post("/api/admin/provider/live-test")
def provider_live_test(body: LiveTestIn, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    """ONE small, explicitly authorised paid generation (max 40 output tokens)."""
    if not body.confirm:
        raise DomainError(422, "confirm_required", "Confirm that one small paid request may be sent.")
    p = live_provider()
    st = p.validate_configuration()
    if not st["ready"]:
        raise DomainError(503, "ai_not_configured", st["reason"])
    chunks, text, final = 0, "", None
    try:
        for ev in p.stream_completion("Reply with the single word: ready", [{"role": "user", "content": "Connection test."}], 40, {}):
            if ev["type"] == "delta":
                chunks, text = chunks + 1, text + ev["text"]
            elif ev["type"] == "final":
                final = ev
    except (ProviderConfigError, ProviderRejected) as e:
        raise DomainError(502, "provider_error", str(e), {"kind": getattr(e, "kind", None), "retryable": getattr(e, "retryable", None)})
    except Exception as e:
        raise DomainError(502, "provider_interrupted", f"The provider stream was interrupted ({type(e).__name__}). A charge may have occurred; check the provider dashboard.")
    audit(db, ctx.user, "provider.live_test", "provider", p.name, {"chunks": chunks})
    db.commit()
    raw = (final or {}).get("usage") or {}
    return {"provider": p.name, "model": p.model, "text": text[:200], "stream_chunks": chunks, "streamed": chunks > 1,
            "usage_reported_by_provider": (final or {}).get("usage_source") != "unknown_estimated", "raw_usage": raw,
            "normalized_usage": p.normalize_usage(raw), "latency_ms": (final or {}).get("latency_ms"),
            "cached_token_fields_present": bool((raw.get("prompt_tokens_details") or {}).get("cached_tokens") is not None or "cache_read_input_tokens" in raw)}


# ------------------------------------------------------------------ Context Optimisation Inspector

def _est(text: str) -> int:
    return math.ceil(len(text) / 3.0)


@router.get("/api/admin/sessions/{sid}/context")
def context_requests(sid: str, ctx: Ctx = Depends(role("ADMIN", "EVALUATOR")), db=Depends(get_db)):
    sess = authorize_session(db, ctx, sid)
    reqs = db.execute(select(m.ModelRequest).where(m.ModelRequest.session_id == sid, m.ModelRequest.purpose == "WORKSPACE")
                      .order_by(m.ModelRequest.requested_at)).scalars().all()
    snaps = {c.id: c for c in db.execute(select(m.ContextSnapshot).where(m.ContextSnapshot.session_id == sid)).scalars()}
    rows = []
    for i, r in enumerate(reqs, 1):
        c = snaps.get(r.context_snapshot_id)
        if c is None:
            continue
        avoided = c.full_history_estimate - c.optimized_estimate
        rows.append({"n": i, "request_id": r.id, "state": r.state, "at": r.requested_at.isoformat(), "response_mode": r.response_mode or (c.compact_state or {}).get("response_mode"),
                     "full_history_estimate": c.full_history_estimate, "optimized_estimate": c.optimized_estimate, "estimated_input_avoided": avoided,
                     "reduction_percent": round(100 * avoided / c.full_history_estimate, 1) if c.full_history_estimate else 0.0,
                     "retained_messages": len(c.retained_message_ids), "removed_messages": len(c.omitted_message_ids), "packer_version": c.packer_version})
    return {"session_id": sid, "mode": sess.mode, "is_synthetic": sess.mode == "SYNTHETIC", "requests": rows,
            "label": "Token figures are tokenizer ESTIMATES of input size. The full-history request was never sent. No cache hit and no monetary saving is claimed."}


@router.get("/api/admin/sessions/{sid}/context/{rid}")
def context_detail(sid: str, rid: str, ctx: Ctx = Depends(role("ADMIN", "EVALUATOR")), db=Depends(get_db)):
    """How ONE request was built. Contains only what was sent to the model plus the candidate's own earlier messages:
    never hidden tests, the reference solution or the bug recipe (none of those are ever in a context)."""
    sess = authorize_session(db, ctx, sid)
    r = db.get(m.ModelRequest, rid)
    if r is None or r.session_id != sid:
        raise DomainError(404, "not_found", "Request not found.")
    c = db.get(m.ContextSnapshot, r.context_snapshot_id) if r.context_snapshot_id else None
    if c is None:
        raise DomainError(404, "not_found", "No stored context for this request (synthetic histories carry authored figures only).")
    msgs = {x.id: x for x in db.execute(select(m.PromptMessage).where(m.PromptMessage.session_id == sid)).scalars()}
    snap = db.execute(select(m.CodeSnapshot).where(m.CodeSnapshot.session_id == sid, m.CodeSnapshot.sha256 == c.code_sha)
                      .order_by(m.CodeSnapshot.revision.desc())).scalars().first()

    def view(ids):
        return [{"ordinal": msgs[i].ordinal, "role": msgs[i].role, "estimated_tokens": _est(msgs[i].text), "excerpt": msgs[i].text[:280]} for i in ids if i in msgs]
    system, outbound = c.outbound.get("system", ""), c.outbound.get("messages", [])
    import re
    sent = re.search(r'<current_code sha="[0-9a-f]+" revision="(\d+)">', outbound[-1]["content"] if outbound else "")
    if sent:   # the revision that was actually attached to this request
        snap = db.execute(select(m.CodeSnapshot).where(m.CodeSnapshot.session_id == sid, m.CodeSnapshot.revision == int(sent.group(1)))).scalars().first() or snap
    prefix = _est(system)
    s = get_settings()
    caching_on = bool(s.ai_prompt_caching) and "claude" in (r.model or "").lower() and r.provider == "aicredits"
    avoided = c.full_history_estimate - c.optimized_estimate
    return {
        "request": {"id": r.id, "state": r.state, "provider": r.provider, "model": r.model, "at": r.requested_at.isoformat(), "latency_ms": r.latency_ms,
                    "response_mode": r.response_mode or (c.compact_state or {}).get("response_mode"), "processed_tokens": r.processed_tokens, "usage_source": r.usage_source},
        "baseline": {"description": "Every earlier exchange sent verbatim, plus the same code, feedback and request.", "estimated_input_tokens": c.full_history_estimate,
                     "messages": view(c.omitted_message_ids + c.retained_message_ids)},
        "optimized": {"estimated_input_tokens": c.optimized_estimate, "stable_prefix_estimated_tokens": prefix,
                      "parts": [{"part": "Stable policy + public problem contract", "estimated_tokens": prefix}]
                               + [{"part": f"{x['role']} message", "estimated_tokens": _est(x["content"])} for x in outbound],
                      "outbound": {"system": system, "messages": outbound}},
        "included_code": {"revision": snap.revision if snap else None, "sha": c.code_sha[:12], "origin": snap.origin if snap else None, "lines": snap.content.count("\n") + 1 if snap else None},
        "retained_messages": view(c.retained_message_ids), "removed_messages": view(c.omitted_message_ids),
        "public_test_feedback": {"sent": False, "failures": []}, "session_state_sent": c.compact_state,
        "estimate": {"before": c.full_history_estimate, "after": c.optimized_estimate, "avoided": avoided,
                     "reduction_percent": round(100 * avoided / c.full_history_estimate, 1) if c.full_history_estimate else 0.0, "method": c.counting_method},
        "cache": {"request_option_enabled": caching_on, "stable_prefix_estimated_tokens": prefix,
                  "status": ("Cache option sent; hits are NOT verified" if caching_on else "Cache option not sent for this request"),
                  "note": "Eligibility depends on provider minimums that are not documented by the gateway. No cache hit is reported unless the provider returns cached-token usage."},
        "label": "Tokenizer estimates. Zero or negative reduction is shown as-is.",
    }


# ------------------------------------------------------------------ Cost Intelligence

def _org_settings(db, org_id: str) -> m.OrgSettings:
    row = db.get(m.OrgSettings, org_id)
    if row is None:
        row = m.OrgSettings(org_id=org_id, data={})
        db.add(row)
        db.flush()
    return row


def _assumptions(db, org_id: str) -> dict:
    data = (_org_settings(db, org_id).data or {})
    catalogue = data.get("catalogue_profiles") or costmod.CATALOGUE_PROFILES          # last live re-check, else the dated snapshot
    custom = [p for p in (data.get("pricing_profiles") or []) if not str(p.get("id", "")).startswith(("aicredits-", "planning-"))]
    return {"assumptions": {**costmod.DEFAULT_ASSUMPTIONS, **(data.get("assumptions") or {})},
            "pricing_profiles": [costmod.PLANNING_PROFILE] + catalogue + custom,
            "price_check": data.get("price_check") or {"checked_on": costmod.PRICE_SNAPSHOT.get("fetched"), "source": costmod.CATALOGUE_URL,
                                                       "models": len(catalogue), "changes": [], "live": False}}


@router.post("/api/admin/cost/refresh-prices")
def refresh_prices(ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    """Re-checks every compared model against the AICredits published catalogue and records the result."""
    try:
        profiles, check = costmod.fetch_catalogue_profiles()
    except Exception as e:   # network, HTTP or format problem: say so, keep the previous verified prices
        raise DomainError(502, "price_check_failed", f"Could not reach the AICredits catalogue ({type(e).__name__}). The previous prices are unchanged.")
    row = _org_settings(db, ctx.user.org_id)
    data = dict(row.data or {})
    data["catalogue_profiles"], data["price_check"] = profiles, {**check, "live": True}
    row.data, row.updated_at = data, m.now()
    for p in profiles:   # live usage is costed with the newest checked price for its model
        pid = p["id"] + "@" + p["verified_on"]
        if not db.get(m.PricingVersion, pid):
            db.add(m.PricingVersion(id=pid, provider="aicredits", model=p["model"], currency="INR", effective_date=p["verified_on"],
                                    input_per_mtok=float(p["input_per_mtok"]), output_per_mtok=float(p["output_per_mtok"]),
                                    cache_read_per_mtok=float(p["cache_read_per_mtok"]), cache_write_per_mtok=float(p["cache_write_per_mtok"]),
                                    is_synthetic=False, note=p["note"]))
    audit(db, ctx.user, "cost.prices_refreshed", "org", ctx.user.org_id, {"changes": len(check["changes"])})
    db.commit()
    return _assumptions(db, ctx.user.org_id)


@router.get("/api/admin/models")
def models(ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    """Models an assessment can use as the candidate's assistant, with their checked prices."""
    prof = {p.get("model"): p for p in _assumptions(db, ctx.user.org_id)["pricing_profiles"] if p.get("model")}
    from .config import get_settings
    return {"default": get_settings().aicredits_model, "models": [
        {"model": mid, "label": prof.get(mid, {}).get("label", mid), "input_per_mtok": prof.get(mid, {}).get("input_per_mtok"),
         "output_per_mtok": prof.get(mid, {}).get("output_per_mtok"), "verified_on": prof.get(mid, {}).get("verified_on")}
        for mid in costmod.SELECTABLE_MODELS]}


@router.get("/api/admin/cost/assumptions")
def get_assumptions(ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    out = _assumptions(db, ctx.user.org_id)
    db.commit()
    return {**out, "benchmarks": costmod.BENCHMARKS, "volumes": costmod.VOLUMES, "verification": costmod.verify_examples(),
            "label": "Editable planning assumptions. Default values are placeholders, not measurements or quoted rates."}


class AssumptionsIn(BaseModel):
    assumptions: dict = Field(default_factory=dict)
    pricing_profiles: list[dict] | None = None


@router.put("/api/admin/cost/assumptions")
def put_assumptions(body: AssumptionsIn, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    try:
        costmod.simulate(body.assumptions)
        profiles = None
        if body.pricing_profiles is not None:
            profiles = []
            for p in body.pricing_profiles[:12]:
                for k in ("input_per_mtok", "output_per_mtok"):
                    if costmod.D(p.get(k)) < 0:
                        raise ValueError("prices cannot be negative")
                profiles.append({"id": str(p.get("id") or p.get("label") or "profile")[:60], "label": str(p.get("label") or p.get("id") or "Profile")[:80], "currency": "INR",
                                 "input_per_mtok": str(costmod.D(p.get("input_per_mtok"))), "output_per_mtok": str(costmod.D(p.get("output_per_mtok"))),
                                 "cache_read_per_mtok": str(costmod.D(p.get("cache_read_per_mtok"))), "cache_write_per_mtok": str(costmod.D(p.get("cache_write_per_mtok"))),
                                 "verified": False, "note": str(p.get("note") or "")[:300]})
    except (ValueError, ArithmeticError) as e:
        raise DomainError(422, "bad_assumption", f"Invalid value: {e}")
    row = _org_settings(db, ctx.user.org_id)
    data = dict(row.data or {})
    data["assumptions"] = {k: str(v) for k, v in body.assumptions.items() if k in costmod.DEFAULT_ASSUMPTIONS and v not in (None, "")}
    if profiles is not None:
        data["pricing_profiles"] = profiles
    row.data, row.updated_at = data, m.now()
    audit(db, ctx.user, "cost.assumptions_updated", "org", ctx.user.org_id, {})
    db.commit()
    return _assumptions(db, ctx.user.org_id)


@router.post("/api/admin/cost/simulate")
def simulate(body: AssumptionsIn, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    base = _assumptions(db, ctx.user.org_id)
    try:
        sim = costmod.simulate({**base["assumptions"], **body.assumptions})
    except (ValueError, ArithmeticError) as e:
        raise DomainError(422, "bad_assumption", f"Invalid value: {e}")
    t = sim["tokens_per_attempt"]
    sim["model_comparison"] = costmod.compare_models(body.pricing_profiles or base["pricing_profiles"], t["input"], t["output"])
    return sim


@router.post("/api/admin/benchmark/fixture-run")
def benchmark_fixture(ctx: Ctx = Depends(role("ADMIN"))):
    """Runs the benchmark harness with the labelled replay script (no provider call, no charge) and the REAL runner."""
    from . import benchlab
    from .runner import RunnerUnavailable
    try:
        return benchlab.run_all(check=benchlab.runner_check, mode="FIXTURE")
    except RunnerUnavailable as e:
        raise DomainError(503, "runner_unavailable", f"The isolated runner is not available: {e}")


PROVENANCE = {"LIVE": "MEASURED provider usage (when the provider reported it), cost CALCULATED with the selected profile",
              "REPLAY": "ESTIMATED tokens from replay responses, cost CALCULATED with the selected profile",
              "TEST": "TEST fixtures", "SYNTHETIC": "SYNTHETIC authored fixtures, not measured"}


@router.get("/api/admin/cost/analytics")
def analytics(profile: str | None = None, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    base = _assumptions(db, ctx.user.org_id)
    prof = next((p for p in base["pricing_profiles"] if p["id"] == profile), base["pricing_profiles"][0])
    sessions = db.execute(select(m.Session, m.Assessment.title).join(m.Assessment, m.Assessment.id == m.Session.assessment_id)
                          .where(m.Assessment.org_id == ctx.user.org_id, m.Session.started_at.is_not(None),
                                 ~(m.Assessment.is_synthetic & m.Assessment.archived_at.is_not(None)))).all()   # superseded synthetic cohorts are not reported
    ids = [s.id for s, _ in sessions]
    led = db.execute(select(m.TokenLedger).where(m.TokenLedger.session_id.in_(ids), m.TokenLedger.entry_type == "SETTLE")).scalars().all() if ids else []
    by_sess: dict[str, list] = {}
    for e in led:
        by_sess.setdefault(e.session_id, []).append(e)
    a = base["assumptions"]
    overhead = sum((costmod.D(a[k]) for k in ("runner_cost_per_attempt", "hosting_db_cost_per_attempt", "ops_support_cost_per_attempt", "monitoring_cost_per_attempt")), Decimal(0))
    buckets: dict[str, dict] = {}
    rows = []
    for s, title in sessions:
        es = by_sess.get(s.id, [])
        c = lambda e: costmod.token_cost(e.uncached_input_tokens, e.output_tokens, e.cache_read_input_tokens, e.cache_write_input_tokens, prof)
        ws = [e for e in es if e.purpose == "WORKSPACE"]
        internal = [e for e in es if e.purpose != "WORKSPACE"]
        cand, grading = sum((c(e) for e in ws), Decimal(0)), sum((c(e) for e in internal), Decimal(0))
        unknown = sum(1 for e in es if e.usage_source == "unknown_estimated")
        b = buckets.setdefault(s.mode, {"ai": [], "per_request": [], "completed": [], "input": Decimal(0), "output": Decimal(0), "cache_read": Decimal(0),
                                        "cache_write": Decimal(0), "grading": Decimal(0), "requests": 0, "attempted": 0, "unknown_usage_requests": 0})
        b["attempted"] += 1
        b["ai"].append(cand + grading)
        if s.status in ("COMPLETED", "REVIEW_REQUIRED", "SUBMITTED", "SCORING", "EXPIRED"):
            b["completed"].append(cand + grading)
        b["per_request"] += [c(e) for e in ws]
        b["requests"] += len(ws)
        b["grading"] += grading
        b["unknown_usage_requests"] += unknown
        for e in es:
            b["input"] += costmod.D(e.uncached_input_tokens) * costmod.D(prof["input_per_mtok"]) / costmod.M
            b["output"] += costmod.D(e.output_tokens) * costmod.D(prof["output_per_mtok"]) / costmod.M
            b["cache_read"] += costmod.D(e.cache_read_input_tokens) * costmod.D(prof.get("cache_read_per_mtok", 0)) / costmod.M
            b["cache_write"] += costmod.D(e.cache_write_input_tokens) * costmod.D(prof.get("cache_write_per_mtok", 0)) / costmod.M
        rows.append({"session_id": s.id, "assessment": title, "mode": s.mode, "status": s.status, "requests": len(ws),
                     "input_tokens": sum(e.uncached_input_tokens + e.cache_read_input_tokens + e.cache_write_input_tokens for e in ws), "output_tokens": sum(e.output_tokens for e in ws),
                     "candidate_ai_cost": costmod.money(cand), "grading_cost": costmod.money(grading), "ai_cost": costmod.money(cand + grading),
                     "estimated_total_cost": costmod.money(cand + grading + overhead), "unknown_usage_requests": unknown})
    out = {}
    for mode, b in buckets.items():
        st = costmod.stats(b["ai"])
        out[mode] = {"provenance": PROVENANCE.get(mode, mode), "attempted": b["attempted"], "completed": len(b["completed"]), "requests": b["requests"],
                     "ai_cost_per_attempt": st, "ai_cost_per_completed": costmod.stats(b["completed"]), "ai_cost_per_request": costmod.stats(b["per_request"]),
                     "input_cost": costmod.money(b["input"]), "output_cost": costmod.money(b["output"]), "cache_read_cost": costmod.money(b["cache_read"]),
                     "cache_write_cost": costmod.money(b["cache_write"]), "grading_cost": costmod.money(b["grading"]),
                     "retry_and_repair_cost": "0.00", "retry_and_repair_note": "The platform never re-sends a paid request and has no repair calls, so there is nothing to report here.",
                     "unknown_usage_requests": b["unknown_usage_requests"],
                     "estimated_total_per_attempt": (costmod.money(costmod.D(st["average"]) + overhead) if st["average"] else None)}
    return {"currency": "INR", "pricing_profile": prof, "by_mode": out, "sessions": sorted(rows, key=lambda r: (r["mode"], r["assessment"])),
            "overhead_per_attempt": {"amount": costmod.money(overhead), "source": "Editable planning assumptions (runner, hosting and database, operations and support, monitoring). Not measured."},
            "benchmarks": costmod.BENCHMARKS, "has_live_usage": "LIVE" in out,
            "label": "Costs are CALCULATED from recorded token counts with the selected pricing profile. They are not provider invoices. "
                     + ("" if "LIVE" in out else "No live provider usage exists yet: only replay estimates and synthetic fixtures are shown, each labelled.")}


@router.post("/api/admin/runner/language-check")
def language_check(ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    """Runs a known-correct Payment Settlement solution in every supported language through the real runner
    (compile, then every BUILD test as its own process) and reports what passed. Proves each toolchain end to end."""
    import time as _time

    from . import languages as langs
    from .runner import RunnerUnavailable, get_runner, run_batch
    ch = db.execute(select(m.Challenge).where(m.Challenge.slug == "payment-settlement")).scalar_one()
    cv = next(v for v in sorted(ch.versions, key=lambda v: -v.version) if v.status == "PUBLISHED")
    tests = db.execute(select(m.TestCase).where(m.TestCase.challenge_version_id == cv.id, m.TestCase.suite == "BUILD")
                       .order_by(m.TestCase.ordinal)).scalars().all()
    pairs = [(t.input, t.expected) for t in tests]
    out = []
    for lang in langs.supported("payment-settlement"):
        code = (cv.reference.code if cv.reference else None) if lang == "python" else langs.REFERENCE.get((lang, "payment-settlement"))
        if not code:
            continue
        t0 = _time.monotonic()
        try:
            res = run_batch(get_runner(), code, pairs, lang)
            bad = next((r for r in res if r["outcome"] != "PASS"), None)
            out.append({"language": lang, "label": langs.LABELS.get(lang, lang), "passed": sum(r["outcome"] == "PASS" for r in res), "total": len(res),
                        "seconds": round(_time.monotonic() - t0, 1), "first_problem": (bad["outcome"] + ": " + ((bad["stderr"] or "")[-300:] or "stdout: " + (bad["stdout"] or "(empty)")[-300:])) if bad else None})
        except RunnerUnavailable as e:
            out.append({"language": lang, "label": langs.LABELS.get(lang, lang), "passed": 0, "total": len(pairs), "seconds": round(_time.monotonic() - t0, 1),
                        "first_problem": f"runner unavailable: {str(e)[:300]}"})
    return {"problem": ch.title, "tests": len(pairs), "languages": out}
