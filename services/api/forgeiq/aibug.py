"""AI-planted DEBUG bug.

Used when a problem has no debug setup of its own (no bug rule from the author), and as a fallback when no
deterministic mutation of the candidate's code fits. The model proposes a few small, realistic defects in the
candidate's OWN passing code; every proposal is then checked by REAL test runs before it can be used. The model never
decides correctness: only the tests do. The candidate's assistant is not involved and the call is recorded as platform
usage, never charged to the candidate's prompts or tokens.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import re
import uuid

from . import models as m
from .db import session_scope

BUG_SYSTEM = """You prepare the DEBUG round of a coding assessment. You receive a candidate's WORKING solution and the
problem it solves. Propose up to 3 alternative versions of the file, each containing exactly ONE realistic bug of the
kind a developer really makes: a wrong boundary, a reversed or missing tie-breaker, a wrong comparison, an off-by-one,
a wrong initial value, a mishandled edge case or a wrong field used.

Rules for every proposal:
- Change at most 2 lines. Keep everything else byte-for-byte identical, including names, the solve entry point,
  imports and formatting.
- The program must still compile and run without crashing on normal inputs; the bug must give WRONG RESULTS for some
  ordinary inputs, not only for exotic ones.
- Do not add or edit comments, do not hint at the bug, do not change the function signature.
- The proposals must differ from each other.

Return ONLY a JSON object: {"bugs": [{"summary": "<one short sentence for the reviewer>", "code": "<the complete file>"}]}"""

MAX_CHANGED_LINES = 3


def _changed_lines(a: str, b: str) -> int:
    return sum(1 for l in difflib.unified_diff(a.splitlines(), b.splitlines(), lineterm="", n=0)
               if l[:1] in "+-" and not l.startswith(("+++", "---")))


def _acceptable(source: str, code: str) -> bool:
    if not code or code.strip() == source.strip():
        return False
    if _changed_lines(source, code) > 2 * MAX_CHANGED_LINES:     # a changed line counts once removed and once added
        return False
    added = [l for l in difflib.ndiff(source.splitlines(), code.splitlines()) if l.startswith("+ ")]
    return not any(re.search(r"(#|//|/\*).*\b(bug|defect|wrong|error|fix)\b", l, re.I) for l in added)


def propose(session_id: str, source: str, language: str, statement: str, report: dict | None = None, hint: str | None = None) -> list[tuple[str, str]]:
    """Ask the session's live provider for candidate bugs. Returns [(summary, mutated_code)]; [] when no live model is
    available (replay and test sessions) or the call fails, in which case the caller uses its deterministic options."""
    from . import ledger
    from .providers import get_provider
    from .scoring import evaluator_model
    from .languages import LABELS
    with session_scope() as db:
        sess = db.get(m.Session, session_id)
        report = report if report is not None else {}
        if sess is None or sess.provider not in ("anthropic", "aicredits", "own_key"):
            report["error"] = "no live AI provider for this session"
            return []
        from .scoring import org_of
        model = evaluator_model(sess, db)
        provider = get_provider(sess.provider, model, org_of(db, sess))
        if not provider.validate_configuration().get("ready"):
            report["error"] = "AI provider not configured"
            return []
        user = (f"<problem>\n{statement.strip()}\n</problem>\n\n<language>{LABELS.get(language, language)}</language>\n\n"
                f"<working_solution>\n{source}\n</working_solution>\n\n"
                + (f"<author_bug_example>\nThe problem author wants this KIND of bug. Here it is in the author's own solution (a diff):\n{hint}\n"
                   "Plant the same kind of mistake in the candidate's code above (adapted to their names and structure).\n</author_bug_example>\n\n" if hint else "")
                + "Return the JSON object now.")
        req = m.ModelRequest(session_id=session_id, idempotency_key=f"debugprep:{hashlib.sha256((session_id + user).encode()).hexdigest()[:24]}:{uuid.uuid4().hex[:12]}",
                             purpose="DEBUG_PREP", provider=sess.provider, model=model, state="STREAMING", settings={"max_tokens": 4000})
        db.add(req)
        db.flush()
        text, final = "", None
        try:
            for e in provider.stream_completion(BUG_SYSTEM, [{"role": "user", "content": user}], 4000, {}):
                if e["type"] == "delta":
                    text += e["text"]
                elif e["type"] == "final":
                    final = e
        except Exception as e:
            req.state, req.error = "PENDING_RECONCILIATION", f"{type(e).__name__}: {str(e)[:250]}"
            report["error"] = req.error[:160]
            return []
        if final is None:
            req.state, req.error = "PENDING_RECONCILIATION", "stream ended without final usage"
            return []
        req.state = "COMPLETED"
        ledger.record_platform_usage(db, session_id, req, final["usage"], provider.normalize_usage(final["usage"]),
                                     final.get("usage_source") or provider.usage_source)
    mm = re.search(r"\{.*\}", text, re.S)
    try:
        bugs = json.loads(mm.group(0)).get("bugs", []) if mm else []
    except ValueError:
        report["error"] = "AI reply was not valid JSON"
        return []
    if not bugs:
        report["error"] = "AI proposed no bugs"
    out = []
    for b in bugs[:3]:
        code = b.get("code") if isinstance(b, dict) else None
        code = re.sub(r"^```[A-Za-z#+]*\s*\n|\n?```\s*$", "", code or "")
        if source.endswith("\n") and not code.endswith("\n"):
            code += "\n"
        if _acceptable(source, code):
            out.append((str(b.get("summary") or "AI-planted defect")[:200], code))
    return out
