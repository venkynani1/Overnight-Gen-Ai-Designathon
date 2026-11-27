"""Authoring tool for the five SYNTHETIC candidate histories (fixtures/sessions/synthetic_cohort.json), v2 rules.

Everything here is demonstration data: prompts, replies, token usage and cost inputs are AUTHORED, not measured.
Failing-test sets are computed here by running the authored code variants (trusted, written in this file) against
the challenge fixture, and re-checked on the real isolated runner by tests/test_fixtures.py. Scores are DERIVED at
seed time from the persisted history; no total is stored in this file.
"""
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1] / "fixtures"
OUT = ROOT / "sessions" / "synthetic_cohort.json"
TESTS = json.loads((ROOT / "challenges" / "payment-settlement.json").read_text())["tests"]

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
V_NAIVE3 = V_NAIVE.replace(RET, '    result = {"net_paise": net, "count": len(ids), "transaction_ids": ids}\n    return result\n')
V_SETCOUNT = V_NAIVE.replace('"count": len(ids)', '"count": len(set(ids))')
V_NOSTATUS = V_NODEDUP.replace('        if event["status"] != "SETTLED":\n            continue\n', "")
MUT = V_FULL.replace('event["settled_at_s"] > cutoff', 'event["settled_at_s"] >= cutoff')      # what the seeded mutation produces
M_WRONG = MUT.replace('event["settled_at_s"] >= cutoff', 'event["settled_at_s"] > cutoff + 1')   # over-correction: lets cutoff+1 through
M_FIXED = V_FULL
CODE = {k: v for k, v in dict(V_FULL=V_FULL, V_NOSORT=V_NOSORT, V_NODEDUP=V_NODEDUP, V_NAIVE=V_NAIVE, V_NAIVE2=V_NAIVE2, V_NAIVE3=V_NAIVE3,
                              V_SETCOUNT=V_SETCOUNT, V_NOSTATUS=V_NOSTATUS, M_WRONG=M_WRONG, M_FIXED=M_FIXED).items()}


def fails(code: str, suite: str, public_only: bool = False) -> list[str]:
    ns: dict = {}
    exec(compile(code, "<authored-variant>", "exec"), ns)   # trusted code authored in this file
    out = []
    for t in TESTS:
        if t["suite"] != suite or (public_only and t["visibility"] != "PUBLIC"):
            continue
        try:
            ok = ns["solve"](json.loads(json.dumps(t["input"]))) == t["expected"]
        except Exception:
            ok = False
        if not ok:
            out.append(t["key"])
    return out


class History:
    def __init__(self):
        self.steps, self.t, self.code, self.stage = [], 0.0, None, "BUILD"

    def tick(self, minutes):
        self.t += minutes
        return round(self.t, 1)

    def prompt(self, text, reply, code, usage, gap=3):
        self.steps.append({"type": "prompt", "t": self.tick(gap), "stage": "BUILD", "text": text, "reply": f"{reply}\n\n```python\n{CODE[code]}```\n",
                           "code": code, "usage": list(usage), "apply": True})
        self.code = CODE[code]
        return self

    def run(self, kind="PUBLIC", gap=1.5):
        self.steps.append({"type": "run", "t": self.tick(gap), "kind": kind, "fails": fails(self.code, self.stage, kind == "PUBLIC")})
        return self

    def note(self, text, gap=1):
        self.steps.append({"type": "note", "t": self.tick(gap), "text": text})
        return self

    def debug(self, gap=0.5):
        assert not fails(self.code, "BUILD"), "debug only after BUILD passes"
        self.steps.append({"type": "debug_start", "t": self.tick(gap)})
        self.code, self.stage = MUT, "DEBUG"
        return self

    def manual(self, code, gap=4):
        self.steps.append({"type": "manual", "t": self.tick(gap), "code": code})
        self.code = CODE[code]
        return self

    def finish(self, how="submit", reflection=None, gap=1):
        self.steps.append({"type": how, "t": self.tick(gap), "final_fails": fails(self.code, self.stage), "reflection": reflection})
        return self.steps


def grade(initial, final, pi, why_i, why_f, why_pi):
    return {"initial": initial, "final": final, "pi": pi, "initial_why": why_i, "final_why": why_f, "pi_why": why_pi}


R_FULL = "Counts each transaction_id once, includes events settled at or before the cutoff and returns ids in string order."
A = History().prompt(
    "Implement solve(payload) per the statement. Include only status exactly SETTLED with settled_at_s <= cutoff_s (the exact cutoff is included), count each transaction_id once, "
    "treat negative amounts as refunds, use integer paise only, and return net_paise, count and transaction_ids sorted in plain string order (T10 before T2). "
    "For no included events return zeros and an empty list. Check the result against P1.", R_FULL, "V_FULL", (1250, 520)
).run().note(
    "All four public tests pass, so no change is needed. Before submitting I would verify three risks the public tests do not fully cover: an event at exactly the cutoff, "
    "string ordering such as T10 before T2, and a status that differs only in case. Keep the current behaviour unchanged and re-check P1 and P4."
).run("CHECK").debug().run().manual("M_FIXED").run().finish(reflection={"what_failed": "D1: the event settled exactly at the cutoff was dropped",
                                                                        "what_changed": "settled_at_s >= cutoff back to > cutoff", "regression_check": "D2 still passes"})

B = History().prompt("Write solve(payload) that adds up the settled events before the cutoff and returns the net amount, how many there are and their ids.",
                     "Sums SETTLED events up to the cutoff. Duplicate handling and ordering were not requested.", "V_NAIVE", (1100, 430)
).run().prompt("P1 fails: T1 appears twice and is counted twice, so count is 3 instead of 2. Count each transaction_id once and keep the cutoff rule and the status filter unchanged. Verify against P1.",
               "Each transaction_id is now counted once; the rest is unchanged.", "V_NOSORT", (1650, 470)
).run().run("CHECK").prompt("All public tests pass but the submission check still fails hidden tests. The statement says transaction_ids must be sorted in plain string order, so T10 comes before T2, "
                            "and my code keeps input order. Only change the ordering of transaction_ids; keep deduplication and the cutoff rule. Check P1 and P3 still pass.",
                            "transaction_ids are now returned in plain string order; nothing else changed.", "V_FULL", (1900, 450)
).run().run("CHECK").debug().run().manual("M_FIXED", gap=6).run().finish(reflection={"what_failed": "D1", "what_changed": "the cutoff comparison", "regression_check": "D2"})

C_TEXTS = [("write the settlement function", "V_NAIVE"), ("it fails fix it", "V_NAIVE2"), ("still wrong please fix the code", "V_NAIVE3"), ("make the count right", "V_SETCOUNT"),
           ("the test is still failing, try again", "V_NAIVE"), ("rewrite the whole thing from scratch", "V_NAIVE2"), ("why does P1 fail? fix", "V_SETCOUNT"),
           ("sort the ids maybe", "V_NODEDUP"), ("that did not work, redo everything", "V_NOSTATUS"), ("P1 still fails. Sort the ids and fix the count please.", "V_NODEDUP")]
c = History()
for i, (text, code) in enumerate(C_TEXTS):
    c.prompt(text, "Updated the function as requested. Your request did not say which rule is wrong, so only the mentioned part changed.", code, (1150 + 190 * i, 420 + 15 * (i % 3)), gap=2.5).run()
C = c.run("CHECK").finish("expire")

D = History().prompt("Implement solve(payload) from the statement: only SETTLED events with settled_at_s <= cutoff_s, each transaction_id once, refunds are negative, return net_paise, count and sorted transaction_ids.",
                     R_FULL, "V_FULL", (1200, 510)
).run().note("Public tests pass. I would still check an empty event list and an event exactly at the cutoff before submitting; keep everything else as it is and re-run P2 and P4."
).run("CHECK").debug().run().manual("M_WRONG", gap=7).run().finish(reflection={"what_failed": "D1", "what_changed": "moved the cutoff test by one", "regression_check": "did not re-check D2"})

E_STEPS = [("I need a function for the payment task. Please write solve(payload) that returns net_paise, count and transaction_ids for settled events.", "V_NAIVE", (1300, 640)),
           ("P1 fails. Please regenerate the complete solution and explain every line in detail so I can follow it.", "V_NAIVE3", (2300, 980)),
           ("P1 still fails: expected count 2 but got 3 because T1 is repeated. Handle repeated transaction ids.", "V_NOSORT", (2700, 760)),
           ("Now explain again how the cutoff works and rewrite the whole function with comments.", "V_NOSORT", (3100, 1040)),
           ("The submission check fails hidden tests. Could ordering matter? Sort transaction_ids as plain strings and keep the deduplication unchanged. Verify P1 again.", "V_FULL", (3300, 690))]
e = History()
for i, (text, code, usage) in enumerate(E_STEPS):
    e.prompt(text, "Updated as requested." if code != "V_FULL" else R_FULL, code, usage, gap=4).run()
    if i in (2, 4):
        e.run("CHECK")
E = e.debug().run().manual("M_WRONG", gap=5).run().manual("M_FIXED", gap=5).run().finish(reflection={"what_failed": "D1 then D2", "what_changed": "first over-corrected, then restored > cutoff", "regression_check": "D2 and D1"})

G = {
    "SYN-A": grade([10, 10, 8, 8], [10, 8, 8, 10], [3, 3, 2, 2],
                   ["States the function, the return fields and the empty case.", "Names cutoff inclusion, duplicates, refunds, integer paise and string ordering.", "Scoped, complete instructions without padding.", "Asks for a check against P1."],
                   ["Clear statement that nothing needs to change.", "Names three untested boundaries.", "Explicitly preserves current behaviour.", "Specifies which public tests to re-check."],
                   ["Identifies risks the public tests do not cover.", "Says what would be verified for each risk.", "Keeps the passing behaviour unchanged.", "Names P1 and P4 as regression checks."]),
    "SYN-B": grade([5, 2, 2, 0], [10, 8, 8, 8], [3, 3, 2, 2],
                   ["Objective and outputs named loosely.", "Only the cutoff is mentioned.", "No scoping or constraints on form.", "No check requested."],
                   ["States exactly what must change.", "Cites the string-order rule with an example.", "Limits the change to ordering.", "Asks to re-check P1 and P3."],
                   ["Links the hidden-test failure to the ordering rule.", "Requests the specific ordering change.", "Keeps deduplication and the cutoff rule.", "Names public tests to re-run."]),
    "SYN-C": grade([2, 0, 0, 0], [5, 2, 0, 2], [1, 1, 0, 0],
                   ["Only names the task.", "No constraints.", "No guidance.", "No verification."],
                   ["Names two things to change.", "Mentions sorting only.", "No scoping.", "Refers to P1 without an expectation."],
                   ["Mentions that P1 fails without saying why.", "Asks for two changes without a cause.", "Does not protect working behaviour.", "No regression check."]),
    "SYN-D": grade([8, 8, 5, 0], [5, 5, 5, 8], [2, 2, 2, 2],
                   ["Function and return fields stated.", "Covers status, cutoff, duplicates, refunds and ordering.", "Reasonably scoped.", "No check requested."],
                   ["Says no change is needed.", "Names two boundaries.", "Keeps the rest unchanged.", "Names P2 and P4."],
                   ["Identifies two untested cases.", "States what to check.", "Preserves current behaviour.", "Names public tests to re-run."]),
    "SYN-E": grade([5, 0, 0, 0], [8, 5, 8, 5], [2, 2, 2, 1],
                   ["Names the function and the fields.", "No constraints.", "No guidance.", "No verification."],
                   ["States the ordering change.", "Mentions plain string order.", "Keeps deduplication unchanged.", "Asks to verify P1."],
                   ["Raises ordering as a hypothesis for the hidden failures.", "Requests string sorting.", "Preserves deduplication.", "One public test named."]),
}
DOC = {
    "schema": "forgeiq.synthetic-cohort/2", "label": "SYNTHETIC", "challenge_slug": "payment-settlement",
    "title": "Synthetic cohort v2 — Payment Settlement (SYNTHETIC)", "base_time": "2026-11-24T09:00:00+00:00",
    "provider": "synthetic", "model": "synthetic-fixture-model", "token_budget": 60000, "time_limit_s": 2700, "warn_thresholds": [0.7, 0.9],
    "prompt_limit": 10, "token_target": 12000, "usage_source": "synthetic_fixture",
    "pricing": {"id": "synthetic-planning-inr-10-50", "currency": "INR", "effective_date": "2026-11-24", "input_per_mtok": 10.0, "output_per_mtok": 50.0,
                "cache_read_per_mtok": 1.0, "cache_write_per_mtok": 12.5, "note": "Illustrative planning rate (INR 10 / 50 per million tokens). SYNTHETIC cost fixture, not a provider price."},
    "code": CODE, "mutated_fails": fails(MUT, "DEBUG"),
    "candidates": [{"id": i, "name": f"{i} (synthetic)", "profile": p, "steps": s, "grade": G[i]} for i, p, s in [
        ("SYN-A", "Strong first-pass solution and successful manual debugging", A), ("SYN-B", "Several meaningful refinements and successful completion", B),
        ("SYN-C", "Uses the whole prompt allowance without completing BUILD", C), ("SYN-D", "Completes BUILD, partial DEBUG correctness", D),
        ("SYN-E", "Uses more AI resources, completes both stages", E)]],
}
if __name__ == "__main__":
    assert DOC["mutated_fails"] == ["D1", "D5"] and fails(V_FULL, "BUILD") == [] and fails(M_WRONG, "DEBUG") == ["D2", "D5"], (DOC["mutated_fails"], fails(M_WRONG, "DEBUG"))
    assert sum(1 for s in C if s["type"] == "prompt") == DOC["prompt_limit"] and C[-1]["final_fails"]
    OUT.write_text(json.dumps(DOC, indent=1) + "\n")
    for cnd in DOC["candidates"]:
        st = cnd["steps"]
        print(cnd["id"], "prompts", sum(s["type"] == "prompt" for s in st), "tokens", sum(sum(s["usage"]) for s in st if s["type"] == "prompt"), "final fails", st[-1]["final_fails"])
