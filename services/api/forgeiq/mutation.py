"""Reproducible bug injection for Python.

A challenge carries an ordered, finite catalog of recipes. `cmp_swap` performs one
small semantic AST-located mutation (a comparison operator) on a copy of the
accepted code, editing only the operator characters so formatting is preserved.
`prepared_variant` is the disclosed fallback: an equivalent prevalidated debug
starter, used when no catalog mutation applies to the candidate's solution.
The same (source, recipe, seed) always yields the same mutated source and hash.
"""
from __future__ import annotations

import ast
import difflib
import hashlib
import re

OPS = {"Gt": ">", "GtE": ">=", "Lt": "<", "LtE": "<=", "Eq": "==", "NotEq": "!="}
OP_RE = {">": r"(?<![<>=!-])>(?!=)", ">=": r">=", "<": r"(?<![<>=!])<(?!=)", "<=": r"<=", "==": r"==", "!=": r"!="}
MAX_ATTEMPTS = 6


def sha(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def unified(a: str, b: str) -> str:
    return "".join(difflib.unified_diff(a.splitlines(True), b.splitlines(True), "accepted", "debug", n=2))


def _offsets(source: str) -> list[int]:
    offs, total = [], 0
    for line in source.encode().splitlines(True):
        offs.append(total)
        total += len(line)
    return offs


def cmp_sites(source: str, recipe: dict) -> list[tuple[int, int]]:
    """Byte spans of comparison operators matching the recipe, in source order."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    raw, offs = source.encode(), _offsets(source)
    src_op = OPS[recipe["from"]]
    sites = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]).__name__ == recipe["from"]):
            continue
        seg = ast.get_source_segment(source, node) or ""
        if recipe.get("involves") and not any(tok in seg for tok in recipe["involves"]):
            continue
        start = offs[node.left.end_lineno - 1] + node.left.end_col_offset
        comp = node.comparators[0]
        end = offs[comp.lineno - 1] + comp.col_offset
        mm = re.search(OP_RE[src_op], raw[start:end].decode())
        if mm:
            sites.append((start + mm.start(), start + mm.end()))
    return sorted(sites)


JS_OPS = {"Gt": ">", "GtE": ">=", "Lt": "<", "LtE": "<=", "Eq": "===", "NotEq": "!=="}
JS_RE = {">": r"(?<![<>=!-])>(?![=>])", ">=": r"(?<![<>=!])>=", "<": r"(?<![<>=!])<(?![=<])", "<=": r"(?<![<>=!])<=",
         "===": r"===", "!==": r"!=="}


# C, C++, Java, C# and Go use == and != (JavaScript's === / !== are handled separately).
CLIKE_OPS = {"Gt": ">", "GtE": ">=", "Lt": "<", "LtE": "<=", "Eq": "==", "NotEq": "!="}
CLIKE_RE = {">": r"(?<![<>=!-])>(?![=>])", ">=": r"(?<![<>=!])>=", "<": r"(?<![<>=!])<(?![=<])", "<=": r"(?<![<>=!])<=",
            "==": r"(?<![=!<>])==(?!=)", "!=": r"!=(?!=)"}


def ops_for(language: str):
    return (JS_OPS, JS_RE) if language == "javascript" else (CLIKE_OPS, CLIKE_RE)


def cmp_sites_js(source: str, recipe: dict, language: str = "javascript") -> list[tuple[int, int]]:
    """JavaScript and C-family languages: comparison operators on code lines that mention the recipe's words
    (// comments and #include lines skipped). Deterministic and byte-exact, like the Python AST version."""
    raw, out, pos = source.encode(), [], 0
    OPSX, REX = ops_for(language)
    op = OPSX[recipe["from"]]
    for line in source.splitlines(True):
        code = line.split("//", 1)[0]
        if code.lstrip().startswith("#"):      # C/C++ preprocessor lines (#include <...>)
            code = ""
        b0 = len(source[:pos].encode())
        scan = re.sub(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|`[^`]*`', lambda q: " " * len(q.group(0)), code)   # never inside string literals
        if not recipe.get("involves") or any(tok in code for tok in recipe["involves"]):
            for mm in re.finditer(REX[op], scan):
                s = b0 + len(code[:mm.start()].encode())
                out.append((s, s + len(op)))
        pos += len(line)
    return sorted(out)


def apply_cmp_swap(source: str, recipe: dict, seed: int, language: str = "python") -> tuple[str, dict] | None:
    if language != "python":
        sites = cmp_sites_js(source, recipe, language)
        if not sites:
            return None
        idx = seed % len(sites)
        s, e = sites[idx]
        raw = source.encode()
        mutated = (raw[:s] + ops_for(language)[0][recipe["to"]].encode() + raw[e:]).decode()
        return mutated, {"operator": "cmp_swap", "from": recipe["from"], "to": recipe["to"], "involves": recipe.get("involves"),
                         "site_index": idx, "site_count": len(sites), "byte_span": [s, e], "language": language}
    sites = cmp_sites(source, recipe)
    if not sites:
        return None
    idx = seed % len(sites)
    s, e = sites[idx]
    raw = source.encode()
    mutated = (raw[:s] + OPS[recipe["to"]].encode() + raw[e:]).decode()
    try:
        ast.parse(mutated)
    except SyntaxError:
        return None
    return mutated, {"operator": "cmp_swap", "from": recipe["from"], "to": recipe["to"],
                     "involves": recipe.get("involves"), "site_index": idx, "site_count": len(sites),
                     "byte_span": [s, e]}


def candidates(source: str, recipes: list[dict], seed: int, language: str = "python"):
    """Yield (operator, stored_recipe, mutated_code, fallback_type) in catalog order, bounded."""
    n = 0
    for r in recipes:
        if n >= MAX_ATTEMPTS:
            return
        if r["operator"] == "cmp_swap":
            res = apply_cmp_swap(source, r["params"], seed, language)
            if res:
                n += 1
                yield "cmp_swap", res[1], res[0], "NONE"
        elif r["operator"] == "prepared_variant" and r.get("variant_code"):
            n += 1
            yield "prepared_variant", {"operator": "prepared_variant", "recipe_ordinal": r.get("ordinal", 0)}, r["variant_code"], "PREPARED_VARIANT"


def replay(source: str, stored_recipe: dict, seed: int, variant_code: str | None = None) -> str:
    """Re-derive the mutated source from the stored recipe (used to prove reproducibility)."""
    if stored_recipe["operator"] == "prepared_variant":
        return variant_code or ""
    if stored_recipe["operator"] == "multi_bug":   # each defect's exact edit of the accepted code, applied from the end
        out = source
        for st, en, new in sorted((b["edit"] for b in stored_recipe["bugs"]), key=lambda x: -x[0]):
            out = out[:st] + new + out[en:]
        return out
    res = apply_cmp_swap(source, {"from": stored_recipe["from"], "to": stored_recipe["to"],
                                  "involves": stored_recipe.get("involves")}, seed, stored_recipe.get("language", "python"))
    if res is None:
        raise ValueError("recipe no longer applies to this source")
    return res[0]


# ---- Automatic fallback: one small defect in the candidate's OWN code -------------------------------------------
# Used when the problem's registered rule does not apply (for example an uploaded problem whose rule names variables
# from its reference solution, while the candidate's AI-written code uses different names). Every candidate mutant is
# still validated against the problem's DEBUG tests before use; nothing here substitutes a different exercise.
SWAP = {"LtE": "Lt", "Lt": "LtE", "GtE": "Gt", "Gt": "GtE", "Eq": "NotEq", "NotEq": "Eq"}
AUTO_MAX = 16


def _py_value_auto(source: str, tree) -> list[tuple[str, dict, str]]:
    """Everyday slips beyond comparisons: a starting value off by one (0 -> 1), + and - swapped, `and`/`or` swapped,
    min/max swapped, an aggregate that drops its last element. Each is one small edit at one site."""
    raw, offs, out = source.encode(), _offsets(source), []
    span = lambda n: (offs[n.lineno - 1] + n.col_offset, offs[n.end_lineno - 1] + n.end_col_offset)
    def add(kind, node, new):
        s, e = span(node)
        out.append(("value_slip", {"operator": "value_slip", "auto": True, "kind": kind, "line": node.lineno, "byte_span": [s, e]},
                    (raw[:s] + new.encode() + raw[e:]).decode()))
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and node.lineno == node.end_lineno:
            vals = node.value.elts if isinstance(node.value, ast.Tuple) else [node.value]
            for v in vals:   # initial values: `total = 0` -> `total = 1`, `a, b = 0, 1` -> `a, b = 1, 1`
                if isinstance(v, ast.Constant) and type(v.value) is int and abs(v.value) <= 2:
                    add("initial_value", v, str(v.value + 1))
        elif isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)) and node.lineno == node.end_lineno:
            if not (isinstance(node.right, ast.Constant) and node.right.value == 1):   # +-1 is covered by off-by-one
                ls, le = span(node.left)
                rs, _ = span(node.right)
                s, e = span(node)
                mid = raw[le:rs].decode().replace("+", "\0").replace("-", "+").replace("\0", "-")
                out.append(("value_slip", {"operator": "value_slip", "auto": True, "kind": "plus_minus", "line": node.lineno, "byte_span": [s, e]},
                            (raw[:le] + mid.encode() + raw[rs:]).decode()))
        elif isinstance(node, ast.BoolOp) and node.lineno == node.end_lineno:
            s, e = span(node)
            text = raw[s:e].decode()
            frm, to = (" and ", " or ") if isinstance(node.op, ast.And) else (" or ", " and ")
            if text.count(frm) == 1:
                add("and_or", node, text.replace(frm, to))
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("min", "max"):
            add("min_max", node.func, "max" if node.func.id == "min" else "min")
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("sum", "len") and len(node.args) == 1
              and isinstance(node.args[0], (ast.Name, ast.Attribute, ast.Subscript))):
            a0 = node.args[0]
            s, e = span(a0)
            add("drops_last", a0, raw[s:e].decode() + "[:-1]")
    for node in ast.walk(tree):
        if isinstance(node, ast.AugAssign) and isinstance(node.op, (ast.Add, ast.Sub)) and node.lineno == node.end_lineno:
            ts, te = span(node.target)
            vs, _ = span(node.value)
            mid = raw[te:vs].decode()
            if mid.count("+=") + mid.count("-=") == 1:
                new = mid.replace("+=", "-=") if "+=" in mid else mid.replace("-=", "+=")
                out.append(("value_slip", {"operator": "value_slip", "auto": True, "kind": "plus_minus_assign", "line": node.lineno},
                            (raw[:te] + new.encode() + raw[vs:]).decode()))
        elif isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], (ast.In, ast.NotIn)) and node.lineno == node.end_lineno:
            ls, le = span(node.left)
            rs, _ = span(node.comparators[0])
            mid = raw[le:rs].decode()
            new = mid.replace("not in", "in", 1) if isinstance(node.ops[0], ast.NotIn) else mid.replace("in", "not in", 1)
            out.append(("value_slip", {"operator": "value_slip", "auto": True, "kind": "in_not_in", "line": node.lineno},
                        (raw[:le] + new.encode() + raw[rs:]).decode()))
        elif isinstance(node, ast.Subscript) and isinstance(node.slice, (ast.Constant, ast.UnaryOp)) and node.lineno == node.end_lineno:
            sl = node.slice
            val = sl.value if isinstance(sl, ast.Constant) else (-sl.operand.value if isinstance(sl.op, ast.USub) and isinstance(sl.operand, ast.Constant) else None)
            if type(val) is int and val in (0, -1, 1):
                add("index", sl, {0: "-1", -1: "0", 1: "0"}[val])
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "sorted" and node.args
              and not any(k.arg == "reverse" for k in node.keywords) and node.lineno == node.end_lineno):
            s, e = span(node)
            out.append(("order_swap", {"operator": "order_swap", "auto": True, "kind": "sort_reversed", "line": node.lineno},
                        (raw[:e - 1] + b", reverse=True" + raw[e - 1:]).decode()))
    return out[:40]


def _py_auto(source: str) -> list[tuple[str, dict, str]]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    raw, offs, out = source.encode(), _offsets(source), []
    for node in ast.walk(tree):
        # off-by-one in a range() bound: `x + 1` -> `x`, `x - 1` -> `x`
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "range":
            for arg in node.args:
                if (isinstance(arg, ast.BinOp) and isinstance(arg.op, (ast.Add, ast.Sub)) and isinstance(arg.right, ast.Constant)
                        and arg.right.value == 1 and arg.end_lineno == arg.lineno):
                    s, e = offs[arg.lineno - 1] + arg.col_offset, offs[arg.end_lineno - 1] + arg.end_col_offset
                    ls, le = offs[arg.left.lineno - 1] + arg.left.col_offset, offs[arg.left.end_lineno - 1] + arg.left.end_col_offset
                    mutated = (raw[:s] + raw[ls:le] + raw[e:]).decode()
                    out.append(("off_by_one", {"operator": "off_by_one", "auto": True, "line": arg.lineno, "byte_span": [s, e]}, mutated))
    for frm, to in SWAP.items():
        recipe = {"from": frm, "to": to}
        for idx, (s, e) in enumerate(cmp_sites(source, recipe)):
            mutated = (raw[:s] + OPS[to].encode() + raw[e:]).decode()
            try:
                ast.parse(mutated)
            except SyntaxError:
                continue
            out.append(("cmp_swap", {"operator": "cmp_swap", "auto": True, "from": frm, "to": to, "site_index": idx, "byte_span": [s, e]}, mutated))
    for c in _py_key_auto(source, tree) + _order_auto(source, "python") + _py_value_auto(source, tree):
        try:
            ast.parse(c[2])
        except SyntaxError:
            continue
        out.append(c)
    return out


def _js_auto(source: str, language: str = "javascript") -> list[tuple[str, dict, str]]:
    raw, out = source.encode(), []
    for frm, to in SWAP.items():
        for idx, (s, e) in enumerate(cmp_sites_js(source, {"from": frm}, language)):
            mutated = (raw[:s] + ops_for(language)[0][to].encode() + raw[e:]).decode()
            out.append(("cmp_swap", {"operator": "cmp_swap", "auto": True, "from": frm, "to": to, "site_index": idx, "byte_span": [s, e],
                                     "language": language}, mutated))
    return out


# ---- Ordering defects: sort keys and comparators -----------------------------------------------------------------
# Ordering problems are usually solved without a single comparison operator: Python `sorted(..., key=lambda t: (...))`,
# JavaScript/C comparators `a.x - b.x`, Java `compareTo`/`Integer.compare`, C# `OrderBy(...).ThenBy(...)`. A
# reversed tie-breaker is the classic bug there, so these operators reverse ONE ordering criterion.
_PATH = r"(?:\.\w+(?:\([^()]*\))?|\[[^\[\]]+\])+"
_SUB = re.compile(r"\b([A-Za-z_]\w*)(" + _PATH + r")\s*-\s*([A-Za-z_]\w*)\2(?![\w.\[(])")
_CMP_CALL = re.compile(r"\b(compare|Compare|cmp|strcmp)\(\s*([A-Za-z_]\w*)(" + _PATH + r")\s*,\s*([A-Za-z_]\w*)\3\s*\)")
_CMP_METHOD = re.compile(r"\b([A-Za-z_]\w*)(" + _PATH + r")\.(compareTo|localeCompare|CompareTo)\(\s*([A-Za-z_]\w*)\2\s*\)")
_LINQ = re.compile(r"\.(OrderBy|ThenBy|OrderByDescending|ThenByDescending)\(")
_JAVA_KEY = re.compile(r"\b(comparingInt|thenComparingInt|comparingLong|thenComparingLong|comparingDouble|thenComparingDouble)\(")


def _close(source: str, i: int) -> int:
    """Index of the parenthesis closing the one opened just before i, or -1."""
    depth = 1
    while i < len(source):
        depth += {"(": 1, ")": -1}.get(source[i], 0)
        if depth == 0:
            return i
        i += 1
    return -1


def _order_auto(source: str, language: str) -> list[tuple[str, dict, str]]:
    out = []
    def add(kind, s, e, text):
        out.append(("order_swap", {"operator": "order_swap", "auto": True, "kind": kind, "byte_span": [s, e], "language": language},
                    source[:s] + text + source[e:]))
    for m in _SUB.finditer(source):
        if m.group(1) != m.group(3):
            add("comparator_subtraction", m.start(), m.end(), f"{m.group(3)}{m.group(2)} - {m.group(1)}{m.group(2)}")
    for m in _CMP_CALL.finditer(source):
        if m.group(2) != m.group(4):
            add("compare_arguments", m.start(), m.end(), f"{m.group(1)}({m.group(4)}{m.group(3)}, {m.group(2)}{m.group(3)})")
    for m in _CMP_METHOD.finditer(source):
        if m.group(1) != m.group(4):
            add("compare_receiver", m.start(), m.end(), f"{m.group(4)}{m.group(2)}.{m.group(3)}({m.group(1)}{m.group(2)})")
    if language == "csharp":
        flip = {"OrderBy": "OrderByDescending", "ThenBy": "ThenByDescending", "OrderByDescending": "OrderBy", "ThenByDescending": "ThenBy"}
        for m in _LINQ.finditer(source):
            add("linq_direction", m.start(1), m.end(1), flip[m.group(1)])
    if language == "java":
        for m in _JAVA_KEY.finditer(source):
            end = _close(source, m.end())
            arrow = source.find("->", m.end(), end if end > 0 else m.end())
            if end > 0 and arrow > 0:
                body = source[arrow + 2:end].strip()
                s = source.index(body, arrow + 2)
                add("key_direction", s, s + len(body), f"-({body})")
    return out


def _py_key_auto(source: str, tree) -> list[tuple[str, dict, str]]:
    """Python sort keys: negate one element of a key tuple (a reversed criterion) or swap two neighbouring elements
    (criteria in the wrong priority). A negated string fails at run time and is discarded by validation."""
    raw, offs, out = source.encode(), _offsets(source), []
    span = lambda n: (offs[n.lineno - 1] + n.col_offset, offs[n.end_lineno - 1] + n.end_col_offset)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        for kw in node.keywords:
            if kw.arg != "key" or not isinstance(kw.value, ast.Lambda):
                continue
            body = kw.value.body
            elts = body.elts if isinstance(body, ast.Tuple) else [body]
            for i, el in enumerate(elts):
                s, e = span(el)
                text = raw[s:e].decode()
                if isinstance(el, ast.Constant):
                    continue
                if isinstance(el, ast.UnaryOp) and isinstance(el.op, ast.USub):
                    os_, oe = span(el.operand)
                    new = raw[os_:oe]
                else:
                    new = (("-" + text) if isinstance(el, (ast.Name, ast.Subscript, ast.Attribute, ast.Call)) else f"-({text})").encode()
                out.append(("order_swap", {"operator": "order_swap", "auto": True, "kind": "key_direction", "line": el.lineno,
                                           "byte_span": [s, e]}, (raw[:s] + new + raw[e:]).decode()))
            for a, b in zip(elts, elts[1:]):
                (sa, ea), (sb, eb) = span(a), span(b)
                if a.end_lineno is None or b.lineno is None:
                    continue
                mutated = raw[:sa] + raw[sb:eb] + raw[ea:sb] + raw[sa:ea] + raw[eb:]
                out.append(("order_swap", {"operator": "order_swap", "auto": True, "kind": "key_priority", "line": a.lineno,
                                           "byte_span": [sa, eb]}, mutated.decode()))
    return out


def auto_candidates(source: str, seed: int, language: str = "python") -> list[tuple[str, dict, str]]:
    """Deterministic: the same code and seed always give the same ordered list. Off-by-one defects first (they read
    like real bugs), then comparison flips; each group rotated by the seed so different candidates get different bugs."""
    cands = _py_auto(source) if language == "python" else _js_auto(source, language) + _order_auto(source, language)
    cands = sorted({c[2]: c for c in cands if c[2] != source}.values(), key=lambda c: (c[0] != "off_by_one", edit_of(source, c[2])[0]))
    obo = [c for c in cands if c[0] == "off_by_one"]
    cmp_ = [c for c in cands if c[0] != "off_by_one"]
    rot = lambda xs: xs[seed % len(xs):] + xs[:seed % len(xs)] if xs else xs
    return (rot(obo) + rot(cmp_))[:AUTO_MAX]


# ---- Several defects at once (debug round) -------------------------------------------------------------------------
# The debug round plants BUG_TARGET defects of mixed kinds in the candidate's own accepted code: comparison operators
# (< > = flips), wrong output text, and logic slips (off-by-one, wrong starting value, + / - swapped, and/or swapped,
# min/max swapped, reversed sort criterion). Every defect is first confirmed ON ITS OWN by real test runs (it breaks at
# least one test), so a candidate who fixes four of five still sees a failing test.
BUG_TARGET = 5
KIND = {"cmp_swap": "operator", "output_slip": "output"}   # everything else is a logic slip


def kind_of(op: str) -> str:
    return KIND.get(op, "logic")


def edit_of(source: str, mutated: str) -> tuple[int, int, str]:
    """The one contiguous region where `mutated` differs from `source`: (start, end) in source, and the new text."""
    p = 0
    while p < min(len(source), len(mutated)) and source[p] == mutated[p]:
        p += 1
    q = 0
    while q < min(len(source), len(mutated)) - p and source[len(source) - 1 - q] == mutated[len(mutated) - 1 - q]:
        q += 1
    return p, len(source) - q, mutated[p:len(mutated) - q]


_STR = re.compile(r'"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'')
_OUT_LINE = re.compile(r"\b(print|println|printf|puts|console\.log|System\.out|Console\.Write|fmt\.Print|cout|return|yield)\b")


def _slip_text(body: str) -> str | None:
    """A believable typo in a piece of output text: a lost separator space, a changed separator, or a capital letter."""
    if not body or body.startswith("\\") or "{" in body or "%" in body and len(body) <= 3:
        return None
    if ": " in body:
        return body.replace(": ", ":", 1)
    if ", " in body:
        return body.replace(", ", ",", 1)
    if " " in body.strip():
        i = body.index(" ", len(body) - len(body.lstrip()))
        return body[:i] + body[i + 1:]
    if body in (" ", ","):
        return "," if body == " " else ";"
    if body[0].isalpha():
        return (body[0].lower() if body[0].isupper() else body[0].upper()) + body[1:]
    return None


def output_slips(source: str, language: str = "python") -> list[tuple[str, dict, str]]:
    """Wrong output: one string literal on a print/return line gets a small typo (one per line)."""
    out, pos = [], 0
    for no, line in enumerate(source.splitlines(True), 1):
        code = line.split("#", 1)[0] if language == "python" else line.split("//", 1)[0]
        if _OUT_LINE.search(code) and not code.lstrip().startswith(("#include", "import", "from ", "using ", "package ")):
            for mm in _STR.finditer(code):
                lit = mm.group(0)
                prefix = code[max(0, mm.start() - 1):mm.start()]
                if prefix.isalpha() and prefix.lower() not in ("f",):   # b"", r"" and similar
                    continue
                new = _slip_text(lit[1:-1])
                if new is None:
                    continue
                s, e = pos + mm.start(), pos + mm.end()
                out.append(("output_slip", {"operator": "output_slip", "auto": True, "kind": "output_text", "line": no,
                                            "from": lit, "to": lit[0] + new + lit[-1]}, source[:s] + lit[0] + new + lit[-1] + source[e:]))
        pos += len(line)
    return out


_INIT = re.compile(r"(?<![=!<>+\-*/%&|^])=\s*(0|1)\s*;")
_ANDOR = re.compile(r"&&|\|\|")
_PM = re.compile(r"(?<=[\w\])]) ([+-]) (?=[A-Za-z_(])")


def logic_slips_clike(source: str, language: str) -> list[tuple[str, dict, str]]:
    """C-family and JavaScript: wrong starting value, && / || swapped, + / - swapped (one site each per line)."""
    out, pos = [], 0
    for no, line in enumerate(source.splitlines(True), 1):
        code = line.split("//", 1)[0]
        scan = re.sub(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|`[^`]*`', lambda q: " " * len(q.group(0)), code)
        if not code.lstrip().startswith("#"):
            for rx, kind, fn in ((_INIT, "initial_value", lambda g: g.group(0).replace(g.group(1), "1" if g.group(1) == "0" else "0")),
                                 (_ANDOR, "and_or", lambda g: "||" if g.group(0) == "&&" else "&&"),
                                 (_PM, "plus_minus", lambda g: " - " if g.group(1) == "+" else " + ")):
                mm = rx.search(scan)
                if mm:
                    s, e = pos + mm.start(), pos + mm.end()
                    out.append(("value_slip", {"operator": "value_slip", "auto": True, "kind": kind, "line": no, "language": language},
                                source[:s] + fn(mm) + source[e:]))
        pos += len(line)
    return out


def bug_pool(source: str, seed: int, language: str = "python", limit: int = 30) -> list[tuple[str, dict, str]]:
    """Candidate single defects for the multi-bug round, alternating kinds (operator, output, logic) so the first
    confirmed ones are already a mix. Deterministic for a given code and seed."""
    if language == "python":
        base = _py_auto(source)
    else:
        base = _js_auto(source, language) + _order_auto(source, language) + logic_slips_clike(source, language)
    cands = {c[2]: c for c in base + output_slips(source, language) if c[2] != source}
    groups: dict[str, list] = {"operator": [], "output": [], "logic": []}
    for c in sorted(cands.values(), key=lambda c: edit_of(source, c[2])[0]):
        groups[kind_of(c[0])].append(c)
    for k, xs in groups.items():   # rotate by the seed so different candidates get different bugs
        if xs:
            r = seed % len(xs)
            groups[k] = xs[r:] + xs[:r]
    out = []
    while any(groups.values()) and len(out) < limit:
        for k in ("operator", "output", "logic"):
            if groups[k]:
                out.append(groups[k].pop(0))
    return out


def _line(source: str, i: int) -> int:
    return source.count("\n", 0, i)


def pick_set(source: str, effective: list[tuple[str, dict, str]], target: int = BUG_TARGET) -> list[tuple[str, dict, str]]:
    """Choose up to `target` confirmed defects covering as many kinds as possible: on separate lines first, then at
    most two on a line when they do not touch."""
    chosen, lines, spans = [], {}, []
    def fits(c, per_line):
        s, e, _ = edit_of(source, c[2])
        ls = set(range(_line(source, s), _line(source, max(s, e - 1)) + 1))
        apart = all(e + 1 < a or b + 1 < s for a, b in spans)   # never touching another defect
        return ls, apart and all(lines.get(x, 0) < per_line for x in ls)
    order = list(effective)
    for want_new_kind, per_line in ((True, 1), (False, 1), (False, 2)):
        for c in order:
            if len(chosen) >= target or c in chosen:
                continue
            if want_new_kind and kind_of(c[0]) in {kind_of(x[0]) for x in chosen}:
                continue
            ls, ok = fits(c, per_line)
            if ok:
                chosen.append(c)
                st, en, _ = edit_of(source, c[2])
                spans.append((st, en))
                for x in ls:
                    lines[x] = lines.get(x, 0) + 1
    return chosen


def combine(source: str, picks: list[tuple[str, dict, str]]) -> str:
    """Apply several non-overlapping single defects together (from the end of the file backwards)."""
    out = source
    for s, e, new in sorted((edit_of(source, c[2]) for c in picks), key=lambda x: -x[0]):
        out = out[:s] + new + out[e:]
    return out
