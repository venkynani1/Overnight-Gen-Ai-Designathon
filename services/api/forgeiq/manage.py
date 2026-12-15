"""HexaIQ administrator workflow: editable assessments, problem upload from an Excel template, the results score sheet,
and a clean-up that removes demonstration data."""
from __future__ import annotations

import base64
import copy
import io
import json
import re
from datetime import datetime

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from pydantic import BaseModel, Field
from sqlalchemy import select, text

from . import models as m
from .auth import Ctx, role
from .db import get_db
from .service import DomainError, utcnow

router = APIRouter()
HEAD_FILL, HEAD_FONT = PatternFill("solid", fgColor="0B3B66"), Font(bold=True, color="FFFFFF")


def _own(db, ctx: Ctx, aid: str) -> m.Assessment:
    a = db.get(m.Assessment, aid)
    if a is None or a.org_id != ctx.user.org_id:
        raise DomainError(404, "not_found", "Assessment not found.")
    return a


# ------------------------------------------------------------------ edit an assessment at any time

class ProctorPatch(BaseModel):
    enabled: bool = False
    tab_switch: bool = True
    fullscreen: bool = False
    paste: bool = True
    webcam: bool = False
    microphone: bool = False
    identity: bool = False
    id_check: bool = False      # government ID shown to the camera at entry (needs identity)
    seb: bool = False
    seb_keys: list[str] = Field(default_factory=list, max_length=5)
    max_warnings: int = Field(default=3, ge=1, le=50)
    policy: str = Field(default="flag", pattern="^(flag|auto_submit)$")


class AssessmentPatch(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=200)
    difficulty: str | None = Field(default=None, pattern="^(easy|medium|hard)$")
    skill_tags: list[str] | None = Field(default=None, max_length=12)
    time_limit_s: int | None = Field(default=None, ge=300, le=4 * 3600)
    pass_mark: float | None = Field(default=None, ge=0, le=100)
    prompt_limit: int | None = Field(default=None, ge=1, le=200)
    token_target: int | None = Field(default=None, ge=0, le=5_000_000)
    proctoring: ProctorPatch | None = None
    deadline_at: str | None = None          # ISO time, or "" to clear
    invite_valid_hours: int | None = Field(default=None, ge=1, le=24 * 60)
    languages: list[str] | None = Field(default=None, min_length=1, max_length=8)
    model_id: str | None = Field(default=None, max_length=100)
    scoring: "ScoringIn | None" = None
    problem_version_ids: list[str] | None = Field(default=None, min_length=1, max_length=5)


class ScoringIn(BaseModel):
    """Points for each part of the score (must add up to 100) and, optionally, the wording of the four prompt-quality
    dimensions the evaluator applies. Blank wording keeps the problem's own rubric."""
    weights: dict[str, float] | None = None
    anchors: dict[str, str] | None = None


AssessmentPatch.model_rebuild()


def clean_scoring(sc: "ScoringIn | dict | None") -> dict | None:
    from .scoring import MAX, PQ_DIMS
    if sc is None:
        return None
    d = sc if isinstance(sc, dict) else sc.model_dump()
    out: dict = {}
    if d.get("weights"):
        w = d["weights"]
        if set(w) - set(MAX):
            raise DomainError(422, "bad_weights", f"Unknown score parts: {', '.join(sorted(set(w) - set(MAX)))}.")
        full = {k: float(w.get(k, v)) for k, v in MAX.items()}
        if any(v < 0 or v > 100 for v in full.values()):
            raise DomainError(422, "bad_weights", "Each part must be between 0 and 100 points.")
        if abs(sum(full.values()) - 100) > 0.01:
            raise DomainError(422, "bad_weights", f"The four parts must add up to 100 points (they add up to {sum(full.values()):g}).")
        if full != {k: float(v) for k, v in MAX.items()}:
            out["weights"] = full
    if d.get("anchors"):
        dims = {k for k, _ in PQ_DIMS}
        if set(d["anchors"]) - dims:
            raise DomainError(422, "bad_rubric", "Unknown prompt-quality dimension.")
        a = {k: str(v).strip()[:600] for k, v in d["anchors"].items() if str(v or "").strip()}
        if a:
            out["anchors"] = a
    return out or None


def scoring_view(a: m.Assessment, db) -> dict:
    """What the admin sees: the effective weights and, per dimension, the wording in force and the problem's own."""
    from .scoring import MAX, PQ_DIMS, weights_of
    cv = db.get(m.ChallengeVersion, a.challenge_version_id)
    own = (cv.rubric or {}).get("anchors") or {}
    over = (a.scoring or {}).get("anchors") or {}
    return {"weights": weights_of(a.scoring), "default_weights": MAX,
            "anchors": [{"key": k, "label": lab, "problem": own.get(k, ""), "override": over.get(k, "")} for k, lab in PQ_DIMS]}


def change_problems(db, ctx: Ctx, a: m.Assessment, pv_ids: list[str]) -> dict:
    """Replace the assessment's problems. Attempts that have not started are moved to the new problems; an attempt in
    progress or finished keeps the problems it started with."""
    from . import languages as langs
    from .api import _usable_cv
    from .providers import REPLAY_SCRIPTS
    pv = list(dict.fromkeys(pv_ids))
    cvs = [_usable_cv(db, ctx, v) for v in pv]
    if any(c.status != "PUBLISHED" for c in cvs):
        raise DomainError(409, "not_published", "Only published problems can be used.")
    if a.mode in ("REPLAY", "TEST") and any(c.challenge.slug not in REPLAY_SCRIPTS for c in cvs):
        raise DomainError(409, "no_replay_script", "This assessment uses the scripted demo assistant, which only has answers for its sample problems.")
    allowed = set.intersection(*[set(langs.supported(c.challenge.slug)) for c in cvs])
    keep = [l for l in (a.languages or ["python"]) if l in allowed]
    if not keep:
        raise DomainError(422, "bad_language", f"These problems support: {', '.join(sorted(allowed))}. Choose one of those languages.")
    a.languages = keep
    a.challenge_version_id = cvs[0].id
    a.problem_version_ids = [c.id for c in cvs] if len(cvs) > 1 else None
    import secrets as _s
    attempts: dict[tuple, list[m.Session]] = {}
    for s in db.execute(select(m.Session).where(m.Session.assessment_id == a.id)).scalars():
        attempts.setdefault((s.candidate_id, s.attempt), []).append(s)
    moved = 0
    for group in attempts.values():
        if any(s.status != "READY" or s.started_at for s in group):
            continue                                   # started: keeps its problems
        group.sort(key=lambda s: s.problem_index)
        first = group[0]
        for extra in group[len(cvs):]:
            db.delete(extra)
        db.flush()
        gid = (first.group_id or _s.token_hex(16)) if len(cvs) > 1 else None
        for i, cv in enumerate(cvs):
            s = group[i] if i < len(group) else None
            if s is None:
                s = m.Session(assessment_id=a.id, candidate_id=first.candidate_id, mode=first.mode, provider=first.provider,
                              model_id=first.model_id, token_budget=first.token_budget, warn_thresholds=first.warn_thresholds,
                              time_limit_s=first.time_limit_s, proctoring=first.proctoring, prompt_limit=first.prompt_limit,
                              token_target=first.token_target, attempt=first.attempt, scoring=first.scoring)
                db.add(s)
            s.challenge_version_id, s.problem_index, s.problem_count, s.group_id = cv.id, i, len(cvs), gid
            s.language = keep[0] if getattr(s, "language", None) not in keep else s.language
        moved += 1
    return {"moved_attempts": moved}


@router.patch("/api/assessments/{aid}")
def edit_assessment(aid: str, body: AssessmentPatch, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    """Settings can be changed at any time. They apply to everyone who has not started yet; a candidate already
    in progress keeps the conditions they started with, so the attempt stays fair."""
    a = _own(db, ctx, aid)
    if a.is_synthetic:
        raise DomainError(409, "synthetic", "Synthetic demonstration data cannot be edited.")
    d = body.model_dump(exclude_unset=True)
    if "deadline_at" in d:
        if not d["deadline_at"]:
            a.deadline_at = None
        else:
            try:
                dt = datetime.fromisoformat(d["deadline_at"].replace("Z", "+00:00"))
            except ValueError:
                raise DomainError(422, "bad_deadline", "The deadline is not a valid date and time.")
            a.deadline_at = dt if dt.tzinfo else dt.replace(tzinfo=utcnow().tzinfo)
    for k in ("title", "difficulty", "time_limit_s", "pass_mark", "prompt_limit", "invite_valid_hours"):
        if d.get(k) is not None:
            setattr(a, k, d[k])
    if "token_target" in d:
        a.token_target = d["token_target"] or None
    if d.get("skill_tags") is not None:
        a.skill_tags = [t.strip()[:40] for t in d["skill_tags"] if t.strip()]
    if d.get("proctoring") is not None:
        a.proctoring = d["proctoring"]
    if d.get("languages") is not None:
        from . import languages as langs
        cv = db.get(m.ChallengeVersion, a.challenge_version_id)
        allowed = langs.supported(cv.challenge.slug)
        if any(x not in allowed for x in d["languages"]):
            raise DomainError(422, "bad_language", f"This problem supports: {', '.join(allowed)}.")
        a.languages = list(dict.fromkeys(d["languages"]))
    if d.get("model_id"):
        from .cost import SELECTABLE_MODELS
        if a.provider != "aicredits" or d["model_id"] not in SELECTABLE_MODELS:
            raise DomainError(422, "bad_model", "Choose one of the listed models (live AI assessments only).")
        a.model_id = d["model_id"]
    if "scoring" in d:
        a.scoring = clean_scoring(body.scoring)
    moved = None
    if d.get("problem_version_ids"):
        cur = list(a.problem_version_ids or [a.challenge_version_id])
        if list(dict.fromkeys(d["problem_version_ids"])) != cur:
            moved = change_problems(db, ctx, a, d["problem_version_ids"])["moved_attempts"]
    db.flush()
    pending = db.execute(select(m.Session).where(m.Session.assessment_id == a.id, m.Session.status == "READY")).scalars().all()
    for s in pending:
        s.time_limit_s, s.prompt_limit, s.token_target, s.proctoring = a.time_limit_s, a.prompt_limit, a.token_target, a.proctoring or {}
        s.model_id, s.scoring = a.model_id, a.scoring
    db.commit()
    return {"id": a.id, "updated_waiting_candidates": len({(s.candidate_id, s.attempt) for s in pending}), "moved_attempts": moved,
            "scoring": scoring_view(a, db)}


# ------------------------------------------------------------------ problem template (Excel)

PROBLEM_FIELDS = [
    ("title", "Overdue Invoice Summary", "Short name shown to candidates."),
    ("difficulty", "easy", "easy, medium or hard."),
    ("description", "", "The full problem statement candidates read (Markdown allowed): business context, input, rules, output and one example."),
    ("starter_code", 'def solve(payload):\n    """Implement the contract from the problem statement."""\n    raise NotImplementedError\n', "Code the candidate starts from. Must define solve(payload) and must NOT already pass the tests."),
    ("reference_solution", "", "Your correct Python solution. Kept private. Used to check the tests and to compute any expected output you leave blank."),
    ("time_limit_minutes", 45, "Default duration (you can change it per assessment)."),
    ("debug_bug_from", "<", "OPTIONAL, quick option for comparison bugs only. The comparison in a passing solution that the platform flips to create the DEBUG bug: one of > >= < <= == !=. For any other kind of bug use debug_buggy_code instead. Leave all debug_* fields empty to let the AI plant a realistic bug in each candidate's own code."),
    ("debug_bug_to", "<=", "OPTIONAL. What it becomes."),
    ("debug_bug_involves", "due_s, today", "OPTIONAL. Words that must appear in that comparison (comma separated), so the right line is chosen."),
    ("debug_buggy_code", "", "OPTIONAL, any kind of bug. Paste a full copy of your reference solution containing ONE realistic mistake: off-by-one, wrong variable, "
                             "missing condition, wrong formula, wrong sort key, and so on. Candidates repair this version in the debug round. It must fail at least "
                             "one PUBLIC debug test and pass the others. Use either this or debug_bug_from/to, not both."),
]
EXAMPLE_DESCRIPTION = """# Overdue Invoice Summary

**Business context.** Finance needs to know which unpaid invoices are overdue today.

Implement `solve(payload)` in Python. `payload` is a JSON object; return a JSON-serialisable dict.

**Input**
- `today_s` — integer current time.
- `invoices` — list of objects with `id` (string), `amount` (integer paise), `due_s` (integer) and `paid` (boolean).

**Rules**
1. An invoice is overdue when it is not paid and `due_s < today_s`. An invoice due exactly today is NOT overdue.
2. Paid invoices are never overdue.

**Output**
`{"overdue_count": <int>, "overdue_total": <int>, "overdue_ids": [<str>, ...]}` with ids sorted in plain string order.

**Example**
Input: `{"today_s":100,"invoices":[{"id":"B","amount":500,"due_s":90,"paid":false},{"id":"A","amount":300,"due_s":100,"paid":false}]}`
Output: `{"overdue_count":1,"overdue_total":500,"overdue_ids":["B"]}`
"""
EXAMPLE_REFERENCE = '''def solve(payload):
    today = payload["today_s"]
    ids = []
    total = 0
    for invoice in payload["invoices"]:
        if invoice["paid"]:
            continue
        if invoice["due_s"] < today:
            ids.append(invoice["id"])
            total += invoice["amount"]
    ids.sort()
    return {"overdue_count": len(ids), "overdue_total": total, "overdue_ids": ids}
'''


def _inv(i, amount, due, paid=False):
    return {"id": i, "amount": amount, "due_s": due, "paid": paid}


EXAMPLE_TESTS = [
    ("BUILD", "PUBLIC", "P1", "Statement example", {"today_s": 100, "invoices": [_inv("B", 500, 90), _inv("A", 300, 100)]}, ""),
    ("BUILD", "PUBLIC", "P2", "No invoices", {"today_s": 5, "invoices": []}, ""),
    ("BUILD", "HIDDEN", "H1", "Paid invoices are ignored", {"today_s": 50, "invoices": [_inv("X", 10, 1, True), _inv("Y", 20, 2)]}, ""),
    ("BUILD", "HIDDEN", "H2", "Ids sorted as strings", {"today_s": 50, "invoices": [_inv("I10", 1, 1), _inv("I2", 1, 1), _inv("I1", 1, 1)]}, ""),
    ("BUILD", "HIDDEN", "H3", "Due exactly today is not overdue", {"today_s": 50, "invoices": [_inv("T", 70, 50)]}, ""),
    ("BUILD", "PUBLIC", "P3", "One overdue invoice", {"today_s": 30, "invoices": [_inv("K", 250, 10)]}, ""),
    ("BUILD", "HIDDEN", "H4", "Due tomorrow is not overdue", {"today_s": 50, "invoices": [_inv("U", 40, 51)]}, ""),
    ("BUILD", "HIDDEN", "H5", "Overdue by one second", {"today_s": 50, "invoices": [_inv("V", 15, 49)]}, ""),
    ("BUILD", "HIDDEN", "H6", "Every invoice paid", {"today_s": 80, "invoices": [_inv("W1", 5, 1, True), _inv("W2", 6, 2, True)]}, ""),
    ("BUILD", "HIDDEN", "H7", "Large amounts add up", {"today_s": 1000, "invoices": [_inv("L1", 9000000, 1), _inv("L2", 1000000, 2)]}, ""),
    ("BUILD", "HIDDEN", "H8", "Mixed paid, due and overdue", {"today_s": 60, "invoices": [_inv("M1", 10, 59), _inv("M2", 20, 60, False),
                                                                                          _inv("M3", 30, 10, True), _inv("M4", 40, 61)]}, ""),
    ("BUILD", "HIDDEN", "H9", "Zero-amount overdue invoice still counts", {"today_s": 9, "invoices": [_inv("Z", 0, 1)]}, ""),
    ("DEBUG", "PUBLIC", "D1", "Invoice due exactly today is not overdue", {"today_s": 200, "invoices": [_inv("E", 900, 200), _inv("F", 100, 150)]}, "defect"),
    ("DEBUG", "PUBLIC", "D2", "Clearly overdue and clearly not due", {"today_s": 200, "invoices": [_inv("G", 5, 10), _inv("H", 7, 999)]}, "stable"),
    ("DEBUG", "HIDDEN", "D3", "Paid invoices stay excluded", {"today_s": 200, "invoices": [_inv("J", 5, 10, True)]}, "stable"),
]
TEST_HEAD = ["stage", "visibility", "id", "name", "input_json", "expected_json", "debug_role"]


def _style(ws, widths):
    for c in ws[1]:
        c.fill, c.font, c.alignment = HEAD_FILL, HEAD_FONT, Alignment(vertical="center", wrap_text=True)
    ws.freeze_panes = "A2"
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w


def problem_template() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "How to fill"
    for row in [["HexaIQ problem template"], [""],
                ["1. Fill the 'Problem' sheet: one value per field (column B). The example values describe a complete, working problem."],
                ["2. Fill the 'Test cases' sheet: one row per test. Inputs and expected outputs are JSON."],
                ["   stage: BUILD (the main task) or DEBUG (used after the platform injects a bug). visibility: PUBLIC (candidate sees details) or HIDDEN."],
                ["   expected_json may be left blank: it is then computed by running your reference solution in the isolated runner."],
                ["   DEBUG tests need debug_role: 'defect' (fails once the bug is injected; at least one must be PUBLIC) or 'stable' (must keep passing)."],
                ["   DEBUG tests are OPTIONAL: with none, the BUILD tests are reused for the DEBUG round."],
                ["   The debug bug, three ways: (a) leave every debug_* field empty and the AI plants a realistic bug of any kind in each candidate's own code;"],
                ["   (b) debug_bug_from / debug_bug_to: flip one comparison such as < into <=; (c) debug_buggy_code: paste your solution with any bug you choose."],
                ["3. Upload the file in Assessments → New assessment → Upload problem. HexaIQ runs your reference solution and the bug against every test"],
                ["   and publishes the problem only if everything checks out. Otherwise it lists exactly what to fix."],
                [""], ["Required: at least one PUBLIC and one HIDDEN BUILD test. If you add DEBUG tests: one PUBLIC with debug_role 'defect' and one 'stable'."]]:
        ws.append(row)
    ws["A1"].font = Font(bold=True, size=14)
    ws.column_dimensions["A"].width = 140
    p = wb.create_sheet("Problem")
    p.append(["field", "value", "help"])
    for k, v, h in PROBLEM_FIELDS:
        val = {"description": EXAMPLE_DESCRIPTION, "reference_solution": EXAMPLE_REFERENCE}.get(k, v)
        p.append([k, val, h])
    _style(p, [22, 90, 70])
    for r in p.iter_rows(min_row=2):
        for c in r:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    t = wb.create_sheet("Test cases")
    t.append(TEST_HEAD)
    for st, vis, key, name, inp, role_ in EXAMPLE_TESTS:
        t.append([st, vis, key, name, json.dumps(inp), "", role_])
    _style(t, [10, 12, 8, 40, 90, 50, 12])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@router.get("/api/problem-template.xlsx")
def download_problem_template(ctx: Ctx = Depends(role("ADMIN"))):
    return Response(problem_template(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="hexaiq-problem-template.xlsx"'})


OPS = {">": "Gt", ">=": "GtE", "<": "Lt", "<=": "LtE", "==": "Eq", "!=": "NotEq"}
GENERIC_CONSTRAINTS = [
    {"label": "boundary / inclusive or exclusive", "pattern": r"inclusive|exclusive|boundary|exact(ly)?|<=|>=|at or before|equal"},
    {"label": "duplicates", "pattern": r"duplicat|once|unique|distinct|repeated"},
    {"label": "ordering", "pattern": r"sort|order|lexicograph|descending|ascending"},
    {"label": "empty input", "pattern": r"empty|no (items|records|events|input)|nothing"},
    {"label": "types / exact output", "pattern": r"integer|\bint\b|null|None|type|json"},
    {"label": "filters / conditions", "pattern": r"only|exclude|ignore|skip|filter|status"},
]


class UploadIn(BaseModel):
    filename: str = Field(max_length=200)
    content_b64: str = Field(max_length=6_000_000)


def parse_problem(data: bytes) -> tuple[dict, list[dict], list[str]]:
    errs: list[str] = []
    try:
        wb = load_workbook(io.BytesIO(data), data_only=True)
    except Exception:
        return {}, [], ["The file is not a readable .xlsx workbook. Start from the downloaded template."]
    if "Problem" not in wb.sheetnames or "Test cases" not in wb.sheetnames:
        return {}, [], ["The workbook must contain the sheets 'Problem' and 'Test cases' (use the template)."]
    prob = {str(r[0].value).strip(): r[1].value for r in wb["Problem"].iter_rows(min_row=2) if r[0].value}
    for k in ("title", "description", "starter_code", "reference_solution"):
        if not str(prob.get(k) or "").strip():
            errs.append(f"Problem sheet: '{k}' is empty.")
    if str(prob.get("difficulty") or "medium").strip().lower() not in ("easy", "medium", "hard"):
        errs.append("Problem sheet: difficulty must be easy, medium or hard.")
    if bool(str(prob.get("debug_bug_from") or "").strip()) != bool(str(prob.get("debug_bug_to") or "").strip()):
        errs.append("Problem sheet: fill both 'debug_bug_from' and 'debug_bug_to', or leave both empty to let the AI plant the debug bug.")
    for k in ("debug_bug_from", "debug_bug_to"):
        if prob.get(k) and str(prob[k]).strip() not in OPS:
            errs.append(f"Problem sheet: '{k}' must be one of {' '.join(OPS)}. For any other kind of bug, use debug_buggy_code.")
    buggy = str(prob.get("debug_buggy_code") or "").strip()
    if buggy and str(prob.get("debug_bug_from") or "").strip():
        errs.append("Problem sheet: use either debug_buggy_code or debug_bug_from/debug_bug_to, not both.")
    if buggy and "def solve" not in buggy:
        errs.append("Problem sheet: debug_buggy_code must be a full copy of your solution, defining solve(payload).")
    if buggy and buggy == str(prob.get("reference_solution") or "").strip():
        errs.append("Problem sheet: debug_buggy_code is identical to the reference solution; it must contain the bug.")
    sheet = wb["Test cases"]
    head = [str(c.value or "").strip().lower() for c in sheet[1]]
    if head[:len(TEST_HEAD)] != TEST_HEAD:
        errs.append("Test cases sheet: the header row must be " + ", ".join(TEST_HEAD) + ".")
        return prob, [], errs
    tests, seen = [], set()
    for n, r in enumerate(sheet.iter_rows(min_row=2, values_only=True), 2):
        if not any(v not in (None, "") for v in r[:7]):
            continue
        st, vis, key, name, inp, exp, role_ = (list(r) + [None] * 7)[:7]
        st, vis, key = str(st or "").strip().upper(), str(vis or "").strip().upper(), str(key or "").strip()
        if st not in ("BUILD", "DEBUG") or vis not in ("PUBLIC", "HIDDEN") or not key:
            errs.append(f"Test cases row {n}: stage must be BUILD/DEBUG, visibility PUBLIC/HIDDEN, and id is required.")
            continue
        if (st, key) in seen:
            errs.append(f"Test cases row {n}: id {key} is repeated in {st}.")
        seen.add((st, key))
        try:
            inp_v = json.loads(str(inp))
        except (ValueError, TypeError):
            errs.append(f"Test cases row {n}: input_json is not valid JSON.")
            continue
        exp_v, has_exp = None, exp not in (None, "")
        if has_exp:
            try:
                exp_v = json.loads(str(exp))
            except (ValueError, TypeError):
                errs.append(f"Test cases row {n}: expected_json is not valid JSON.")
                continue
        role_ = str(role_ or "").strip().lower()
        tests.append({"suite": st, "visibility": vis, "key": key, "name": str(name or key)[:200], "input": inp_v, "expected": exp_v,
                      "has_expected": has_exp, "tags": [role_] if role_ in ("defect", "stable") else [], "weight": 1.0})
    if not tests:
        errs.append("Test cases sheet: no tests found.")
    return prob, tests, errs


def _slug(db, title: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:50] or "problem"
    slug, i = base, 2
    while db.execute(select(m.Challenge).where(m.Challenge.slug == slug)).first():
        slug, i = f"{base}-{i}", i + 1
    return slug


@router.post("/api/problems/upload")
def upload_problem(body: UploadIn, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    try:
        data = base64.b64decode(body.content_b64, validate=True)
    except ValueError:
        raise DomainError(422, "bad_file", "The upload could not be read.")
    prob, tests, errs = parse_problem(data)
    if errs:
        return {"ok": False, "errors": errs[:30]}
    return publish_problem(db, ctx, prob, tests)


def fill_expected(ref: str, tests: list[dict]) -> str | None:
    """Fill blank expected values by running the reference solution on every such input in ONE sandbox (a fresh
    sandbox per test took several seconds each). Returns an error message, or None. Touches no database."""
    from .runner import RunnerUnavailable, get_runner, run_batch
    todo = [t for t in tests if not t["has_expected"]]
    if not todo:
        return None
    try:
        outs = run_batch(get_runner(), ref, [(t["input"], None) for t in todo])
    except RunnerUnavailable as e:
        raise DomainError(503, "runner_unavailable", f"The isolated runner is not available: {e}")
    for t, out in zip(todo, outs):
        if out["actual"] is None:
            return f"Your reference solution did not return a JSON result for test {t['key']} ({out['outcome']}). {out['stderr'][-300:]}"
        t["expected"], t["has_expected"] = out["actual"], True
    return None


def finish_validation(cv) -> None:
    from .validation import validate_version
    cv.validation_report = validate_version(cv)
    if cv.validation_report["ok"]:
        cv.status, cv.published_at = "PUBLISHED", m.now()


def publish_problem(db, ctx: Ctx, prob: dict, tests: list[dict], commit: bool = True, validate: bool = True) -> dict:
    """Create and validate one problem from template fields and tests (blank expected values are computed by running
    the reference solution in the isolated runner). Published only if every check passes; otherwise kept as a draft.
    validate=False creates the version and leaves validation to the caller (the AI builder validates problems in parallel)."""
    ref = str(prob["reference_solution"])
    problem = fill_expected(ref, tests)
    if problem:
        return {"ok": False, "errors": [problem]}
    title = str(prob["title"]).strip()[:200]
    ch = m.Challenge(org_id=ctx.user.org_id, slug=_slug(db, title), title=title, difficulty=str(prob.get("difficulty") or "medium").strip().lower())
    db.add(ch)
    db.flush()
    donor = db.execute(select(m.ChallengeVersion).where(m.ChallengeVersion.status == "PUBLISHED")).scalars().first()
    rubric = copy.deepcopy(donor.rubric) if donor else {}
    if rubric.get("signals"):
        rubric["signals"]["constraints_edge_cases"] = GENERIC_CONSTRAINTS
    minutes = int(prob.get("time_limit_minutes") or 45)
    cv = m.ChallengeVersion(challenge_id=ch.id, version=1, statement_md=str(prob["description"]), starter_code=str(prob["starter_code"]),
                            contract={"function": "solve", "input": "JSON object", "output": "JSON-serialisable dict", "comparison": "strict JSON equality"},
                            language="python", rubric=rubric, rubric_version=donor.rubric_version if donor else "hexaiq-rubric-1",
                            time_limit_s=max(300, minutes * 60), token_budget=15000, warn_thresholds=[0.7, 0.9],
                            ai_policy={"BUILD": True, "DEBUG": False}, debug_policy={"mode": "mutate_accepted_code", "fallback": "technical_review"})
    for i, t in enumerate(tests):
        cv.tests.append(m.TestCase(suite=t["suite"], visibility=t["visibility"], key=t["key"], name=t["name"], input=t["input"],
                                   expected=t["expected"], weight=1.0, tags=t["tags"], ordinal=i))
    if str(prob.get("debug_bug_from") or "").strip():
        involves = [w.strip() for w in str(prob.get("debug_bug_involves") or "").split(",") if w.strip()]
        cv.bug_recipes.append(m.BugRecipe(ordinal=0, operator="cmp_swap", params={"from": OPS[str(prob["debug_bug_from"]).strip()], "to": OPS[str(prob["debug_bug_to"]).strip()], "involves": involves},
                                          description_private=f"{prob['debug_bug_from']} becomes {prob['debug_bug_to']}"))
    if str(prob.get("debug_buggy_code") or "").strip():   # any kind of bug, written by the author
        cv.bug_recipes.append(m.BugRecipe(ordinal=len(cv.bug_recipes), operator="prepared_variant", params={}, variant_code=str(prob["debug_buggy_code"]),
                                          description_private="Author-written buggy version"))
    from .validation import ensure_debug_suite
    ensure_debug_suite(cv)
    cv.reference = m.ReferenceSolution(code=ref)
    db.add(cv)
    db.flush()
    if not validate:
        return {"ok": True, "cv": cv, "challenge_version_id": cv.id, "title": title, "tests": len(tests)}
    finish_validation(cv)
    if commit:
        db.commit()
    return {"ok": cv.validation_report["ok"], "challenge_version_id": cv.id, "title": title, "tests": len(tests),
            "errors": cv.validation_report["errors"], "checks": cv.validation_report.get("checks"),
            "note": "Published and ready to use." if cv.validation_report["ok"] else "Saved as a draft. Fix the listed problems and upload again."}


# ------------------------------------------------------------------ results score sheet

@router.get("/api/assessments/{aid}/score-sheet.xlsx")
def score_sheet(aid: str, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    from .api import _session_row
    from .scoring import PI_CRITERIA, PQ_DIMS
    from .service import prompt_usage
    a = _own(db, ctx, aid)
    cv = db.get(m.ChallengeVersion, a.challenge_version_id)
    sessions = db.execute(select(m.Session).where(m.Session.assessment_id == a.id).order_by(m.Session.created_at)).scalars().all()
    from .scoring import weights_of
    W = weights_of(a.scoring)
    g = lambda x: f"{x:g}"
    pq_labels = [lbl for _, lbl in PQ_DIMS]
    pi_labels = [lbl for _, lbl, _ in PI_CRITERIA]
    head = (["Candidate", "Email", "Attempt", "Status", "Submitted (UTC)"] + [f"Prompt Quality: {x} ({g(W['PROMPT_QUALITY'] / 4)})" for x in pq_labels] + [f"Prompt Quality total ({g(W['PROMPT_QUALITY'])})"]
            + [f"Prompt Improvement: {lbl} ({g(mx * W['PROMPT_IMPROVEMENT'] / 10)})" for _, lbl, mx in PI_CRITERIA] + [f"Prompt Improvement total ({g(W['PROMPT_IMPROVEMENT'])})", f"Test Cases ({g(W['TEST_CASES'])})", f"Debug Test Cases ({g(W['DEBUG_TEST_CASES'])})",
               "Total (100)", f"Result (pass mark {a.pass_mark:g})", "Score status", "Prompts used", "Tokens used",
               "Estimated AI cost (INR)", "Score per 1,000 tokens", "Score per prompt"])
    ws_rows = []
    for s in sessions:
        u = db.get(m.User, s.candidate_id)
        row = _session_row(db, s)
        card = db.execute(select(m.Scorecard).where(m.Scorecard.session_id == s.id, m.Scorecard.is_current)).scalar_one_or_none()
        per: dict = {}
        for c in (card.criteria if card else []):
            per[(c.component, c.dimension)] = per.get((c.component, c.dimension), 0.0) + float(c.points)
        pq = [round(next((v for (comp, dim), v in per.items() if comp == "PROMPT_QUALITY" and dim.startswith(lbl)), 0.0), 2) if card else None for lbl in pq_labels]
        pi = [round(next((v for (comp, dim), v in per.items() if comp == "PROMPT_IMPROVEMENT" and dim.startswith(lbl)), 0.0), 2) if card else None for lbl in pi_labels]
        sc, total = row["scores"], row["total"]
        used, tok = prompt_usage(db, s)["used"], row.get("tokens_used")
        ws_rows.append([u.display_name, u.email, s.attempt, s.status.replace("_", " ").title(), s.submitted_at.isoformat(timespec="minutes") if s.submitted_at else ""]
                       + pq + [sc.get("PROMPT_QUALITY")] + pi + [sc.get("PROMPT_IMPROVEMENT"), sc.get("TEST_CASES"), sc.get("DEBUG_TEST_CASES"), total,
                                                                ("" if total is None else "Pass" if total >= a.pass_mark else "Below pass mark"),
                                                                (row["review_status"] or "Not scored").replace("_", " ").title(), used]
                       + [tok or 0, row.get("estimated_cost"),
                          (round(1000 * total / tok, 2) if total is not None and tok else None),   # AI-usage efficiency: advisory, never part of the score
                          (round(total / used, 2) if total is not None and used else None)])
    wb = Workbook()
    ws = wb.active
    ws.title = "Score sheet"
    ws.append(head)
    for r in ws_rows:
        ws.append([("'" + v) if isinstance(v, str) and v.startswith(("=", "+", "-", "@")) else v for v in r])
    _style(ws, [24, 30, 9, 16, 18] + [16] * (len(head) - 5))
    ws.auto_filter.ref = f"A1:{get_column_letter(len(head))}{max(2, len(ws_rows) + 1)}"
    ws.row_dimensions[1].height = 48
    info = wb.create_sheet("Rubric")
    info.append(["Item", "Description"])
    for r in [["Assessment", a.title], ["Problem", f"{cv.challenge.title} (version {cv.version})"], ["Generated (UTC)", utcnow().isoformat(timespec="minutes")],
              ["Total", f"Prompt Quality {g(W['PROMPT_QUALITY'])} + Prompt Improvement {g(W['PROMPT_IMPROVEMENT'])} + Test Cases {g(W['TEST_CASES'])} + Debug Test Cases {g(W['DEBUG_TEST_CASES'])} = 100."],
              [f"Prompt Quality ({g(W['PROMPT_QUALITY'])})", "Four dimensions, equal share each: " + "; ".join(f"{d['label']}: {d['override'] or d['problem']}" for d in scoring_view(a, db)["anchors"])],
              [f"Prompt Improvement ({g(W['PROMPT_IMPROVEMENT'])})", "; ".join(f"{lbl} 0-{g(mx * W['PROMPT_IMPROVEMENT'] / 10)}" for _, lbl, mx in PI_CRITERIA) + "."],
              ["AI-usage efficiency", "Tokens used, estimated AI cost, score per 1,000 tokens and score per prompt compare each solution with the AI it consumed. "
                                      "They are advisory and never change the 100-point score."],
              [f"Test Cases ({g(W['TEST_CASES'])})", f"{g(W['TEST_CASES'])} x passed / total official BUILD tests (public and hidden). Frozen when BUILD is submitted and passes."],
              [f"Debug Test Cases ({g(W['DEBUG_TEST_CASES'])})", f"{g(W['DEBUG_TEST_CASES'])} x passed / total official DEBUG tests after the platform injects one bug and the candidate repairs it by hand."],
              ["Score status", "'Review Required' means prompt marks were produced automatically and have not been confirmed by an administrator yet."],
              ["Not scored", "Prompt count, tokens and cost are reported separately and never change the score."]]:
        info.append(r)
    _style(info, [26, 120])
    buf = io.BytesIO()
    wb.save(buf)
    slug = re.sub(r"[^a-z0-9]+", "-", a.title.lower()).strip("-")[:40] or "assessment"
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="hexaiq-scores-{slug}.xlsx"'})


# ------------------------------------------------------------------ clean-up of demonstration data

def purge_assessments(db, org_id: str, keep: set[str] | None = None) -> int:
    ids = [a.id for a in db.execute(select(m.Assessment).where(m.Assessment.org_id == org_id)).scalars() if a.id not in (keep or set())]
    if not ids:
        return 0
    delete_assessments_data(db, ids)
    db.execute(text("DELETE FROM auth_sessions WHERE user_id IN (SELECT id FROM users WHERE is_synthetic)"))
    # throwaway load-test candidates (tests/load/prepare.py uses the reserved .invalid domain) go with their attempts
    gone = "(is_synthetic OR email LIKE '%@load.invalid') AND id NOT IN (SELECT candidate_id FROM sessions)"
    db.execute(text(f"DELETE FROM auth_sessions WHERE user_id IN (SELECT id FROM users WHERE {gone})"))
    db.execute(text(f"DELETE FROM users WHERE {gone}"))
    return len(ids)


def delete_assessments_data(db, ids: list[str]) -> None:
    """Remove assessments with every row that belongs to their attempts (and their stored photos). One list of tables,
    used by both the demo clean-up and the admin's Delete, so a new feature's table cannot be forgotten in one of them."""
    p = {"a": ids}
    from .privacy import _delete_objects   # camera stills, selfies and ID photos in the bucket go first
    _delete_objects(db, list(db.execute(select(m.Session.id).where(m.Session.assessment_id.in_(ids))).scalars()))
    S = "(SELECT id FROM sessions WHERE assessment_id = ANY(:a))"
    for sql in [f"DELETE FROM test_results WHERE run_id IN (SELECT id FROM execution_runs WHERE session_id IN {S})",
                f"DELETE FROM score_criteria WHERE scorecard_id IN (SELECT id FROM scorecards WHERE session_id IN {S})",
                f"DELETE FROM review_actions WHERE session_id IN {S}",
                f"DELETE FROM signal_labels WHERE session_id IN {S}", f"DELETE FROM blind_grades WHERE session_id IN {S}",
                f"DELETE FROM integrity_reviews WHERE session_id IN {S}",
                f"DELETE FROM live_signals WHERE call_id IN (SELECT id FROM live_calls WHERE session_id IN {S})",
                f"DELETE FROM live_calls WHERE session_id IN {S}", f"DELETE FROM alerts WHERE session_id IN {S}",
                f"DELETE FROM seb_launches WHERE session_id IN {S}", f"DELETE FROM mobile_checkins WHERE session_id IN {S}"] + [
                f"DELETE FROM {t} WHERE session_id IN {S}" for t in ("scorecards", "token_ledger", "model_requests", "execution_runs", "mutation_events",
                                                                       "integrity_events", "session_events", "prompt_messages", "code_snapshots",
                                                                       "context_snapshots", "join_tokens", "invitations", "proctor_snapshots", "share_links")] + [
                "DELETE FROM sessions WHERE assessment_id = ANY(:a)", "DELETE FROM invitations WHERE assessment_id = ANY(:a)",
                "DELETE FROM assessments WHERE id = ANY(:a)"]:
        db.execute(text(sql), p)
