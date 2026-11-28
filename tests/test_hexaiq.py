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
