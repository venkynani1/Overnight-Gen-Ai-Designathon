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


def ensure_debug_suite(cv: m.ChallengeVersion) -> bool:
    """A problem without DEBUG tests reuses its BUILD tests for the DEBUG round (same visibility, no roles).
    Returns True when the suite was derived."""
    if any(t.suite == "DEBUG" for t in cv.tests):
        return False
    n = max((t.ordinal for t in cv.tests), default=-1) + 1
    for i, t in enumerate([t for t in cv.tests if t.suite == "BUILD"]):
        cv.tests.append(m.TestCase(suite="DEBUG", visibility=t.visibility, key="D-" + t.key, name=t.name, input=t.input,
                                   expected=t.expected, weight=t.weight, tags=[], ordinal=n + i))
    return True


def ai_debug(cv: m.ChallengeVersion) -> bool:
    """The author gave no comparison rule: the debug bug is planted per candidate (AI first, deterministic fallback).
    An author-written buggy version, if any, tells the AI which kind of bug to plant."""
    return not any(r.operator == "cmp_swap" for r in cv.bug_recipes)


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
    if not 10 <= len(build) <= 16:
        err(f"Each problem needs 10 to 16 build test cases; this one has {len(build)}.")
    roles = any(t.tags for t in debug)
    if not debug:
        err("DEBUG suite is empty.")
    elif not any(t.visibility == "PUBLIC" for t in debug):
        err("DEBUG suite needs at least one public test.")
    elif roles and not any("defect" in (t.tags or []) and t.visibility == "PUBLIC" for t in debug):
        err("DEBUG suite needs a public test tagged 'defect'.")
    elif roles and not any("stable" in (t.tags or []) for t in debug):
        err("DEBUG suite needs at least one regression test tagged 'stable'.")
    if cv.reference is None:
        err("A reference solution is required.")
    try:
        ast.parse(cv.starter_code)
    except SyntaxError as e:
        err(f"Starter code does not parse: {e}")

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
        if ai_debug(cv):
            # No author rule: report whether a deterministic bug exists for the reference as a fallback; the AI plants
            # the bug per candidate at run time, and every planted bug is still checked against these tests.
            # informational only, so at most 3 tries (each is a sandbox run)
            fb = next((op for op, _, code in mutation.auto_candidates(cv.reference.code, 0)[:3] if validate_mutant(run_suite(code, debug))["valid"]), None)
            report["checks"]["debug_bug"] = {"mode": "ai_per_candidate", "deterministic_fallback_for_reference": fb}
        elif not any(x.get("valid") for x in recs):
            err("No bug recipe produces a validated mutant.")
    except RunnerUnavailable as e:
        err(f"Runner became unavailable during validation: {e}")
    report["ok"] = not report["errors"]
    return report
