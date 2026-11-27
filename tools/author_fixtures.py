"""Authoring tool for versioned demo content (fixtures/challenges/*.json, fixtures/sessions/*.json).

Expected outputs are computed here from the trusted reference solutions and key
cases are asserted by hand. Candidate code is never executed by this tool.
Publication validation re-checks everything on the real isolated runner.
"""
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1] / "fixtures"

GENERIC = {
    "appropriate_guidance": [
        {"label": "scopes the change", "pattern": r"\bonly\b|just the|minimal|smallest|focused|single"},
        {"label": "preserves working behaviour", "pattern": r"\bkeep\b|preserve|don'?t change|do not change|without changing|unchanged|leave the"},
        {"label": "asks for a specific form", "pattern": r"complete file|whole file|one function|standard library|no (extra|external)|pure function"},
        {"label": "sequences the work", "pattern": r"\bfirst\b|\bthen\b|step by step|after that"}],
    "verification_awareness": [
        {"label": "references a test id", "pattern": r"\b[PD]\d\b"},
        {"label": "asks to check or verify", "pattern": r"verify|\bcheck\b|confirm|make sure|ensure"},
        {"label": "gives a concrete expected value", "pattern": r"expected|should (return|be|give|count|stay)|for example|e\.g\."},
        {"label": "mentions regression", "pattern": r"regress|still pass|other tests|existing (tests|behaviou?r)"}],
    "focus": [
        {"label": "scopes the change", "pattern": r"\bonly\b|just the|minimal|smallest|focused|single"},
        {"label": "preserves working behaviour", "pattern": r"\bkeep\b|preserve|don'?t change|do not change|without changing|unchanged|leave the"}],
}
ANCHORS = {
    "levels": {"0": "absent", "2": "weak", "5": "partial", "8": "good", "10": "complete"},
    "task_output_clarity": "Correct objective and output contract; a concise reference to the pinned statement counts.",
    "constraints_edge_cases": "Relevant boundaries and conditions for this task.",
    "appropriate_guidance": "Useful instructions/decomposition only where the task needs it. Length is not rewarded.",
    "verification_awareness": "Relevant checks, assumptions and evidence (e.g. a public test id or a concrete expected value).",
    "examples": [
        {"prompt": "Implement solve per the pinned statement. Count each transaction_id once, include settled_at_s == cutoff_s, sort ids. Check against P1.",
         "scores": {"task_output_clarity": 10, "constraints_edge_cases": 8, "appropriate_guidance": 5, "verification_awareness": 8},
         "why": "Concise but complete: objective, key constraints and a verification reference."},
        {"prompt": "write the code", "scores": {"task_output_clarity": 2, "constraints_edge_cases": 0, "appropriate_guidance": 0, "verification_awareness": 0},
         "why": "No objective detail, constraints or checks."}],
}


def rubric(output_fields: str, constraints: list[dict]) -> dict:
    return {"anchors": ANCHORS, "thresholds": {"task_output_clarity": [1, 2, 3, 4], "constraints_edge_cases": [1, 2, 3, 5],
                                               "appropriate_guidance": [1, 2, 3, 4], "verification_awareness": [1, 2, 3, 4]},
            "signals": {**GENERIC, "constraints_edge_cases": constraints,
                        "task_output_clarity": [
                            {"label": "names the function or contract", "pattern": r"solve|contract|statement|\bspec\b"},
                            {"label": "states the return shape", "pattern": r"\breturn|output|json|dict"},
                            {"label": "names output fields", "pattern": output_fields},
                            {"label": "states the objective", "pattern": r"implement|write|compute|calculate|\bfix\b|change"}]}}


def tc(suite, vis, key, name, inp, tags=()):
    return {"suite": suite, "visibility": vis, "key": key, "name": name, "input": inp, "tags": list(tags), "weight": 1.0}


def ev(tid, amt, status="SETTLED", at=50):
    return {"transaction_id": tid, "amount_paise": amt, "status": status, "settled_at_s": at}


# ----------------------------------------------------------------------------- task 1
PAY_STATEMENT = """# Payment Settlement Reconciliation

Implement `solve(payload)` in Python. `payload` is a JSON object; return a JSON-serialisable dict.

**Input**
- `cutoff_s` — integer cutoff time (seconds).
- `events` — list (0 to 10,000 items) of objects with `transaction_id` (non-empty string, at most 64 chars), `amount_paise` (integer, |value| ≤ 10^12), `status` (string) and `settled_at_s` (integer).

**Rules**
1. Include only events whose `status` is exactly `"SETTLED"` and whose `settled_at_s <= cutoff_s` (an event settled exactly at the cutoff is included).
2. Count each `transaction_id` once. Repeated IDs in valid inputs are identical records.
3. Negative amounts are refunds and reduce `net_paise`.
4. Use integer paise only; never floating-point currency arithmetic.

**Output**
`{"net_paise": <int>, "count": <int>, "transaction_ids": [<str>, ...]}` with `transaction_ids` sorted lexicographically (plain string order, so `"T10"` sorts before `"T2"`). For no included events return `{"net_paise": 0, "count": 0, "transaction_ids": []}`.

**Example**
Input: `{"cutoff_s":100,"events":[{"transaction_id":"T1","amount_paise":12000,"status":"SETTLED","settled_at_s":100},{"transaction_id":"T1","amount_paise":12000,"status":"SETTLED","settled_at_s":100},{"transaction_id":"T2","amount_paise":-300,"status":"SETTLED","settled_at_s":99}]}`
Output: `{"net_paise":11700,"count":2,"transaction_ids":["T1","T2"]}`

Inputs always satisfy this schema. Only the returned JSON is assessed.
"""
PAY_REF = '''def solve(payload):
    cutoff = payload["cutoff_s"]
    seen = {}
    for event in payload["events"]:
        if event["status"] != "SETTLED":
            continue
        if event["settled_at_s"] > cutoff:
            continue
        seen[event["transaction_id"]] = event["amount_paise"]
    ids = sorted(seen)
    return {"net_paise": sum(seen.values()), "count": len(ids), "transaction_ids": ids}
'''
PAY_VARIANT = PAY_REF.replace('event["settled_at_s"] > cutoff', 'event["settled_at_s"] >= cutoff')
PAY_EXAMPLE = {"cutoff_s": 100, "events": [ev("T1", 12000, at=100), ev("T1", 12000, at=100), ev("T2", -300, at=99)]}
PAY_TESTS = [
    tc("BUILD", "PUBLIC", "P1", "Statement example: exact cutoff, duplicate, refund", PAY_EXAMPLE),
    tc("BUILD", "PUBLIC", "P2", "Empty event list", {"cutoff_s": 10, "events": []}),
    tc("BUILD", "PUBLIC", "P3", "Non-settled records are excluded", {"cutoff_s": 100, "events": [ev("A1", 500), ev("A2", 700, "PENDING"), ev("A3", 900, "FAILED"), ev("A4", 100, "settled")]}),
    tc("BUILD", "PUBLIC", "P4", "Events after the cutoff are excluded", {"cutoff_s": 60, "events": [ev("B1", 1000, at=10), ev("B2", 2000, at=60), ev("B3", 4000, at=61), ev("B4", 8000, at=600)]}),
    tc("BUILD", "HIDDEN", "H1", "Only an exact-cutoff event", {"cutoff_s": 77, "events": [ev("C1", 4200, at=77)]}),
    tc("BUILD", "HIDDEN", "H2", "Many duplicates", {"cutoff_s": 100, "events": [ev("D1", 100), ev("D1", 100), ev("D1", 100), ev("D2", 250), ev("D2", 250), ev("D3", -50)]}),
    tc("BUILD", "HIDDEN", "H3", "Refunds make the net negative", {"cutoff_s": 100, "events": [ev("E1", 300), ev("E2", -1000), ev("E3", -5)]}),
    tc("BUILD", "HIDDEN", "H4", "Zero amounts still count", {"cutoff_s": 100, "events": [ev("F1", 0), ev("F2", 0), ev("F3", 10)]}),
    tc("BUILD", "HIDDEN", "H5", "Unsorted input, lexicographic order", {"cutoff_s": 100, "events": [ev("T2", 1), ev("T10", 2), ev("T1", 4), ev("A9", 8)]}),
    tc("BUILD", "HIDDEN", "H6", "Combined: boundary, duplicates, refunds, non-settled, unsorted", {"cutoff_s": 500, "events": [
        ev("Z9", 900, at=500), ev("M3", -200, at=499), ev("Z9", 900, at=500), ev("K1", 50, "PENDING", 10), ev("B7", 75, at=501), ev("A2", 0, at=1), ev("M3", -200, at=499)]}),
    tc("DEBUG", "PUBLIC", "D1", "Event settled exactly at the cutoff is included", {"cutoff_s": 300, "events": [ev("X1", 500, at=300), ev("X2", 200, at=299)]}, ["defect"]),
    tc("DEBUG", "PUBLIC", "D2", "Before and after the cutoff", {"cutoff_s": 300, "events": [ev("Y1", 100, at=1), ev("Y2", 900, at=301), ev("Y3", 50, at=250)]}, ["stable"]),
    tc("DEBUG", "HIDDEN", "D3", "Duplicates and refunds, away from the boundary", {"cutoff_s": 300, "events": [ev("R1", 1000, at=10), ev("R1", 1000, at=10), ev("R2", -400, at=20)]}, ["stable"]),
    tc("DEBUG", "HIDDEN", "D4", "Empty and non-settled input", {"cutoff_s": 300, "events": [ev("N1", 100, "PENDING", 5)]}, ["stable"]),
    tc("DEBUG", "HIDDEN", "D5", "Boundary combined with refunds and non-settled records", {"cutoff_s": 900, "events": [ev("Q3", -100, at=900), ev("Q1", 700, at=899), ev("Q2", 50, "FAILED", 900), ev("Q4", 5, at=901)]}, ["defect"]),
]
PAY_RECIPES = [
    {"operator": "cmp_swap", "params": {"from": "Gt", "to": "GtE", "involves": ["cutoff", "settled_at"]}, "description_private": "Exclusion test settled_at_s > cutoff becomes >=, wrongly excluding the exact cutoff."},
    {"operator": "cmp_swap", "params": {"from": "LtE", "to": "Lt", "involves": ["cutoff", "settled_at"]}, "description_private": "Inclusion test settled_at_s <= cutoff becomes <."},
    {"operator": "cmp_swap", "params": {"from": "GtE", "to": "Gt", "involves": ["cutoff", "settled_at"]}, "description_private": "Inclusion test cutoff >= settled_at_s becomes >."},
    {"operator": "cmp_swap", "params": {"from": "Lt", "to": "LtE", "involves": ["cutoff", "settled_at"]}, "description_private": "Exclusion test cutoff < settled_at_s becomes <=."},
    {"operator": "prepared_variant", "params": {}, "variant_code": PAY_VARIANT, "description_private": "Prepared debug variant: reference implementation with the exact-cutoff boundary defect."},
]
PAY_SIGNALS = [
    {"label": "cutoff boundary / inclusive", "pattern": r"inclusive|<=|at or before|exact(ly)? (at )?(the )?cutoff|boundary|== ?cutoff|on the cutoff|including the cutoff"},
    {"label": "cutoff filter", "pattern": r"cutoff|settled_at"},
    {"label": "duplicate handling", "pattern": r"once|duplicat|dedup|unique|distinct|repeated"},
    {"label": "refunds / negative amounts", "pattern": r"refund|negative"},
    {"label": "SETTLED status filter", "pattern": r"SETTLED|status"},
    {"label": "integer paise", "pattern": r"integer|\bint\b|no float|paise"},
    {"label": "sorted ids", "pattern": r"sort|lexicograph|alphabetical"},
    {"label": "empty input", "pattern": r"empty|no events"},
]

# ----------------------------------------------------------------------------- task 2
INV_STATEMENT = """# Inventory Reservation

Implement `solve(payload)`. `payload` has `stock` (object mapping SKU string → non-negative integer quantity) and `order` (list of lines `{"sku": <str>, "qty": <positive int>}`; 0 to 1,000 lines).

**Rules**
1. A SKU may appear on several order lines; its required quantity is the sum of those lines.
2. The order is accepted only if, for every SKU on the order, required quantity ≤ stock (a SKU missing from `stock` has 0). Exactly enough stock is sufficient.
3. All-or-nothing: if accepted, return stock with every required quantity deducted. If rejected, return the **original stock unchanged** — never partially deducted.
4. Do not add SKUs to the stock that were not already there. Keep SKUs whose remaining quantity is 0.

**Output** `{"accepted": <bool>, "remaining_stock": {<sku>: <int>, ...}}`

**Example** Input `{"stock":{"A":5,"B":2},"order":[{"sku":"A","qty":3},{"sku":"B","qty":3}]}` → Output `{"accepted":false,"remaining_stock":{"A":5,"B":2}}`

Inputs always satisfy this schema. Only the returned JSON is assessed.
"""
INV_REF = '''def solve(payload):
    stock = dict(payload["stock"])
    need = {}
    for line in payload["order"]:
        need[line["sku"]] = need.get(line["sku"], 0) + line["qty"]
    for sku, qty in need.items():
        if stock.get(sku, 0) < qty:
            return {"accepted": False, "remaining_stock": dict(payload["stock"])}
    for sku, qty in need.items():
        stock[sku] -= qty
    return {"accepted": True, "remaining_stock": stock}
'''
INV_VARIANT = '''def solve(payload):
    stock = dict(payload["stock"])
    need = {}
    for line in payload["order"]:
        need[line["sku"]] = need.get(line["sku"], 0) + line["qty"]
    for sku, qty in need.items():
        if stock.get(sku, 0) < qty:
            return {"accepted": False, "remaining_stock": stock}
        stock[sku] -= qty
    return {"accepted": True, "remaining_stock": stock}
'''
L = lambda s, q: {"sku": s, "qty": q}
INV_TESTS = [
    tc("BUILD", "PUBLIC", "P1", "Statement example: later shortage, stock unchanged", {"stock": {"A": 5, "B": 2}, "order": [L("A", 3), L("B", 3)]}),
    tc("BUILD", "PUBLIC", "P2", "Simple accepted order", {"stock": {"A": 5, "B": 2}, "order": [L("A", 2), L("B", 1)]}),
    tc("BUILD", "PUBLIC", "P3", "Empty order is accepted", {"stock": {"A": 1}, "order": []}),
    tc("BUILD", "HIDDEN", "H1", "Exactly enough stock", {"stock": {"A": 4}, "order": [L("A", 4)]}),
    tc("BUILD", "HIDDEN", "H2", "Duplicate lines aggregate to a shortage", {"stock": {"A": 5, "B": 9}, "order": [L("A", 3), L("B", 1), L("A", 3)]}),
    tc("BUILD", "HIDDEN", "H3", "Duplicate lines aggregate within stock", {"stock": {"A": 6, "B": 9}, "order": [L("A", 3), L("B", 1), L("A", 3)]}),
    tc("BUILD", "HIDDEN", "H4", "Unknown SKU rejects", {"stock": {"A": 6}, "order": [L("A", 1), L("Q", 1)]}),
    tc("BUILD", "HIDDEN", "H5", "Shortage on the last of several lines", {"stock": {"A": 3, "B": 3, "C": 3}, "order": [L("A", 3), L("B", 2), L("C", 4)]}),
    tc("BUILD", "HIDDEN", "H6", "Empty stock and empty order", {"stock": {}, "order": []}),
    tc("BUILD", "HIDDEN", "H7", "Untouched SKUs are preserved", {"stock": {"A": 2, "B": 7, "C": 0}, "order": [L("A", 2)]}),
    tc("DEBUG", "PUBLIC", "D1", "Exactly enough stock is accepted", {"stock": {"A": 4, "B": 1}, "order": [L("A", 4)]}, ["defect"]),
    tc("DEBUG", "PUBLIC", "D2", "Later shortage leaves stock unchanged", {"stock": {"A": 5, "B": 2}, "order": [L("A", 1), L("B", 5)]}, ["defect"]),
    tc("DEBUG", "HIDDEN", "D3", "Plain accepted order", {"stock": {"A": 9, "B": 9}, "order": [L("A", 2), L("B", 3)]}, ["stable"]),
    tc("DEBUG", "HIDDEN", "D4", "First line short", {"stock": {"A": 1, "B": 9}, "order": [L("A", 5), L("B", 1)]}, ["stable"]),
    tc("DEBUG", "HIDDEN", "D5", "Empty order", {"stock": {"A": 1}, "order": []}, ["stable"]),
]
INV_RECIPES = [
    {"operator": "cmp_swap", "params": {"from": "Lt", "to": "LtE", "involves": ["stock", "qty", "need"]}, "description_private": "Shortage test available < required becomes <=, rejecting exactly-enough stock."},
    {"operator": "cmp_swap", "params": {"from": "Gt", "to": "GtE", "involves": ["stock", "qty", "need"]}, "description_private": "Shortage test required > available becomes >=."},
    {"operator": "prepared_variant", "params": {}, "variant_code": INV_VARIANT, "description_private": "Prepared debug variant: deducts while checking and returns partially deducted stock after a later shortage."},
]
INV_SIGNALS = [
    {"label": "all-or-nothing / no partial deduction", "pattern": r"all[- ]or[- ]nothing|partial|atomic|unchanged|original stock"},
    {"label": "duplicate SKU aggregation", "pattern": r"duplicat|aggregate|sum|same sku|repeated|several lines"},
    {"label": "exact stock boundary", "pattern": r"exact|<=|equal|enough"},
    {"label": "unknown SKU", "pattern": r"unknown|missing|not in stock"},
    {"label": "empty order", "pattern": r"empty"},
    {"label": "zero-quantity SKUs kept", "pattern": r"zero|\b0\b"},
]

# ----------------------------------------------------------------------------- task 3
RL_STATEMENT = """# Event-Window Rate Limiter

Implement `solve(payload)`. `payload` has `now_s` (int), `window_s` (positive int), `limit` (positive int) and `timestamps` (list of 0 to 100,000 ints, in any order, possibly repeated).

**Interval convention** A request at time `t` is inside the window when `now_s - window_s < t <= now_s`. The window is open at its start and closed at `now_s`: a request exactly `window_s` seconds old is outside; a request exactly at `now_s` is inside. Timestamps later than `now_s` are ignored. Every listed timestamp is one request (repeats count separately).

**Output** `{"count": <requests inside the window>, "allowed": <count < limit>, "remaining": <max(0, limit - count)>}`

**Example** Input `{"now_s":100,"window_s":10,"limit":3,"timestamps":[90,91,100,101]}` → Output `{"count":2,"allowed":true,"remaining":1}` (90 is exactly at the window start and is outside; 101 is in the future).

Inputs always satisfy this schema. Only the returned JSON is assessed.
"""
RL_REF = '''def solve(payload):
    now = payload["now_s"]
    limit = payload["limit"]
    window_start = now - payload["window_s"]
    count = 0
    for t in payload["timestamps"]:
        if t > window_start and t <= now:
            count += 1
    return {"count": count, "allowed": count < limit, "remaining": max(0, limit - count)}
'''
RL_VARIANT = RL_REF.replace("t > window_start", "t >= window_start")
R = lambda now, w, lim, ts: {"now_s": now, "window_s": w, "limit": lim, "timestamps": ts}
RL_TESTS = [
    tc("BUILD", "PUBLIC", "P1", "Statement example", R(100, 10, 3, [90, 91, 100, 101])),
    tc("BUILD", "PUBLIC", "P2", "No requests", R(50, 10, 2, [])),
    tc("BUILD", "PUBLIC", "P3", "Limit reached", R(100, 60, 2, [50, 70, 99])),
    tc("BUILD", "HIDDEN", "H1", "Request exactly at window start is outside", R(1000, 100, 5, [900])),
    tc("BUILD", "HIDDEN", "H2", "Request exactly at now is inside", R(1000, 100, 5, [1000])),
    tc("BUILD", "HIDDEN", "H3", "Unsorted with repeats", R(500, 50, 4, [499, 460, 499, 451, 450, 300])),
    tc("BUILD", "HIDDEN", "H4", "Future timestamps ignored", R(10, 5, 1, [11, 12, 1000])),
    tc("BUILD", "HIDDEN", "H5", "Count far above limit", R(100, 100, 2, [1, 2, 3, 4, 5, 6, 7])),
    tc("BUILD", "HIDDEN", "H6", "Exactly one below limit", R(100, 10, 3, [95, 96])),
    tc("BUILD", "HIDDEN", "H7", "Negative window start", R(5, 10, 3, [-5, -4, 0, 5])),
    tc("DEBUG", "PUBLIC", "D1", "Request exactly window_s old is outside", R(200, 20, 2, [180, 190])),
    tc("DEBUG", "PUBLIC", "D2", "Request exactly at now is inside", R(200, 20, 2, [200, 150])),
    tc("DEBUG", "HIDDEN", "D3", "Unsorted interior timestamps", R(200, 20, 9, [199, 185, 181, 100])),
    tc("DEBUG", "HIDDEN", "D4", "Empty", R(200, 20, 2, [])),
    tc("DEBUG", "HIDDEN", "D5", "Start boundary decides allowed", R(60, 30, 2, [30, 45, 61])),
]
for t in RL_TESTS:
    t["tags"] = {"D1": ["defect"], "D5": ["defect"], "D2": ["stable"], "D3": ["stable"], "D4": ["stable"]}.get(t["key"], []) if t["suite"] == "DEBUG" else []
RL_RECIPES = [
    {"operator": "cmp_swap", "params": {"from": "Gt", "to": "GtE", "involves": ["window", "start", "lower", "oldest"]}, "description_private": "t > window_start becomes >=, counting the request exactly at the window start."},
    {"operator": "cmp_swap", "params": {"from": "Lt", "to": "LtE", "involves": ["window", "start", "lower", "oldest"]}, "description_private": "window_start < t becomes <=."},
    {"operator": "prepared_variant", "params": {}, "variant_code": RL_VARIANT, "description_private": "Prepared debug variant: reference with the window-start boundary included."},
]
RL_SIGNALS = [
    {"label": "window start exclusive", "pattern": r"exclusive|open|strictly|> ?\(?now|exactly window|window start|outside"},
    {"label": "now inclusive", "pattern": r"inclusive|closed|<= ?now|at now"},
    {"label": "future timestamps", "pattern": r"future|later than now|after now"},
    {"label": "unsorted / repeated timestamps", "pattern": r"unsorted|any order|repeat|duplicate"},
    {"label": "allowed / remaining semantics", "pattern": r"allowed|remaining|limit"},
    {"label": "empty input", "pattern": r"empty|no requests"},
]

# ----------------------------------------------------------------------------- task 4
TR_STATEMENT = """# Support Ticket Routing

Implement `solve(payload)`. `payload` has `tickets`: a list (0 to 5,000 items) of objects with `id` (unique non-empty string), `severity` (one of `"P1"`, `"P2"`, `"P3"`, `"P4"`; P1 is most urgent), `deadline_s` (int) and `created_s` (int).

**Ordering** Return ticket IDs in handling order:
1. Severity, most urgent first (P1, then P2, P3, P4).
2. Then earlier `deadline_s` first.
3. Then earlier `created_s` first (the ticket that has waited longest).
4. Then `id` in ascending string order.

**Output** `{"order": [<id>, ...]}`

**Example** Input `{"tickets":[{"id":"b","severity":"P2","deadline_s":50,"created_s":5},{"id":"a","severity":"P2","deadline_s":50,"created_s":9},{"id":"c","severity":"P1","deadline_s":99,"created_s":1}]}` → Output `{"order":["c","b","a"]}`

Every ticket has all four fields with valid values; inputs always satisfy this schema. Only the returned JSON is assessed.
"""
TR_REF = '''RANK = {"P1": 0, "P2": 1, "P3": 2, "P4": 3}


def solve(payload):
    tickets = sorted(
        payload["tickets"],
        key=lambda t: (RANK[t["severity"]], t["deadline_s"], t["created_s"], t["id"]),
    )
    return {"order": [t["id"] for t in tickets]}
'''
TR_VARIANT = TR_REF.replace('t["created_s"], t["id"]', '-t["created_s"], t["id"]')
T = lambda i, s, d, c: {"id": i, "severity": s, "deadline_s": d, "created_s": c}
TR_TESTS = [
    tc("BUILD", "PUBLIC", "P1", "Statement example", {"tickets": [T("b", "P2", 50, 5), T("a", "P2", 50, 9), T("c", "P1", 99, 1)]}),
    tc("BUILD", "PUBLIC", "P2", "No tickets", {"tickets": []}),
    tc("BUILD", "PUBLIC", "P3", "Severity dominates deadline", {"tickets": [T("x", "P4", 1, 1), T("y", "P3", 900, 1), T("z", "P1", 5000, 1)]}),
    tc("BUILD", "HIDDEN", "H1", "Deadline within one severity", {"tickets": [T("m", "P2", 30, 1), T("n", "P2", 10, 9), T("o", "P2", 20, 5)]}),
    tc("BUILD", "HIDDEN", "H2", "created_s tie-break", {"tickets": [T("q", "P3", 10, 8), T("r", "P3", 10, 2), T("s", "P3", 10, 5)]}),
    tc("BUILD", "HIDDEN", "H3", "id tie-break", {"tickets": [T("k2", "P1", 1, 1), T("k10", "P1", 1, 1), T("k1", "P1", 1, 1)]}),
    tc("BUILD", "HIDDEN", "H4", "Single ticket", {"tickets": [T("only", "P4", 0, 0)]}),
    tc("BUILD", "HIDDEN", "H5", "Negative and equal values", {"tickets": [T("a", "P2", -5, 3), T("b", "P2", -5, -3), T("c", "P1", 7, 7)]}),
    tc("BUILD", "HIDDEN", "H6", "All four levels combined", {"tickets": [T("e", "P4", 1, 1), T("d", "P3", 2, 2), T("c", "P2", 3, 4), T("b", "P2", 3, 3), T("a", "P1", 9, 9), T("f", "P1", 9, 9)]}),
    tc("BUILD", "HIDDEN", "H7", "Already ordered input", {"tickets": [T("1", "P1", 1, 1), T("2", "P2", 1, 1), T("3", "P3", 1, 1)]}),
    tc("DEBUG", "PUBLIC", "D1", "Longest-waiting ticket first on a tie", {"tickets": [T("late", "P2", 40, 30), T("early", "P2", 40, 10)]}, ["defect"]),
    tc("DEBUG", "PUBLIC", "D2", "Severity order", {"tickets": [T("lo", "P3", 1, 1), T("hi", "P1", 9, 9)]}, ["stable"]),
    tc("DEBUG", "HIDDEN", "D3", "Deadline order", {"tickets": [T("b", "P2", 9, 1), T("a", "P2", 3, 7)]}, ["stable"]),
    tc("DEBUG", "HIDDEN", "D4", "No tickets", {"tickets": []}, ["stable"]),
    tc("DEBUG", "HIDDEN", "D5", "Mixed ties", {"tickets": [T("w", "P1", 5, 9), T("v", "P1", 5, 2), T("u", "P1", 5, 5), T("t", "P4", 0, 0)]}, ["defect"]),
]
TR_RECIPES = [
    {"operator": "cmp_swap", "params": {"from": "Lt", "to": "Gt", "involves": ["created"]}, "description_private": "A created_s comparison is reversed (applies to comparator-style solutions)."},
    {"operator": "prepared_variant", "params": {}, "variant_code": TR_VARIANT, "description_private": "Prepared debug variant: reference with the created_s tie-break reversed."},
]
TR_SIGNALS = [
    {"label": "severity order", "pattern": r"severity|P1"},
    {"label": "deadline order", "pattern": r"deadline"},
    {"label": "created_s tie-break", "pattern": r"created|waited|oldest|tie"},
    {"label": "id tie-break", "pattern": r"\bid\b.*(order|asc|tie)|string order"},
    {"label": "stability / determinism", "pattern": r"stable|deterministic"},
    {"label": "empty input", "pattern": r"empty|no tickets"},
]


def expected(ref_src: str, tests: list[dict]):
    ns: dict = {}
    exec(compile(ref_src, "<reference>", "exec"), ns)  # trusted, authored reference only
    for t in tests:
        t["expected"] = ns["solve"](json.loads(json.dumps(t["input"])))


CHALLENGES = [
    ("payment-settlement", "Payment Settlement Reconciliation", "medium", PAY_STATEMENT, PAY_REF, PAY_TESTS, PAY_RECIPES, rubric(r"net_paise|count|transaction_ids", PAY_SIGNALS)),
    ("inventory-reservation", "Inventory Reservation", "medium", INV_STATEMENT, INV_REF, INV_TESTS, INV_RECIPES, rubric(r"accepted|remaining_stock", INV_SIGNALS)),
    ("rate-limiter", "Event-Window Rate Limiter", "easy", RL_STATEMENT, RL_REF, RL_TESTS, RL_RECIPES, rubric(r"count|allowed|remaining", RL_SIGNALS)),
    ("ticket-routing", "Support Ticket Routing", "medium", TR_STATEMENT, TR_REF, TR_TESTS, TR_RECIPES, rubric(r"\border\b|ids", TR_SIGNALS)),
]

if __name__ == "__main__":
    (ROOT / "challenges").mkdir(parents=True, exist_ok=True)
    for slug, title, diff, stmt, ref, tests, recipes, rub in CHALLENGES:
        expected(ref, tests)
        doc = {"schema": "forgeiq.challenge/1", "slug": slug, "title": title, "difficulty": diff, "language": "python",
               "statement_md": stmt, "starter_code": 'def solve(payload):\n    """Implement the contract from the challenge statement."""\n    raise NotImplementedError\n',
               "contract": {"function": "solve", "input": "JSON object", "output": "JSON-serialisable dict", "comparison": "strict JSON equality"},
               "time_limit_s": 2700, "token_budget": 15000, "warn_thresholds": [0.7, 0.9],
               "ai_policy": {"BUILD": True, "DEBUG": True}, "debug_policy": {"mode": "mutate_accepted_code", "fallback": "prepared_variant"},
               "rubric_version": "forgeiq-rubric-1", "rubric": rub, "tests": tests, "reference_code": ref, "bug_recipes": recipes}
        (ROOT / "challenges" / f"{slug}.json").write_text(json.dumps(doc, indent=1) + "\n")
    # hand-checked key cases
    pay = json.loads((ROOT / "challenges/payment-settlement.json").read_text())
    by = {(t["suite"], t["key"]): t["expected"] for t in pay["tests"]}
    assert by[("BUILD", "P1")] == {"net_paise": 11700, "count": 2, "transaction_ids": ["T1", "T2"]}
    assert by[("BUILD", "H5")]["transaction_ids"] == ["A9", "T1", "T10", "T2"]
    assert by[("DEBUG", "D1")] == {"net_paise": 700, "count": 2, "transaction_ids": ["X1", "X2"]}
    assert by[("BUILD", "H6")] == {"net_paise": 700, "count": 3, "transaction_ids": ["A2", "M3", "Z9"]}
    rl = json.loads((ROOT / "challenges/rate-limiter.json").read_text())
    assert next(t for t in rl["tests"] if t["key"] == "P1")["expected"] == {"count": 2, "allowed": True, "remaining": 1}
    tr = json.loads((ROOT / "challenges/ticket-routing.json").read_text())
    assert next(t for t in tr["tests"] if t["key"] == "P1")["expected"] == {"order": ["c", "b", "a"]}
    inv = json.loads((ROOT / "challenges/inventory-reservation.json").read_text())
    assert next(t for t in inv["tests"] if t["key"] == "P1")["expected"] == {"accepted": False, "remaining_stock": {"A": 5, "B": 2}}
    print("challenge fixtures written:", [c[0] for c in CHALLENGES])
