"""Public status: a live check of each part of HexaIQ, recorded at most every five minutes, with uptime from those records.
Checks never cost money: the code runner is judged from its cached self-check and from real test runs in the last day
(no new sandbox is started), and the AI provider from its configuration (no paid request)."""
from __future__ import annotations

import time
from datetime import timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func, select

from . import models as m
from .config import get_settings
from .db import get_db
from .service import utcnow

router = APIRouter()
NAMES = {"api": "Website and API", "database": "Database", "runner": "Code runner", "ai": "AI assistant", "email": "Invitation email"}


def _runner(db) -> dict:
    from .runner import ForgeRunner, VercelSandboxRunner
    for cls in (VercelSandboxRunner, ForgeRunner):
        rep = (getattr(cls, "_cache", {}) or {}).get("report")
        if rep and rep.get("ready"):
            return {"state": "operational", "detail": "Self-check passed recently."}
    since = utcnow() - timedelta(hours=24)
    runs = db.execute(select(m.ExecutionRun.status, m.ExecutionRun.infra_error).where(m.ExecutionRun.created_at >= since,
                                                                                     m.ExecutionRun.status.in_(["COMPLETED", "INFRA_ERROR"]))
                      .order_by(m.ExecutionRun.created_at.desc()).limit(20)).all()
    if not runs:
        return {"state": "operational", "detail": "No test runs in the last day; it starts on demand."}
    bad = sum(1 for st, _ in runs if st == "INFRA_ERROR")
    if bad == 0:
        return {"state": "operational", "detail": f"The last {len(runs)} test runs completed."}
    return {"state": "degraded" if bad < len(runs) else "outage", "detail": f"{bad} of the last {len(runs)} test runs could not run."}


def check(db) -> dict:
    t0 = time.perf_counter()
    comps = {"api": {"state": "operational", "detail": "Responding."}}
    try:
        db.execute(select(1))
        comps["database"] = {"state": "operational", "detail": "Responding."}
    except Exception:
        db.rollback()
        comps["database"] = {"state": "outage", "detail": "Not responding."}
    try:
        comps["runner"] = _runner(db)
    except Exception:
        db.rollback()
        comps["runner"] = {"state": "degraded", "detail": "Could not check."}
    s = get_settings()
    try:
        from .providers import get_provider
        ok = get_provider(s.ai_provider).validate_configuration().get("ready") if s.ai_mode == "live" else True
        comps["ai"] = {"state": "operational" if ok else "degraded",
                       "detail": "Configured." if ok else "The AI provider is not configured; the scripted demo assistant still works."}
    except Exception:
        comps["ai"] = {"state": "degraded", "detail": "Could not check."}
    from .mailer import provider_status
    comps["email"] = {"state": "operational" if provider_status()["ready"] else "degraded",
                      "detail": "Sending." if provider_status()["ready"] else "Not configured; invitation links can still be copied and shared."}
    for k, v in comps.items():
        v["name"] = NAMES[k]
    ms = int((time.perf_counter() - t0) * 1000)
    return {"ok": all(v["state"] == "operational" for k, v in comps.items() if k in ("api", "database", "runner")), "components": comps, "latency_ms": ms}


def _uptime(db, days: int) -> float | None:
    since = utcnow() - timedelta(days=days)
    n, good = db.execute(select(func.count(m.StatusProbe.id), func.count(m.StatusProbe.id).filter(m.StatusProbe.ok.is_(True)))
                         .where(m.StatusProbe.created_at >= since)).one()
    return round(100 * good / n, 3) if n else None


@router.get("/api/status")
def status(db=Depends(get_db)):
    now = check(db)
    last = db.execute(select(m.StatusProbe.created_at).order_by(m.StatusProbe.created_at.desc()).limit(1)).scalar_one_or_none()
    if last is None or last < utcnow() - timedelta(minutes=5):
        db.add(m.StatusProbe(ok=now["ok"], components={k: v["state"] for k, v in now["components"].items()}, latency_ms=now["latency_ms"]))
        db.commit()
    since = utcnow() - timedelta(days=30)
    probes = db.execute(select(m.StatusProbe.created_at, m.StatusProbe.ok).where(m.StatusProbe.created_at >= since)).all()
    days: dict[str, list] = {}
    for at, ok in probes:
        days.setdefault(at.astimezone(timezone.utc).strftime("%Y-%m-%d"), []).append(ok)
    history = []
    for i in range(29, -1, -1):
        d = (utcnow() - timedelta(days=i)).strftime("%Y-%m-%d")
        v = days.get(d)
        history.append({"day": d, "checks": len(v or []), "uptime": round(100 * sum(v) / len(v), 2) if v else None})
    incidents = db.execute(select(m.StatusProbe).where(m.StatusProbe.created_at >= since, m.StatusProbe.ok.is_(False))
                           .order_by(m.StatusProbe.created_at.desc()).limit(10)).scalars().all()
    return {"overall": "operational" if now["ok"] else "degraded", "checked_at": utcnow().isoformat(), "components": list(now["components"].values()),
            "uptime": {"24h": _uptime(db, 1), "7d": _uptime(db, 7), "30d": _uptime(db, 30)}, "history": history,
            "incidents": [{"at": p.created_at.isoformat(), "components": {k: v for k, v in (p.components or {}).items() if v != "operational"}} for p in incidents],
            "target": 99.5,
            "method": "Each visit to this page, and an automatic check every 30 minutes, records the state of the website, database and code runner "
                      "at most once every five minutes. Uptime is the share of those checks in which all three were working."}
