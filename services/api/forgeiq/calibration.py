"""Rubric calibration check: the deterministic prompt scorer against reference labels written to the published anchors."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends
from sqlalchemy import select

from . import models as m
from .auth import Ctx, role
from .db import get_db
from .scoring import PQ_DIMS, _anchor, _sig_hits
from .seed import FIXTURES

router = APIRouter()
DIR = FIXTURES / "calibration"


def score_text(rubric: dict, text: str) -> dict:
    sig, th = rubric.get("signals", {}), rubric.get("thresholds", {})
    return {k: _anchor(len(_sig_hits(text, sig.get(k, []))), th.get(k, [1, 2, 3, 4])) for k, _ in PQ_DIMS}


def run(db) -> list[dict]:
    out = []
    for f in sorted(DIR.glob("*.json")):
        doc = json.loads(f.read_text())
        ch = db.execute(select(m.Challenge).where(m.Challenge.slug == doc["challenge_slug"])).scalar_one_or_none()
        cv = ch and next((v for v in reversed(ch.versions) if v.status == "PUBLISHED"), None)
        if cv is None:
            continue
        tol, rows, agree, cells, abs_err = doc.get("tolerance", 3), [], 0, 0, 0
        for it in doc["items"]:
            got = score_text(cv.rubric or {}, it["prompt"])
            dims = []
            for k, _ in PQ_DIMS:
                h, g = it["human"][k], got[k]
                ok = abs(h - g) <= tol
                agree += ok; cells += 1; abs_err += abs(h - g)
                dims.append({"dimension": k, "human": h, "scorer": g, "within_tolerance": ok})
            hs, gs = sum(it["human"].values()), sum(got.values())
            rows.append({"id": it["id"], "prompt": it["prompt"], "human_total": hs, "scorer_total": gs, "dimensions": dims})
        out.append({"challenge": doc["challenge_slug"], "note": doc.get("note"), "tolerance": tol, "items": rows,
                    "agreement": round(agree / cells, 3) if cells else None, "mean_abs_error": round(abs_err / cells, 2) if cells else None,
                    "total_within_8": sum(abs(r["human_total"] - r["scorer_total"]) <= 8 for r in rows), "count": len(rows)})
    return out


@router.get("/api/admin/calibration")
def calibration(ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    return {"scorer": "deterministic rubric heuristic (demo mode)", "sets": run(db),
            "limits": "Reference labels were written by the team, not an independent panel. The live model evaluator is not included "
                      "because each check is a paid request; it can be added once the AI wallet is funded."}
