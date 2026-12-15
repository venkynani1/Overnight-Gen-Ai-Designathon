"""AI assessment builder for administrators.

The administrator describes the assessment in a chat; the AI asks for whatever is missing (problems, difficulty,
test counts, duration, prompts, languages) and returns a structured spec. Each problem is then drafted by the AI
(statement, starter code, reference solution, test inputs). Expected outputs are never taken from the AI: they are
computed by running the reference solution in the isolated runner. Nothing is published until the administrator
approves, and every problem then goes through the same validation as a template upload.

With AI_MODE=replay or test there is no model: a scripted builder asks the same questions and drafts from the
built-in sample problems. The UI labels it as such.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from .auth import Ctx, role
from .db import get_db
from .service import DomainError

router = APIRouter()

LANG_NAMES = {"python": "Python", "javascript": "JavaScript", "java": "Java", "cpp": "C++", "c": "C", "csharp": "C#", "go": "Go"}
LIMITS = {"problems": (1, 5), "minutes": (15, 240), "prompts": (5, 200), "public_tests": (2, 6), "hidden_tests": (4, 14), "pass_mark": (0, 100)}


def _languages() -> list[str]:
    from .languages import supported
    return supported("builder")


def _mode(org_id: str | None = None) -> str:
    from .providers import own_ai_for, provider_state
    own = own_ai_for(org_id)
    if own is not None:   # option 1: the company's own key runs the builder too
        if own:
            return "LIVE"
        raise DomainError(503, "ai_not_configured", "Your company uses its own AI key, and none is connected yet. Add it under AI & Cost, or create the assessment manually.")
    st = provider_state()
    if st["mode"] == "LIVE" and st.get("ready"):
        return "LIVE"
    if st["mode"] in ("REPLAY", "TEST"):
        return "SCRIPTED"
    raise DomainError(503, "ai_not_configured", "The AI connection is not ready, so the assessment builder cannot run. Use manual creation, or fix the connection in AI settings.")


def _llm(system: str, messages: list[dict], max_tokens: int, org_id: str | None = None) -> str:
    from .config import get_settings
    from .providers import OwnKeyProvider, live_provider, own_ai_for
    own = own_ai_for(org_id)
    if own:
        p = OwnKeyProvider(own.get("eval_model") or own.get("model"), org_id, own)
    else:
        p = live_provider()
        model = get_settings().aicredits_eval_model if p.name == "aicredits" and get_settings().aicredits_eval_model else None
        if model:
            p = type(p)(model)
    text = ""
    try:
        for e in p.stream_completion(system, messages, max_tokens, {}):
            if e["type"] == "delta":
                text += e["text"]
    except Exception as e:  # provider errors are shown to the admin in plain words
        from .providers import ProviderConfigError, ProviderRejected
        if isinstance(e, (ProviderRejected, ProviderConfigError)) and getattr(e, "status", None) in (401, 403) or "invalid, expired or deactivated" in str(e):
            raise DomainError(502, "ai_key_invalid", "The AI provider refused HexaIQ's API key (it is invalid, expired or deactivated). "
                                                     "Renew the AICredits key on the API project, then try again. Nothing was charged.")
        if isinstance(e, ProviderRejected):
            raise DomainError(502, "ai_failed", f"The AI provider refused the request: {str(e)[:200]}")
        raise DomainError(502, "ai_failed", f"The AI could not answer ({type(e).__name__}). Try again in a moment.")
    return text


def _json(text: str) -> dict | None:
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        v = json.loads(t)
        return v if isinstance(v, dict) else None
    except ValueError:
        a, b = t.find("{"), t.rfind("}")
        if a >= 0 and b > a:
            try:
                v = json.loads(t[a:b + 1])
                return v if isinstance(v, dict) else None
            except ValueError:
                return None
    return None


TESTS_MIN, TESTS_MAX = 10, 16   # build test cases per problem


def _test_split(pub: int, hid: int) -> dict:
    """Every problem has 10-16 build test cases: hidden tests are added or removed to fit."""
    hid = max(TESTS_MIN - pub, min(TESTS_MAX - pub, hid))
    return {"public_tests": pub, "hidden_tests": hid}


def _clamp(v, key, default):
    lo, hi = LIMITS[key]
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return default


def normalize_spec(spec: dict) -> dict:
    """Bring a spec from the AI (or the browser) inside the platform's limits; never trust it as given."""
    langs = [l for l in (spec.get("languages") or ["python"]) if l in _languages()] or ["python"]
    probs = []
    for p in (spec.get("problems") or [])[:LIMITS["problems"][1]]:
        d = str(p.get("difficulty") or "medium").lower()
        probs.append({"topic": str(p.get("topic") or "Your choice")[:300], "difficulty": d if d in ("easy", "medium", "hard") else "medium",
                      **_test_split(_clamp(p.get("public_tests"), "public_tests", 3), _clamp(p.get("hidden_tests"), "hidden_tests", 9))})
    if not probs:
        raise DomainError(422, "bad_spec", "The assessment needs at least one problem.")
    return {"title": str(spec.get("title") or "AI-built assessment")[:200], "minutes": _clamp(spec.get("minutes"), "minutes", 45 * len(probs)),
            "prompts": _clamp(spec.get("prompts"), "prompts", 40), "pass_mark": _clamp(spec.get("pass_mark"), "pass_mark", 60),
            "languages": list(dict.fromkeys(langs)), "debug_round": True, "problems": probs}


# ------------------------------------------------------------------ chat

CHAT_SYSTEM = """You help a hiring administrator create a coding assessment on HexaIQ.

How HexaIQ assessments work: the candidate solves one or more coding problems by prompting an AI (the AI writes the code),
then a debug round plants about five bugs in each solution that passed, and the candidate fixes them by hand.
The debug round is always included. Each problem has public tests (the candidate sees them) and hidden tests.
Every problem uses one function, solve(payload), taking a JSON object and returning a JSON object.

Collect these values:
- title of the assessment
- number of problems (1 to 5)
- for each problem: a topic or scenario (the admin may say "your choice"), difficulty (easy, medium or hard),
  number of public tests (2 to 6) and hidden tests; public + hidden must be 10 to 16 test cases per problem
- total duration in minutes (15 to 240; suggest about 30 minutes per easy, 40 per medium, 55 per hard problem)
- prompts allowed per problem (5 to 200; suggest 40)
- languages candidates may choose, from: {languages}
- pass mark in percent (suggest 60)

Rules:
- If a job description analysis is given below, base the title and every problem topic on it, recommend the number of
  problems, the level of each problem (from the seniority and the number of problems) and the total time, and ask the
  admin to confirm or change those three things before anything else.
- Ask only about what is still missing, at most 3 short questions per turn, and offer a sensible default for each.
- Use only values the admin gave or accepted. If the admin says "you decide" or "defaults", use the suggested defaults.
- When every value is known, summarise the whole assessment in a few short lines and ask the admin to confirm.
- Only after the admin confirms, include the complete spec.

Reply with ONLY a JSON object, no other text:
{{"reply": "<your message to the admin, plain text, short>", "spec": null}}
or, after confirmation:
{{"reply": "<short confirmation>", "spec": {{"title": "...", "minutes": 90, "prompts": 40, "pass_mark": 60, "languages": ["python"],
  "problems": [{{"topic": "...", "difficulty": "medium", "public_tests": 3, "hidden_tests": 9}}]}}}}"""


class Msg(BaseModel):
    role: str = Field(pattern="^(admin|ai)$")
    text: str = Field(max_length=4000)


class ChatIn(BaseModel):
    messages: list[Msg] = Field(min_length=1, max_length=40)
    jd: dict | None = None   # the job description analysis from /api/builder/jd, if the admin imported one


@router.post("/api/builder/chat")
def chat(body: ChatIn, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    from . import auth
    auth.rate_limit(db, f"builder-chat:{ctx.user.id}", 40, 600)
    mode = _mode(ctx.user.org_id)
    jd = _jd(body.jd)
    if mode == "SCRIPTED":
        return {**scripted_chat([m.model_dump() for m in body.messages], jd), "mode": mode}
    system = CHAT_SYSTEM.format(languages=", ".join(f"{k} ({LANG_NAMES.get(k, k)})" for k in _languages()))
    if jd:
        system += "\n\nJob description analysis (from the document the admin imported):\n" + json.dumps(jd)
    msgs = [{"role": "user" if m.role == "admin" else "assistant", "content": m.text if m.role == "admin" else json.dumps({"reply": m.text, "spec": None})}
            for m in body.messages]
    out = _json(_llm(system, msgs, 4000, ctx.user.org_id))
    if not out or not isinstance(out.get("reply"), str):
        return {"reply": "Sorry, I could not read that. Could you say it again?", "spec": None, "mode": mode}
    spec = normalize_spec(out["spec"]) if isinstance(out.get("spec"), dict) and out["spec"].get("problems") else None
    return {"reply": out["reply"][:2000], "spec": spec, "mode": mode}


def _jd(a: dict | None) -> dict | None:
    """Only the expected, size-limited fields of an imported job description analysis reach the AI."""
    if not isinstance(a, dict):
        return None
    from .jd import clean_analysis
    return clean_analysis(a, _languages())


WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "single": 1}


def scripted_chat(messages: list[dict], jd: dict | None = None) -> dict:
    """Deterministic builder for demo/test environments: reads the admin's messages for each value and asks for the rest."""
    said = " ".join(m["text"] for m in messages if m["role"] == "admin").lower()
    last = next((m["text"].lower() for m in reversed(messages) if m["role"] == "admin"), "")
    defaults = bool(re.search(r"\b(default|you decide|your choice|anything)\b", said))

    def num(pattern):
        hits = re.findall(pattern, said)
        if not hits:
            return None
        h = hits[-1]
        return WORDS.get(h, None) if not str(h).isdigit() else int(h)
    n = num(r"\b(\d+|one|two|three|four|five|single)\s+(?:coding\s+)?(?:problems?|questions?|challenges?)")
    diffs = re.findall(r"\b(easy|medium|hard)\b", said)
    minutes = num(r"(\d+)\s*(?:min|minutes|mins)\b") or (60 * num(r"(\d+)\s*(?:hours?|hrs?)\b") if num(r"(\d+)\s*(?:hours?|hrs?)\b") else None)
    pub = num(r"(\d+)\s+public")
    hid = num(r"(\d+)\s+hidden")
    prompts = num(r"(\d+)\s+prompts?")
    langs = [k for k, v in LANG_NAMES.items() if re.search(rf"(?<![a-z+#]){re.escape(v.lower())}(?![a-z+#])", said) and k in _languages()]
    missing = []
    if jd:
        rec = jd["recommended"]
        if n is None and len(messages) <= 1:
            from .jd import recommend
            return {"reply": f"I read the job description: {jd['role']} ({jd['seniority']} level"
                             + (f", {', '.join(jd['skills'][:4])}" if jd["skills"] else "") + "). "
                             f"I suggest {rec['problems']} problems ({', '.join(rec['difficulties'])}) based on "
                             f"{', '.join(t.rstrip('.') for t in jd['topics'][:rec['problems']])}, {rec['minutes']} minutes in total. "
                             "How many problems do you want, what level should each be, and what is the total time limit? Reply 'use your suggestion' to accept.",
                    "spec": None}
        if re.search(r"\b(suggest|suggestion|recommend|as proposed|sounds good)\b", said):
            n, diffs, minutes = n or rec["problems"], diffs or rec["difficulties"], minutes or rec["minutes"]
            defaults = True
        if n is not None and not diffs:
            from .jd import recommend
            diffs = recommend(jd["seniority"], min(5, n))["difficulties"]
        langs = langs or jd["languages"]
    if n is None:
        missing.append("How many problems should the assessment have (1 to 5)? The debug round is added at the end automatically.")
    if not diffs and not defaults:
        missing.append("What difficulty: easy, medium or hard? You can give one per problem.")
    if (pub is None or hid is None) and not defaults and not jd:   # with a job description, 3 public + 9 hidden by default
        missing.append("How many public and hidden tests per problem? For example 3 public and 9 hidden (10 to 16 in total).")
    if minutes is None and not defaults:
        missing.append("How long should it be, in minutes? About 40 minutes per medium problem works well.")
    if missing:
        intro = "Sure, let's build it. " if len(messages) <= 1 else ""
        return {"reply": intro + " ".join(missing[:3]) + ("" if len(missing) <= 3 else " (Defaults are fine for the rest.)"), "spec": None}
    n = n or 1
    d = [diffs[min(i, len(diffs) - 1)] if diffs else "medium" for i in range(n)]
    topics = (jd or {}).get("topics") or []
    spec = normalize_spec({"title": f"{jd['role']} assessment" if jd else f"{n}-problem AI coding assessment", "minutes": minutes or sum({"easy": 30, "medium": 40, "hard": 55}[x] for x in d),
                           "prompts": prompts or 40, "pass_mark": 60, "languages": langs or ["python"],
                           "problems": [{"topic": topics[i] if i < len(topics) else "Sample library", "difficulty": d[i], "public_tests": pub or 3, "hidden_tests": hid or 9} for i in range(n)]})
    summary = (f"Here is the plan: {n} problem{'s' if n > 1 else ''} ({', '.join(d)}), {spec['problems'][0]['public_tests']} public and "
               f"{spec['problems'][0]['hidden_tests']} hidden tests each, then one debug round. {spec['minutes']} minutes, {spec['prompts']} prompts per problem, "
               f"{', '.join(LANG_NAMES[x] for x in spec['languages'])}, pass mark {spec['pass_mark']}%.")
    if re.search(r"\b(yes|confirm|go ahead|looks good|create|ok|okay|sure|correct)\b", last) and "?" not in last and len(messages) > 1:
        return {"reply": summary + " Drafting the problems now.", "spec": spec}
    return {"reply": summary + " Shall I draft the problems? Reply yes, or tell me what to change.", "spec": None}


# ------------------------------------------------------------------ drafting

DRAFT_SYSTEM = """You write one coding problem for a HexaIQ assessment. Candidates will solve it by prompting an AI, so the
statement must be complete and unambiguous: every rule, the exact input shape, the exact output shape and the edge cases.

Contract: the candidate writes solve(payload) in Python (or another language) taking ONE JSON object and returning ONE
JSON object. Use only JSON types (objects, arrays, strings, integers, booleans, null). Avoid floats; use integers
(for example amounts in paise or cents). Outputs must be deterministic: specify ordering for every list.

Write a reference solution in Python that is correct for every rule. Then write test INPUTS only (no outputs): the
platform computes expected outputs by running your reference solution. Cover the normal case, each rule, each boundary
and the empty case. Public tests are shown to the candidate; hidden tests check the rules they must infer from the
statement. Include at least one condition with a clear boundary (such as "on or before", "at least") so a debug round
can plant a meaningful bug.

Reply with ONLY a JSON object, no other text:
{"title": "<short title>",
 "statement_md": "<markdown: scenario, input, output, rules, edge cases, one worked example>",
 "starter_code": "def solve(payload):\\n    # TODO\\n    return {}\\n",
 "reference_solution": "<complete Python code defining solve(payload)>",
 "tests": [{"visibility": "PUBLIC", "name": "<what it checks>", "input": {...}}, {"visibility": "HIDDEN", "name": "...", "input": {...}}]}"""


class DraftIn(BaseModel):
    spec: dict
    index: int = Field(ge=0, le=4)
    avoid: list[str] = Field(default_factory=list, max_length=10)   # titles already drafted, so problems differ


def _run_reference(ref: str, tests: list[dict]) -> tuple[list[dict], list[str]]:
    from .runner import RunnerUnavailable, get_runner, run_batch
    errs = []
    try:
        # all tests in one sandbox: a fresh sandbox per test made each draft take a minute or more
        outs = run_batch(get_runner(), ref, [(t["input"], None) for t in tests])
        for t, out in zip(tests, outs):
            if out["actual"] is None:
                errs.append(f"The reference solution failed on “{t['name']}” ({out['outcome'].replace('_', ' ').lower()}).")
            t["expected"] = out["actual"]
    except RunnerUnavailable as e:
        raise DomainError(503, "runner_unavailable", f"The isolated runner is not available: {e}")
    return tests, errs


def _keyed(tests: list[dict]) -> list[dict]:
    np_, nh = 0, 0
    out = []
    for t in tests:
        vis = "HIDDEN" if str(t.get("visibility", "")).upper() == "HIDDEN" else "PUBLIC"
        if vis == "PUBLIC":
            np_ += 1
            key = f"P{np_}"
        else:
            nh += 1
            key = f"H{nh}"
        out.append({"visibility": vis, "key": key, "name": str(t.get("name") or key)[:200], "input": t.get("input")})
    return out


@router.post("/api/builder/draft")
def draft(body: DraftIn, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    """Draft one problem of the spec (one request per problem keeps each request short)."""
    from . import auth
    auth.rate_limit(db, f"builder-draft:{ctx.user.id}", 30, 600)
    spec = normalize_spec(body.spec)
    if body.index >= len(spec["problems"]):
        raise DomainError(422, "bad_index", "There is no such problem in the plan.")
    return _draft_one(ctx, spec["problems"][body.index], body.index, body.avoid)


def _draft_one(ctx: Ctx, p: dict, index: int, avoid: list[str]) -> dict:
    mode = _mode(ctx.user.org_id)
    if mode == "SCRIPTED":
        d = scripted_draft(p, index, avoid)
    else:
        user = (f"Topic: {p['topic']}\nDifficulty: {p['difficulty']}\nPublic tests: exactly {p['public_tests']}\nHidden tests: exactly {p['hidden_tests']}\n"
                + (f"It must be clearly different from: {', '.join(avoid)}\n" if avoid else "") + "Return the JSON object now.")
        d = _json(_llm(DRAFT_SYSTEM, [{"role": "user", "content": user}], 8000, ctx.user.org_id))
        if not d or not all(isinstance(d.get(k), str) and d[k].strip() for k in ("title", "statement_md", "starter_code", "reference_solution")) or not isinstance(d.get("tests"), list):
            return {"ok": False, "errors": ["The AI's draft was incomplete. Press Regenerate to try again."], "mode": mode}
        d = {"title": d["title"][:200], "statement_md": d["statement_md"][:20000], "starter_code": d["starter_code"][:5000],
             "reference_solution": d["reference_solution"][:20000], "tests": [t for t in d["tests"] if isinstance(t, dict) and isinstance(t.get("input"), dict)][:30]}
    d["difficulty"] = p["difficulty"]
    tests = _keyed(d["tests"])
    errs = []
    pub, hid = sum(t["visibility"] == "PUBLIC" for t in tests), sum(t["visibility"] == "HIDDEN" for t in tests)
    if pub < 1 or hid < 1:
        errs.append("The draft needs at least one public and one hidden test.")
    if mode != "SCRIPTED" and len(tests) > TESTS_MAX:   # the AI wrote too many: keep the asked number of each kind
        tests = [t for t in tests if t["visibility"] == "PUBLIC"][:p["public_tests"]] + [t for t in tests if t["visibility"] == "HIDDEN"][:TESTS_MAX - min(pub, p["public_tests"])]
        pub, hid = sum(t["visibility"] == "PUBLIC" for t in tests), sum(t["visibility"] == "HIDDEN" for t in tests)
    if not TESTS_MIN <= len(tests) <= TESTS_MAX:
        errs.append(f"Each problem needs {TESTS_MIN} to {TESTS_MAX} test cases; this draft has {len(tests)}. Press Regenerate.")
    if "def solve" not in d["reference_solution"]:
        errs.append("The reference solution does not define solve(payload).")
    if not errs:
        tests, errs = _run_reference(d["reference_solution"], tests)
    return {"ok": not errs, "errors": errs, "mode": mode, "problem": {**d, "tests": tests},
            "counts": {"public": pub, "hidden": hid, "asked_public": p["public_tests"], "asked_hidden": p["hidden_tests"]}}


class ProblemGenIn(BaseModel):
    topic: str = Field(min_length=3, max_length=300)
    difficulty: str = Field(default="medium", pattern="^(easy|medium|hard)$")
    public_tests: int = Field(default=3, ge=2, le=6)
    hidden_tests: int = Field(default=9, ge=4, le=14)


@router.post("/api/builder/problem")
def generate_problem(body: ProblemGenIn, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    """New problem with AI, straight into the problem bank: the AI drafts it, the reference solution is run against every
    test in the isolated runner, and the problem is published only if everything passes (the same checks as an upload)."""
    from . import auth
    from .manage import publish_problem
    auth.rate_limit(db, f"builder-draft:{ctx.user.id}", 30, 600)
    if _mode(ctx.user.org_id) == "SCRIPTED":
        raise DomainError(409, "scripted", "AI problem generation needs a live AI connection. Use the template or write the problem yourself.")
    p = {"topic": body.topic.strip(), "difficulty": body.difficulty, **_test_split(body.public_tests, body.hidden_tests)}
    d = _draft_one(ctx, p, 0, [])
    if not d["ok"]:
        return {"ok": False, "errors": d["errors"]}
    pr = d["problem"]
    tests = [{"suite": "BUILD", "visibility": t["visibility"], "key": t["key"], "name": t["name"], "input": t["input"], "expected": None,
              "has_expected": False, "tags": [], "weight": 1.0} for t in pr["tests"]]
    r = publish_problem(db, ctx, {"title": pr["title"], "description": pr["statement_md"], "starter_code": pr["starter_code"],
                                  "reference_solution": pr["reference_solution"], "difficulty": body.difficulty}, tests)
    return {**r, "title": pr["title"]}


def _fixtures() -> Path:
    from .seed import FIXTURES as root
    return root / "challenges"


def scripted_draft(p: dict, index: int, avoid: list[str]) -> dict:
    """Demo/test environments: take a sample problem of the requested difficulty from the built-in library."""
    pool = []
    from .providers import REPLAY_SCRIPTS
    fx = _fixtures()
    for f in sorted(fx.glob("*.json")) if fx.exists() else []:
        try:
            x = json.loads(f.read_text())
        except ValueError:
            continue
        if x.get("slug") in REPLAY_SCRIPTS:   # only samples the scripted assistant can serve
            pool.append(x)
    if not pool:
        raise DomainError(503, "no_samples", "The demo builder has no sample problems in this environment.")
    fresh = [x for x in pool if x["title"] not in avoid]
    match = [x for x in fresh if x.get("difficulty") == p["difficulty"]] or fresh or pool
    x = match[index % len(match)] if not avoid else match[0]
    # Sample problems are used as published, so the preview shows every test they really have.
    build = [t for t in x["tests"] if t["suite"] == "BUILD"]
    pub = [t for t in build if t["visibility"] == "PUBLIC"]
    hid = [t for t in build if t["visibility"] == "HIDDEN"]
    return {"sample_slug": x["slug"], "title": x["title"], "statement_md": x["statement_md"], "starter_code": x["starter_code"], "reference_solution": x["reference_code"],
            "tests": [{"visibility": t["visibility"], "name": t["name"], "input": t["input"]} for t in pub + hid]}


# ------------------------------------------------------------------ approve

class ApproveIn(BaseModel):
    spec: dict
    problems: list[dict] = Field(min_length=1, max_length=5)


@router.post("/api/builder/approve")
def approve(body: ApproveIn, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    """Publish every drafted problem (same validation as a template upload) and create the assessment.
    All or nothing: if any problem fails validation nothing is saved."""
    from .api import AssessmentIn, create_assessment
    from .manage import publish_problem
    spec = normalize_spec(body.spec)
    # One approve per set of drafts at a time: a second click (or a retry after a slow first one) waits for nothing and
    # is told the first is still running, instead of failing half-way on duplicate problem names.
    import hashlib

    from sqlalchemy import text
    key = int(hashlib.sha256(json.dumps([ctx.user.org_id, spec["title"], [p.get("title") for p in body.problems]], sort_keys=True).encode()).hexdigest()[:15], 16)
    if db.bind.dialect.name == "postgresql" and not db.execute(text("SELECT pg_try_advisory_xact_lock(:k)"), {"k": key}).scalar():
        raise DomainError(409, "approve_running", "This assessment is already being created. It will appear in Assessments in a minute or two; there is no need to approve again.")
    if len(body.problems) != len(spec["problems"]):
        raise DomainError(422, "bad_drafts", "Draft every problem in the plan before approving.")
    vids, errors = [], []
    if _mode(ctx.user.org_id) == "SCRIPTED":   # demo builder: the sample problems are already published; use them as they are
        from sqlalchemy import select

        from . import models as m
        for d in body.problems:
            cv = db.execute(select(m.ChallengeVersion).join(m.Challenge).where(m.Challenge.slug == str(d.get("sample_slug")), m.ChallengeVersion.status == "PUBLISHED")
                            .order_by(m.ChallengeVersion.version.desc())).scalars().first()
            if cv is None:
                raise DomainError(422, "bad_drafts", "The demo builder can only use its sample problems. Regenerate the drafts.")
            vids.append(cv.id)
    from concurrent.futures import ThreadPoolExecutor

    from .manage import fill_expected, finish_validation
    from .runner import with_request_context
    work = []
    for i, d in enumerate(body.problems if not vids else []):
        for k in ("title", "statement_md", "starter_code", "reference_solution"):
            if not isinstance(d.get(k), str) or not d[k].strip():
                raise DomainError(422, "bad_drafts", f"Problem {i + 1} is missing its {k.replace('_', ' ')}.")
        tests = [{"suite": "BUILD", "visibility": t["visibility"], "key": t["key"], "name": t["name"], "input": t["input"], "expected": None,
                  "has_expected": False, "tags": [], "weight": 1.0} for t in _keyed(d.get("tests") or [])]   # outputs are recomputed here, never taken from the browser
        prob = {"title": d["title"].strip()[:200], "description": d["statement_md"], "starter_code": d["starter_code"], "reference_solution": d["reference_solution"],
                "difficulty": spec["problems"][i]["difficulty"], "time_limit_minutes": spec["minutes"]}
        work.append((i, prob, tests))
    # Sandbox work runs for all problems at once (it took minutes one after another and timed out at the gateway):
    # 1) expected outputs, one sandbox per problem; 2) the versions are created in this request's session; 3) each version
    # is validated in parallel (validation only runs code, it does not use the database session).
    if work:
        with ThreadPoolExecutor(max_workers=min(4, len(work))) as pool:
            filled = list(pool.map(with_request_context(lambda w: fill_expected(w[1]["reference_solution"], w[2])), work))
        cvs = []
        for (i, prob, tests), problem in zip(work, filled):
            if problem:
                errors.append(f"Problem {i + 1} ({prob['title']}): {problem}")
                continue
            r = publish_problem(db, ctx, prob, tests, commit=False, validate=False)
            cvs.append((i, prob, r["cv"]))
            vids.append(r["challenge_version_id"])
        if not errors:
            with ThreadPoolExecutor(max_workers=min(4, len(cvs))) as pool:
                list(pool.map(with_request_context(lambda c: finish_validation(c[2])), cvs))
            for i, prob, cv in cvs:
                if not cv.validation_report["ok"]:
                    errors += [f"Problem {i + 1} ({prob['title']}): {e}" for e in (cv.validation_report.get("errors") or ["did not pass validation"])]
    if errors:
        db.rollback()
        return {"ok": False, "errors": errors[:20]}
    a = create_assessment(AssessmentIn(title=spec["title"], challenge_version_id=vids[0], problem_version_ids=vids if len(vids) > 1 else None,
                                       token_budget=15000, time_limit_s=spec["minutes"] * 60, warn_thresholds=[0.7, 0.9], pass_mark=spec["pass_mark"],
                                       difficulty=spec["problems"][0]["difficulty"] if len({p["difficulty"] for p in spec["problems"]}) == 1 else "medium",
                                       languages=spec["languages"], prompt_limit=spec["prompts"]), ctx, db)
    return {"ok": True, "assessment_id": a["id"], "problems": len(vids)}
