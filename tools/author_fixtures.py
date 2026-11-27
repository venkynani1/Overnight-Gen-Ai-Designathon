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
    tc("BUILD", "HIDDEN", "H7", "No matching events", {"cutoff_s": 50, "events": [ev("G1", 100, "PENDING", 10), ev("G2", 200, at=51), ev("G3", 300, "REVERSED", 50)]}),
    tc("BUILD", "HIDDEN", "H8", "Status is case-sensitive", {"cutoff_s": 100, "events": [ev("S1", 100, "settled"), ev("S2", 200, "Settled"), ev("S3", 400, "SETTLED"), ev("S4", 800, " SETTLED")]}),
    tc("BUILD", "HIDDEN", "H9", "Negative timestamps", {"cutoff_s": -5, "events": [ev("N1", 100, at=-10), ev("N2", 200, at=-5), ev("N3", 400, at=-4), ev("N4", 800, at=0)]}),
    tc("BUILD", "HIDDEN", "H10", "Exact output types: zero net stays an integer", {"cutoff_s": 100, "events": [ev("Z1", 500), ev("Z2", -500)]}),
    tc("BUILD", "HIDDEN", "H11", "Maximum event count (10,000) with a total above 2^53", {"cutoff_s": 100, "events": [ev(f"TX{i:05d}", 10**12, at=i % 100) for i in range(9999, -1, -1)]}, ["large"]),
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


# ----------------------------------------------------------------------------- task 5
def mv(id_, sku, type_, qty, seq):
    return {"id": id_, "sku": sku, "type": type_, "qty": qty, "seq": seq}


IL_STATEMENT = """# Inventory Ledger Reconciliation

**Business context.** A warehouse keeps an opening stock count and a ledger of stock movements. Finance needs the reconciled balance of every SKU as of a given ledger position.

Implement `solve(payload)` in Python. `payload` is a JSON object; return a JSON-serialisable dict.

**Input**
- `opening` — object mapping SKU (string) to an integer opening quantity.
- `as_of_seq` — integer ledger position.
- `movements` — list (0 to 5,000 items) of objects with `id` (string), `sku` (string), `type` (`"IN"`, `"OUT"` or `"ADJUST"`), `qty` (integer; positive for IN and OUT, signed for ADJUST) and `seq` (integer).

**Rules**
1. Apply only movements whose `seq <= as_of_seq` (a movement exactly at `as_of_seq` is applied).
2. Apply each movement `id` once. A repeated `id` is the same record delivered twice.
3. `IN` adds `qty`, `OUT` subtracts `qty`, `ADJUST` adds the signed `qty`.
4. A SKU that is not in `opening` starts at 0.

**Output**
`{"balances": {<sku>: <int>, ...}, "negative_skus": [<str>, ...], "movements_applied": <int>}`. `balances` contains every SKU from `opening` and every SKU touched by an applied movement. `negative_skus` lists SKUs whose balance is below zero, sorted in plain string order.

**Example**
Input: `{"opening":{"A":10},"as_of_seq":3,"movements":[{"id":"m1","sku":"A","type":"OUT","qty":4,"seq":1},{"id":"m2","sku":"B","type":"OUT","qty":2,"seq":3},{"id":"m3","sku":"A","type":"IN","qty":9,"seq":4}]}`
Output: `{"balances":{"A":6,"B":-2},"negative_skus":["B"],"movements_applied":2}`

Inputs always satisfy this schema. Only the returned JSON is assessed.
"""
IL_REF = '''def solve(payload):
    as_of = payload["as_of_seq"]
    balances = dict(payload["opening"])
    seen = set()
    applied = 0
    for move in payload["movements"]:
        if move["seq"] > as_of:
            continue
        if move["id"] in seen:
            continue
        seen.add(move["id"])
        qty = move["qty"]
        if move["type"] == "OUT":
            qty = -qty
        balances[move["sku"]] = balances.get(move["sku"], 0) + qty
        applied += 1
    negative = sorted(sku for sku in balances if balances[sku] < 0)
    return {"balances": balances, "negative_skus": negative, "movements_applied": applied}
'''
IL_VARIANT = IL_REF.replace('move["seq"] > as_of', 'move["seq"] >= as_of')
IL_TESTS = [
    tc("BUILD", "PUBLIC", "P1", "Statement example: boundary applied, later movement ignored", {"opening": {"A": 10}, "as_of_seq": 3, "movements": [mv("m1", "A", "OUT", 4, 1), mv("m2", "B", "OUT", 2, 3), mv("m3", "A", "IN", 9, 4)]}),
    tc("BUILD", "PUBLIC", "P2", "No movements", {"opening": {"A": 1, "B": 0}, "as_of_seq": 10, "movements": []}),
    tc("BUILD", "PUBLIC", "P3", "IN, OUT and signed ADJUST", {"opening": {"A": 5}, "as_of_seq": 9, "movements": [mv("a", "A", "IN", 3, 1), mv("b", "A", "OUT", 2, 2), mv("c", "A", "ADJUST", -4, 3), mv("d", "A", "ADJUST", 1, 4)]}),
    tc("BUILD", "HIDDEN", "H1", "Duplicate movement ids are applied once", {"opening": {"A": 0}, "as_of_seq": 9, "movements": [mv("x", "A", "IN", 5, 1), mv("x", "A", "IN", 5, 1), mv("y", "A", "OUT", 1, 2), mv("y", "A", "OUT", 1, 2)]}),
    tc("BUILD", "HIDDEN", "H2", "Unknown SKU starts at zero", {"opening": {"A": 2}, "as_of_seq": 5, "movements": [mv("n1", "NEW", "IN", 7, 1)]}),
    tc("BUILD", "HIDDEN", "H3", "Several negative SKUs, sorted", {"opening": {"B": 1, "A": 1, "C": 9}, "as_of_seq": 5, "movements": [mv("o1", "B", "OUT", 3, 1), mv("o2", "A", "OUT", 2, 2), mv("o3", "A10", "OUT", 1, 3)]}),
    tc("BUILD", "HIDDEN", "H4", "Everything after the position", {"opening": {"A": 4}, "as_of_seq": 0, "movements": [mv("l1", "A", "OUT", 4, 1), mv("l2", "Z", "IN", 1, 2)]}),
    tc("BUILD", "HIDDEN", "H5", "Empty opening and empty ledger", {"opening": {}, "as_of_seq": 1, "movements": []}),
    tc("BUILD", "HIDDEN", "H6", "Balance of exactly zero is not negative", {"opening": {"A": 3}, "as_of_seq": 7, "movements": [mv("z1", "A", "OUT", 3, 7)]}),
    tc("BUILD", "HIDDEN", "H7", "Negative positions and unordered ledger", {"opening": {"A": 1}, "as_of_seq": -2, "movements": [mv("q3", "A", "IN", 4, -1), mv("q1", "A", "IN", 1, -9), mv("q2", "A", "OUT", 5, -2)]}),
    tc("DEBUG", "PUBLIC", "D1", "Movement exactly at the position is applied", {"opening": {"A": 10}, "as_of_seq": 5, "movements": [mv("d1", "A", "OUT", 4, 5), mv("d2", "A", "IN", 1, 2)]}, ["defect"]),
    tc("DEBUG", "PUBLIC", "D2", "Before and after the position", {"opening": {"A": 10}, "as_of_seq": 5, "movements": [mv("e1", "A", "OUT", 1, 1), mv("e2", "A", "OUT", 9, 6)]}, ["stable"]),
    tc("DEBUG", "HIDDEN", "D3", "Duplicates away from the boundary", {"opening": {"A": 0}, "as_of_seq": 50, "movements": [mv("f1", "A", "IN", 2, 1), mv("f1", "A", "IN", 2, 1), mv("f2", "B", "OUT", 1, 3)]}, ["stable"]),
    tc("DEBUG", "HIDDEN", "D4", "Empty ledger", {"opening": {"A": 7}, "as_of_seq": 5, "movements": []}, ["stable"]),
    tc("DEBUG", "HIDDEN", "D5", "Boundary movement creates a negative SKU", {"opening": {"A": 1}, "as_of_seq": 8, "movements": [mv("g1", "B", "OUT", 2, 8), mv("g2", "A", "IN", 1, 7), mv("g3", "A", "OUT", 9, 9)]}, ["defect"]),
]
IL_RECIPES = [
    {"operator": "cmp_swap", "params": {"from": "Gt", "to": "GtE", "involves": ["as_of", "seq"]}, "description_private": "Skip test seq > as_of becomes >=, dropping the movement exactly at the position."},
    {"operator": "cmp_swap", "params": {"from": "LtE", "to": "Lt", "involves": ["as_of", "seq"]}, "description_private": "Apply test seq <= as_of becomes <."},
    {"operator": "cmp_swap", "params": {"from": "GtE", "to": "Gt", "involves": ["as_of", "seq"]}, "description_private": "Apply test as_of >= seq becomes >."},
    {"operator": "cmp_swap", "params": {"from": "Lt", "to": "LtE", "involves": ["as_of", "seq"]}, "description_private": "Skip test as_of < seq becomes <=."},
    {"operator": "prepared_variant", "params": {}, "variant_code": IL_VARIANT, "description_private": "Reference with the as-of boundary defect (kept for publication validation only)."},
]
IL_SIGNALS = [
    {"label": "as-of boundary / inclusive", "pattern": r"inclusive|<=|at or before|exact(ly)? at|boundary|as[_ -]of"},
    {"label": "duplicate ids once", "pattern": r"once|duplicat|dedup|unique|repeated"},
    {"label": "movement types", "pattern": r"\bIN\b|\bOUT\b|ADJUST|signed"},
    {"label": "unknown SKU starts at zero", "pattern": r"unknown|not in opening|starts? at (0|zero)|missing sku"},
    {"label": "negative balances sorted", "pattern": r"negative|below zero|sort"},
    {"label": "empty input", "pattern": r"empty|no movements"},
]

# ----------------------------------------------------------------------------- task 6
def rec(key, status, latency, ts, endpoint="/v1/orders"):
    return {"api_key": key, "endpoint": endpoint, "status": status, "latency_ms": latency, "ts_s": ts}


AU_STATEMENT = """# API Usage Log Analysis

**Business context.** A platform team bills and monitors customers from API gateway logs. They need a per-key usage summary for one reporting window.

Implement `solve(payload)` in Python. `payload` is a JSON object; return a JSON-serialisable dict.

**Input**
- `window_start_s`, `window_end_s` — integers with `window_start_s <= window_end_s`.
- `records` — list (0 to 20,000 items) of objects with `api_key` (string), `endpoint` (string), `status` (integer HTTP status), `latency_ms` (non-negative integer) and `ts_s` (integer).

**Rules**
1. Include a record only when `window_start_s <= ts_s < window_end_s`. The start is inclusive and the end is exclusive.
2. For every `api_key` with at least one included record, count `requests` and `errors`. An error is a record whose `status` is 500 or higher.
3. `slowest_ms` is the largest `latency_ms` among included records, or `null` when nothing is included.

**Output**
`{"total_requests": <int>, "by_key": [{"api_key": <str>, "requests": <int>, "errors": <int>}, ...], "slowest_ms": <int or null>}`. Sort `by_key` by `requests` descending, then by `api_key` in plain string order.

**Example**
Input: `{"window_start_s":100,"window_end_s":200,"records":[{"api_key":"k1","endpoint":"/v1/orders","status":200,"latency_ms":30,"ts_s":100},{"api_key":"k1","endpoint":"/v1/orders","status":503,"latency_ms":90,"ts_s":150},{"api_key":"k2","endpoint":"/v1/orders","status":200,"latency_ms":400,"ts_s":200}]}`
Output: `{"total_requests":2,"by_key":[{"api_key":"k1","requests":2,"errors":1}],"slowest_ms":90}`

Inputs always satisfy this schema. Only the returned JSON is assessed.
"""
AU_REF = '''def solve(payload):
    start = payload["window_start_s"]
    end = payload["window_end_s"]
    stats = {}
    slowest = None
    total = 0
    for record in payload["records"]:
        ts = record["ts_s"]
        if ts < start:
            continue
        if ts >= end:
            continue
        total += 1
        entry = stats.setdefault(record["api_key"], [0, 0])
        entry[0] += 1
        if record["status"] >= 500:
            entry[1] += 1
        if slowest is None or record["latency_ms"] > slowest:
            slowest = record["latency_ms"]
    rows = [{"api_key": key, "requests": value[0], "errors": value[1]} for key, value in stats.items()]
    rows.sort(key=lambda row: (-row["requests"], row["api_key"]))
    return {"total_requests": total, "by_key": rows, "slowest_ms": slowest}
'''
AU_VARIANT = AU_REF.replace("if ts >= end:", "if ts > end:")
AU_TESTS = [
    tc("BUILD", "PUBLIC", "P1", "Statement example: inclusive start, exclusive end", {"window_start_s": 100, "window_end_s": 200, "records": [rec("k1", 200, 30, 100), rec("k1", 503, 90, 150), rec("k2", 200, 400, 200)]}),
    tc("BUILD", "PUBLIC", "P2", "No records", {"window_start_s": 0, "window_end_s": 10, "records": []}),
    tc("BUILD", "PUBLIC", "P3", "Ordering by requests then key", {"window_start_s": 0, "window_end_s": 100, "records": [rec("b", 200, 1, 1), rec("a", 200, 2, 2), rec("c", 200, 3, 3), rec("c", 404, 4, 4)]}),
    tc("BUILD", "HIDDEN", "H1", "Nothing inside the window gives null", {"window_start_s": 50, "window_end_s": 60, "records": [rec("k", 200, 9, 49), rec("k", 200, 9, 60)]}),
    tc("BUILD", "HIDDEN", "H2", "Only 5xx statuses are errors", {"window_start_s": 0, "window_end_s": 100, "records": [rec("k", 499, 1, 1), rec("k", 500, 1, 2), rec("k", 599, 1, 3), rec("k", 404, 1, 4), rec("k", 200, 1, 5)]}),
    tc("BUILD", "HIDDEN", "H3", "Empty window (start equals end)", {"window_start_s": 5, "window_end_s": 5, "records": [rec("k", 200, 1, 5)]}),
    tc("BUILD", "HIDDEN", "H4", "Zero latency is a valid slowest value", {"window_start_s": 0, "window_end_s": 10, "records": [rec("k", 200, 0, 1), rec("j", 200, 0, 2)]}),
    tc("BUILD", "HIDDEN", "H5", "String order of keys: K10 before K2", {"window_start_s": 0, "window_end_s": 10, "records": [rec("K2", 200, 1, 1), rec("K10", 200, 1, 1), rec("K1", 200, 1, 1)]}),
    tc("BUILD", "HIDDEN", "H6", "Negative timestamps", {"window_start_s": -10, "window_end_s": -5, "records": [rec("k", 200, 7, -10), rec("k", 500, 8, -6), rec("k", 200, 99, -5), rec("k", 200, 99, -11)]}),
    tc("BUILD", "HIDDEN", "H7", "Many keys and mixed endpoints", {"window_start_s": 0, "window_end_s": 1000, "records": [rec(f"key{i % 7}", 200 + (300 if i % 11 == 0 else 0), i, i, "/v1/items") for i in range(300)]}),
    tc("DEBUG", "PUBLIC", "D1", "Record exactly at the window end is excluded", {"window_start_s": 0, "window_end_s": 60, "records": [rec("k1", 200, 10, 59), rec("k1", 500, 999, 60)]}, ["defect"]),
    tc("DEBUG", "PUBLIC", "D2", "Records well inside and well outside", {"window_start_s": 0, "window_end_s": 60, "records": [rec("k1", 200, 10, 5), rec("k2", 200, 20, 300), rec("k2", 502, 5, 30)]}, ["stable"]),
    tc("DEBUG", "HIDDEN", "D3", "Start boundary is still included", {"window_start_s": 10, "window_end_s": 60, "records": [rec("k1", 200, 3, 10), rec("k1", 200, 4, 9)]}, ["stable"]),
    tc("DEBUG", "HIDDEN", "D4", "No records", {"window_start_s": 0, "window_end_s": 60, "records": []}, ["stable"]),
    tc("DEBUG", "HIDDEN", "D5", "End boundary changes the ordering", {"window_start_s": 0, "window_end_s": 100, "records": [rec("a", 200, 1, 1), rec("b", 200, 1, 2), rec("b", 200, 1, 100), rec("a", 200, 1, 50)]}, ["defect"]),
]
AU_RECIPES = [
    {"operator": "cmp_swap", "params": {"from": "GtE", "to": "Gt", "involves": ["end"]}, "description_private": "Exclusion test ts >= end becomes >, wrongly including the record exactly at the window end."},
    {"operator": "cmp_swap", "params": {"from": "Lt", "to": "LtE", "involves": ["end"]}, "description_private": "Inclusion test ts < end becomes <=."},
    {"operator": "cmp_swap", "params": {"from": "Gt", "to": "GtE", "involves": ["end"]}, "description_private": "Inclusion test end > ts becomes >=."},
    {"operator": "cmp_swap", "params": {"from": "LtE", "to": "Lt", "involves": ["end"]}, "description_private": "Exclusion test end <= ts becomes <."},
    {"operator": "prepared_variant", "params": {}, "variant_code": AU_VARIANT, "description_private": "Reference with the window-end boundary defect (kept for publication validation only)."},
]
AU_SIGNALS = [
    {"label": "window boundaries (inclusive start, exclusive end)", "pattern": r"inclusive|exclusive|<=|>=|half[- ]open|boundary|window_(start|end)|exactly at"},
    {"label": "error definition", "pattern": r"5xx|500|error"},
    {"label": "ordering rule", "pattern": r"sort|descending|order|tie"},
    {"label": "slowest / null when empty", "pattern": r"slowest|latency|null|None"},
    {"label": "per-key aggregation", "pattern": r"per[- ]key|api_key|group|count"},
    {"label": "empty input", "pattern": r"empty|no records"},
]

# ----------------------------------------------------------------------------- task 7
def tk(id_, sev, created, sla, tier="standard"):
    return {"id": id_, "severity": sev, "created_s": created, "sla_s": sla, "customer_tier": tier}


TP_STATEMENT = """# Support Ticket Prioritisation

**Business context.** A support desk works one queue. Agents must pick up tickets that have run out of their response time first, then the most severe, then the most valuable customers.

Implement `solve(payload)` in Python. `payload` is a JSON object; return a JSON-serialisable dict.

**Input**
- `now_s` — integer current time.
- `tickets` — list (0 to 5,000 items) of objects with `id` (unique string), `severity` (integer 1 to 4, 1 is most severe), `created_s` (integer), `sla_s` (positive integer response time allowed) and `customer_tier` (`"gold"`, `"silver"` or `"standard"`).

**Rules**
1. A ticket is **breached** when its age `now_s - created_s` is greater than or equal to `sla_s` (an age exactly equal to the allowance is breached).
2. Order the queue by: breached tickets first; then lower `severity` number; then tier (`gold`, then `silver`, then `standard`); then older `created_s`; then `id` in plain string order.

**Output**
`{"order": [<id>, ...], "breached": [<id>, ...], "breached_count": <int>}` where `order` is the full queue and `breached` lists breached ids in plain string order.

**Example**
Input: `{"now_s":1000,"tickets":[{"id":"a","severity":1,"created_s":900,"sla_s":600,"customer_tier":"standard"},{"id":"b","severity":3,"created_s":400,"sla_s":600,"customer_tier":"gold"},{"id":"c","severity":2,"created_s":950,"sla_s":600,"customer_tier":"gold"}]}`
Output: `{"order":["b","a","c"],"breached":["b"],"breached_count":1}`

Inputs always satisfy this schema. Only the returned JSON is assessed.
"""
TP_REF = '''TIER = {"gold": 0, "silver": 1, "standard": 2}


def solve(payload):
    now = payload["now_s"]
    breached = set()
    for ticket in payload["tickets"]:
        age = now - ticket["created_s"]
        if age >= ticket["sla_s"]:
            breached.add(ticket["id"])

    def rank(ticket):
        late = 0 if ticket["id"] in breached else 1
        return (late, ticket["severity"], TIER[ticket["customer_tier"]], ticket["created_s"], ticket["id"])

    order = [ticket["id"] for ticket in sorted(payload["tickets"], key=rank)]
    late_ids = sorted(breached)
    return {"order": order, "breached": late_ids, "breached_count": len(late_ids)}
'''
TP_VARIANT = TP_REF.replace('if age >= ticket["sla_s"]:', 'if age > ticket["sla_s"]:')
TP_TESTS = [
    tc("BUILD", "PUBLIC", "P1", "Statement example: breached ticket jumps the queue", {"now_s": 1000, "tickets": [tk("a", 1, 900, 600), tk("b", 3, 400, 600, "gold"), tk("c", 2, 950, 600, "gold")]}),
    tc("BUILD", "PUBLIC", "P2", "Empty queue", {"now_s": 5, "tickets": []}),
    tc("BUILD", "PUBLIC", "P3", "Severity, then tier", {"now_s": 100, "tickets": [tk("s", 2, 90, 999, "standard"), tk("g", 2, 95, 999, "gold"), tk("v", 2, 80, 999, "silver"), tk("x", 1, 99, 999)]}),
    tc("BUILD", "HIDDEN", "H1", "Age exactly equal to the allowance is breached", {"now_s": 700, "tickets": [tk("e", 4, 100, 600), tk("f", 1, 650, 600, "gold")]}),
    tc("BUILD", "HIDDEN", "H2", "Older ticket first within the same severity and tier", {"now_s": 100, "tickets": [tk("n", 2, 50, 999), tk("o", 2, 10, 999), tk("p", 2, 30, 999)]}),
    tc("BUILD", "HIDDEN", "H3", "Id breaks a full tie in string order", {"now_s": 100, "tickets": [tk("t2", 3, 10, 999), tk("t10", 3, 10, 999), tk("t1", 3, 10, 999)]}),
    tc("BUILD", "HIDDEN", "H4", "Several breached tickets are still ranked among themselves", {"now_s": 5000, "tickets": [tk("b3", 3, 0, 10, "gold"), tk("b1", 1, 0, 10), tk("ok", 1, 4999, 10, "gold"), tk("b2", 1, 0, 10, "gold")]}),
    tc("BUILD", "HIDDEN", "H5", "Nothing breached", {"now_s": 10, "tickets": [tk("q", 4, 9, 100), tk("r", 1, 8, 100)]}),
    tc("BUILD", "HIDDEN", "H6", "Negative times", {"now_s": -100, "tickets": [tk("m", 2, -700, 600), tk("k", 1, -150, 600)]}),
    tc("BUILD", "HIDDEN", "H7", "Larger mixed queue", {"now_s": 10_000, "tickets": [tk(f"T{i:03d}", 1 + i % 4, 10_000 - 37 * i, 900, ["gold", "silver", "standard"][i % 3]) for i in range(120)]}),
    tc("DEBUG", "PUBLIC", "D1", "Ticket whose age equals its allowance is breached", {"now_s": 1000, "tickets": [tk("late", 4, 400, 600), tk("fresh", 1, 990, 600, "gold")]}, ["defect"]),
    tc("DEBUG", "PUBLIC", "D2", "Clearly breached and clearly fresh", {"now_s": 1000, "tickets": [tk("old", 3, 0, 600), tk("new", 1, 999, 600)]}, ["stable"]),
    tc("DEBUG", "HIDDEN", "D3", "Ordering without any breach", {"now_s": 10, "tickets": [tk("a", 2, 5, 999, "silver"), tk("b", 2, 5, 999, "gold"), tk("c", 1, 9, 999)]}, ["stable"]),
    tc("DEBUG", "HIDDEN", "D4", "Empty queue", {"now_s": 10, "tickets": []}, ["stable"]),
    tc("DEBUG", "HIDDEN", "D5", "Boundary breach among several tickets", {"now_s": 2000, "tickets": [tk("x1", 2, 1400, 600, "gold"), tk("x2", 1, 1401, 600), tk("x3", 3, 100, 600)]}, ["defect"]),
]
TP_RECIPES = [
    {"operator": "cmp_swap", "params": {"from": "GtE", "to": "Gt", "involves": ["sla", "age"]}, "description_private": "Breach test age >= sla becomes >, missing the ticket exactly at its allowance."},
    {"operator": "cmp_swap", "params": {"from": "LtE", "to": "Lt", "involves": ["sla", "age"]}, "description_private": "Breach test sla <= age becomes <."},
    {"operator": "cmp_swap", "params": {"from": "Lt", "to": "LtE", "involves": ["sla", "age"]}, "description_private": "Fresh test age < sla becomes <=."},
    {"operator": "cmp_swap", "params": {"from": "Gt", "to": "GtE", "involves": ["sla", "age"]}, "description_private": "Fresh test sla > age becomes >=."},
    {"operator": "prepared_variant", "params": {}, "variant_code": TP_VARIANT, "description_private": "Reference with the SLA boundary defect (kept for publication validation only)."},
]
TP_SIGNALS = [
    {"label": "SLA boundary / breached definition", "pattern": r"breach|>=|at least|exact(ly)?|boundary|sla"},
    {"label": "severity ordering", "pattern": r"severity"},
    {"label": "tier ordering", "pattern": r"tier|gold|silver"},
    {"label": "oldest first", "pattern": r"created|oldest|older|age"},
    {"label": "id tie-break", "pattern": r"\bid\b|tie|string order"},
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
    ("inventory-ledger", "Inventory Ledger Reconciliation", "medium", IL_STATEMENT, IL_REF, IL_TESTS, IL_RECIPES, rubric(r"balances|negative_skus|movements_applied", IL_SIGNALS)),
    ("api-usage-log", "API Usage Log Analysis", "easy", AU_STATEMENT, AU_REF, AU_TESTS, AU_RECIPES, rubric(r"total_requests|by_key|slowest_ms", AU_SIGNALS)),
    ("ticket-priority", "Support Ticket Prioritisation", "hard", TP_STATEMENT, TP_REF, TP_TESTS, TP_RECIPES, rubric(r"\border\b|breached", TP_SIGNALS)),
]

if __name__ == "__main__":
    (ROOT / "challenges").mkdir(parents=True, exist_ok=True)
    for slug, title, diff, stmt, ref, tests, recipes, rub in CHALLENGES:
        expected(ref, tests)
        doc = {"schema": "forgeiq.challenge/1", "slug": slug, "title": title, "difficulty": diff, "language": "python",
               "statement_md": stmt, "starter_code": 'def solve(payload):\n    """Implement the contract from the challenge statement."""\n    raise NotImplementedError\n',
               "contract": {"function": "solve", "input": "JSON object", "output": "JSON-serialisable dict", "comparison": "strict JSON equality"},
               "time_limit_s": 2700, "token_budget": 15000, "warn_thresholds": [0.7, 0.9],
               "ai_policy": {"BUILD": True, "DEBUG": False}, "debug_policy": {"mode": "mutate_accepted_code", "fallback": "technical_review"},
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
    assert by[("BUILD", "H8")] == {"net_paise": 400, "count": 1, "transaction_ids": ["S3"]}
    assert by[("BUILD", "H9")] == {"net_paise": 300, "count": 2, "transaction_ids": ["N1", "N2"]}
    assert by[("BUILD", "H11")]["net_paise"] == 10**16 > 2**53 and by[("BUILD", "H11")]["count"] == 10000 and by[("BUILD", "H11")]["transaction_ids"][:2] == ["TX00000", "TX00001"]
    load = lambda n: {t["key"]: t["expected"] for t in json.loads((ROOT / f"challenges/{n}.json").read_text())["tests"]}
    assert load("inventory-ledger")["P1"] == {"balances": {"A": 6, "B": -2}, "negative_skus": ["B"], "movements_applied": 2}
    assert load("api-usage-log")["P1"] == {"total_requests": 2, "by_key": [{"api_key": "k1", "requests": 2, "errors": 1}], "slowest_ms": 90}
    assert load("api-usage-log")["D1"] == {"total_requests": 1, "by_key": [{"api_key": "k1", "requests": 1, "errors": 0}], "slowest_ms": 10}
    assert load("ticket-priority")["P1"] == {"order": ["b", "a", "c"], "breached": ["b"], "breached_count": 1}
    assert load("ticket-priority")["D1"] == {"order": ["late", "fresh"], "breached": ["late"], "breached_count": 1}
    print("challenge fixtures written:", [c[0] for c in CHALLENGES])
