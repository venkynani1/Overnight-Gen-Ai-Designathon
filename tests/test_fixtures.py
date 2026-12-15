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
            elif st["type"] == "manual":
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
    assert len(build) == 15 and sum(t["visibility"] == "PUBLIC" for t in build) == 4 and {t["weight"] for t in PAY["tests"]} == {1.0}


def _synthetic(evaluator):
    a = next(x for x in evaluator.get("/api/assessments").json() if x["is_synthetic"] and not x["archived"])
    return a, evaluator.get(f"/api/assessments/{a['id']}").json()


def test_five_synthetic_histories_are_labelled_consistent_and_derived_from_records(evaluator):
    a, d = _synthetic(evaluator)
    assert d["mode"] == "SYNTHETIC" and d["pricing"]["is_synthetic"] and len(d["rows"]) == 5 and a["prompt_limit"] == COHORT["prompt_limit"]
    by = {r["candidate"].split(" ")[0]: r for r in d["rows"]}
    for c in COHORT["candidates"]:
        row, steps = by[c["id"]], c["steps"]
        prompts = [s for s in steps if s["type"] == "prompt"]
        tokens = sum(sum(s["usage"]) for s in prompts)
        sc = row["scores"]
        assert row["is_synthetic"] and row["mode"] == "SYNTHETIC"
        assert row["prompts"] == {"limit": 10, "used": len(prompts), "pending": 0, "remaining": 10 - len(prompts)}
        assert row["tokens_used"] == tokens == row["input_tokens"] + row["output_tokens"] and row["tokens_reserved"] == 0
        assert abs(row["total"] - sum(sc.values())) < 1e-9 and row["correctness"] == sc["TEST_CASES"] + sc["DEBUG_TEST_CASES"]
        ev = evaluator.get(f"/api/review/sessions/{row['session_id']}").json()
        reached = ev["mutation"] is not None
        assert reached == any(s["type"] == "debug_start" for s in steps) == (sc["TEST_CASES"] == 30) and (ev["session"]["debug_state"] == "ATTEMPTED") == reached
        final = next(r for r in ev["runs"] if r["kind"] == "FINAL")
        assert final["is_synthetic"] and final["suite"] == ("DEBUG" if reached else "BUILD")
        assert abs((20 if reached else 30) * final["passed_count"] / final["total_count"] - (sc["DEBUG_TEST_CASES"] if reached else sc["TEST_CASES"])) < 1e-9
        assert final["total_count"] - final["passed_count"] == len(steps[-1]["final_fails"])
        assert all(e["usage_source"] == "synthetic_fixture" for e in ev["ledger"]) and sum(e["consumed_delta"] for e in ev["ledger"]) == tokens
        assert all(cr["source"] in ("synthetic_fixture", "deterministic") for comp in ev["scorecard"]["components"].values() for cr in comp["criteria"])
        ids = {x["id"] for x in ev["messages"]} | {r["id"] for r in ev["runs"]} | {s["id"] for s in ev["snapshots"]} | ({ev["mutation"]["id"]} if reached else set())
        assert all(e["id"] in ids for comp in ev["scorecard"]["components"].values() for cr in comp["criteria"] for e in cr["evidence"]), "every evidence link resolves"
        # v2 rules hold inside the authored histories: no prompt in DEBUG, manual revisions only in DEBUG, at most one note
        assert not any(x["role"] == "candidate" and x["stage"] == "DEBUG" for x in ev["messages"])
        assert all(s["stage"] == "DEBUG" for s in ev["snapshots"] if s["origin"] == "MANUAL") and not any(s["origin"] == "MANUAL" for s in ev["snapshots"] if s["stage"] == "BUILD")
        assert sum(1 for x in ev["messages"] if x["kind"] == "DRAFT") <= 1
        if reached:
            assert ev["mutation"]["fallback_type"] == "NONE"
            with session_scope() as db:
                src = db.get(m.CodeSnapshot, ev["session"]["build_frozen_snapshot_id"]).content
            assert mutation.sha(mutation.replay(src, ev["mutation"]["recipe"], ev["mutation"]["seed"])) == ev["mutation"]["mutated_sha"]
    # the five profiles asked for
    assert by["SYN-A"]["total"] > 90 and by["SYN-A"]["prompts"]["used"] == 1 and by["SYN-A"]["scores"]["PROMPT_IMPROVEMENT"] == 10     # first-pass success keeps full improvement marks via the note
    assert by["SYN-B"]["prompts"]["used"] == 3 and by["SYN-B"]["correctness"] == 50
    assert by["SYN-C"]["prompts"]["remaining"] == 0 and by["SYN-C"]["scores"]["TEST_CASES"] < 30 and by["SYN-C"]["scores"]["DEBUG_TEST_CASES"] == 0
    assert by["SYN-D"]["scores"]["TEST_CASES"] == 30 and 0 < by["SYN-D"]["scores"]["DEBUG_TEST_CASES"] < 20
    assert by["SYN-E"]["correctness"] == 50 and by["SYN-E"]["tokens_used"] > 5 * by["SYN-A"]["tokens_used"] and by["SYN-E"]["total"] < by["SYN-A"]["total"]
    assert by["SYN-C"]["tokens_used"] > by["SYN-E"]["tokens_used"] and by["SYN-C"]["total"] < by["SYN-E"]["total"]      # spending more is not rewarded
    assert "ranking" not in json.dumps(d).lower().replace("no overall ranking", "")


SHEETS = ["Results", "Candidate Summary", "Assessment Scores", "Prompt History", "Prompt and Token Usage", "Context Optimisation", "Cost Analytics",
          "Test Execution Results", "Debugging Evidence", "Evaluator Review", "Data Dictionary"]


def _rows(ws):
    head = [c.value for c in ws[1]]
    return [dict(zip(head, [c.value for c in r])) for r in ws.iter_rows(min_row=2)]


def test_synthetic_workbook_has_ten_sheets_reconciles_and_neutralises_formulas(evaluator, admin):
    from decimal import Decimal

    from forgeiq import cost
    a, d = _synthetic(evaluator)
    x = evaluator.get(f"/api/assessments/{a['id']}/export.xlsx")
    assert x.headers["content-type"].startswith("application/vnd.openxmlformats")
    wb = load_workbook(io.BytesIO(x.content))
    assert wb.sheetnames == SHEETS
    by = {r["candidate"]: r for r in d["rows"]}
    summary = _rows(wb["Candidate Summary"])
    assert len(summary) == 5 and all(r["Data source"] == "SYNTHETIC" for r in summary)
    usage, scores, costs = _rows(wb["Prompt and Token Usage"]), _rows(wb["Assessment Scores"]), _rows(wb["Cost Analytics"])
    history, ctx, dbg, review = _rows(wb["Prompt History"]), _rows(wb["Context Optimisation"]), _rows(wb["Debugging Evidence"]), _rows(wb["Evaluator Review"])
    for r in summary:
        api, name = by[r["Candidate"]], r["Candidate"]
        assert (r["Prompt Quality (40)"], r["Prompt Improvement (10)"], r["Test Cases (30)"], r["Debug Test Cases (20)"], r["Total (100)"]) == (
            api["scores"]["PROMPT_QUALITY"], api["scores"]["PROMPT_IMPROVEMENT"], api["scores"]["TEST_CASES"], api["scores"]["DEBUG_TEST_CASES"], api["total"])
        assert r["Prompts used"] == api["prompts"]["used"] and r["Prompt allowance"] == 10 and r["Tokens used"] == api["tokens_used"] and r["Advisory token target"] == 12000
        mine = [u for u in usage if u["Candidate"] == name]
        assert sum(u["Consumed Δ"] for u in mine) == r["Tokens used"] and sum(u["Reserved Δ"] for u in mine) == 0
        assert abs(sum(s["Points"] for s in scores if s["Candidate"] == name) - r["Total (100)"]) < 1e-9                       # scores reconcile with criteria
        assert sum(1 for h in history if h["Candidate"] == name and h["Type"] == "Prompt") == r["Prompts used"]
        c = next(c for c in costs if c["Candidate"] == name)
        assert c["Provenance"] == "SYNTHETIC fixture" and c["Currency"] == "INR" and c["Uncached input tokens"] + c["Output tokens"] == r["Tokens used"]
        assert abs(Decimal(str(c["Total AI cost"])) - cost.token_cost(c["Uncached input tokens"], c["Output tokens"])) < Decimal("0.0001")   # cost reconciles with tokens
        assert all(k["Full-history input (estimate)"] is None for k in ctx if k["Candidate"] == name)                         # no invented context figures for authored histories
    assert {h["Type"] for h in history} == {"Prompt", "Assistant reply", "Verification note (not sent, no prompt used)"}
    d_row = next(r for r in dbg if r["Candidate"].startswith("SYN-D"))
    assert d_row["Mutation operator"] == "cmp_swap" and d_row["Substitute exercise used"] == "NONE" and d_row["Manual revisions"] == 1 and d_row["Final DEBUG tests passed"] == "3 of 5"
    assert next(r for r in dbg if r["Candidate"].startswith("SYN-C"))["Final DEBUG tests passed"] == "not reached"
    assert len(review) == 5 and all(r["Current"] == "yes" for r in review)
    blob = json.dumps([[c.value for c in r] for r in wb["Test Execution Results"].iter_rows()])
    assert "H6" in blob and "H11" in blob and "Z9" not in blob and "amount_paise" not in blob and "TX00001" not in blob    # identifiers only, no private inputs
    everything = json.dumps([[c.value for c in r] for sh in wb.worksheets for r in sh.iter_rows()])
    assert "private_diff" not in everything and "--- accepted" not in everything
    dd = json.dumps([[c.value for c in r] for r in wb["Data Dictionary"].iter_rows()])
    assert "SYNTHETIC" in dd and "ADVISORY" in dd and "Not a provider invoice" in dd
    for sheet in wb.worksheets:
        assert sheet.freeze_panes == ("F3" if sheet.title == "Results" else "A2") and sheet.auto_filter.ref   # Results: 2 header rows, names stay in view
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
