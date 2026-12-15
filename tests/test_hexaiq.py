"""HexaIQ admin workflow: problem template upload, editable assessments, CSV-style invitations, score sheet, new replay problems."""
import base64
import io
import json

from openpyxl import Workbook, load_workbook

from conftest import Api, apply_last, ask, run
from forgeiq import manage


def _launch(admin, slug, **extra):
    vid = [v for v in next(c for c in admin.get("/api/challenges").json() if c["slug"] == slug)["versions"] if v["status"] == "PUBLISHED"][-1]["id"]
    body = {"title": f"HexaIQ {slug}", "challenge_version_id": vid, "token_budget": 15000, "time_limit_s": 2700, "warn_thresholds": [0.7, 0.9], **extra}
    r = admin.post("/api/assessments", body)
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _join(admin, aid, email):
    r = admin.post(f"/api/assessments/{aid}/candidates", {"candidates": [{"email": email, "name": "Csv Person"}]}).json()
    cand = Api()
    sid = cand.join(r["sessions"][0]["join_token"])
    return cand, sid


def test_problem_template_round_trip_publishes_a_validated_problem(admin):
    x = admin.get("/api/problem-template.xlsx")
    assert x.status_code == 200 and x.content[:2] == b"PK"
    wb = load_workbook(io.BytesIO(x.content))
    assert wb.sheetnames == ["How to fill", "Problem", "Test cases"]
    r = admin.post("/api/problems/upload", {"filename": "t.xlsx", "content_b64": base64.b64encode(x.content).decode()}).json()
    assert r["ok"], r
    assert r["tests"] == 15 and r["checks"]["reference"]["passed"] == 15 and r["checks"]["recipes"][0]["valid"]
    ch = next(c for c in admin.get("/api/challenges").json() if c["title"] == "Overdue Invoice Summary")
    assert ch["versions"][0]["status"] == "PUBLISHED"
    # a second upload of the same file gets its own problem, never overwriting the first
    r2 = admin.post("/api/problems/upload", {"filename": "t.xlsx", "content_b64": base64.b64encode(x.content).decode()}).json()
    assert r2["ok"] and r2["challenge_version_id"] != r["challenge_version_id"]


def test_bad_problem_uploads_are_explained_not_published(admin):
    wb = load_workbook(io.BytesIO(manage.problem_template()))
    p = wb["Problem"]
    for row in p.iter_rows(min_row=2):
        if row[0].value == "reference_solution":
            row[1].value = "def solve(payload):\n    return {}\n"       # a wrong reference fails the given expectations
    t = wb["Test cases"]
    t.cell(row=2, column=6, value='{"overdue_count": 1, "overdue_total": 500, "overdue_ids": ["B"]}')
    buf = io.BytesIO()
    wb.save(buf)
    r = admin.post("/api/problems/upload", {"filename": "bad.xlsx", "content_b64": base64.b64encode(buf.getvalue()).decode()}).json()
    assert r["ok"] is False and any("Reference solution fails" in e or "did not return" in e for e in r["errors"])
    junk = Workbook()
    buf2 = io.BytesIO()
    junk.save(buf2)
    r = admin.post("/api/problems/upload", {"filename": "x.xlsx", "content_b64": base64.b64encode(buf2.getvalue()).decode()}).json()
    assert r["ok"] is False and "Problem" in r["errors"][0]


def test_assessment_settings_are_editable_and_reach_only_candidates_who_have_not_started(admin):
    aid = _launch(admin, "payment-settlement", prompt_limit=50)
    started, sid1 = _join(admin, aid, "started-edit@test.invalid")
    started.post(f"/api/sessions/{sid1}/start")
    waiting, sid2 = _join(admin, aid, "waiting-edit@test.invalid")
    r = admin.patch(f"/api/assessments/{aid}", {"title": "Renamed", "prompt_limit": 40, "time_limit_s": 1800, "difficulty": "hard", "skill_tags": ["Python", " SQL "],
                                                "deadline_at": "2099-01-01T10:00:00Z", "invite_valid_hours": 24, "token_target": 5000,
                                                "proctoring": {"enabled": True, "tab_switch": True}})
    assert r.status_code == 200 and r.json()["updated_waiting_candidates"] == 1
    a = next(x for x in admin.get("/api/assessments").json() if x["id"] == aid)
    assert (a["title"], a["prompt_limit"], a["time_limit_s"], a["difficulty"], a["skill_tags"], a["invite_valid_hours"], a["token_target"]) == ("Renamed", 40, 1800, "hard", ["Python", "SQL"], 24, 5000)
    assert a["deadline_at"].startswith("2099-01-01") and a["proctoring"]["enabled"]
    assert started.get(f"/api/sessions/{sid1}").json()["prompts"]["limit"] == 50          # in progress: unchanged, fair
    assert waiting.get(f"/api/sessions/{sid2}").json()["prompts"]["limit"] == 40          # not started: new settings
    assert admin.patch(f"/api/assessments/{aid}", {"deadline_at": ""}).status_code == 200
    assert next(x for x in admin.get("/api/assessments").json() if x["id"] == aid)["deadline_at"] is None
    assert started.patch(f"/api/assessments/{aid}", {"title": "hijack"}).status_code == 403


def test_score_sheet_lists_each_participant_with_rubric_scores(admin):
    from conftest import REFINE, VAGUE
    aid = _launch(admin, "payment-settlement")
    cand, sid = _join(admin, aid, "score-sheet@test.invalid")
    cand.post(f"/api/sessions/{sid}/start")
    ask(cand, sid, VAGUE)
    apply_last(cand, sid)
    ask(cand, sid, REFINE)
    apply_last(cand, sid)
    assert run(cand, sid, "CHECK")["all_passed"]
    cand.post(f"/api/sessions/{sid}/submit", {})
    _join(admin, aid, "not-started@test.invalid")
    x = admin.get(f"/api/assessments/{aid}/score-sheet.xlsx")
    assert x.status_code == 200 and "hexaiq-scores" in x.headers["content-disposition"]
    wb = load_workbook(io.BytesIO(x.content))
    ws = wb["Score sheet"]
    head = [c.value for c in ws[1]]
    rows = {r[1]: dict(zip(head, r)) for r in ws.iter_rows(min_row=2, values_only=True)}
    done = rows["score-sheet@test.invalid"]
    card = admin.get(f"/api/review/sessions/{sid}").json()["scorecard"]
    assert done["Total (100)"] == card["total"] and done["Test Cases (30)"] == 30
    pq = [v for k, v in done.items() if k.startswith("Prompt Quality:")]
    pi = [v for k, v in done.items() if k.startswith("Prompt Improvement:")]
    assert len(pq) == 4 and len(pi) == 4 and abs(sum(pq) - done["Prompt Quality total (40)"]) < 0.02 and abs(sum(pi) - done["Prompt Improvement total (10)"]) < 0.02
    assert rows["not-started@test.invalid"]["Total (100)"] is None and rows["not-started@test.invalid"]["Status"] == "Ready"
    assert "Rubric" in wb.sheetnames and ws.freeze_panes == "A2"
    assert Api().get(f"/api/assessments/{aid}/score-sheet.xlsx").status_code == 401


def _flow(admin, slug, naive, refine, fails_first):
    aid = _launch(admin, slug)
    cand, sid = _join(admin, aid, f"{slug}@test.invalid")
    cand.post(f"/api/sessions/{sid}/start")
    assert ask(cand, sid, naive).json()["state"] == "COMPLETED"
    apply_last(cand, sid)
    first = run(cand, sid, "PUBLIC")
    assert [t["key"] for t in first["public"] if t["outcome"] != "PASS"] == fails_first
    assert ask(cand, sid, refine).json()["state"] == "COMPLETED"
    apply_last(cand, sid)
    chk = run(cand, sid, "CHECK")
    assert chk["all_passed"], chk
    st = cand.get(f"/api/sessions/{sid}").json()
    assert st["stage"] == "DEBUG" and st["status"] == "ACTIVE" and st["debug"]["public_failing_test"] == "D1"   # validated mutation on the candidate's code


def test_inventory_ledger_replay_reacts_to_the_prompt_and_reaches_debug(admin):
    _flow(admin, "inventory-ledger", "Write solve(payload) that applies the movements up to as_of_seq and returns balances and movements_applied.",
          "P1 fails: negative_skus is empty. List SKUs whose balance is below zero, sorted, and apply each movement id once. Keep the as_of rule.", ["P1"])


def test_api_usage_replay_reacts_to_the_prompt_and_reaches_debug(admin):
    _flow(admin, "api-usage-log", "Write solve(payload) that counts requests and errors per api_key inside the window and returns slowest_ms.",
          "P3 fails: sort by_key by requests descending, then api_key. Errors are only 5xx statuses. Keep the window rule.", ["P3"])


def _upload_without_debug_setup(admin):
    """The downloadable template with the debug rule and every DEBUG test removed."""
    wb = load_workbook(io.BytesIO(manage.problem_template()))
    ref = None
    for row in wb["Problem"].iter_rows(min_row=2):
        if row[0].value in ("debug_bug_from", "debug_bug_to", "debug_bug_involves"):
            row[1].value = None
        if row[0].value == "title":
            row[1].value = "No Debug Setup Invoices"
        if row[0].value == "reference_solution":
            ref = row[1].value
    t = wb["Test cases"]
    for r in range(t.max_row, 1, -1):
        if str(t.cell(row=r, column=1).value or "").upper() == "DEBUG":
            t.delete_rows(r)
    buf = io.BytesIO()
    wb.save(buf)
    r = admin.post("/api/problems/upload", {"filename": "nodebug.xlsx", "content_b64": base64.b64encode(buf.getvalue()).decode()}).json()
    return r, ref


def test_problem_without_debug_setup_publishes_and_the_ai_plants_a_tested_bug(admin, evaluator, monkeypatch):
    from conftest import save, started
    from forgeiq import aibug, mutation
    r, ref = _upload_without_debug_setup(admin)
    assert r["ok"], r
    assert r["checks"]["debug_bug"]["mode"] == "ai_per_candidate"
    slug = next(c for c in admin.get("/api/challenges").json() if c["title"] == "No Debug Setup Invoices")["slug"]
    bug = mutation.apply_cmp_swap(ref, {"from": "Lt", "to": "LtE", "involves": ["due_s"]}, 0)[0]
    proposals = [("crashes", ref.replace("def solve", "def solve_renamed")), ("boundary flipped", bug)]
    monkeypatch.setattr(aibug, "propose", lambda *a, **k: proposals)
    from forgeiq import providers
    monkeypatch.setattr(providers, "REPLAY_SCRIPTS", {**dict.fromkeys(providers.REPLAY_SCRIPTS), slug: None})   # launchable in the test sandbox
    _, cand, sid = started(admin, slug=slug)
    save(cand, sid, ref)
    assert run(cand, sid, "CHECK")["all_passed"]
    st = cand.get(f"/api/sessions/{sid}").json()
    assert st["stage"] == "DEBUG" and st["status"] == "ACTIVE", st
    rv = evaluator.get(f"/api/review/sessions/{sid}").json()
    mut = rv["mutation"]
    ops = [b["operator"] for b in mut["recipe"]["bugs"]] if mut["operator"] == "multi_bug" else [mut["operator"]]
    assert ops[0] == "ai_bug"                                           # the crashing proposal was rejected by the tests
    from forgeiq import mutation
    assert mutation.edit_of(ref, bug)[2] in st["code"] and st["code"] != ref   # THEIR code, with the AI's defect among the planted ones


def test_ai_proposals_that_rewrite_too_much_or_announce_the_bug_are_refused():
    from forgeiq import aibug
    src = "def solve(p):\n    a = 1\n    b = 2\n    c = 3\n    return {'x': a + b + c}\n"
    assert aibug._acceptable(src, src.replace("c = 3", "c = 4"))
    assert not aibug._acceptable(src, src.replace("c = 3", "c = 4  # bug here"))
    assert not aibug._acceptable(src, "def solve(p):\n    return {'x': 0}\n" + "#\n" * 8)
    assert not aibug._acceptable(src, src)


def test_same_email_can_be_invited_again_for_a_new_attempt(admin):
    from conftest import launch, save, reference
    aid, [(cand, sid)] = launch(admin)
    email = admin.get(f"/api/assessments/{aid}").json()["rows"][0]["email"]
    # not started yet: inviting again gives a fresh link to the SAME attempt, never a duplicate
    again = admin.post(f"/api/assessments/{aid}/candidates", {"candidates": [{"email": email}]}).json()["sessions"][0]
    assert again["session_id"] == sid and again["reused_unfinished_attempt"] and again["attempt"] == 1
    # finish attempt 1
    assert cand.post(f"/api/sessions/{sid}/start", {"consent": True}).status_code == 200
    save(cand, sid, reference())
    r = cand.post(f"/api/sessions/{sid}/submit", {})
    assert r.status_code == 200, r.text
    third = admin.post(f"/api/assessments/{aid}/candidates", {"candidates": [{"email": email}]}).json()["sessions"][0]
    assert third["session_id"] != sid and third["attempt"] == 2 and not third["reused_unfinished_attempt"]
    rows = admin.get(f"/api/assessments/{aid}").json()["rows"]
    assert sorted(r["attempt"] for r in rows if r["email"] == email) == [1, 2]        # attempt 1 and its result are kept
    c2 = Api()
    assert c2.join(third["join_token"]) == third["session_id"]
    mine = c2.get("/api/my/sessions").json()
    assert any(x["id"] == third["session_id"] and x["title"].endswith("Attempt 2") for x in mine)


def test_small_problem_without_debug_setup_never_pauses_even_without_the_ai(admin, evaluator, monkeypatch):
    """Regression: a 6-test problem where every realistic bug breaks most tests used to pause the session."""
    from conftest import save, started
    from forgeiq import aibug, providers
    r, ref = _upload_without_debug_setup(admin)
    slug = next(c for c in admin.get("/api/challenges").json() if c["title"] == "No Debug Setup Invoices")["slug"]
    monkeypatch.setattr(aibug, "propose", lambda *a, **k: [])                  # AI unavailable
    monkeypatch.setattr(providers, "REPLAY_SCRIPTS", {**dict.fromkeys(providers.REPLAY_SCRIPTS), slug: None})
    _, cand, sid = started(admin, slug=slug)
    save(cand, sid, ref)
    assert run(cand, sid, "CHECK")["all_passed"]
    st = cand.get(f"/api/sessions/{sid}").json()
    assert st["stage"] == "DEBUG" and st["status"] == "ACTIVE", st
    assert st["code"] != ref


def test_everyday_slips_are_generated_for_python():
    from forgeiq import mutation
    code = 'def solve(p):\n    a, b = 0, 1\n    seq = []\n    for _ in range(p["n"] + 1):\n        seq.append(a)\n        a, b = b, a + b\n    return {"sum": sum(seq), "m": max(seq) if seq and p["n"] else 0}\n'
    kinds = {r.get("kind") for _, r, _ in mutation.auto_candidates(code, 1)}
    assert {"initial_value", "plus_minus", "drops_last", "min_max", "and_or"} <= kinds


def _vid(admin, slug):
    return [v for v in next(c for c in admin.get("/api/challenges").json() if c["slug"] == slug)["versions"] if v["status"] == "PUBLISHED"][-1]["id"]


def test_multi_problem_attempt_runs_one_problem_at_a_time_on_one_timer(admin):
    from conftest import save
    from conftest import reference as ref
    from datetime import datetime as _dt
    p1, p2 = _vid(admin, "payment-settlement"), _vid(admin, "inventory-ledger")
    aid = _launch(admin, "payment-settlement", problem_version_ids=[p1, p2])
    cand, sid = _join(admin, aid, "multi@example.com")
    mine = cand.get("/api/my/sessions").json()
    assert len(mine) == 1 and mine[0]["problem_count"] == 2 and mine[0]["id"] == sid
    st = cand.post(f"/api/sessions/{sid}/start").json()
    g = st["group"]
    assert [p["status"] for p in g["problems"]] == ["ACTIVE", "READY"] and g["current"] == sid   # only problem 1 is open
    sid2 = g["problems"][1]["id"]
    r = cand.post(f"/api/sessions/{sid2}/start")
    assert r.status_code == 409 and r.json()["error"]["code"] == "in_order"                      # no skipping ahead
    assert ask(cand, sid2, "Write solve(payload).").status_code == 409
    deadline = _dt.fromisoformat(st["deadline_at"])
    assert g["total_s"] == 2700
    # problem 1: BUILD passes -> its own debug round starts straight away
    save(cand, sid, ref())
    assert run(cand, sid, "CHECK")["all_passed"]
    st = cand.get(f"/api/sessions/{sid}").json()
    if st["status"] == "TRANSITIONING":
        st = cand.post(f"/api/sessions/{sid}/debug/prepare").json()
    assert st["stage"] == "DEBUG" and st["status"] == "ACTIVE", st
    # submitting problem 1 opens problem 2 on the same clock
    r = cand.post(f"/api/sessions/{sid}/submit", {}).json()
    assert r["next"] == sid2
    st2 = cand.get(f"/api/sessions/{sid2}").json()
    assert st2["status"] == "ACTIVE" and st2["stage"] == "BUILD" and st2["challenge"]["slug"] == "inventory-ledger"
    assert abs((_dt.fromisoformat(st2["deadline_at"]) - deadline).total_seconds()) < 600     # not a fresh 45 minutes
    # "Finish this problem" without a passing build: submitted as it is, nothing left -> attempt complete
    r = cand.post(f"/api/sessions/{sid2}/submit", {}).json()
    assert r["next"] is None
    rows = {x["session_id"]: x for x in admin.get(f"/api/assessments/{aid}").json()["rows"]}
    assert {rows[sid]["status"], rows[sid2]["status"]} <= {"COMPLETED", "REVIEW_REQUIRED"}, rows
    assert rows[sid]["total"] is not None and rows[sid2]["total"] is not None


def test_finish_assessment_and_auto_submit_close_every_problem(admin):
    p1, p2, p3 = _vid(admin, "payment-settlement"), _vid(admin, "inventory-ledger"), _vid(admin, "api-usage-log")
    # Finish assessment on problem 1: problems 2 and 3 are recorded as not attempted, everything is scored
    aid = _launch(admin, "payment-settlement", problem_version_ids=[p1, p2, p3])
    cand, sid = _join(admin, aid, "finish-all@example.com")
    cand.post(f"/api/sessions/{sid}/start")
    r = cand.post(f"/api/sessions/{sid}/finish-assessment", {})
    assert r.status_code == 200 and r.json()["finalized"] == 3, r.text
    rows = admin.get(f"/api/assessments/{aid}").json()["rows"]
    assert len(rows) == 3 and all(x["status"] in ("COMPLETED", "REVIEW_REQUIRED") and x["total"] is not None for x in rows), rows
    # proctoring auto-submit: warnings count across problems and close the whole assessment
    pro = {"enabled": True, "tab_switch": True, "fullscreen": False, "paste": False, "webcam": False, "microphone": False,
           "max_warnings": 2, "policy": "auto_submit"}
    aid = _launch(admin, "payment-settlement", problem_version_ids=[p1, p2, p3], proctoring=pro)
    cand, sid = _join(admin, aid, "auto-all@example.com")
    cand.post(f"/api/sessions/{sid}/start", {"consent": True})
    for _ in range(3):
        out = cand.post(f"/api/sessions/{sid}/integrity", {"type": "tab_hidden", "meta": {}}).json()
    assert out["action"] == "submitted", out
    rows = admin.get(f"/api/assessments/{aid}").json()["rows"]
    assert all(x["status"] in ("COMPLETED", "REVIEW_REQUIRED") and x["total"] is not None for x in rows), rows


def test_time_up_closes_problems_never_reached(admin):
    from forgeiq import models as m
    from forgeiq.db import session_scope
    from datetime import timedelta
    p1, p2 = _vid(admin, "payment-settlement"), _vid(admin, "inventory-ledger")
    aid = _launch(admin, "payment-settlement", problem_version_ids=[p1, p2])
    cand, sid = _join(admin, aid, "timeup@example.com")
    cand.post(f"/api/sessions/{sid}/start")
    with session_scope() as db:
        s = db.get(m.Session, sid)
        s.deadline_at = s.deadline_at - timedelta(hours=2)   # the assessment's time has run out
        db.commit()
    assert cand.get(f"/api/sessions/{sid}").json()["status"] in ("EXPIRED", "SCORING", "COMPLETED", "REVIEW_REQUIRED")
    rows = admin.get(f"/api/assessments/{aid}").json()["rows"]
    assert all(x["status"] in ("COMPLETED", "REVIEW_REQUIRED") for x in rows), rows


def test_ai_builder_asks_drafts_with_computed_outputs_and_creates_a_multi_problem_assessment(admin):
    msgs = [{"role": "admin", "text": "Create an assessment with 2 problems and a debug round at the end"}]
    r = admin.post("/api/builder/chat", {"messages": msgs}).json()
    assert r["spec"] is None and "difficulty" in r["reply"].lower() and "tests" in r["reply"].lower()
    msgs += [{"role": "ai", "text": r["reply"]}, {"role": "admin", "text": "medium, 2 public and 3 hidden tests, 80 minutes"}]
    r = admin.post("/api/builder/chat", {"messages": msgs}).json()
    assert r["spec"] is None and "Shall I draft" in r["reply"]
    msgs += [{"role": "ai", "text": r["reply"]}, {"role": "admin", "text": "yes"}]
    spec = admin.post("/api/builder/chat", {"messages": msgs}).json()["spec"]
    assert spec and len(spec["problems"]) == 2 and spec["minutes"] == 80 and spec["problems"][0]["public_tests"] == 2
    drafts = []
    for i in range(2):
        d = admin.post("/api/builder/draft", {"spec": spec, "index": i, "avoid": [x["title"] for x in drafts]}).json()
        assert d["ok"], d
        assert d["counts"]["asked_public"] == 2 and d["counts"]["asked_hidden"] == 8 and d["counts"]["public"] >= 1 and d["counts"]["hidden"] >= 1
        assert all(t["expected"] is not None for t in d["problem"]["tests"])   # computed by running the reference
        drafts.append(d["problem"])
    assert drafts[0]["title"] != drafts[1]["title"]
    drafts[0]["tests"][0]["expected"] = {"forged": True}   # the browser cannot set expected outputs
    a = admin.post("/api/builder/approve", {"spec": spec, "problems": drafts}).json()
    assert a.get("ok"), a
    row = next(x for x in admin.get("/api/assessments").json() if x["id"] == a["assessment_id"])
    assert len(row["problems"]) == 2 and row["time_limit_s"] == 4800
    ch = admin.get("/api/challenges").json()
    v = next(v for c in ch for v in c["versions"] if v["id"] == row["problem_version_ids"][0])
    assert v["status"] == "PUBLISHED"


def test_ai_builder_live_path_publishes_new_problems_through_validation(admin, monkeypatch):
    from forgeiq import api as api_mod
    from forgeiq import builder
    draft = {"title": "Late Fee Counter", "statement_md": "Count invoices paid after their due day. Input: invoices, each with id, due and paid (integers). "
             "Output: late (count) and late_ids (sorted). Paid on the due day is on time.",
             "starter_code": "def solve(payload):\n    return {}\n",
             "reference_solution": "def solve(payload):\n    late = sorted(i['id'] for i in payload['invoices'] if i['paid'] > i['due'])\n    return {'late': len(late), 'late_ids': late}\n",
             "tests": [{"visibility": "PUBLIC", "name": "one late", "input": {"invoices": [{"id": "a", "due": 3, "paid": 5}, {"id": "b", "due": 3, "paid": 2}]}},
                       {"visibility": "PUBLIC", "name": "on the due day", "input": {"invoices": [{"id": "c", "due": 4, "paid": 4}]}},
                       {"visibility": "HIDDEN", "name": "empty", "input": {"invoices": []}},
                       {"visibility": "HIDDEN", "name": "sorted ids", "input": {"invoices": [{"id": "z", "due": 1, "paid": 9}, {"id": "m", "due": 1, "paid": 2}, {"id": "q", "due": 5, "paid": 5}]}},
                       {"visibility": "HIDDEN", "name": "all late", "input": {"invoices": [{"id": "x", "due": 0, "paid": 1}, {"id": "y", "due": 0, "paid": 3}]}},
                       *[{"visibility": "HIDDEN", "name": f"more {i}", "input": {"invoices": [{"id": f"k{i}", "due": i, "paid": i + (i % 3) - 1}, {"id": f"j{i}", "due": 2, "paid": i}]}} for i in range(7)]]}
    replies = iter([json.dumps({"reply": "Confirmed.", "spec": {"title": "Live built", "minutes": 30, "prompts": 30, "languages": ["python"],
                                                                 "problems": [{"topic": "invoices", "difficulty": "easy", "public_tests": 2, "hidden_tests": 3}]}}),
                    "```json\n" + json.dumps(draft) + "\n```"])
    monkeypatch.setattr(builder, "_mode", lambda *a: "LIVE")
    monkeypatch.setattr(builder, "_llm", lambda *a, **k: next(replies))
    monkeypatch.setattr(api_mod, "default_provider_for_new_assessment", lambda *a: ("aicredits", "anthropic/claude-haiku-5.5", "LIVE"))
    spec = admin.post("/api/builder/chat", {"messages": [{"role": "admin", "text": "yes, create it"}]}).json()["spec"]
    assert spec["problems"][0]["difficulty"] == "easy"
    d = admin.post("/api/builder/draft", {"spec": spec, "index": 0}).json()
    assert d["ok"], d
    exp = {t["key"]: t["expected"] for t in d["problem"]["tests"]}
    assert exp["P1"] == {"late": 1, "late_ids": ["a"]} and exp["P2"] == {"late": 0, "late_ids": []} and exp["H2"]["late_ids"] == ["m", "z"]
    a = admin.post("/api/builder/approve", {"spec": spec, "problems": [d["problem"]]}).json()
    assert a.get("ok"), a
    row = next(x for x in admin.get("/api/assessments").json() if x["id"] == a["assessment_id"])
    assert row["challenge"] == "Late Fee Counter" and row["problems"] == ["Late Fee Counter"]


def test_problems_can_be_changed_after_creation_for_candidates_who_have_not_started(admin):
    p1, p2, p3 = _vid(admin, "payment-settlement"), _vid(admin, "inventory-ledger"), _vid(admin, "api-usage-log")
    aid = _launch(admin, "payment-settlement")
    started, sid1 = _join(admin, aid, "edit-probs-started@example.com")
    started.post(f"/api/sessions/{sid1}/start")
    waiting, sid2 = _join(admin, aid, "edit-probs-waiting@example.com")
    r = admin.patch(f"/api/assessments/{aid}", {"problem_version_ids": [p2, p1, p3]})
    assert r.status_code == 200 and r.json()["moved_attempts"] == 1, r.text
    a = next(x for x in admin.get("/api/assessments").json() if x["id"] == aid)
    assert a["problem_version_ids"] == [p2, p1, p3] and a["challenge_version_id"] == p2
    # the waiting candidate's invitation now opens the new first problem, with three problems in the sitting
    mine = waiting.get("/api/my/sessions").json()
    assert mine[0]["id"] == sid2 and mine[0]["problem_count"] == 3
    st = waiting.post(f"/api/sessions/{sid2}/start").json()
    assert st["challenge"]["slug"] == "inventory-ledger" and [p["status"] for p in st["group"]["problems"]] == ["ACTIVE", "READY", "READY"]
    # the candidate already in progress keeps the single problem they started with
    st1 = started.get(f"/api/sessions/{sid1}").json()
    assert st1["challenge"]["slug"] == "payment-settlement" and not st1.get("group")
    # back to one problem: extra sessions of a not-started attempt are removed
    _, sid3 = _join(admin, aid, "edit-probs-later@example.com")
    assert admin.patch(f"/api/assessments/{aid}", {"problem_version_ids": [p3]}).json()["moved_attempts"] == 1
    assert next(x for x in admin.get("/api/assessments").json() if x["id"] == aid)["problem_version_ids"] == [p3]
    assert admin.patch(f"/api/assessments/{aid}", {"problem_version_ids": ["nope"]}).status_code == 404


def test_scoring_weights_and_rubric_wording_are_editable_and_apply_to_new_attempts(admin):
    from conftest import REFINE, VAGUE
    aid = _launch(admin, "payment-settlement", scoring={"weights": {"PROMPT_QUALITY": 30, "PROMPT_IMPROVEMENT": 10, "TEST_CASES": 40, "DEBUG_TEST_CASES": 20}})
    a = next(x for x in admin.get("/api/assessments").json() if x["id"] == aid)
    assert a["scoring"]["weights"]["TEST_CASES"] == 40 and len(a["scoring"]["anchors"]) == 4 and a["scoring"]["anchors"][0]["problem"]
    bad = admin.patch(f"/api/assessments/{aid}", {"scoring": {"weights": {"PROMPT_QUALITY": 50, "PROMPT_IMPROVEMENT": 10, "TEST_CASES": 30, "DEBUG_TEST_CASES": 20}}})
    assert bad.status_code == 422 and "add up to 100" in bad.json()["error"]["message"]
    r = admin.patch(f"/api/assessments/{aid}", {"scoring": {"weights": {"PROMPT_QUALITY": 20, "PROMPT_IMPROVEMENT": 10, "TEST_CASES": 50, "DEBUG_TEST_CASES": 20},
                                                           "anchors": {"verification_awareness": "Names a concrete public test or expected value to check against."}}})
    assert r.status_code == 200, r.text
    sc = r.json()["scoring"]
    assert sc["weights"]["TEST_CASES"] == 50 and next(x for x in sc["anchors"] if x["key"] == "verification_awareness")["override"].startswith("Names a concrete")
    cand, sid = _join(admin, aid, "weights@example.com")
    cand.post(f"/api/sessions/{sid}/start")
    ask(cand, sid, VAGUE)
    apply_last(cand, sid)
    ask(cand, sid, REFINE)
    apply_last(cand, sid)
    assert run(cand, sid, "CHECK")["all_passed"]
    cand.post(f"/api/sessions/{sid}/submit", {})
    card = admin.get(f"/api/review/sessions/{sid}").json()["scorecard"]
    by = {k: (v["points"], v["max"]) for k, v in card["components"].items()}
    assert abs(by["TEST_CASES"][1] - 50) < 0.01 and abs(by["TEST_CASES"][0] - 50) < 0.01      # all BUILD tests passed: full 50
    assert abs(by["PROMPT_QUALITY"][1] - 20) < 0.01 and abs(sum(v[1] for v in by.values()) - 100) < 0.01
    # back to the default split
    assert admin.patch(f"/api/assessments/{aid}", {"scoring": {"weights": {"PROMPT_QUALITY": 40, "PROMPT_IMPROVEMENT": 10, "TEST_CASES": 30, "DEBUG_TEST_CASES": 20}}}).json()["scoring"]["weights"]["PROMPT_QUALITY"] == 40


def test_problem_name_difficulty_and_draft_rubric_wording_are_editable(admin):
    c = admin.post("/api/challenges", {"slug": "editable-labels", "title": "Editable labels", "difficulty": "easy"}).json()
    r = admin.patch(f"/api/challenges/{c['id']}", {"title": "Renamed problem", "difficulty": "hard"})
    assert r.status_code == 200 and r.json()["title"] == "Renamed problem"
    ch = next(x for x in admin.get("/api/challenges").json() if x["id"] == c["id"])
    assert (ch["title"], ch["difficulty"]) == ("Renamed problem", "hard")
    cv = admin.get(f"/api/challenge-versions/{c['version_id']}").json()
    body = {"statement_md": cv["statement_md"], "starter_code": cv["starter_code"], "time_limit_s": cv["time_limit_s"], "token_budget": cv["token_budget"],
            "warn_thresholds": cv["warn_thresholds"], "tests": [], "reference_code": "", "bug_recipes": [],
            "rubric_anchors": {"task_output_clarity": "States solve(payload) and the exact output keys."}}
    out = admin.put(f"/api/challenge-versions/{c['version_id']}", body)
    assert out.status_code == 200, out.text
    assert out.json()["rubric"]["anchors"]["task_output_clarity"] == "States solve(payload) and the exact output keys."
    assert admin.patch("/api/challenges/does-not-exist", {"title": "Mine now"}).status_code == 404


def test_invitation_emails_carry_an_unsubscribe_link_and_respect_it(admin, monkeypatch):
    from urllib.parse import parse_qs, urlparse
    from forgeiq import mailer
    sent = []
    monkeypatch.setattr(mailer, "provider_status", lambda: {"ready": True, "provider": "resend"})
    def fake_send(inv, rendered):
        sent.append(rendered)
        inv.status = "SENT"
    monkeypatch.setattr(mailer, "send", fake_send)
    aid = _launch(admin, "payment-settlement")
    r = admin.post(f"/api/assessments/{aid}/candidates", {"candidates": [{"email": "optout@example.com", "name": "Opt Out"}], "send_email": True}).json()
    assert r["sessions"][0]["email_status"] == "SENT" and sent
    link = sent[-1]["unsubscribe"]
    assert link and link in sent[-1]["text"] and "Unsubscribe from assessment invitations" in sent[-1]["html"]
    q = {k: v[0] for k, v in parse_qs(urlparse(link).query).items()}
    assert Api().post("/api/email/opt-out", {"e": q["e"], "t": "0" * 32}).status_code == 422          # forged token refused
    out = Api().post("/api/email/opt-out", q)
    assert out.status_code == 200 and out.json()["unsubscribed"] and "@example.com" in out.json()["email"]
    n = len(sent)
    aid2 = _launch(admin, "payment-settlement")
    r = admin.post(f"/api/assessments/{aid2}/candidates", {"candidates": [{"email": "OptOut@example.com"}], "send_email": True}).json()
    assert len(sent) == n and r["sessions"][0]["email_status"] == "NOT_SENT" and "unsubscribed" in r["sessions"][0]["email_error"]
    assert r["sessions"][0]["join_token"]                                    # the link itself still exists for the admin to share
    assert Api().post("/api/email/opt-out", {**q, "subscribe": True}).json()["unsubscribed"] is False


def test_retention_deletes_old_proctoring_images_only(admin):
    from datetime import timedelta
    from forgeiq import models as m
    from forgeiq import privacy
    from forgeiq.db import session_scope
    from forgeiq.service import utcnow
    aid = _launch(admin, "payment-settlement")
    cand, sid = _join(admin, aid, "retention@example.com")
    cand.post(f"/api/sessions/{sid}/start")
    with session_scope() as db:
        s = db.get(m.Session, sid)
        s.identity_photo = "data:image/jpeg;base64,AAAA"
        s.submitted_at = utcnow() - timedelta(days=200)
        db.add(m.ProctorSnapshot(session_id=sid, kind="periodic", image="data:image/jpeg;base64,BBBB"))
    with session_scope() as db:
        out = privacy.purge(db)
    assert out["identity_photos_deleted"] >= 1 and out["camera_stills_deleted"] >= 1
    with session_scope() as db:
        s = db.get(m.Session, sid)
        assert s.identity_photo is None and s.submitted_at is not None
        assert db.query(m.ProctorSnapshot).filter_by(session_id=sid).count() == 0


def test_results_sheet_follows_the_template_and_ranks_flagged_attempts_last(admin, evaluator):
    """Results tab: one row per attempt, a column group per problem, average, and an integrity-aware rank."""
    import io
    from openpyxl import load_workbook
    p1, p2 = _vid(admin, "payment-settlement"), _vid(admin, "inventory-ledger")
    aid = _launch(admin, "payment-settlement", problem_version_ids=[p1, p2])
    a_cand, a_sid = _join(admin, aid, "rank-a@example.com")
    b_cand, b_sid = _join(admin, aid, "rank-b@example.com")
    for cand, sid in ((a_cand, a_sid), (b_cand, b_sid)):
        cand.post(f"/api/sessions/{sid}/start")
    for t in ("phone_detected", "multiple_faces"):   # candidate B: high risk
        b_cand.post(f"/api/sessions/{b_sid}/integrity", {"type": t, "meta": {}})
    for cand, sid in ((a_cand, a_sid), (b_cand, b_sid)):
        assert cand.post(f"/api/sessions/{sid}/finish-assessment", {}).status_code == 200
    wb = load_workbook(io.BytesIO(evaluator.get(f"/api/assessments/{aid}/export.xlsx").content))
    assert wb.sheetnames[0] == "Results"
    ws = wb["Results"]
    head = [c.value for c in ws[2]]
    per = ["Test ID", "Test Name", "Group total (Max 100)", "Prompt Quality (40)", "Prompt Improvement (10)", "Test Case (30)", "Debug Test Case (20)"]
    assert head[:5] == ["Test User ID", "Candidate ID", "Name", "Primary Email", "Current Status"]
    assert head[5:5 + 14] == per * 2 and head[19:21] == ["Overall Marks Avg", "Rank"] and "Risk level" in head
    assert str(ws.cell(1, 6).value).startswith("Problem 1:") and str(ws.cell(1, 13).value).startswith("Problem 2:")
    rows = {r[3]: r for r in ws.iter_rows(min_row=3, values_only=True)}
    a, b = rows["rank-a@example.com"], rows["rank-b@example.com"]
    assert a[4].startswith("Completed") and a[5] == "payment-settlement v1" and a[12].startswith("inventory-ledger")
    assert b[head.index("Risk level")] == "high" and b[head.index("Integrity")] == "Hold: high risk"
    if a[19] is not None and b[19] is not None:     # both scored: the flagged attempt ranks after the clean one
        assert a[20] < b[20]
