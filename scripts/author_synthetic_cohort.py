"""Authors the SYNTHETIC cohort for Support Ticket Routing (fixtures/sessions/synthetic_ticket_routing.json).

Every pass/fail in the fixture is produced here by running the code variants against the problem's real tests,
and the debug defect is the one the platform's own automatic bug planter produces. Prompt Quality / Improvement
points are authored demonstration values and are labelled as such wherever they appear.

    python scripts/author_synthetic_cohort.py          # from the repo root
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "api"))
from forgeiq import mutation  # noqa: E402

CH = json.loads((ROOT / "services/api/fixtures/challenges/ticket-routing.json").read_text())
OUT = ROOT / "services/api/fixtures/sessions/synthetic_ticket_routing.json"
REF = CH["reference_code"]

HEAD = 'RANK = {"P1": 0, "P2": 1, "P3": 2, "P4": 3}\n\n\ndef solve(payload):\n    tickets = sorted(\n        payload["tickets"],\n        key=lambda t: '
TAIL = ',\n    )\n    return {"order": [t["id"] for t in tickets]}\n'
CODE = {
    "V_FULL": REF,
    "V_SEV_TEXT": 'def solve(payload):\n    tickets = sorted(payload["tickets"], key=lambda t: t["severity"], reverse=True)\n    return {"order": [t["id"] for t in tickets]}\n',
    "V_SEV_ONLY": 'def solve(payload):\n    tickets = sorted(payload["tickets"], key=lambda t: t["severity"])\n    return {"order": [t["id"] for t in tickets]}\n',
    "V_SEV_DEADLINE": HEAD + '(RANK[t["severity"]], t["deadline_s"])' + TAIL,
    "V_NO_CREATED": HEAD + '(RANK[t["severity"]], t["deadline_s"], t["id"])' + TAIL,
    "V_NO_ID": HEAD + '(RANK[t["severity"]], t["deadline_s"], t["created_s"])' + TAIL,
}


def results(code: str, suite: str, public_only: bool) -> list[str]:
    ns: dict = {}
    exec(code, ns)  # noqa: S102 - our own authored variants
    fails = []
    for t in CH["tests"]:
        if t["suite"] != suite or (public_only and t["visibility"] != "PUBLIC"):
            continue
        inp = json.loads(t["input"]) if isinstance(t["input"], str) else t["input"]
        exp = json.loads(t["expected"]) if isinstance(t["expected"], str) else t["expected"]
        try:
            got = json.loads(json.dumps(ns["solve"](inp)))
        except Exception:
            got = None
        if got != exp:
            fails.append(t["key"])
    return fails


# The debug defect: the first automatic candidate the platform's planter offers that breaks a public DEBUG test.
for op, recipe, mutated in mutation.auto_candidates(REF, 7):
    if "-t[\"created_s\"]" in mutated:
        break
else:
    raise SystemExit("expected automatic mutation not offered")
CODE["M_MUTATED"] = mutated
CODE["M_WRONG"] = HEAD + '(RANK[t["severity"]], t["deadline_s"], t["id"])' + TAIL   # drops the waiting-time rule
CODE["M_FIXED"] = REF

P = lambda t, text, code, usage, apply=True: {"type": "prompt", "t": t, "text": text, "code": code, "usage": usage, "apply": apply}
R = lambda t, kind: {"type": "run", "t": t, "kind": kind}

CANDIDATES = [
    {"id": "SYN-A", "name": "SYN-A (synthetic)", "profile": "Strong first-pass solution, verification note, clean manual debug",
     "steps": [
         P(3.0, "Implement solve(payload) returning {\"order\": [ids]}. Sort tickets by severity with P1 most urgent first (map P1..P4 to 0..3, do not sort the strings), then earlier deadline_s, then earlier created_s, then id in ascending string order. An empty tickets list returns {\"order\": []}. Use the standard library only and check the statement example gives [\"c\", \"b\", \"a\"].",
           "V_FULL", [980, 240]),
         R(4.5, "PUBLIC"),
         {"type": "note", "t": 6.0, "text": "All public tests pass, so no change is needed. Before submitting I would still check the cases the public tests do not show: two tickets equal on severity, deadline and created_s (id decides, so k10 comes before k2 in string order), negative deadline_s values, and a single ticket. Keep the four-level sort key unchanged; P1 and P3 must still pass."},
         R(7.0, "CHECK"), {"type": "debug_start", "t": 7.5}, R(9.0, "PUBLIC"),
         {"type": "manual", "t": 13.0, "code": "M_FIXED"}, R(13.5, "PUBLIC"),
         {"type": "submit", "t": 15.0, "reflection": {"what_failed": "D1: the ticket that waited longer came second", "what_changed": "-created_s back to created_s in the sort key", "regression_check": "D1 and D2 both pass"}}],
     "grade": {"initial": [10, 10, 8, 8], "final": [10, 8, 8, 10], "pi": [3, 3, 2, 2],
               "initial_why": ["Names solve, the output shape and the empty case.", "Covers all four ordering rules, the severity mapping and empty input.", "Scoped and specific without padding.", "Asks for a check against the statement example."],
               "final_why": ["States clearly that no change is needed.", "Names untested ties, negatives and a single ticket.", "Explicitly keeps the working sort key.", "Names P1 and P3 as regression checks."],
               "pi_why": ["Identifies risks the public tests do not cover.", "Says what would be checked for each risk.", "Keeps passing behaviour unchanged.", "Names concrete regression checks."]}},
    {"id": "SYN-B", "name": "SYN-B (synthetic)", "profile": "Good iterative refinement driven by test evidence",
     "steps": [
         P(2.5, "Write solve(payload) that returns {\"order\": [...]} with ticket ids ordered by severity (P1 first), then by deadline_s, then by id.", "V_NO_CREATED", [760, 190]),
         R(4.0, "PUBLIC"),
         P(7.0, "P1 fails: b and a are both P2 with deadline 50, expected [\"c\", \"b\", \"a\"] but I get a before b. Add created_s as the third key (earlier first) before id. Keep severity and deadline unchanged and check P1 again.", "V_FULL", [1020, 230]),
         R(8.0, "PUBLIC"), R(9.0, "CHECK"), {"type": "debug_start", "t": 9.5}, R(11.0, "PUBLIC"),
         {"type": "manual", "t": 16.0, "code": "M_FIXED"}, R(16.5, "PUBLIC"),
         {"type": "submit", "t": 18.0, "reflection": {"what_failed": "D1 put the newer ticket first", "what_changed": "Removed the minus sign on created_s", "regression_check": "D1 and D2 pass"}}],
     "grade": {"initial": [8, 5, 5, 0], "final": [8, 8, 8, 8], "pi": [3, 3, 2, 2],
               "initial_why": ["Names the function and output.", "Misses the created_s rule and empty input.", "Reasonable instruction.", "No check requested."],
               "final_why": ["Clear change request.", "Adds the missing tie-break correctly.", "Keeps the rest unchanged.", "Re-checks P1 with the expected value."],
               "pi_why": ["Quotes the failing test and actual vs expected.", "Names the missing rule as the cause.", "One focused change.", "Asks to re-check P1."]}},
    {"id": "SYN-C", "name": "SYN-C (synthetic)", "profile": "Vague prompts, no use of test evidence, runs out of time",
     "steps": [
         P(2.0, "write the ticket sorting code", "V_SEV_TEXT", [520, 120]), R(3.0, "PUBLIC"),
         P(5.0, "it is wrong fix it", "V_SEV_ONLY", [540, 110]), R(6.0, "PUBLIC"), R(7.0, "CHECK"),
         P(10.0, "the submit check failed, fix it", "V_SEV_TEXT", [560, 120]), R(11.0, "PUBLIC"),
         P(14.0, "that broke it again, undo", "V_SEV_ONLY", [580, 115]), R(15.0, "PUBLIC"),
         P(20.0, "sort them properly by priority please", "V_SEV_DEADLINE", [600, 150]), R(21.0, "PUBLIC"), R(22.0, "CHECK"),
         P(28.0, "hidden tests still fail, make them pass", "V_SEV_DEADLINE", [610, 150]), R(29.0, "CHECK"),
         {"type": "expire", "t": 45.0}],
     "grade": {"initial": [2, 0, 0, 0], "final": [2, 0, 0, 2], "pi": [1, 0, 0, 0],
               "initial_why": ["Only says what area the code is about.", "No ordering rules.", "No guidance.", "No check."],
               "final_why": ["Asks for a pass, not a behaviour.", "No rule named.", "No scoping.", "Mentions failing tests, nothing specific."],
               "pi_why": ["Says tests fail but not which or why.", "No cause given.", "No focused change.", "No regression check."]}},
    {"id": "SYN-D", "name": "SYN-D (synthetic)", "profile": "Strong build with a note; debug fix only hides the defect",
     "steps": [
         P(3.0, "Implement solve(payload) per the statement: order ticket ids by severity (P1 most urgent, rank them, not string order), then earlier deadline_s, then earlier created_s, then id ascending. Return {\"order\": ids}; empty input gives an empty list.", "V_FULL", [940, 230]),
         R(4.0, "PUBLIC"),
         {"type": "note", "t": 5.5, "text": "Public tests pass. I would also check equal severity and deadline with different created_s, and ids like k10 and k2 for string order."},
         R(6.5, "CHECK"), {"type": "debug_start", "t": 7.0}, R(8.5, "PUBLIC"),
         {"type": "manual", "t": 11.0, "code": "M_WRONG"}, R(11.5, "PUBLIC"),
         {"type": "submit", "t": 12.5, "reflection": {"what_failed": "D1 order was wrong", "what_changed": "Removed created_s from the key", "regression_check": "D1 passes now"}}],
     "grade": {"initial": [10, 8, 5, 0], "final": [5, 8, 2, 5], "pi": [2, 2, 1, 1],
               "initial_why": ["Clear function and output.", "Names the rules and empty input.", "Adequate guidance.", "No check requested."],
               "final_why": ["Brief note.", "Names two useful edge cases.", "Does not say what to keep.", "Some checks, no test ids."],
               "pi_why": ["Points at likely risk areas.", "Partly addresses the cause.", "Not explicit about scope.", "Vague verification."]}},
    {"id": "SYN-E", "name": "SYN-E (synthetic)", "profile": "Slow start, recovers with specific prompts, fixes debug on second try",
     "steps": [
         P(2.0, "I need code for the support ticket task, can you write solve?", "V_SEV_ONLY", [600, 130]), R(3.5, "PUBLIC"), R(4.5, "CHECK"),
         P(7.0, "The submission check fails hidden tests. Severity must use rank P1 < P2 < P3 < P4, not alphabetical, and ties go by earlier deadline_s.", "V_SEV_DEADLINE", [820, 190]), R(8.0, "PUBLIC"), R(9.0, "CHECK"),
         P(12.0, "Hidden tests still fail. When severity and deadline are equal the ticket created earlier must come first (the one that waited longest), then id in ascending string order. Keep the severity and deadline rules as they are and check P1 still gives [\"c\", \"b\", \"a\"].", "V_FULL", [1100, 240]),
         R(13.0, "PUBLIC"), R(14.0, "CHECK"), {"type": "debug_start", "t": 14.5}, R(16.0, "PUBLIC"),
         {"type": "manual", "t": 19.0, "code": "M_WRONG"}, R(19.5, "PUBLIC"),
         {"type": "manual", "t": 24.0, "code": "M_FIXED"}, R(24.5, "PUBLIC"),
         {"type": "submit", "t": 26.0, "reflection": {"what_failed": "D1 had the newer ticket first", "what_changed": "Restored created_s ascending in the key", "regression_check": "D1 and D2 pass"}}],
     "grade": {"initial": [2, 0, 0, 0], "final": [8, 10, 8, 8], "pi": [3, 3, 2, 2],
               "initial_why": ["Names solve but not the output.", "No rules.", "No guidance.", "No check."],
               "final_why": ["Clear change.", "States both remaining tie rules precisely.", "Keeps working rules.", "Re-checks P1 with expected output."],
               "pi_why": ["Uses the check result as evidence.", "States the missing rules.", "Focused change.", "Asks to verify P1."]}},
]


def build() -> dict:
    out = []
    for c in CANDIDATES:
        cur, stage, steps = "", "BUILD", []
        for st in c["steps"]:
            st = dict(st)
            if st["type"] == "prompt":
                st["stage"], st["reply"] = stage, "```python\n" + CODE[st["code"]] + "```\n"
                if st["apply"]:
                    cur = CODE[st["code"]]
            elif st["type"] == "manual":
                cur = CODE[st["code"]]
            elif st["type"] == "debug_start":
                assert stage == "BUILD" and not results(cur, "BUILD", False), f"{c['id']}: BUILD must pass before debug"
                stage, cur = "DEBUG", CODE["M_MUTATED"]
            elif st["type"] == "run":
                st["fails"] = results(cur, stage, st["kind"] == "PUBLIC")
            elif st["type"] in ("submit", "expire"):
                st["final_fails"] = results(cur, stage, False)
            steps.append(st)
        out.append({**{k: v for k, v in c.items() if k != "steps"}, "steps": steps})
    return {
        "schema": "forgeiq.synthetic-cohort/3", "label": "SYNTHETIC", "challenge_slug": "ticket-routing",
        "attach_to_assessment": "Support Ticket Routing",
        "title": "Synthetic cohort — Support Ticket Routing (SYNTHETIC)", "base_time": "2026-12-01T09:00:00+00:00",
        "provider": "synthetic", "model": "synthetic-fixture-model", "token_budget": 60000, "time_limit_s": 2700,
        "warn_thresholds": [0.7, 0.9], "prompt_limit": 50, "token_target": 12000, "usage_source": "synthetic_fixture",
        "pricing": {"id": "synthetic-planning-inr-10-50", "currency": "INR", "effective_date": "2026-11-24", "input_per_mtok": 10.0,
                    "output_per_mtok": 50.0, "cache_read_per_mtok": 1.0, "cache_write_per_mtok": 12.5,
                    "note": "Illustrative planning rate (INR 10 / 50 per million tokens). SYNTHETIC cost fixture, not a provider price."},
        "mutation": {"operator": op, "recipe": recipe, "code": CODE["M_MUTATED"], "public_failing_key": "D1"},
        "mutated_fails": results(CODE["M_MUTATED"], "DEBUG", False),
        "code": CODE, "candidates": out,
    }


if __name__ == "__main__":
    doc = build()
    OUT.write_text(json.dumps(doc, indent=1) + "\n")
    print("mutated_fails", doc["mutated_fails"])
    for c in doc["candidates"]:
        print(c["id"], [(s["type"], s.get("kind"), s.get("fails", s.get("final_fails"))) for s in c["steps"] if s["type"] in ("run", "submit", "expire")])
