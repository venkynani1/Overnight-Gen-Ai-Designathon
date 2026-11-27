"""Publication validation: a challenge version can be published only after its reference
solution and its bug recipes have been checked by REAL runs on the isolated runner."""
from __future__ import annotations

import ast
import hashlib
import json

from . import models as m
from . import mutation
from .runner import RunnerUnavailable, get_runner
from .tasks import run_suite, validate_mutant


def content_hash(cv: m.ChallengeVersion) -> str:
    body = {"statement": cv.statement_md, "starter": cv.starter_code, "ref": cv.reference.code if cv.reference else None,
            "tests": [[t.suite, t.visibility, t.key, t.input, t.expected, t.weight, t.tags] for t in cv.tests],
            "recipes": [[r.operator, r.params, r.variant_code] for r in cv.bug_recipes],
            "limits": [cv.time_limit_s, cv.token_budget, cv.warn_thresholds], "rubric": cv.rubric}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def validate_version(cv: m.ChallengeVersion) -> dict:
    report: dict = {"ok": False, "content_hash": content_hash(cv), "errors": [], "checks": {}, "validated_at": m.now().isoformat()}
    err = report["errors"].append
    runner = get_runner().validate()
    report["runner"] = {k: runner.get(k) for k in ("ready", "kind", "runtime_label", "reason")}
    if not runner.get("ready"):
        err(f"Isolated runner is not ready: {runner.get('reason') or runner.get('detail')}")
        return report
    build = [t for t in cv.tests if t.suite == "BUILD"]
    debug = [t for t in cv.tests if t.suite == "DEBUG"]
    if not any(t.visibility == "PUBLIC" for t in build) or not any(t.visibility == "HIDDEN" for t in build):
        err("BUILD suite needs at least one public and one hidden test.")
    if not any("defect" in (t.tags or []) and t.visibility == "PUBLIC" for t in debug):
        err("DEBUG suite needs a public test tagged 'defect'.")
    if not any("stable" in (t.tags or []) for t in debug):
        err("DEBUG suite needs at least one regression test tagged 'stable'.")
    if cv.reference is None:
        err("A reference solution is required.")
    try:
        ast.parse(cv.starter_code)
    except SyntaxError as e:
        err(f"Starter code does not parse: {e}")
    if not cv.bug_recipes or not any(r.operator == "prepared_variant" for r in cv.bug_recipes):
        err("At least one bug recipe and a prepared debug variant (fallback) are required.")
    if report["errors"]:
        return report
    try:
        ref = run_suite(cv.reference.code, cv.tests)
        bad = [r["test"].key for r in ref if r["outcome"] != "PASS"]
        report["checks"]["reference"] = {"passed": len(ref) - len(bad), "total": len(ref), "failing": bad}
        if bad:
            err(f"Reference solution fails: {', '.join(bad)}")
        starter = run_suite(cv.starter_code, build)
        report["checks"]["starter_build_passes"] = sum(r["outcome"] == "PASS" for r in starter)
        if all(r["outcome"] == "PASS" for r in starter):
            err("Starter code already passes every BUILD test.")
        recs = []
        for r in cv.bug_recipes:
            if r.operator == "cmp_swap":
                res = mutation.apply_cmp_swap(cv.reference.code, r.params, 0)
                code = res[0] if res else None
            else:
                code = r.variant_code
            if code is None:
                recs.append({"ordinal": r.ordinal, "operator": r.operator, "applies_to_reference": False})
                continue
            v = validate_mutant(run_suite(code, debug))
            recs.append({"ordinal": r.ordinal, "operator": r.operator, "applies_to_reference": True, "valid": v["valid"],
                         "defect_tests_failing": v["defect_fail"], "public_failing": v["public_failing"],
                         "stable_broken": v["stable_broken"], "mutated_sha": mutation.sha(code)[:12]})
            if r.operator == "prepared_variant" and not v["valid"]:
                err(f"Prepared variant (recipe {r.ordinal}) is not a valid debug starter: {v}")
        report["checks"]["recipes"] = recs
        if not any(x.get("valid") for x in recs):
            err("No bug recipe produces a validated mutant.")
    except RunnerUnavailable as e:
        err(f"Runner became unavailable during validation: {e}")
    report["ok"] = not report["errors"]
    return report
