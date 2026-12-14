"""Accuracy evidence: signal labels give detection precision; blind grades give AI-vs-human scoring agreement."""
from conftest import VAGUE, apply_last, ask, launch
from forgeiq import models as m
from forgeiq.db import session_scope
from forgeiq.study import agreement, precision_recall, quadratic_kappa

from test_integrity_guard import _proctored


def test_metric_functions():
    assert quadratic_kappa([0, 1, 2, 3, 4], [0, 1, 2, 3, 4], 0, 4) == 1.0
    assert quadratic_kappa([0, 0, 4, 4], [4, 4, 0, 0], 0, 4) < 0
    assert abs(quadratic_kappa([1, 2, 3, 4, 4], [1, 2, 3, 3, 4], 0, 4) - 0.918033) < 1e-5   # scikit-learn: 0.918033
    p = precision_recall(8, 2, 2)
    assert (p["precision"], p["recall"], p["f1"]) == (0.8, 0.8, 0.8)
    a = agreement([(8, 8, 10), (6, 7, 10), (3, 5, 10), (10, 9, 10)])
    assert a["n"] == 4 and a["mae"] == 1.0 and a["exact"] == 0.25 and a["within_1"] == 0.75 and a["pearson"] > 0.9


def test_reviewer_labels_give_detection_precision(admin, evaluator):
    cand, sid = _proctored(admin)
    for typ in ("tab_hidden", "tab_hidden", "tab_hidden", "second_screen"):
        cand.post(f"/api/sessions/{sid}/integrity", {"type": typ, "meta": {}})
    queue = evaluator.get("/api/study/signals/queue").json()
    mine = [q for q in queue if q["session_id"] == sid]
    assert {q["type"] for q in mine} == {"tab_hidden", "second_screen"}
    tabs = [q for q in mine if q["type"] == "tab_hidden"]
    for q, v in zip(tabs, ("correct", "correct", "false_alarm")):
        assert evaluator.post(f"/api/review/events/{q['id']}/label", {"verdict": v}).status_code == 200
    with session_scope() as db:
        aid = db.get(m.Session, sid).assessment_id
    rep = evaluator.get(f"/api/study/signals?aid={aid}").json()
    tab = next(s for s in rep["signals"] if s["type"] == "tab_hidden")
    assert tab["tp"] == 2 and tab["fp"] == 1 and tab["precision"] == 0.667
    assert rep["labelled"] == 3 and rep["raised"] >= 4
    assert all(q["session_id"] != sid or q["type"] != "tab_hidden" for q in evaluator.get("/api/study/signals/queue").json())
    assert cand.post(f"/api/review/events/{tabs[0]['id']}/label", {"verdict": "false_alarm"}).status_code in (401, 403)


def test_blind_grading_hides_ai_scores_and_reports_agreement(admin, evaluator):
    aid, [(cand, sid)] = launch(admin)
    cand.post(f"/api/sessions/{sid}/start")
    ask(cand, sid, VAGUE)
    apply_last(cand, sid)
    cand.post(f"/api/sessions/{sid}/submit", {})
    nxt = evaluator.get(f"/api/study/blind/next?aid={aid}").json()
    assert nxt["session_id"] == sid and nxt["prompts"] and nxt["dimensions"]
    assert "points" not in str(nxt["dimensions"]) and "rationale" not in str(nxt)
    scores = {d["dimension"]: min(d["max"], 5) for d in nxt["dimensions"]}
    assert evaluator.post(f"/api/study/blind/{sid}", {"scores": {"Not a dimension": 1}}).status_code == 422
    assert evaluator.post(f"/api/study/blind/{sid}", {"scores": scores}).status_code == 200
    rep = evaluator.get(f"/api/study/agreement?aid={aid}").json()
    assert rep["attempts"] == 1 and rep["overall"]["n"] == len(scores)
    assert evaluator.get(f"/api/study/blind/next?aid={aid}").json()["session_id"] is None   # already graded by this reviewer
