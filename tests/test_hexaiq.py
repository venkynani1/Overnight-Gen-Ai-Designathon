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
    assert r["tests"] == 8 and r["checks"]["reference"]["passed"] == 8 and r["checks"]["recipes"][0]["valid"]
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
    assert rv["mutation"]["operator"] == "ai_bug"                       # the crashing proposal was rejected by the tests
    assert st["code"] == bug                                            # the candidate repairs THEIR code with one defect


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
