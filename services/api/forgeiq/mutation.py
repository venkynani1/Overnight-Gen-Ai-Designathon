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


def cmp_sites_js(source: str, recipe: dict) -> list[tuple[int, int]]:
    """JavaScript: comparison operators on code lines that mention the recipe's words (comments skipped).
    Deterministic and byte-exact, like the Python AST version."""
    raw, out, pos = source.encode(), [], 0
    op = JS_OPS[recipe["from"]]
    for line in source.splitlines(True):
        code = line.split("//", 1)[0]
        b0 = len(source[:pos].encode())
        if not recipe.get("involves") or any(tok in code for tok in recipe["involves"]):
            for mm in re.finditer(JS_RE[op], code):
                s = b0 + len(code[:mm.start()].encode())
                out.append((s, s + len(op)))
        pos += len(line)
    return sorted(out)


def apply_cmp_swap(source: str, recipe: dict, seed: int, language: str = "python") -> tuple[str, dict] | None:
    if language == "javascript":
        sites = cmp_sites_js(source, recipe)
        if not sites:
            return None
        idx = seed % len(sites)
        s, e = sites[idx]
        raw = source.encode()
        mutated = (raw[:s] + JS_OPS[recipe["to"]].encode() + raw[e:]).decode()
        return mutated, {"operator": "cmp_swap", "from": recipe["from"], "to": recipe["to"], "involves": recipe.get("involves"),
                         "site_index": idx, "site_count": len(sites), "byte_span": [s, e], "language": "javascript"}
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
