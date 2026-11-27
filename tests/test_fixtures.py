"""AC 3, 15, 16: synthetic fixtures are internally consistent, labelled, verified on the real runner, and export correctly."""
import io
import json

from openpyxl import load_workbook
from sqlalchemy import select

from conftest import ROOT
from forgeiq import models as m
from forgeiq import mutation
from forgeiq.db import session_scope
from forgeiq.export import safe
from forgeiq.runner import get_runner, run_one

COHORT = json.loads((ROOT / "fixtures" / "sessions" / "synthetic_cohort.json").read_text())
PAY = json.loads((ROOT / "fixtures" / "challenges" / "payment-settlement.json").read_text())
TABLE = {"SYN-A": (36, 10, 30, 20, 96, 4800), "SYN-B": (36, 8, 30, 20, 94, 12600), "SYN-C": (32, 7, 30, 16, 85, 6200),
         "SYN-D": (28, 6, 30, 12, 76, 3400), "SYN-E": (24, 4, 18, 0, 46, 8200)}


def _fails(code, suite, public_only=False):
    r = get_runner()
    return [t["key"] for t in PAY["tests"] if t["suite"] == suite and (not public_only or t["visibility"] == "PUBLIC")
            and run_one(r, code, t["input"], t["expected"])["outcome"] != "PASS"]


def test_declared_fixture_outcomes_match_real_execution():
    """Every test outcome stored in the synthetic histories is what the real runner produces for that code."""
    recipes = [{**r, "ordinal": i} for i, r in enumerate(PAY["bug_recipes"])]
    cache = {}
    for c in COHORT["candidates"]:
        code, stage = PAY["starter_code"], "BUILD"
        for st in c["steps"]:
            if st["type"] == "prompt" and st["apply"]:
                code = COHORT["code"][st["code"]]
            elif st["type"] == "debug_start":
                op, _, code, fb = next(mutation.candidates(code, recipes, 1))
                assert (op, fb) == ("cmp_swap", "NONE")
                assert _fails(code, "DEBUG") == COHORT["mutated_fails"]
                stage = "DEBUG"
            elif st["type"] == "run":
                key = (code, stage, st["kind"] == "PUBLIC")
                cache[key] = cache.get(key) or _fails(code, stage, st["kind"] == "PUBLIC") or ["<none>"]
                assert cache[key] == (st["fails"] or ["<none>"]), (c["id"], st)
            elif st["type"] in ("submit", "expire"):
                assert _fails(code, stage) == st["final_fails"], c["id"]


def test_reference_solutions_and_known_bugs_behave_as_declared():
    r = get_runner()
    for path in sorted((ROOT / "fixtures" / "challenges").glob("*.json")):
        doc = json.loads(path.read_text())
        assert all(run_one(r, doc["reference_code"], t["input"], t["expected"])["outcome"] == "PASS" for t in doc["tests"]), path.name
        variant = next(x["variant_code"] for x in doc["bug_recipes"] if x["operator"] == "prepared_variant")
        dbg = {t["key"]: run_one(r, variant, t["input"], t["expected"])["outcome"] for t in doc["tests"] if t["suite"] == "DEBUG"}
        tags = {t["key"]: t["tags"] for t in doc["tests"] if t["suite"] == "DEBUG"}
        assert any(v == "FAIL" and "defect" in tags[k] for k, v in dbg.items()), path.name
        assert all(v == "PASS" for k, v in dbg.items() if "stable" in tags[k]), path.name
        counts = [(t["suite"], t["visibility"]) for t in doc["tests"]]
        assert counts.count(("BUILD", "PUBLIC")) >= 3 and counts.count(("BUILD", "HIDDEN")) >= 6 and sum(1 for s, _ in counts if s == "DEBUG") == 5
    build = [t for t in PAY["tests"] if t["suite"] == "BUILD"]
    assert len(build) == 10 and sum(t["visibility"] == "PUBLIC" for t in build) == 4 and {t["weight"] for t in PAY["tests"]} == {1.0}


def test_synthetic_scorecards_match_the_specified_table_and_are_derived(evaluator):
    a = next(x for x in evaluator.get("/api/assessments").json() if x["is_synthetic"])
    d = evaluator.get(f"/api/assessments/{a['id']}").json()
    assert d["mode"] == "SYNTHETIC" and d["pricing"]["is_synthetic"] and len(d["rows"]) == 5
    for row in d["rows"]:
        sid = row["candidate"].split(" ")[0]
        pq, pi, t, dbg, total, tokens = TABLE[sid]
        assert row["is_synthetic"] and row["mode"] == "SYNTHETIC"
        assert (row["scores"]["PROMPT_QUALITY"], row["scores"]["PROMPT_IMPROVEMENT"], row["scores"]["TEST_CASES"], row["scores"]["DEBUG_TEST_CASES"]) == (pq, pi, t, dbg)
        assert row["total"] == total == pq + pi + t + dbg and row["tokens_used"] == tokens and row["correctness"] == t + dbg
        assert row["tokens_reserved"] == 0 and row["input_tokens"] + row["output_tokens"] == tokens
        ev = evaluator.get(f"/api/review/sessions/{row['session_id']}").json()
        # consistent stage histories: debug reached <=> build frozen at 30
        reached = ev["mutation"] is not None
        assert reached == (t == 30 and sid != "SYN-E") and (ev["session"]["debug_state"] == "ATTEMPTED") == reached
        final = next(r for r in ev["runs"] if r["kind"] == "FINAL")
        assert final["is_synthetic"] and final["suite"] == ("DEBUG" if reached else "BUILD")
        assert round((20 if reached else 30) * final["passed_count"] / final["total_count"], 6) == (dbg if reached else t)
        assert all(e["usage_source"] == "synthetic_fixture" for e in ev["ledger"])
        assert sum(e["consumed_delta"] for e in ev["ledger"]) == tokens and sum(e["reserved_delta"] for e in ev["ledger"]) == 0
        assert all(c["source"] in ("synthetic_fixture", "deterministic") for comp in ev["scorecard"]["components"].values() for c in comp["criteria"])
        ids = {x["id"] for x in ev["messages"]} | {r["id"] for r in ev["runs"]} | {s["id"] for s in ev["snapshots"]} | ({ev["mutation"]["id"]} if reached else set())
        for comp in ev["scorecard"]["components"].values():
            for c in comp["criteria"]:
                assert all(e["id"] in ids for e in c["evidence"]), "every evidence link resolves"
        if reached:
            with session_scope() as db:
                src = db.get(m.CodeSnapshot, ev["session"]["build_frozen_snapshot_id"]).content
            assert mutation.sha(mutation.replay(src, ev["mutation"]["recipe"], ev["mutation"]["seed"])) == ev["mutation"]["mutated_sha"]
    by = {r["candidate"].split(" ")[0]: r for r in d["rows"]}
    assert by["SYN-A"]["correctness"] == by["SYN-B"]["correctness"] == 50 and by["SYN-B"]["tokens_used"] > 2.5 * by["SYN-A"]["tokens_used"]
    assert by["SYN-D"]["tokens_used"] < by["SYN-A"]["tokens_used"] and by["SYN-D"]["total"] < by["SYN-A"]["total"]   # cheap is not better
    assert "ranking" not in json.dumps(d).lower().replace("no overall ranking", "")


def test_synthetic_workbook_reconciles_and_neutralises_formulas(evaluator, admin):
    a = next(x for x in evaluator.get("/api/assessments").json() if x["is_synthetic"])
    x = evaluator.get(f"/api/assessments/{a['id']}/export.xlsx")
    assert x.headers["content-type"].startswith("application/vnd.openxmlformats")
    wb = load_workbook(io.BytesIO(x.content))
    ws = wb["Candidate Summary"]
    head = [c.value for c in ws[1]]
    rows = [dict(zip(head, [c.value for c in r])) for r in ws.iter_rows(min_row=2)]
    assert len(rows) == 5 and all(r["Data source"] == "SYNTHETIC" for r in rows)
    for r in rows:
        pq, pi, t, dbg, total, tokens = TABLE[r["Candidate"].split(" ")[0]]
        assert (r["Prompt Quality (40)"], r["Prompt Improvement (10)"], r["Test Cases (30)"], r["Debug Test Cases (20)"], r["Total (100)"], r["Tokens used"]) == (pq, pi, t, dbg, total, tokens)
        assert isinstance(r["Total (100)"], (int, float)) and isinstance(r["Estimated cost"], float) and r["Pricing version"].startswith("synthetic")
    tok = wb["Token Usage"]
    th = [c.value for c in tok[1]]
    trs = [dict(zip(th, [c.value for c in r])) for r in tok.iter_rows(min_row=2)]
    for name, (_, _, _, _, _, tokens) in TABLE.items():
        mine = [r for r in trs if r["Candidate"].startswith(name)]
        assert sum(r["Consumed Δ"] for r in mine) == tokens and sum(r["Reserved Δ"] for r in mine) == 0
        assert sum(r["Processed tokens"] for r in mine if r["Ledger entry"] == "SETTLE") == tokens
    rub = wb["Rubric Evidence"]
    rh = [c.value for c in rub[1]]
    rrs = [dict(zip(rh, [c.value for c in r])) for r in rub.iter_rows(min_row=2)]
    assert abs(sum(r["Points"] for r in rrs if r["Candidate"].startswith("SYN-C")) - 85) < 1e-9
    tests = wb["Test Results"]
    blob = json.dumps([[c.value for c in r] for r in tests.iter_rows()])
    assert "H6" in blob and "Z9" not in blob and "amount_paise" not in blob   # identifiers only, no private inputs
    assert "SYNTHETIC" in json.dumps([[c.value for c in r] for r in wb["Read Me"].iter_rows()])
    for sheet in wb.worksheets:
        assert sheet.freeze_panes == "A2" and sheet.auto_filter.ref
        for row in sheet.iter_rows():
            for c in row:
                assert c.data_type != "f", "no cell may be a live formula"
    assert safe("=HYPERLINK(\"http://x\")") == "'=HYPERLINK(\"http://x\")" and safe("+1+1") == "'+1+1" and safe("@SUM(A1)").startswith("'")
    assert safe("-5 apples") == "'-5 apples" and safe(-5) == -5 and safe("plain") == "plain"


def test_user_controlled_formula_text_is_neutralised_in_a_real_export(admin, evaluator):
    from conftest import ask, started
    aid, cand, sid = started(admin)
    with session_scope() as db:
        s = db.get(m.Session, sid)
        db.get(m.User, s.candidate_id).display_name = "=cmd|' /C calc'!A0"
    ask(cand, sid, "=1+1 write solve(payload) returning net_paise count transaction_ids")
    cand.post(f"/api/sessions/{sid}/submit", {})
    wb = load_workbook(io.BytesIO(evaluator.get(f"/api/assessments/{aid}/export.xlsx").content))
    for sheet in wb.worksheets:
        for row in sheet.iter_rows(min_row=2):
            for c in row:
                assert c.data_type != "f" and not (isinstance(c.value, str) and c.value.startswith(("=", "+", "@")))
    assert wb["Candidate Summary"]["A2"].value.startswith("'=cmd")
