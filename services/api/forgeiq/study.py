"""Evidence for how accurate HexaIQ's AI is, built from the company's own reviews.

Detection accuracy: reviewers mark each detected signal "correct" or "false alarm". The report gives precision per
signal (how often a raised signal was right). Recall needs ground truth that a reviewer cannot see in the product (what
was missed); it comes from the recorded study in tests/accuracy, which uses the same metric code.

Scoring agreement: an evaluator grades an attempt's prompts *blind* (the AI's scores are hidden) on the same rubric
dimensions. The report compares the AI's original scores with the blind human scores: mean absolute error, exact and
within-one-point agreement, Pearson correlation and quadratic-weighted kappa.
"""
from __future__ import annotations

import math
import random

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select

from . import auth
from . import integrity_guard as guard
from . import models as m
from .auth import Ctx, role
from .db import get_db
from .service import DomainError

router = APIRouter()
PROMPT_COMPONENTS = ("PROMPT_QUALITY", "PROMPT_IMPROVEMENT")


# ---------------------------------------------------------------------------------------------- metrics (pure)
def precision_recall(tp: int, fp: int, fn: int | None = None) -> dict:
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if fn is not None and tp + fn else None
    f1 = 2 * p * r / (p + r) if p is not None and r is not None and p + r else None
    return {"tp": tp, "fp": fp, "fn": fn, "precision": _r(p), "recall": _r(r), "f1": _r(f1)}


def _r(x):
    return None if x is None else round(x, 3)


def pearson(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < 3:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    sy = math.sqrt(sum((y - my) ** 2 for y in ys))
    return None if sx == 0 or sy == 0 else sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (sx * sy)


def quadratic_kappa(a: list[int], b: list[int], lo: int, hi: int) -> float | None:
    """Cohen's kappa with quadratic weights on integer ratings in [lo, hi]."""
    k = hi - lo + 1
    n = len(a)
    if n < 2 or k < 2:
        return None
    obs = [[0.0] * k for _ in range(k)]
    for x, y in zip(a, b):
        obs[min(max(x, lo), hi) - lo][min(max(y, lo), hi) - lo] += 1
    ra = [sum(row) for row in obs]
    rb = [sum(obs[i][j] for i in range(k)) for j in range(k)]
    num = den = 0.0
    for i in range(k):
        for j in range(k):
            w = ((i - j) ** 2) / ((k - 1) ** 2)
            num += w * obs[i][j]
            den += w * ra[i] * rb[j] / n
    return None if den == 0 else 1 - num / den


def agreement(pairs: list[tuple[float, float, float]]) -> dict:
    """pairs: (ai, human, max_points). Points are compared on the 0..max scale of each dimension."""
    if not pairs:
        return {"n": 0}
    diffs = [abs(a - h) for a, h, _ in pairs]
    ai, hu = [a for a, _, _ in pairs], [h for _, h, _ in pairs]
    top = int(max(mx for _, _, mx in pairs))
    return {"n": len(pairs), "mae": _r(sum(diffs) / len(diffs)), "exact": _r(sum(d < 0.5 for d in diffs) / len(diffs)),
            "within_1": _r(sum(d <= 1 for d in diffs) / len(diffs)), "pearson": _r(pearson(ai, hu)),
            "qwk": _r(quadratic_kappa([round(a) for a in ai], [round(h) for h in hu], 0, top)),
            "ai_mean": _r(sum(ai) / len(ai)), "human_mean": _r(sum(hu) / len(hu))}


# ------------------------------------------------------------------------------------------ detection accuracy
class LabelIn(BaseModel):
    verdict: str = Field(pattern="^(correct|false_alarm)$")


def _event(db, ctx: Ctx, eid: str) -> m.IntegrityEvent:
    e = db.get(m.IntegrityEvent, eid)
    if e is None:
        raise DomainError(404, "not_found", "Signal not found.")
    auth.authorize_session(db, ctx, e.session_id)
    return e


@router.post("/api/review/events/{eid}/label")
def label(eid: str, body: LabelIn, ctx: Ctx = Depends(role("ADMIN", "EVALUATOR")), db=Depends(get_db)):
    e = _event(db, ctx, eid)
    if e.type in guard.NOT_SIGNALS:
        raise DomainError(422, "not_a_signal", "Only detected signals can be labelled.")
    row = db.execute(select(m.SignalLabel).where(m.SignalLabel.event_id == eid, m.SignalLabel.user_id == ctx.user.id)).scalar_one_or_none()
    if row is None:
        db.add(m.SignalLabel(event_id=eid, session_id=e.session_id, user_id=ctx.user.id, verdict=body.verdict))
    else:
        row.verdict = body.verdict
    db.commit()
    return {"ok": True}


def _org_sessions(db, ctx: Ctx, aid: str | None):
    q = select(m.Session.id).join(m.Assessment, m.Assessment.id == m.Session.assessment_id).where(m.Assessment.org_id == ctx.user.org_id)
    if aid:
        q = q.where(m.Assessment.id == aid)
    return q


@router.get("/api/study/signals")
def signal_accuracy(aid: str | None = None, ctx: Ctx = Depends(role("ADMIN", "EVALUATOR")), db=Depends(get_db)):
    rows = db.execute(select(m.IntegrityEvent.type, m.SignalLabel.verdict).join(m.SignalLabel, m.SignalLabel.event_id == m.IntegrityEvent.id)
                      .where(m.IntegrityEvent.session_id.in_(_org_sessions(db, ctx, aid)))).all()
    by: dict[str, list[int]] = {}
    for typ, verdict in rows:
        c = by.setdefault(typ, [0, 0])
        c[0 if verdict == "correct" else 1] += 1
    signals = [{"type": t, "severity": guard.severity_of(t), **precision_recall(c[0], c[1])} for t, c in sorted(by.items())]
    tp = sum(c[0] for c in by.values())
    fp = sum(c[1] for c in by.values())
    raised = db.execute(select(m.IntegrityEvent.id).where(m.IntegrityEvent.session_id.in_(_org_sessions(db, ctx, aid)),
                                                         m.IntegrityEvent.type.not_in(guard.NOT_SIGNALS))).all()
    return {"signals": signals, "overall": precision_recall(tp, fp), "raised": len(raised), "labelled": tp + fp,
            "note": "Precision from reviewer labels. Recall and F1 need the recorded ground-truth study (tests/accuracy)."}


@router.get("/api/study/signals/queue")
def signal_queue(aid: str | None = None, ctx: Ctx = Depends(role("ADMIN", "EVALUATOR")), db=Depends(get_db)):
    """Signals this reviewer has not labelled yet, newest first, with the still taken at that moment when there is one."""
    from .extras import _still_src
    mine = select(m.SignalLabel.event_id).where(m.SignalLabel.user_id == ctx.user.id)
    evs = db.execute(select(m.IntegrityEvent).where(m.IntegrityEvent.session_id.in_(_org_sessions(db, ctx, aid)),
                                                    m.IntegrityEvent.type.not_in(guard.NOT_SIGNALS), m.IntegrityEvent.id.not_in(mine))
                     .order_by(m.IntegrityEvent.created_at.desc()).limit(20)).scalars().all()
    snaps = {s.id: s for s in db.execute(select(m.ProctorSnapshot).where(m.ProctorSnapshot.id.in_(
        [e.meta.get("snapshot_id") for e in evs if (e.meta or {}).get("snapshot_id")] or [""]))).scalars().all()}
    return [{"id": e.id, "session_id": e.session_id, "type": e.type, "severity": guard.severity_of(e.type), "meta": e.meta,
             "at": e.created_at.isoformat(), "still": _still_src(snaps[e.meta["snapshot_id"]]) if (e.meta or {}).get("snapshot_id") in snaps else None}
            for e in evs]


# --------------------------------------------------------------------------------------------- scoring agreement
def _card(db, sid: str):
    return db.execute(select(m.Scorecard).where(m.Scorecard.session_id == sid, m.Scorecard.is_current)).scalar_one_or_none()


def _ai_points(c: m.ScoreCriterion) -> float:
    return c.original_points if c.original_points is not None else c.points


@router.get("/api/study/blind/next")
def blind_next(aid: str | None = None, ctx: Ctx = Depends(role("ADMIN", "EVALUATOR")), db=Depends(get_db)):
    done = select(m.BlindGrade.session_id).where(m.BlindGrade.user_id == ctx.user.id)
    ids = db.execute(select(m.Scorecard.session_id).where(m.Scorecard.is_current, m.Scorecard.session_id.in_(_org_sessions(db, ctx, aid)),
                                                          m.Scorecard.session_id.not_in(done))).scalars().all()
    real = [i for i in ids if db.get(m.Session, i).mode != "SYNTHETIC"] if ids else []
    if not real:
        return {"session_id": None, "remaining": 0}
    sid = random.choice(real)
    card = _card(db, sid)
    msgs = db.execute(select(m.PromptMessage).where(m.PromptMessage.session_id == sid, m.PromptMessage.role == "candidate",
                                                    m.PromptMessage.kind == "SENT").order_by(m.PromptMessage.ordinal)).scalars().all()
    sess = db.get(m.Session, sid)
    # what the grader sees: the problem, the candidate's prompts, and the rubric dimensions — never the AI's score
    return {"session_id": sid, "remaining": len(real), "problem": db.get(m.ChallengeVersion, sess.challenge_version_id).challenge.title,
            "prompts": [{"stage": p.stage, "text": p.text} for p in msgs],
            "dimensions": [{"dimension": c.dimension, "component": c.component, "max": c.max_points}
                           for c in card.criteria if c.component in PROMPT_COMPONENTS]}


class BlindIn(BaseModel):
    scores: dict[str, float] = Field(min_length=1, max_length=20)


@router.post("/api/study/blind/{sid}")
def blind_submit(sid: str, body: BlindIn, ctx: Ctx = Depends(role("ADMIN", "EVALUATOR")), db=Depends(get_db)):
    auth.authorize_session(db, ctx, sid)
    card = _card(db, sid)
    if card is None:
        raise DomainError(409, "not_scored", "This attempt has no score yet.")
    dims = {c.dimension: c.max_points for c in card.criteria if c.component in PROMPT_COMPONENTS}
    for k, v in body.scores.items():
        if k not in dims or not 0 <= v <= dims[k]:
            raise DomainError(422, "bad_score", f"{k}: enter a score between 0 and {dims.get(k, 0):g}.")
    row = db.execute(select(m.BlindGrade).where(m.BlindGrade.session_id == sid, m.BlindGrade.user_id == ctx.user.id)).scalar_one_or_none()
    if row is None:
        db.add(m.BlindGrade(session_id=sid, user_id=ctx.user.id, scores=body.scores))
    else:
        row.scores = body.scores
    db.commit()
    return {"ok": True}


@router.get("/api/study/agreement")
def scoring_agreement(aid: str | None = None, ctx: Ctx = Depends(role("ADMIN", "EVALUATOR")), db=Depends(get_db)):
    grades = db.execute(select(m.BlindGrade).where(m.BlindGrade.session_id.in_(_org_sessions(db, ctx, aid)))).scalars().all()
    pairs, by_dim = [], {}
    for g in grades:
        card = _card(db, g.session_id)
        if card is None:
            continue
        for c in card.criteria:
            if c.component in PROMPT_COMPONENTS and c.dimension in (g.scores or {}):
                p = (_ai_points(c), float(g.scores[c.dimension]), c.max_points)
                pairs.append(p)
                by_dim.setdefault(c.dimension, []).append(p)
    return {"overall": agreement(pairs), "attempts": len({g.session_id for g in grades}), "graders": len({g.user_id for g in grades}),
            "dimensions": [{"dimension": d, **agreement(ps)} for d, ps in sorted(by_dim.items())],
            "method": "AI = the score before any reviewer override. Human = blind grade (AI score hidden). QWK on rounded points."}
