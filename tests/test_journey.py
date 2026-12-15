"""AC 1, 2, 3, 10, 11, 12, 16, 17 (backend journey): admin launch -> prompt/apply/run/refine -> debug -> submit -> review -> export."""
import io

from openpyxl import load_workbook
from sqlalchemy import select

from conftest import DEBUG_FIX, REFINE, VAGUE, apply_last, ask, launch, run
from forgeiq import models as m
from forgeiq import mutation
from forgeiq.db import session_scope


def test_full_assessment_journey(admin, evaluator):
    aid, [(cand, sid)] = launch(admin)
    pre = cand.get(f"/api/sessions/{sid}").json()
    assert pre["status"] == "READY" and pre["mode"] == "REPLAY" and pre["code"] is None
    st = cand.post(f"/api/sessions/{sid}/start").json()
    assert st["status"] == "ACTIVE" and st["stage"] == "BUILD" and "Python" in st["runtime_label"]

    # prompt-driven generation, explicit apply, real execution
    prev = cand.post(f"/api/sessions/{sid}/ai/preview", {"text": VAGUE}).json()
    assert prev["fits"] and prev["input_estimate"] > 0 and not prev["count_is_exact"]
    r = ask(cand, sid, VAGUE)
    assert r.status_code == 200 and r.json()["state"] == "COMPLETED", r.text
    assert cand.get(f"/api/sessions/{sid}").json()["code_revision"] == 2  # generated code lands in the editor at once
    applied = apply_last(cand, sid)                                         # an explicit Apply is now a no-op
    assert applied["revision"] == 2
    # BUILD is read-only: arbitrary client code and restores are rejected server-side
    assert cand.put(f"/api/sessions/{sid}/code", {"content": "def solve(p):\n    return 1\n", "expected_revision": 2}).json()["error"]["code"] == "build_read_only"
    first = cand.get(f"/api/sessions/{sid}/snapshots").json()[0]
    assert cand.post(f"/api/sessions/{sid}/restore", {"snapshot_id": first["id"], "expected_revision": 2}).json()["error"]["code"] == "restore_disabled"
    pub = run(cand, sid, "PUBLIC")
    by = {t["key"]: t for t in pub["public"]}
    assert by["P1"]["outcome"] == "FAIL" and by["P1"]["actual"]["count"] == 3 and by["P2"]["outcome"] == "PASS"
    assert "hidden_aggregate" not in pub

    # evidence-linked refinement
    assert ask(cand, sid, REFINE).json()["state"] == "COMPLETED"
    apply_last(cand, sid)
    chk = run(cand, sid, "CHECK")
    assert chk["all_passed"] and chk["hidden_aggregate"] == {"passed": 11, "total": 11}
    st = cand.get(f"/api/sessions/{sid}").json()
    assert st["build_passed"] and st["stage"] == "DEBUG" and st["status"] == "ACTIVE"   # Submit BUILD passed: straight into DEBUG, no extra click

    # reproducible bug injection after initial success
    st = cand.post(f"/api/sessions/{sid}/debug/start").json()
    assert st["stage"] == "DEBUG" and st["status"] == "ACTIVE" and st["debug"]["public_failing_test"] == "D1"
    assert st["code_origin"] == "MUTATED" and ">= cutoff" in st["code"]
    with session_scope() as db:
        mut = db.execute(select(m.MutationEvent).where(m.MutationEvent.session_id == sid)).scalar_one()
        sess = db.get(m.Session, sid)
        src = db.get(m.CodeSnapshot, sess.build_frozen_snapshot_id).content
        # stored recipe + seed replays to the same hashes
        assert mutation.sha(src) == mut.source_sha
        assert mutation.sha(mutation.replay(src, mut.recipe, mut.seed)) == mut.mutated_sha
        assert mut.fallback_type == "NONE" and mut.clean_validation == {f"D{i}": "PASS" for i in range(1, 6)}
        assert mut.mutated_validation["D1"] == "FAIL"
        # several defects of mixed kinds, each confirmed on its own, on different lines
        assert mut.operator == "multi_bug" and mut.recipe["count"] >= 3, mut.recipe
        assert len({b["kind_group"] for b in mut.recipe["bugs"]}) >= 2 and "operator" in {b["kind_group"] for b in mut.recipe["bugs"]}
        print("planted", mut.recipe["count"], [(b["kind_group"], b.get("kind") or b["operator"], b["line"]) for b in mut.recipe["bugs"]])
    dbg = run(cand, sid, "PUBLIC")
    assert {t["key"]: t["outcome"] for t in dbg["public"]}["D1"] == "FAIL"

    # DEBUG is manual: generation, application of BUILD artifacts and restore are all rejected; manual saves work
    used = st["prompts"]["used"]
    assert ask(cand, sid, DEBUG_FIX).json()["error"]["code"] == "ai_disabled"
    assert not [x for x in cand.get(f"/api/sessions/{sid}/messages").json() if x["code_artifact"]]   # BUILD code hidden in DEBUG
    art = [x for x in evaluator.get(f"/api/sessions/{sid}/messages").json() if x["role"] == "assistant" and x["code_artifact"]][-1]
    assert cand.post(f"/api/sessions/{sid}/apply", {"message_id": art["id"], "expected_revision": st["code_revision"]}).json()["error"]["code"] == "ai_disabled"
    assert not [s for s in cand.get(f"/api/sessions/{sid}/snapshots").json() if s["origin"] == "GENERATED"]   # hidden from the candidate
    good = [s for s in evaluator.get(f"/api/sessions/{sid}/snapshots").json() if s["origin"] == "GENERATED"][-1]
    assert cand.post(f"/api/sessions/{sid}/restore", {"snapshot_id": good["id"], "expected_revision": st["code_revision"]}).status_code == 403
    assert cand.post(f"/api/sessions/{sid}/drafts", {"text": "late note"}).status_code == 409        # scored note is frozen
    partly = st["code"].replace(">= cutoff", "> cutoff")   # fixing one defect is not enough
    assert cand.put(f"/api/sessions/{sid}/code", {"content": partly, "expected_revision": st["code_revision"]}).status_code == 200
    assert not run(cand, sid, "CHECK")["all_passed"]
    st = cand.get(f"/api/sessions/{sid}").json()
    fixed = src                                            # every defect fixed
    assert cand.put(f"/api/sessions/{sid}/code", {"content": fixed, "expected_revision": st["code_revision"]}).status_code == 200
    assert run(cand, sid, "CHECK")["all_passed"]
    assert cand.get(f"/api/sessions/{sid}").json()["prompts"]["used"] == used == 2      # tests, saves and rejected requests cost nothing
    r = cand.post(f"/api/sessions/{sid}/submit", {"reflection": {"what_failed": "D1", "what_changed": "cutoff comparison", "regression_check": "D2"}})
    assert r.status_code == 200
    mine = cand.get(f"/api/sessions/{sid}/result").json()
    assert mine["scorecard"] is None and "budget" not in mine and mine["completed"] is not None   # candidates never see scores
    res = evaluator.get(f"/api/sessions/{sid}/result").json()
    comp = res["scorecard"]["components"]
    assert res["status"] == "REVIEW_REQUIRED"  # replay heuristic is never auto-final
    assert comp["TEST_CASES"] == {"points": 30.0, "max": 30.0} and comp["DEBUG_TEST_CASES"] == {"points": 20.0, "max": 20.0}
    assert comp["PROMPT_QUALITY"]["max"] == 40 and comp["PROMPT_IMPROVEMENT"]["max"] == 10
    assert cand.put(f"/api/sessions/{sid}/code", {"content": "x", "expected_revision": 99}).status_code == 409  # read-only now

    # evaluator review with justified override; originals retained
    ev = evaluator.get(f"/api/review/sessions/{sid}").json()
    card = ev["scorecard"]
    assert abs(card["total"] - sum(c["points"] for c in card["components"].values())) < 1e-6 and card["total"] <= 100
    pq = card["components"]["PROMPT_QUALITY"]["criteria"]
    assert all(e["type"] == "message" and e["excerpt"] is not None for c in pq for e in c["evidence"])
    msg_ids = {x["id"] for x in ev["messages"]}
    assert all(e["id"] in msg_ids for c in pq for e in c["evidence"])
    tc = card["components"]["TEST_CASES"]["criteria"][0]
    assert not evaluator.post(f"/api/review/sessions/{sid}/review", {"overrides": [{"criterion_id": tc["id"], "points": 10, "reason": "x"}]}).is_success
    assert evaluator.post(f"/api/review/sessions/{sid}/review", {"overrides": [{"criterion_id": pq[0]["id"], "points": 11, "reason": "x"}]}).status_code == 422
    assert evaluator.post(f"/api/review/sessions/{sid}/review", {"overrides": [{"criterion_id": pq[0]["id"], "points": 8, "reason": ""}]}).status_code == 422
    r = evaluator.post(f"/api/review/sessions/{sid}/review", {"overrides": [{"criterion_id": pq[0]["id"], "points": 8, "reason": "Objective is clear and complete."}], "comment": "ok"})
    assert r.status_code == 200, r.text
    new = r.json()
    assert new["status"] == "REVIEWED" and new["version"] == 2 and len(new["history"]) == 2
    c0 = new["components"]["PROMPT_QUALITY"]["criteria"][0]
    assert c0["points"] == 8 and c0["original_points"] == pq[0]["points"]
    assert cand.get(f"/api/sessions/{sid}/result").json()["status"] == "COMPLETED"

    # genuine workbook, values reconcile with persisted data
    x = evaluator.get(f"/api/assessments/{aid}/export.xlsx")
    assert x.status_code == 200 and x.content[:2] == b"PK"
    wb = load_workbook(io.BytesIO(x.content))
    assert wb.sheetnames[:2] == ["Results", "Candidate Summary"] and len(wb.sheetnames) == 11 and wb.sheetnames[-1] == "Data Dictionary"
    row = [c.value for c in wb["Candidate Summary"][2]]
    head = [c.value for c in wb["Candidate Summary"][1]]
    d = dict(zip(head, row))
    assert d["Data source"] == "REPLAY" and d["Total (100)"] == new["total"] and d["Test Cases (30)"] == 30 and d["Estimated cost"] == "Cost unavailable"
    assert d["Tokens used"] == ev["session"]["tokens_used"] == evaluator.get(f"/api/sessions/{sid}/result").json()["budget"]["consumed"]
    assert isinstance(d["Tokens used"], int) and wb["Candidate Summary"].freeze_panes == "A2" and wb["Candidate Summary"].auto_filter.ref


def test_build_incomplete_is_partial_and_debug_not_reached(admin, evaluator):
    """AC 11: partial build score, correctly labelled debug-not-reached zero."""
    aid, [(cand, sid)] = launch(admin)
    cand.post(f"/api/sessions/{sid}/start")
    ask(cand, sid, VAGUE)
    apply_last(cand, sid)
    assert cand.post(f"/api/sessions/{sid}/debug/start").status_code == 409
    cand.post(f"/api/sessions/{sid}/submit", {})
    card = evaluator.get(f"/api/review/sessions/{sid}").json()["scorecard"]
    t, d = card["components"]["TEST_CASES"], card["components"]["DEBUG_TEST_CASES"]
    assert t["points"] == 20.0 and t["criteria"][0]["state"] == "Build incomplete"   # 10 of 15 equal-weight tests
    assert d["points"] == 0 and d["criteria"][0]["state"] == "Debug not reached"


def test_debug_failure_cannot_overwrite_frozen_build_score(admin, evaluator):
    """AC 11: breaking everything in DEBUG keeps T = 30."""
    aid, [(cand, sid)] = launch(admin)
    cand.post(f"/api/sessions/{sid}/start")
    ask(cand, sid, VAGUE + " Follow the statement for all the rules.")
    apply_last(cand, sid)
    assert run(cand, sid, "CHECK")["all_passed"]
    st = cand.post(f"/api/sessions/{sid}/debug/start").json()
    r = cand.put(f"/api/sessions/{sid}/code", {"content": "def solve(payload):\n    return {}\n", "expected_revision": st["code_revision"]})
    assert r.status_code == 200
    cand.post(f"/api/sessions/{sid}/submit", {})
    card = evaluator.get(f"/api/review/sessions/{sid}").json()["scorecard"]
    assert card["components"]["TEST_CASES"]["points"] == 30.0
    assert card["components"]["DEBUG_TEST_CASES"]["points"] == 0.0
    assert card["components"]["DEBUG_TEST_CASES"]["criteria"][0]["state"] == "Debug attempted"


def test_debug_cannot_be_solved_by_restoring_the_passing_version(admin, evaluator):
    from conftest import to_debug
    aid, [(cand, sid)] = launch(admin)
    cand.post(f"/api/sessions/{sid}/start")
    st = to_debug(cand, sid)
    good = [s for s in evaluator.get(f"/api/sessions/{sid}/snapshots").json() if s["origin"] == "GENERATED"][-1]
    r = cand.post(f"/api/sessions/{sid}/restore", {"snapshot_id": good["id"], "expected_revision": st["code_revision"]})
    assert r.status_code == 403 and r.json()["error"]["code"] == "restore_disabled"
    assert "private_diff" not in cand.get(f"/api/sessions/{sid}").text and "recipe" not in cand.get(f"/api/sessions/{sid}").text
    cand.post(f"/api/sessions/{sid}/submit", {})          # unrepaired: build stays 30, debug reflects the failing checks
    card = evaluator.get(f"/api/review/sessions/{sid}").json()["scorecard"]["components"]
    assert card["TEST_CASES"]["points"] == 30.0 and 0 <= card["DEBUG_TEST_CASES"]["points"] < 20   # several bugs: often 0
