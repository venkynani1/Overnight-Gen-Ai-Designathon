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
    return out


def _js_auto(source: str, language: str = "javascript") -> list[tuple[str, dict, str]]:
    raw, out = source.encode(), []
    for frm, to in SWAP.items():
        for idx, (s, e) in enumerate(cmp_sites_js(source, {"from": frm}, language)):
            mutated = (raw[:s] + ops_for(language)[0][to].encode() + raw[e:]).decode()
            out.append(("cmp_swap", {"operator": "cmp_swap", "auto": True, "from": frm, "to": to, "site_index": idx, "byte_span": [s, e],
                                     "language": language}, mutated))
    return out


def auto_candidates(source: str, seed: int, language: str = "python") -> list[tuple[str, dict, str]]:
    """Deterministic: the same code and seed always give the same ordered list. Off-by-one defects first (they read
    like real bugs), then comparison flips; each group rotated by the seed so different candidates get different bugs."""
    cands = _py_auto(source) if language == "python" else _js_auto(source, language)
    cands = sorted({c[2]: c for c in cands if c[2] != source}.values(), key=lambda c: (c[0] != "off_by_one", c[1]["byte_span"][0]))
    obo = [c for c in cands if c[0] == "off_by_one"]
    cmp_ = [c for c in cands if c[0] != "off_by_one"]
    rot = lambda xs: xs[seed % len(xs):] + xs[:seed % len(xs)] if xs else xs
    return (rot(obo) + rot(cmp_))[:AUTO_MAX]
