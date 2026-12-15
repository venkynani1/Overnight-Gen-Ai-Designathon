"""Problem bank: library problems readable by companies, what changed between versions, any-kind debug bugs in
templates, one-click AI problems, and the assistant's no-complete-programs rule."""
import base64
import io
import json

from openpyxl import load_workbook

from conftest import Api, run, save, started
from forgeiq import aibug, builder, context, manage, providers
from test_billing import _company, _super


def _company_admin(name):
    sup = _super()
    _, email, pw = _company(sup, name)
    a = Api(email, pw)
    a.post("/api/auth/change-password", {"current_password": pw, "new_password": "Bank-pass-999"})
    return Api(email, "Bank-pass-999")


def test_companies_can_read_library_versions_but_not_their_private_parts(admin):
    co = _company_admin("Library Reader Ltd")
    lib = next(c for c in co.get("/api/challenges").json() if c["library"])
    assert all(v["status"] == "PUBLISHED" for v in lib["versions"])             # HexaIQ's drafts are never listed
    vid = lib["versions"][-1]["id"]
    r = co.get(f"/api/challenge-versions/{vid}")
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["library"] and v["read_only"] and v["reference_code"] == "" and v["bug_recipes"] == []
    assert v["tests"] and all(t["visibility"] == "PUBLIC" for t in v["tests"]) and v["hidden_tests"] >= 1
    assert co.c.put(f"/api/challenge-versions/{vid}", json={}, headers={"x-csrf-token": co.csrf}).status_code in (404, 422)


def test_a_new_version_shows_what_changed_from_the_one_before(admin):
    content, _ = _template("Versioned Invoices")      # its own problem, so other tests' problems never get a draft version
    assert admin.post("/api/problems/upload", {"filename": "v.xlsx", "content_b64": content}).json()["ok"]
    ch = next(c for c in admin.get("/api/challenges").json() if c["title"] == "Versioned Invoices")
    new = admin.post(f"/api/challenges/{ch['id']}/versions").json()["version_id"]
    d = admin.get(f"/api/challenge-versions/{new}").json()
    assert d["changes"]["from_version"] == ch["versions"][-1]["version"] and not d["changes"]["statement_changed"]
    body = {"statement_md": d["statement_md"] + "\n\n### Note\nAmounts are in paise.", "starter_code": d["starter_code"], "time_limit_s": d["time_limit_s"] + 600,
            "token_budget": d["token_budget"], "warn_thresholds": d["warn_thresholds"], "tests": [t for t in d["tests"] if t["key"] != d["tests"][-1]["key"]],
            "reference_code": d["reference_code"], "bug_recipes": d["bug_recipes"], "language": "python", "rubric_anchors": (d["rubric"] or {}).get("anchors") or {}}
    res = admin.c.put(f"/api/challenge-versions/{new}", json=body, headers={"x-csrf-token": admin.csrf})
    assert res.status_code == 200, res.text[:600]
    c = admin.get(f"/api/challenge-versions/{new}").json()["changes"]
    assert c["statement_changed"] and "+### Note" in c["statement_diff"] and c["tests_removed"] and "time limit" in c["limits_changed"]


def _template(title, buggy=None, flip=True):
    wb = load_workbook(io.BytesIO(manage.problem_template()))
    ref = None
    for row in wb["Problem"].iter_rows(min_row=2):
        if row[0].value == "title":
            row[1].value = title
        if row[0].value == "reference_solution":
            ref = row[1].value
        if row[0].value in ("debug_bug_from", "debug_bug_to", "debug_bug_involves") and not flip:
            row[1].value = None
        if row[0].value == "debug_buggy_code" and buggy:
            row[1].value = buggy(ref)
    buf = io.BytesIO()
    wb.save(buf)
    return base64.b64encode(buf.getvalue()).decode(), ref


def test_templates_accept_any_kind_of_debug_bug(admin, evaluator, monkeypatch):
    arith = lambda ref: ref.replace('if invoice["due_s"] < today:', 'if invoice["due_s"] < today + 1:')   # not a comparison flip
    both, _ = _template("Both Bug Kinds", buggy=arith, flip=True)
    r = admin.post("/api/problems/upload", {"filename": "b.xlsx", "content_b64": both}).json()
    assert r["ok"] is False and any("not both" in e for e in r["errors"])
    good, ref = _template("Any Bug Invoices", buggy=arith, flip=False)
    r = admin.post("/api/problems/upload", {"filename": "g.xlsx", "content_b64": good}).json()
    assert r["ok"], r
    assert any(x["operator"] == "prepared_variant" and x["valid"] for x in r["checks"]["recipes"])
    # in the debug round the candidate keeps THEIR code; the author's bug tells the AI which kind to plant
    seen = {}

    def propose(*a, **k):
        seen["hint"] = k.get("hint")
        return [("same kind as the author's", arith(a[1]))]
    monkeypatch.setattr(aibug, "propose", propose)
    slug = next(c for c in admin.get("/api/challenges").json() if c["title"] == "Any Bug Invoices")["slug"]
    monkeypatch.setattr(providers, "REPLAY_SCRIPTS", {**dict.fromkeys(providers.REPLAY_SCRIPTS), slug: None})
    _, cand, sid = started(admin, slug=slug)
    save(cand, sid, ref)
    assert run(cand, sid, "CHECK")["all_passed"]
    st = cand.get(f"/api/sessions/{sid}").json()
    from forgeiq import mutation
    assert st["stage"] == "DEBUG" and mutation.edit_of(ref, arith(ref))[2] in st["code"]   # the AI's defect, among the planted ones
    assert seen["hint"] and "+" in seen["hint"] and "today + 1" in seen["hint"]


def test_one_problem_can_be_generated_with_ai_into_the_bank(admin, monkeypatch):
    draft = {"title": "Streak Counter", "statement_md": "### Task\nReturn the longest run of consecutive login days.\n\n**Input**: `days` (sorted unique integers).\n**Output**: `{\"streak\": n}`; 0 for no days.",
             "starter_code": "def solve(payload):\n    return {}\n",
             "reference_solution": "def solve(payload):\n    best = cur = 0\n    prev = None\n    for d in payload['days']:\n        cur = cur + 1 if prev is not None and d == prev + 1 else 1\n        best = max(best, cur)\n        prev = d\n    return {'streak': best}\n",
             "tests": [{"visibility": "PUBLIC", "name": "two runs", "input": {"days": [1, 2, 3, 7, 8]}},
                       {"visibility": "HIDDEN", "name": "empty", "input": {"days": []}},
                       {"visibility": "HIDDEN", "name": "single", "input": {"days": [5]}},
                       *[{"visibility": "HIDDEN", "name": f"case {i}", "input": {"days": list(range(1, i + 2)) + [i + 5, i + 6]}} for i in range(8)]]}
    monkeypatch.setattr(builder, "_mode", lambda *a: "LIVE")
    monkeypatch.setattr(builder, "_llm", lambda *a, **k: json.dumps(draft))
    r = admin.post("/api/builder/problem", {"topic": "login streaks", "difficulty": "easy", "public_tests": 2, "hidden_tests": 8}).json()
    assert r["ok"], r
    ch = next(c for c in admin.get("/api/challenges").json() if c["title"] == "Streak Counter")
    assert ch["versions"][0]["status"] == "PUBLISHED" and ch["difficulty"] == "easy"


def test_the_assistant_is_told_not_to_hand_over_unspecified_complete_programs():
    assert "Never hand over a complete program" in context.SYSTEM_TEMPLATE and context.POLICY_VERSION == "assistant-policy-5"


def test_a_draft_version_can_be_discarded_but_a_published_one_cannot(admin):
    ch = next(c for c in admin.get("/api/challenges").json() if c["slug"] == "rate-limiter")
    pub = next(v for v in ch["versions"] if v["status"] == "PUBLISHED")
    r = admin.post(f"/api/challenges/{ch['id']}/versions")
    assert r.status_code == 200, r.text
    vid = r.json()["version_id"]
    assert admin.delete(f"/api/challenge-versions/{pub['id']}").status_code == 409
    r = admin.delete(f"/api/challenge-versions/{vid}")
    assert r.status_code == 200 and r.json()["discarded"], r.text
    assert admin.get(f"/api/challenge-versions/{vid}").status_code == 404
    after = next(c for c in admin.get("/api/challenges").json() if c["slug"] == "rate-limiter")
    assert [v["id"] for v in after["versions"]] == [v["id"] for v in ch["versions"]]
