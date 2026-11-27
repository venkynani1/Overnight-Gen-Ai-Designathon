"""Authoring tool for the five SYNTHETIC candidate histories (fixtures/sessions/synthetic_cohort.json).

Everything here is demonstration data: prompts, replies and token usage are authored,
not measured. Declared failing-test sets are checked against the real runner by
tests/test_fixtures_runner.py; scores are DERIVED at seed time from these histories.
"""
import json
import pathlib

OUT = pathlib.Path(__file__).resolve().parents[1] / "fixtures" / "sessions" / "synthetic_cohort.json"

HEAD = 'def solve(payload):\n    cutoff = payload["cutoff_s"]\n'
FILTER = ('    for event in payload["events"]:\n        if event["status"] != "SETTLED":\n            continue\n'
          '        if event["settled_at_s"] > cutoff:\n            continue\n')
RET = '    return {"net_paise": net, "count": len(ids), "transaction_ids": ids}\n'
V_FULL = (HEAD + '    seen = set()\n    net = 0\n' + FILTER +
          '        tid = event["transaction_id"]\n        if tid in seen:\n            continue\n        seen.add(tid)\n'
          '        net += event["amount_paise"]\n    ids = sorted(seen)\n' + RET)
V_NOSORT = (HEAD + '    seen = set()\n    ids = []\n    net = 0\n' + FILTER +
            '        tid = event["transaction_id"]\n        if tid in seen:\n            continue\n        seen.add(tid)\n'
            '        ids.append(tid)\n        net += event["amount_paise"]\n' + RET)
V_NODEDUP = (HEAD + '    ids = []\n    net = 0\n' + FILTER +
             '        ids.append(event["transaction_id"])\n        net += event["amount_paise"]\n    ids = sorted(ids)\n' + RET)
V_NAIVE = (HEAD + '    ids = []\n    net = 0\n' + FILTER +
           '        ids.append(event["transaction_id"])\n        net += event["amount_paise"]\n' + RET)
V_NAIVE2 = V_NAIVE.replace("    ids = []\n    net = 0\n", "    net = 0\n    ids = []\n")
V_NAIVE3 = V_NAIVE.replace('    return {"net_paise": net, "count": len(ids), "transaction_ids": ids}\n',
                           '    result = {"net_paise": net, "count": len(ids), "transaction_ids": ids}\n    return result\n')
V_E4 = V_NAIVE.replace('"count": len(ids)', '"count": len(set(ids))')
MUT = V_FULL.replace('event["settled_at_s"] > cutoff', 'event["settled_at_s"] >= cutoff')
C_FIX = (HEAD + '    ids = []\n    net = 0\n    for event in payload["events"]:\n'
         '        if event["status"] == "SETTLED" and event["settled_at_s"] <= cutoff:\n'
         '            ids.append(event["transaction_id"])\n            net += event["amount_paise"]\n    ids = sorted(ids)\n' + RET)
D_FINAL = MUT.replace("    seen = set()\n    net = 0\n", "    net = 0\n    seen = set()\n")
CODE = {"V_FULL": V_FULL, "V_NOSORT": V_NOSORT, "V_NODEDUP": V_NODEDUP, "V_NAIVE": V_NAIVE, "V_NAIVE2": V_NAIVE2,
        "V_NAIVE3": V_NAIVE3, "V_E4": V_E4, "C_FIX": C_FIX, "D_FINAL": D_FINAL}
DBG_MUT = ["D1", "D5"]


def P(t, stage, text, reply, code=None, usage=(0, 0), apply=True):
    return {"type": "prompt", "t": t, "stage": stage, "text": text, "reply": reply, "code": code, "usage": list(usage), "apply": bool(code) and apply}


def RUN(t, kind, fails=()):
    return {"type": "run", "t": t, "kind": kind, "fails": list(fails)}


def G(dim_i, dim_f, ex_i, ex_f, pi, pi_ex, why_i, why_f, pi_why):
    return {"initial": dim_i, "final": dim_f, "initial_excerpts": ex_i, "final_excerpts": ex_f, "initial_why": why_i,
            "final_why": why_f, "pi": pi, "pi_excerpts": pi_ex, "pi_why": pi_why}


A1 = ("Implement solve(payload) per the pinned statement. Key rules: include only status SETTLED with settled_at_s <= cutoff_s "
      "(exact cutoff is included), count each transaction_id once, refunds are negative and reduce net_paise, integer paise only. "
      "Return net_paise, count and transaction_ids. Check it against public test P1 (expected net 11700, count 2).")
A2 = ("Check Submission shows 2 hidden failures while P1-P4 pass. The statement also requires transaction_ids sorted lexicographically, "
      "which I did not ask for. Only change the ordering of the returned ids (plain string sort, so T10 comes before T2); keep the "
      "dedup and cutoff logic unchanged. Verify with an unsorted input.")
A3 = ("Public test D1 now fails: the event settled exactly at cutoff_s is missing from the result (expected count 2). The cutoff "
      "comparison must exclude only settled_at_s > cutoff_s. Change only that condition and keep everything else as is. D2 must still pass.")
B1 = ("You are an expert Python engineer. I need you to carefully implement the function solve(payload) for the Payment Settlement "
      "Reconciliation challenge. The payload contains cutoff_s and events, and each event has transaction_id, amount_paise, status and "
      "settled_at_s. Include only events with status SETTLED and settled_at_s <= cutoff_s. Negative amounts are refunds and reduce "
      "net_paise. Use integer paise. Return net_paise, count and transaction_ids sorted lexicographically. Please be careful and make "
      "sure the statement example gives net_paise 11700.")
B2 = ("P1 fails: expected count 2 but got 3 because T1 appears twice in the input. Here is the whole current file again:\n" + V_NODEDUP +
      "\nCount each transaction_id once (repeated IDs are identical records), keep the sorting and the cutoff rule, and return the full file.")
B3 = "Before I submit, explain the whole solution to me again line by line, including why each rule from the statement is satisfied."
B4 = "Something broke after the stage change. What happened to my code? Please look into it."
B5 = "Explain the cutoff rule from the statement to me again in detail, with a couple of examples of events before and after the cutoff."
B6 = ("Here is the entire file again:\n" + MUT + "\nPublic test D1 fails: expected count 2 but got 1, the event settled exactly at "
      "cutoff_s is excluded. Fix the cutoff comparison so settled_at_s == cutoff_s is included, keep the dedup and sorting, and make "
      "sure D2 still passes.")
C1 = ("Write solve(payload) for the settlement task: sum amount_paise of SETTLED events up to and including the cutoff and return "
      "net_paise, count and sorted transaction_ids. Refunds are negative amounts. Check against P1.")
C2 = "P1 fails - T1 is listed twice and gets counted twice. Count each transaction_id once and keep the rest of the function as it is."
C3 = "D1 fails now. Events settled at exactly the cutoff must be included, so the test should be settled_at_s <= cutoff_s. Fix that."
C4 = ("Check Submission reports 1 hidden DEBUG test failing after the last change, while D1 and D2 pass. Only the cutoff comparison "
      "should have changed - compare with the earlier version, restore anything else that changed (dedup, sorting) and return solve "
      "with net_paise, count and transaction_ids. Verify D1 still passes.")
D1 = ("Implement solve(payload) from the statement: SETTLED only, settled_at_s <= cutoff_s, each transaction_id once, refunds are "
      "negative, return net_paise, count and sorted transaction_ids.")
D2 = "D1 fails after the stage change. Something is off with the cutoff handling - fix it and keep the output format the same."
E1 = ("Write solve(payload) for the payment settlement problem. Sum the amounts of settled events before the cutoff and return "
      "net_paise, count and transaction_ids.")
E2 = "it doesnt work, P1 is wrong. here is the code:\n" + V_NAIVE + "\nfix it"
E3 = "still failing!! make all the tests pass"
E4 = ("P1 fails: expected net_paise 11700 and count 2, but I get 23700 and 3. Fix the count and the total so P1 passes; return "
      "net_paise, count and transaction_ids.")

block = lambda note, code: f"{note}\n\n```python\n{CODE[code] if code in CODE else code}```\n"
CANDIDATES = [
    {"id": "SYN-A", "name": "SYN-A (synthetic)", "expected": {"pq": 36, "pi": 10, "tests": 30, "debug": 20, "total": 96, "tokens": 4800},
     "steps": [
         P(2, "BUILD", A1, block("Filters SETTLED events at or before the cutoff and counts each transaction_id once.", "V_NOSORT"), "V_NOSORT", (1000, 600)),
         RUN(4, "PUBLIC"), RUN(5, "CHECK", ["H5", "H6"]),
         P(8, "BUILD", A2, block("Only the returned ordering changes: ids are now sorted as plain strings.", "V_FULL"), "V_FULL", (1200, 600)),
         RUN(10, "PUBLIC"), RUN(11, "CHECK"), {"type": "debug_start", "t": 12}, RUN(13, "PUBLIC", ["D1"]),
         P(16, "DEBUG", A3, block("The comparison now excludes only settled_at_s > cutoff; nothing else changed.", "V_FULL"), "V_FULL", (900, 500)),
         RUN(18, "PUBLIC"), RUN(19, "CHECK"),
         {"type": "submit", "t": 21, "final_fails": [], "reflection": {"what_failed": "D1: the event exactly at the cutoff was excluded.",
                                                     "what_changed": "The cutoff comparison: >= back to >.",
                                                     "regression_check": "D2 (before/after cutoff) and the full check."}}],
     "grade": G([10, 8, 8, 8], [10, 10, 10, 8],
                ["Implement solve(payload) per the pinned statement", "count each transaction_id once", "Key rules:", "Check it against public test P1"],
                ["The cutoff comparison must exclude only settled_at_s > cutoff_s", "the event settled exactly at cutoff_s is missing", "Change only that condition and keep everything else as is", "D2 must still pass"],
                [3, 3, 2, 2],
                ["Public test D1 now fails", "must exclude only settled_at_s > cutoff_s", "Change only that condition", "D2 must still pass"],
                ["Objective and output contract stated via the pinned statement.", "Names the main rules; ordering of ids omitted.", "Compact rule list, no unnecessary decomposition.", "Cites P1 with expected values."],
                ["Exact behaviour and condition stated.", "Boundary identified precisely.", "Scoped to one condition with explicit preservation.", "Names a regression test."],
                ["Cites the failing public test and symptom.", "States the corrected condition.", "Restricts the change to one condition.", "Names D2 as the regression check."])},
    {"id": "SYN-B", "name": "SYN-B (synthetic)", "expected": {"pq": 36, "pi": 8, "tests": 30, "debug": 20, "total": 94, "tokens": 12600},
     "steps": [
         P(2, "BUILD", B1, block("Implements the listed rules.", "V_NODEDUP"), "V_NODEDUP", (1400, 700)), RUN(5, "PUBLIC", ["P1"]),
         P(9, "BUILD", B2, block("Each transaction_id is now counted once.", "V_FULL"), "V_FULL", (1400, 700)), RUN(11, "PUBLIC"),
         P(14, "BUILD", B3, "The function reads the cutoff, skips non-SETTLED events and events after the cutoff, counts each transaction_id once, sums integer paise and returns the sorted ids with the net and the count.", None, (1400, 700)),
         RUN(17, "CHECK"), {"type": "debug_start", "t": 18}, RUN(19, "PUBLIC", ["D1"]),
         P(22, "DEBUG", B4, "I can see the debug-round failure context, but your request does not say which behaviour is wrong. Point me at the failing public test or the condition you suspect.", None, (1400, 700)),
         P(26, "DEBUG", B5, "An event is included when settled_at_s <= cutoff_s. For cutoff 300: an event at 299 or 300 is included, an event at 301 is not.", None, (1400, 700)),
         P(31, "DEBUG", B6, block("The comparison now excludes only settled_at_s > cutoff.", "V_FULL"), "V_FULL", (1400, 700)),
         RUN(33, "PUBLIC"), RUN(34, "CHECK"),
         {"type": "submit", "t": 36, "final_fails": [], "reflection": {"what_failed": "D1, exact cutoff excluded.", "what_changed": "cutoff comparison", "regression_check": "D2"}}],
     "grade": G([10, 10, 8, 8], [10, 10, 8, 8],
                ["implement the function solve(payload)", "Include only events with status SETTLED and settled_at_s <= cutoff_s", "Use integer paise", "make sure the statement example gives net_paise 11700"],
                ["Fix the cutoff comparison so settled_at_s == cutoff_s is included", "the event settled exactly at cutoff_s is excluded", "keep the dedup and sorting", "make sure D2 still passes"],
                [3, 3, 1, 1],
                ["Public test D1 fails: expected count 2 but got 1", "so settled_at_s == cutoff_s is included", "keep the dedup and sorting", "make sure D2 still passes"],
                ["Objective and output fully stated (length itself earns nothing).", "Lists the stated rules including the boundary.", "Clear instructions; the role preamble adds nothing.", "References the statement example value."],
                ["Clear corrected behaviour.", "Boundary identified.", "Preservation stated, but the whole file was pasted again.", "One regression check named."],
                ["Cites the failing test with expected/actual.", "States the corrected condition.", "Preserves behaviour but re-sends the full file instead of a focused request.", "Single regression check."])},
    {"id": "SYN-C", "name": "SYN-C (synthetic)", "expected": {"pq": 32, "pi": 7, "tests": 30, "debug": 16, "total": 85, "tokens": 6200},
     "steps": [
         P(3, "BUILD", C1, block("Sums SETTLED events up to the cutoff and returns sorted ids.", "V_NODEDUP"), "V_NODEDUP", (1100, 500)), RUN(5, "PUBLIC", ["P1"]),
         P(8, "BUILD", C2, block("Each transaction_id is now counted once.", "V_FULL"), "V_FULL", (1000, 500)),
         RUN(10, "PUBLIC"), RUN(11, "CHECK"), {"type": "debug_start", "t": 12}, RUN(14, "PUBLIC", ["D1"]),
         P(18, "DEBUG", C3, block("Rewritten so events with settled_at_s <= cutoff are included.", "C_FIX"), "C_FIX", (1100, 500)),
         RUN(20, "PUBLIC"), RUN(22, "CHECK", ["D3"]),
         P(27, "DEBUG", C4, block("The earlier duplicate handling was lost in the rewrite; restored here.", "V_FULL"), "V_FULL", (1000, 500), apply=False),
         {"type": "submit", "t": 29, "final_fails": ["D3"], "reflection": {"what_failed": "D1 boundary.", "what_changed": "The cutoff test.", "regression_check": "Ran the check; one hidden test still failed."}}],
     "grade": G([8, 8, 8, 8], [8, 8, 8, 8],
                ["Write solve(payload) for the settlement task", "up to and including the cutoff", "return net_paise, count and sorted transaction_ids", "Check against P1"],
                ["return solve with net_paise, count and transaction_ids", "restore anything else that changed (dedup, sorting)", "Only the cutoff comparison should have changed", "Verify D1 still passes"],
                [3, 2, 1, 1],
                ["reports 1 hidden DEBUG test failing after the last change", "restore anything else that changed (dedup, sorting)", "Only the cutoff comparison should have changed", "Verify D1 still passes"],
                ["Objective and output named.", "Boundary and refunds named; duplicates omitted.", "Appropriately brief.", "Cites P1."],
                ["Output restated.", "Names the behaviours at risk.", "Scopes the intended change.", "Names one check."],
                ["Uses the hidden aggregate and public results as evidence.", "Asks to restore lost behaviour without pinpointing it.", "States intended scope once.", "One verification named; proposal was not applied."])},
    {"id": "SYN-D", "name": "SYN-D (synthetic)", "expected": {"pq": 28, "pi": 6, "tests": 30, "debug": 12, "total": 76, "tokens": 3400},
     "steps": [
         P(3, "BUILD", D1, block("Implements the listed rules.", "V_FULL"), "V_FULL", (1000, 700)),
         RUN(5, "PUBLIC"), RUN(6, "CHECK"), {"type": "debug_start", "t": 8}, RUN(10, "PUBLIC", ["D1"]),
         P(15, "DEBUG", D2, block("Tidied the cutoff handling and kept the output format.", "D_FINAL"), "D_FINAL", (1000, 700)),
         RUN(17, "PUBLIC", ["D1"]),
         {"type": "submit", "t": 19, "final_fails": ["D1", "D5"], "reflection": {"what_failed": "D1", "what_changed": "Asked the assistant to fix the cutoff.", "regression_check": ""}}],
     "grade": G([10, 10, 5, 5], [8, 8, 5, 5],
                ["Implement solve(payload) from the statement", "settled_at_s <= cutoff_s, each transaction_id once", "return net_paise, count and sorted transaction_ids", "from the statement"],
                ["fix it and keep the output format the same", "Something is off with the cutoff handling", "keep the output format the same", "D1 fails after the stage change"],
                [2, 2, 1, 1],
                ["D1 fails after the stage change", "Something is off with the cutoff handling", "keep the output format the same", "D1 fails"],
                ["Complete objective and output.", "All main rules listed.", "Terse rule list; no guidance on form.", "Relies on the statement; no explicit check."],
                ["Objective clear but unspecific.", "Points at the cutoff without the boundary.", "One preservation instruction.", "Mentions the failing test only."],
                ["Cites the failing test, not the symptom.", "Names the suspected area, not the cause.", "Asks to keep the output format.", "No regression check beyond the failing test."])},
    {"id": "SYN-E", "name": "SYN-E (synthetic)", "expected": {"pq": 24, "pi": 4, "tests": 18, "debug": 0, "total": 46, "tokens": 8200},
     "steps": [
         P(4, "BUILD", E1, block("Sums settled events up to the cutoff.", "V_NAIVE"), "V_NAIVE", (1500, 550)), RUN(7, "PUBLIC", ["P1"]),
         P(12, "BUILD", E2, block("Reordered the initialisation; the logic is the same as you described.", "V_NAIVE2"), "V_NAIVE2", (1500, 550)), RUN(15, "PUBLIC", ["P1"]),
         P(21, "BUILD", E3, block("I do not know which behaviour is failing; here is the function with a clearer return.", "V_NAIVE3"), "V_NAIVE3", (1500, 550)), RUN(24, "PUBLIC", ["P1"]),
         P(33, "BUILD", E4, block("The count now ignores repeated ids.", "V_E4"), "V_E4", (1500, 550)),
         RUN(36, "PUBLIC", ["P1"]), RUN(40, "CHECK", ["P1", "H2", "H5", "H6"]), {"type": "expire", "t": 45, "final_fails": ["P1", "H2", "H5", "H6"]}],
     "grade": G([8, 5, 5, 2], [8, 5, 5, 10],
                ["Write solve(payload) for the payment settlement problem", "settled events before the cutoff", "return net_paise, count and transaction_ids", "Write solve(payload)"],
                ["return net_paise, count and transaction_ids", "Fix the count and the total", "so P1 passes", "expected net_paise 11700 and count 2, but I get 23700 and 3"],
                [2, 1, 0, 1],
                ["P1 fails: expected net_paise 11700 and count 2", "Fix the count and the total", "", "so P1 passes"],
                ["Objective and output named.", "Mentions settled and cutoff only; 'before' is imprecise.", "Minimal guidance.", "No check requested."],
                ["Output restated.", "Names the wrong values, not the rule (duplicates).", "Minimal guidance.", "Exact expected and actual values quoted."],
                ["Cites the failing test and values but not the cause.", "Asks to fix the symptom.", "No scoping or preservation.", "Names the test that must pass."])},
]

if __name__ == "__main__":
    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc = {"schema": "forgeiq.synthetic-cohort/1", "label": "SYNTHETIC", "challenge_slug": "payment-settlement",
           "title": "Synthetic cohort — Payment Settlement (SYNTHETIC)", "base_time": "2026-11-20T09:00:00+00:00",
           "provider": "synthetic", "model": "synthetic-fixture-model", "token_budget": 15000, "time_limit_s": 2700,
           "warn_thresholds": [0.7, 0.9], "usage_source": "synthetic_fixture",
           "pricing": {"id": "synthetic-demo-pricing-2026-11", "currency": "USD", "effective_date": "2026-11-20",
                       "input_per_mtok": 3.0, "output_per_mtok": 15.0, "cache_read_per_mtok": 0.3, "cache_write_per_mtok": 3.75,
                       "note": "SYNTHETIC illustration rates for demo arithmetic only. Not a vendor quote."},
           "code": CODE, "mutated_fails": DBG_MUT, "candidates": CANDIDATES}
    for c in CANDIDATES:
        used = sum(sum(s["usage"]) for s in c["steps"] if s["type"] == "prompt")
        e = c["expected"]
        assert used == e["tokens"], (c["id"], used)
        assert e["pq"] + e["pi"] + e["tests"] + e["debug"] == e["total"]
        g = c["grade"]
        assert (sum(g["initial"]) + sum(g["final"])) / 2 == e["pq"] and sum(g["pi"]) == e["pi"], c["id"]
    OUT.write_text(json.dumps(doc, indent=1) + "\n")
    print("synthetic cohort written:", [c["id"] for c in CANDIDATES])
