"""Hiring insights: similarity between candidates, hiring decisions, team analytics and the question bank."""
from __future__ import annotations

import re
import statistics
from collections import defaultdict
from datetime import timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from . import models as m
from .auth import Ctx, role
from .db import get_db
from .service import DomainError, utcnow

router = APIRouter()
FINISHED = ("SUBMITTED", "SCORING", "REVIEW_REQUIRED", "COMPLETED", "EXPIRED")
DECISIONS = ("SHORTLISTED", "HIRED", "REJECTED", "ON_HOLD")


def _own_assessment(db, ctx: Ctx, aid: str) -> m.Assessment:
    a = db.get(m.Assessment, aid)
    if a is None or a.org_id != ctx.user.org_id:
        raise DomainError(404, "not_found", "Assessment not found.")
    return a


# ------------------------------------------------------------------ similarity

WORD = re.compile(r"[a-z0-9_]+")
KEYWORDS = set("""and as assert async await break case catch class const continue def default del do elif else enum except export extends
false final finally for from func function go if import in interface is lambda let new nil none not null or package pass private
protected public raise return self static struct super switch this throw true try type var void while with yield int long float double
string str bool boolean char list dict map set len range sorted sum min max append""".split())


def _shingles(tokens: list[str], k: int) -> set[tuple]:
    return {tuple(tokens[i:i + k]) for i in range(max(0, len(tokens) - k + 1))} if len(tokens) >= k else ({tuple(tokens)} if tokens else set())


def _jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def prompt_tokens(text: str) -> list[str]:
    return WORD.findall(text.lower())


def code_tokens(code: str) -> list[str]:
    """Structure, not names: comments and literals removed, every identifier that is not a keyword becomes 'v'."""
    code = re.sub(r"(#|//)[^\n]*|/\*.*?\*/|\"\"\"(.|\n)*?\"\"\"|'''(.|\n)*?'''", " ", code, flags=re.S)
    code = re.sub(r"\"(\\.|[^\"\\])*\"|'(\\.|[^'\\])*'", " S ", code)
    out = []
    for t in re.findall(r"[A-Za-z_][A-Za-z0-9_]*|\d+|[^\sA-Za-z0-9_]", code):
        out.append("N" if t.isdigit() else t if t in KEYWORDS or not (t[0].isalpha() or t[0] == "_") else ("v" if t != "S" else "S"))
    return out


def _shared_phrase(a: list[str], b: list[str], k: int = 8) -> str:
    sb = _shingles(b, k)
    for i in range(max(0, len(a) - k + 1)):
        if tuple(a[i:i + k]) in sb:
            return " ".join(a[i:i + k])
    return ""


@router.get("/api/assessments/{aid}/similarity")
def similarity(aid: str, ctx: Ctx = Depends(role("ADMIN", "EVALUATOR")), db=Depends(get_db)):
    """Pairs of candidates on the same problem whose own prompts (the part they write themselves) or final code are
    unusually alike. Advisory evidence for a reviewer; it never changes a score. AI-written code is naturally similar,
    so prompt similarity is the stronger signal."""
    a = _own_assessment(db, ctx, aid)
    sessions = db.execute(select(m.Session).where(m.Session.assessment_id == a.id, m.Session.started_at.is_not(None),
                                                  m.Session.mode != "SYNTHETIC")).scalars().all()   # sample attempts are not compared
    by_problem: dict[str, list] = defaultdict(list)
    for s in sessions:
        texts = db.execute(select(m.PromptMessage.text).where(m.PromptMessage.session_id == s.id, m.PromptMessage.role == "candidate",
                                                                m.PromptMessage.kind == "SENT").order_by(m.PromptMessage.ordinal)).scalars().all()
        snap_id = s.final_snapshot_id or s.current_snapshot_id
        code = db.get(m.CodeSnapshot, snap_id).content if snap_id and db.get(m.CodeSnapshot, snap_id) else ""
        ptok = prompt_tokens(" ".join(texts))
        u = db.get(m.User, s.candidate_id)
        by_problem[s.challenge_version_id].append({"session_id": s.id, "candidate": u.display_name, "attempt": s.attempt, "ptok": ptok,
                                                   "psh": _shingles(ptok, 5), "csh": _shingles(code_tokens(code), 6), "has_code": bool(code.strip())})
    pairs = []
    for vid, rows in by_problem.items():
        title = db.get(m.ChallengeVersion, vid).challenge.title
        for i in range(len(rows)):
            for j in range(i + 1, len(rows)):
                x, y = rows[i], rows[j]
                if x["candidate"] == y["candidate"] and x["attempt"] != y["attempt"]:
                    continue                                  # the same person's earlier attempt is not copying
                ps = _jaccard(x["psh"], y["psh"])
                cs = _jaccard(x["csh"], y["csh"]) if x["has_code"] and y["has_code"] else 0.0
                level = "high" if ps >= 0.6 else "review" if ps >= 0.35 or cs >= 0.9 else None
                if level:
                    pairs.append({"problem": title, "a": {"session_id": x["session_id"], "candidate": x["candidate"]},
                                  "b": {"session_id": y["session_id"], "candidate": y["candidate"]},
                                  "prompt_similarity": round(ps, 3), "code_similarity": round(cs, 3), "level": level,
                                  "shared_phrase": _shared_phrase(x["ptok"], y["ptok"])})
    pairs.sort(key=lambda p: (-p["prompt_similarity"], -p["code_similarity"]))
    return {"compared": sum(len(r) * (len(r) - 1) // 2 for r in by_problem.values()), "pairs": pairs[:100],
            "method": "Prompts: overlap of 5-word phrases between the candidates' own prompts. Code: overlap of 6-token structure with names "
                      "and literals removed. High ≥ 60% prompt overlap; review ≥ 35% prompt overlap or ≥ 90% code overlap. Advisory only."}


# ------------------------------------------------------------------ hiring decisions

class DecisionIn(BaseModel):
    decision: str | None = Field(default=None, pattern="^(SHORTLISTED|HIRED|REJECTED|ON_HOLD)$")


@router.patch("/api/sessions/{sid}/decision")
def set_decision(sid: str, body: DecisionIn, ctx: Ctx = Depends(role("ADMIN", "EVALUATOR")), db=Depends(get_db)):
    s = db.get(m.Session, sid)
    if s is None or db.get(m.Assessment, s.assessment_id).org_id != ctx.user.org_id:
        raise DomainError(404, "not_found", "Attempt not found.")
    if s.mode == "SYNTHETIC":
        raise DomainError(409, "synthetic", "This is a sample attempt, not a real candidate, so it cannot be given a hiring decision.")
    group = db.execute(select(m.Session).where(m.Session.group_id == s.group_id)).scalars().all() if s.group_id else [s]
    for x in group:
        x.decision, x.decided_at = body.decision, utcnow() if body.decision else None
    db.commit()
    from .integrations import fire
    fire(db, ctx.user.org_id, "candidate.decision", {"session_id": s.id, "decision": body.decision})
    return {"session_id": s.id, "decision": body.decision}


@router.post("/api/sessions/{sid}/rescore")
def rescore(sid: str, ctx: Ctx = Depends(role("ADMIN", "EVALUATOR")), db=Depends(get_db)):
    """Score a finished attempt again when the AI evaluator failed (for example a cut-off answer).
    Test results are kept; only the prompt marks are worked out again. A reviewer's confirmed marks are never replaced."""
    from .scoring import build_scorecard
    s = db.get(m.Session, sid)
    if s is None or db.get(m.Assessment, s.assessment_id).org_id != ctx.user.org_id:
        raise DomainError(404, "not_found", "Attempt not found.")
    if s.status not in ("REVIEW_REQUIRED", "COMPLETED"):
        raise DomainError(409, "not_finished", "Only finished, scored attempts can be scored again.")
    cur = db.execute(select(m.Scorecard).where(m.Scorecard.session_id == s.id, m.Scorecard.is_current)).scalar_one_or_none()
    if cur is not None and cur.status == "REVIEWED":
        raise DomainError(409, "already_reviewed", "A reviewer has already confirmed these marks, so they are kept.")
    card = build_scorecard(db, s)
    s.status = "REVIEW_REQUIRED" if card.status == "REVIEW_REQUIRED" else "COMPLETED"
    db.commit()
    return {"session_id": s.id, "status": s.status, "total": card.total, "error": (card.evaluator_meta or {}).get("error")}


# ------------------------------------------------------------------ analytics

@router.get("/api/admin/analytics")
def analytics(days: int = 90, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    """Funnel, outcomes and spend per assessment and per role/level over the last `days` days (by invitation date)."""
    since = utcnow() - timedelta(days=max(1, min(days, 730)))
    rows = db.execute(select(m.Session, m.Assessment).join(m.Assessment, m.Assessment.id == m.Session.assessment_id)
                      .where(m.Assessment.org_id == ctx.user.org_id, m.Assessment.is_synthetic.is_(False), m.Session.mode != "SYNTHETIC",
                             m.Session.created_at >= since)).all()
    sids = [s.id for s, _ in rows]
    cost = dict(db.execute(select(m.TokenLedger.session_id, func.sum(m.TokenLedger.estimated_cost))
                           .where(m.TokenLedger.session_id.in_(sids or [""]), m.TokenLedger.entry_type.in_(["SETTLE", "ADJUST"]))
                           .group_by(m.TokenLedger.session_id)).all())
    totals = {s.id: c.total for s, c in [(s, db.execute(select(m.Scorecard).where(m.Scorecard.session_id == s.id, m.Scorecard.is_current)).scalar_one_or_none()) for s, _ in rows] if c}
    attempts: dict[tuple, list] = defaultdict(list)     # one attempt = all problems of one sitting
    for s, a in rows:
        attempts[(a.id, s.candidate_id, s.attempt)].append((s, a))
    per_asm: dict[str, dict] = {}
    per_role: dict[str, dict] = {}
    for (aid, _, _), group in attempts.items():
        group.sort(key=lambda x: x[0].problem_index)
        first, a = group[0]
        cv = db.get(m.ChallengeVersion, a.challenge_version_id)
        key_role = f"{cv.challenge.role or 'General'} · {cv.challenge.level or 'any level'}"
        scores = [totals[s.id] for s, _ in group if s.id in totals]
        score = sum(scores) / len(scores) if scores else None
        finished = all(s.status in FINISHED for s, _ in group) and first.started_at is not None
        minutes = None
        if finished and first.started_at:
            ends = [s.submitted_at for s, _ in group if s.submitted_at]
            minutes = (max(ends) - first.started_at).total_seconds() / 60 if ends else None
        spend = sum(float(cost.get(s.id) or 0) for s, _ in group)
        for bucket, key, label in ((per_asm, aid, a.title), (per_role, key_role, key_role)):
            b = bucket.setdefault(key, {"key": key, "title": label, "invited": 0, "started": 0, "finished": 0, "passed": 0, "scores": [],
                                        "minutes": [], "ai_cost": 0.0, "decisions": {d: 0 for d in DECISIONS}})
            b["invited"] += 1
            b["started"] += first.started_at is not None
            b["finished"] += finished
            b["passed"] += bool(score is not None and score >= a.pass_mark)
            if score is not None:
                b["scores"].append(score)
            if minutes is not None:
                b["minutes"].append(minutes)
            b["ai_cost"] += spend
            if first.decision:
                b["decisions"][first.decision] += 1

    def out(b: dict) -> dict:
        hires = b["decisions"]["HIRED"]
        return {"key": b["key"], "title": b["title"], "invited": b["invited"], "started": b["started"], "finished": b["finished"],
                "completion_rate": round(b["finished"] / b["invited"], 3) if b["invited"] else None,
                "pass_rate": round(b["passed"] / b["finished"], 3) if b["finished"] else None,
                "average_score": round(statistics.mean(b["scores"]), 1) if b["scores"] else None,
                "median_minutes": round(statistics.median(b["minutes"]), 1) if b["minutes"] else None,
                "ai_cost": round(b["ai_cost"], 2), "decisions": b["decisions"], "hires": hires,
                "ai_cost_per_hire": round(b["ai_cost"] / hires, 2) if hires else None}
    from .billing import bill, plan_of, usage
    org = db.get(m.Organization, ctx.user.org_id)
    u = usage(db, org.id)
    month_bill = bill(plan_of(org), u)
    from zoneinfo import ZoneInfo
    ist = ZoneInfo("Asia/Kolkata")                       # the billing month is counted in India time
    this_month = utcnow().astimezone(ist).strftime("%Y-%m")
    hires_month = sum(1 for g in attempts.values() if g[0][0].decision == "HIRED" and g[0][0].decided_at
                      and g[0][0].decided_at.astimezone(ist).strftime("%Y-%m") == this_month)
    return {"days": days, "by_assessment": sorted((out(b) for b in per_asm.values()), key=lambda r: -r["invited"]),
            "by_role": sorted((out(b) for b in per_role.values()), key=lambda r: -r["invited"]),
            "this_month": {"bill_total": month_bill["total"], "currency": month_bill["currency"], "hires": hires_month,
                           "cost_per_hire": round(month_bill["total"] / hires_month, 2) if hires_month else None},
            "definitions": {"completion_rate": "Finished attempts ÷ invited attempts.", "pass_rate": "Attempts at or above the pass mark ÷ finished attempts.",
                            "cost_per_hire": "This month's bill (including GST) ÷ candidates marked Hired this month.",
                            "ai_cost": "Metered AI cost of the attempts, at provider prices."}}


# ------------------------------------------------------------------ question bank

class BankPatch(BaseModel):
    role: str | None = Field(default=None, max_length=60)
    level: str | None = Field(default=None, pattern="^(junior|mid|senior|)$")


@router.patch("/api/challenges/{cid}/bank")
def set_bank(cid: str, body: BankPatch, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    c = db.get(m.Challenge, cid)
    if c is None or c.org_id != ctx.user.org_id:
        raise DomainError(404, "not_found", "Problem not found (shared library problems are tagged by HexaIQ).")
    d = body.model_dump(exclude_unset=True)
    if "role" in d:
        c.role = (d["role"] or "").strip() or None
    if "level" in d:
        c.level = d["level"] or None
    db.commit()
    return {"id": c.id, "role": c.role, "level": c.level}
