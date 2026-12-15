"""Session domain logic. The server owns time, stage transitions, budgets and scores."""
from __future__ import annotations

import hashlib
import math
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from . import context as ctxmod
from . import ledger
from . import models as m
from .config import get_settings
from .events import emit, integrity
from .providers import get_provider


class DomainError(Exception):
    def __init__(self, status: int, code: str, message: str, extra: dict | None = None):
        self.status, self.code, self.message, self.extra = status, code, message, extra or {}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def sha(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def lock_session(db, session_id: str) -> m.Session:
    s = db.execute(select(m.Session).where(m.Session.id == session_id).with_for_update()).scalar_one_or_none()
    if s is None:
        raise DomainError(404, "not_found", "Session not found.")
    return s


def expire_if_due(db, sess: m.Session) -> bool:
    """At expiry, freeze the last server-accepted snapshot. Late saves/AI output never change it."""
    if sess.status in ("ACTIVE", "TRANSITIONING") and sess.deadline_at and utcnow() >= sess.deadline_at:
        sess.status = "EXPIRED"
        sess.final_snapshot_id = sess.current_snapshot_id
        sess.submitted_at = sess.deadline_at
        emit(db, sess.id, "deadline.expired", {"final_snapshot_id": sess.final_snapshot_id})
        return True
    return False


def require_active(db, sess: m.Session):
    if expire_if_due(db, sess):
        db.commit()
        from .tasks import enqueue
        enqueue("finalize", sess.id)
        raise DomainError(409, "expired", "Time has expired. Your last saved code was submitted automatically.")
    if sess.status != "ACTIVE":
        raise DomainError(409, "not_active", f"This session is {sess.status.replace('_', ' ').lower()}; the workspace is read-only.")


def add_snapshot(db, sess: m.Session, content: str, origin: str, source_message_id=None, restored_from_id=None) -> m.CodeSnapshot:
    sess.code_revision += 1
    snap = m.CodeSnapshot(session_id=sess.id, revision=sess.code_revision, content=content, sha256=sha(content),
                          parent_id=sess.current_snapshot_id, origin=origin, stage=sess.stage,
                          source_message_id=source_message_id, restored_from_id=restored_from_id)
    db.add(snap)
    db.flush()
    sess.current_snapshot_id = snap.id
    return snap


def start_session(db, sess: m.Session, cv: m.ChallengeVersion, runtime_label: str | None):
    if sess.status != "READY":
        return  # start once; reload/reconnect never resets the timer
    sess.status, sess.stage = "ACTIVE", "BUILD"
    sess.started_at = utcnow()
    sess.deadline_at = sess.started_at + timedelta(seconds=sess.time_limit_s)
    sess.runtime_snapshot = {"runtime_label": runtime_label, "runner_kind": get_settings().runner_kind,
                             "packer_version": ctxmod.PACKER_VERSION, "rubric_version": cv.rubric_version}
    starter = cv.starter_code
    if sess.language != "python":
        from . import languages
        from .runner import LANGUAGES
        starter = languages.STARTERS[sess.language]
        sess.runtime_snapshot = {**sess.runtime_snapshot, "runtime_label": LANGUAGES[sess.language]["label"]}
    add_snapshot(db, sess, starter, "STARTER")
    emit(db, sess.id, "session.started", {"deadline_at": sess.deadline_at.isoformat()})
    integrity(db, sess.id, "session_start")


def group_sessions(db, sess: m.Session) -> list[m.Session]:
    """All sessions of one multi-problem attempt, in problem order ([sess] for a single-problem attempt)."""
    if not sess.group_id:
        return [sess]
    return list(db.execute(select(m.Session).where(m.Session.group_id == sess.group_id).order_by(m.Session.problem_index)).scalars())


# ------------------------------------------------------------------ multi-problem attempts: one problem at a time
# One timer for the whole assessment. Problem 1 opens alone; BUILD -> DEBUG for that problem; when it is submitted,
# finished or its time runs out, the next problem opens on the same clock. Finishing the assessment, an automatic
# submission (proctoring) or the end of time closes every remaining problem, so an attempt always completes.
OPEN = ("ACTIVE", "TRANSITIONING", "INTERRUPTED")


def group_deadline(sibs: list[m.Session]):
    return max([x.deadline_at for x in sibs if x.deadline_at], default=None)


def _open_problem(db, first: m.Session, x: m.Session, deadline) -> None:
    from . import idcheck, identity
    x.language, x.consent_at, x.identity_name, x.identity_photo = first.language, first.consent_at, first.identity_name, first.identity_photo
    identity.copy_to(first, x)
    idcheck.copy_to(first, x)
    start_session(db, x, db.get(m.ChallengeVersion, x.challenge_version_id), (first.runtime_snapshot or {}).get("runtime_label"))
    x.started_at, x.deadline_at = utcnow(), deadline   # the assessment's clock, not a fresh one per problem


def _close_unstarted(db, first: m.Session, x: m.Session, reason: str) -> None:
    """A problem the candidate never reached: recorded with the starter code, so it scores 0 and the attempt completes."""
    _open_problem(db, first, x, utcnow())
    x.status, x.submitted_at, x.final_snapshot_id = "SUBMITTED", utcnow(), x.current_snapshot_id
    emit(db, x.id, "problem.not_attempted", {"reason": reason})


def advance_group(db, sess: m.Session) -> str | None:
    """After a problem ends, open the next one, or close the rest when time is up. Returns the problem now open."""
    if not sess.group_id:
        return None
    sibs = [lock_session(db, x.id) for x in group_sessions(db, sess)]
    for x in sibs:
        expire_if_due(db, x)
    if any(x.status in OPEN for x in sibs):
        return next(x.id for x in sibs if x.status in OPEN)
    waiting = [x for x in sibs if x.status == "READY"]
    started = [x for x in sibs if x.started_at]
    if not waiting or not started:
        return None
    first, dl = started[0], group_deadline(sibs)
    if dl and utcnow() < dl - timedelta(seconds=5):
        _open_problem(db, first, waiting[0], dl)
        return waiting[0].id
    for x in waiting:
        _close_unstarted(db, first, x, "time_up")
    return None


def finish_group(db, sess: m.Session, reason: str, reflection: dict | None = None) -> list[str]:
    """End the whole attempt now (Finish assessment, automatic submission or time). Returns sessions to score."""
    sibs = [lock_session(db, x.id) for x in group_sessions(db, sess)]
    started = [x for x in sibs if x.started_at]
    first = started[0] if started else sess
    done = []
    for x in sibs:
        if expire_if_due(db, x):
            done.append(x.id)
        elif x.status in ("ACTIVE", "TRANSITIONING", "INTERRUPTED"):
            x.status, x.submitted_at, x.final_snapshot_id = "SUBMITTED", utcnow(), x.current_snapshot_id
            if reflection and x.id == sess.id:
                x.reflection = {k: str(v)[:1000] for k, v in reflection.items() if k in ("what_failed", "what_changed", "regression_check")}
            emit(db, x.id, "session.submitted", {"final_snapshot_id": x.final_snapshot_id, "reason": reason})
            done.append(x.id)
        elif x.status == "READY" and first.started_at:
            _close_unstarted(db, first, x, reason)
            done.append(x.id)
    return done


def save_code(db, sess: m.Session, content: str, expected_revision: int, origin: str = "MANUAL",
              source_message_id=None, restored_from_id=None) -> m.CodeSnapshot:
    require_active(db, sess)
    if origin == "RESTORED":
        raise DomainError(403, "restore_disabled", "Restoring earlier versions is not available. In BUILD, apply a generated suggestion; in DEBUG, repair the code by hand.")
    if sess.stage == "BUILD" and origin == "MANUAL":
        raise DomainError(403, "build_read_only", "The editor is read-only in the BUILD stage. Ask the assistant for a change and press Apply.")
    if sess.stage == "DEBUG" and origin == "GENERATED":
        raise DomainError(403, "ai_disabled", "AI suggestions cannot be applied in the DEBUG stage. Repair the code manually.")
    if len(content) > 60_000:
        raise DomainError(413, "too_large", "Code is larger than the 60 KB workspace limit.")
    if expected_revision != sess.code_revision:
        cur = db.get(m.CodeSnapshot, sess.current_snapshot_id)
        raise DomainError(409, "conflict", "A newer version of your code exists on the server.",
                          {"server_revision": sess.code_revision, "server_content": cur.content})
    cur = db.get(m.CodeSnapshot, sess.current_snapshot_id)
    if cur.sha256 == sha(content) and origin == "MANUAL":
        return cur
    snap = add_snapshot(db, sess, content, origin, source_message_id, restored_from_id)
    emit(db, sess.id, "code.saved", {"revision": snap.revision, "origin": origin, "sha": snap.sha256[:12]})
    if origin == "RESTORED":
        integrity(db, sess.id, "snapshot_restore", {"restored_from": restored_from_id, "stage": sess.stage})
    return snap


# ------------------------------------------------------------------ budget views

def warn_level(sess: m.Session, bal: dict) -> dict:
    used = (bal["consumed"] + bal["reserved"]) / sess.token_budget if sess.token_budget else 1.0
    th = sorted(sess.warn_thresholds or [])
    level = sum(1 for t in th if used >= t)
    text = None
    if bal["available"] <= 0:
        text = "AI budget exhausted. You can keep editing and running tests until time expires."
    elif level >= 2:
        text = f"High consumption: {round(used*100)}% of your AI budget is used or reserved. Make each request specific."
    elif level == 1:
        text = f"{round(used*100)}% of your AI budget is used or reserved. Prefer short, targeted requests."
    return {"level": level, "used_fraction": round(used, 4), "thresholds": th, "text": text}


def prompt_usage(db, sess: m.Session) -> dict:
    """Candidate allowance is a PROMPT COUNT. One accepted logical generation request = one prompt, whatever its size.
    Released (pre-acceptance failure) and rejected requests do not count; uncertain ones stay counted until reconciled."""
    rows = dict(db.execute(select(m.ModelRequest.state, func.count()).where(
        m.ModelRequest.session_id == sess.id, m.ModelRequest.purpose == "WORKSPACE").group_by(m.ModelRequest.state)).all())
    cut = db.execute(select(func.count()).where(m.ModelRequest.session_id == sess.id, m.ModelRequest.purpose == "WORKSPACE",
                                                m.ModelRequest.state == "COMPLETED", m.ModelRequest.response_mode == "TRUNCATED")).scalar() or 0
    used = rows.get("COMPLETED", 0) - cut + rows.get("PENDING_RECONCILIATION", 0)   # replies cut off by our length limit are free
    reserved = rows.get("RESERVED", 0) + rows.get("STREAMING", 0)
    return {"limit": sess.prompt_limit, "used": used, "pending": reserved, "remaining": max(0, sess.prompt_limit - used - reserved)}


def token_intel(db, sess: m.Session) -> dict:
    """ADVISORY token analytics. The hard allowance is the prompt count; nothing here blocks, charges or scores."""
    es = db.execute(select(m.TokenLedger).where(m.TokenLedger.session_id == sess.id, m.TokenLedger.entry_type == "SETTLE",
                                                m.TokenLedger.purpose == "WORKSPACE").order_by(m.TokenLedger.created_at)).scalars().all()
    per, cum = [], 0
    for i, e in enumerate(es, 1):
        inp = e.uncached_input_tokens + e.cache_write_input_tokens + e.cache_read_input_tokens
        cum += e.processed_tokens
        per.append({"n": i, "input": inp, "output": e.output_tokens, "processed": e.processed_tokens, "cumulative": cum,
                    "estimated": e.usage_source != "provider_final"})
    total_in, total_out = sum(p["input"] for p in per), sum(p["output"] for p in per)
    target = sess.token_target
    progress = round(100 * cum / target, 1) if target else None
    notes = []
    if target and cum > target:
        notes.append("You are past the advisory token target. This does not block you, cost extra prompts or change your score.")
    elif target and cum > 0.8 * target:
        notes.append("You are close to the advisory token target. It is guidance only.")
    if len(per) >= 3 and per[-1]["output"] > 1.5 * (sum(p["output"] for p in per[:-1]) / (len(per) - 1)):
        notes.append("The last answer was much longer than earlier ones. Consider requesting a focused change instead of regenerating the entire solution.")
    return {"input_tokens": total_in, "output_tokens": total_out, "processed_tokens": cum, "per_request": per,
            "advisory_target": target, "advisory_progress_percent": progress, "advisory_notes": notes,
            "figures_are_estimates": any(p["estimated"] for p in per),
            "guidance": ["The current code is already available to the assistant.",
                         "Refer to the relevant public test failure rather than repeating the full problem statement.",
                         "Consider requesting a focused change instead of regenerating the entire solution."],
            "label": "Advisory only. The token target never blocks prompting, never uses extra prompts and never reduces marks."}


def budget_view(db, sess: m.Session) -> dict:
    bal = ledger.balance(db, sess.id, sess.token_budget)
    reqs = db.execute(select(m.ModelRequest).where(m.ModelRequest.session_id == sess.id,
                                                   m.ModelRequest.purpose == "WORKSPACE")
                      .order_by(m.ModelRequest.requested_at)).scalars().all()
    entries = {e.model_request_id: e for e in db.execute(select(m.TokenLedger).where(
        m.TokenLedger.session_id == sess.id, m.TokenLedger.entry_type == "SETTLE",
        m.TokenLedger.purpose == "WORKSPACE")).scalars()}
    history, cum, provisional = [], 0, 0
    for i, r in enumerate(reqs, 1):
        e = entries.get(r.id)
        if r.state in ("RESERVED", "STREAMING"):
            provisional = r.input_estimate + r.provisional_output
        if e:
            cum += e.processed_tokens
        history.append({"n": i, "request_id": r.id, "state": r.state, "stage": None,
                        "input": (e.uncached_input_tokens + e.cache_write_input_tokens + e.cache_read_input_tokens) if e else None,
                        "output": e.output_tokens if e else None, "processed": e.processed_tokens if e else None,
                        "cumulative": cum, "reserved": r.reserved_tokens, "status": e.reconciliation_status if e else
                        ("pending reconciliation" if r.state == "PENDING_RECONCILIATION" else r.state.lower()),
                        "usage_source": e.usage_source if e else None, "at": r.requested_at.isoformat()})
    return {**bal, "provisional_in_reserved": min(provisional, bal["reserved"]), "history": history,
            "warning": warn_level(sess, bal), "ai_blocked_reason": sess.ai_blocked_reason,
            "definition": "Budget = cumulative processed input + output tokens of your workspace AI requests, "
                          "including repeated and cached input. Grading and platform calls are not charged to you."}


# ------------------------------------------------------------------ AI requests

def _prepare(db, sess: m.Session, cv: m.ChallengeVersion, text: str) -> dict:
    s = get_settings()
    asm = db.get(m.Assessment, sess.assessment_id)
    provider = get_provider(sess.provider, sess.model_id, asm.org_id if asm else None)
    v = provider.validate_configuration()
    if not v["ready"]:
        raise DomainError(503, "ai_not_configured", f"The AI assistant is not configured: {v['reason']} Editing and tests still work.")
    packed = ctxmod.build_context(db, sess, cv, text)
    try:
        opt, method, exact = provider.count_input(packed.system, packed.messages)
        full, _, _ = provider.count_input(packed.system, packed.full_messages)
    except Exception as e:
        raise DomainError(503, "ai_count_failed", f"Could not size this request ({type(e).__name__}). Nothing was sent or charged.")
    margin = math.ceil(opt * (0.02 if exact else s.token_estimate_margin))
    bal = ledger.balance(db, sess.id, sess.token_budget)
    room = bal["available"] - (opt + margin)
    max_out = s.ai_max_output_tokens   # v2: no cumulative candidate token quota; only the per-response technical limit
    code = db.get(m.CodeSnapshot, sess.current_snapshot_id).content
    return {"provider": provider, "packed": packed, "opt": opt, "full": full, "method": method, "exact": exact,
            "margin": margin, "balance": bal, "max_out": max_out, "fits": True,
            "reserve": opt + margin + max_out,
            "hints": ctxmod.hints(text, code, cv.statement_md, opt + margin + max_out, bal["available"], packed.public_evidence)}


def preview_ai(db, sess: m.Session, cv: m.ChallengeVersion, text: str) -> dict:
    p = _prepare(db, sess, cv, text)
    pk = p["packed"]
    return {
        "prompts": prompt_usage(db, sess), "fits": prompt_usage(db, sess)["remaining"] > 0, "input_estimate": p["opt"], "safety_margin": p["margin"], "max_output": p["max_out"],
        "would_reserve": p["reserve"], "counting_method": p["method"], "count_is_exact": p["exact"],
        "available": p["balance"]["available"],
        "comparison": ctxmod.comparison(p["full"], p["opt"]),
        "included": ["Reusable system instructions + public challenge contract (once)",
                     f"Current code, revision {sess.code_revision} (once)",
                     "Latest public test feedback, grouped and bounded" if pk.public_evidence.get("run_id") else "No test feedback yet",
                     f"Last {len(pk.retained_ids)//2} exchange(s), assistant code elided",
                     "Compact session state (earlier requests, applied changes, unresolved public failures)",
                     "Your request, unchanged"],
        "omitted": [f"{len(pk.omitted_ids)//2} older exchange(s) verbatim (kept in history for review; summarised in session state)"] if pk.omitted_ids else [],
        "hints": p["hints"], "packer_version": ctxmod.PACKER_VERSION,
    }


def submit_ai(db, session_id: str, text: str, idem_key: str) -> tuple[m.ModelRequest, bool]:
    sess = lock_session(db, session_id)  # row lock: concurrent sends serialize here
    existing = db.execute(select(m.ModelRequest).where(m.ModelRequest.session_id == session_id,
                                                       m.ModelRequest.idempotency_key == idem_key)).scalar_one_or_none()
    text = text.strip()
    fingerprint = hashlib.sha256(text.encode()).hexdigest()
    if existing:
        if existing.payload_hash and existing.payload_hash != fingerprint:
            raise DomainError(409, "idempotency_mismatch", "This request key was already used for a different prompt.")
        return existing, False   # retry / duplicate click / redelivery: never a second deduction
    require_active(db, sess)
    cv = db.get(m.ChallengeVersion, sess.challenge_version_id)
    if sess.stage != "BUILD":
        raise DomainError(403, "ai_disabled", "The assistant is switched off in the DEBUG stage. Repair the code manually, run the tests and submit.")
    if sess.group_id and sess.build_frozen_snapshot_id:
        raise DomainError(409, "build_submitted", "This problem's BUILD is submitted and frozen. Move to another problem, or start the debug round.")
    usage = prompt_usage(db, sess)
    if usage["remaining"] <= 0:
        raise DomainError(402, "prompts_exhausted", f"You have used all {usage['limit']} prompts. You can still apply a completed suggestion, run tests and submit.",
                          {"prompts": usage})
    if not text or len(text) > 8000:
        raise DomainError(422, "bad_prompt", "A request must be between 1 and 8,000 characters.")
    active = db.execute(select(m.ModelRequest.id).where(
        m.ModelRequest.session_id == session_id, m.ModelRequest.state.in_(["RESERVED", "STREAMING"]))).first()
    if active:
        raise DomainError(409, "ai_busy", "The assistant is still answering your previous request.")
    p = _prepare(db, sess, cv, text)
    if False:
        emit(db, sess.id, "ai.rejected", {"reason": "budget", "needed": p["opt"] + p["margin"] + ctxmod.MIN_OUTPUT,
                                           "available": p["balance"]["available"]})
        db.commit()
        raise DomainError(402, "budget_insufficient",
                          f"This request needs about {p['opt'] + p['margin']} input tokens plus room for an answer, but only "
                          f"{p['balance']['available']} tokens remain. Nothing was sent. You can still edit and run tests.",
                          {"hints": p["hints"], "available": p["balance"]["available"]})
    pk = p["packed"]
    ordinal = (db.execute(select(func.max(m.PromptMessage.ordinal)).where(m.PromptMessage.session_id == session_id)).scalar() or 0) + 1
    ev = pk.public_evidence
    cmsg = m.PromptMessage(session_id=session_id, ordinal=ordinal, role="candidate", kind="SENT", stage=sess.stage, text=text,
                           evidence={"run_id": ev.get("run_id"), "failing_public": [f["test"] for f in ev.get("failures", [])],
                                     "code_revision": sess.code_revision})
    db.add(cmsg)
    cs = m.ContextSnapshot(session_id=session_id, code_sha=pk.code_sha, packer_version=ctxmod.PACKER_VERSION,
                           retained_message_ids=pk.retained_ids, omitted_message_ids=pk.omitted_ids,
                           compact_state=pk.compact_state, public_evidence=pk.public_evidence, counting_method=p["method"],
                           full_history_estimate=p["full"], optimized_estimate=p["opt"], outbound=pk.outbound(),
                           outbound_hash=pk.outbound_hash())
    db.add(cs)
    db.flush()
    req = m.ModelRequest(session_id=session_id, idempotency_key=idem_key, payload_hash=fingerprint, purpose="WORKSPACE", provider=sess.provider,
                         model=sess.model_id, settings={"max_tokens": p["max_out"], "margin": p["margin"],
                                                         "count_exact": p["exact"]},
                         state="RESERVED", context_snapshot_id=cs.id, candidate_message_id=cmsg.id,
                         input_estimate=p["opt"], max_output=p["max_out"])
    db.add(req)
    db.flush()
    ledger.reserve(db, req, p["reserve"])
    cmsg.model_request_id = req.id
    emit(db, sess.id, "ai.started", {"request_id": req.id, "message_id": cmsg.id, "reserved": p["reserve"]})
    emit(db, sess.id, "budget.updated", {})
    return req, True


def save_draft(db, sess: m.Session, text: str) -> m.PromptMessage:
    """Evidence-linked revised prompt that the candidate chose NOT to send (labelled 'Draft, not sent')."""
    require_active(db, sess)
    if sess.stage != "BUILD" or sess.build_frozen_snapshot_id:
        raise DomainError(409, "note_frozen", "The verification note is frozen once the BUILD solution has passed. It cannot be changed in DEBUG.")
    text = text.strip()
    if not text or len(text) > 4000:
        raise DomainError(422, "bad_prompt", "The note must be between 1 and 4,000 characters.")
    existing = db.execute(select(m.PromptMessage).where(m.PromptMessage.session_id == sess.id, m.PromptMessage.kind == "DRAFT")).scalars().first()
    if existing is not None:   # one optional note per attempt: saving again replaces it; no prompt is consumed and no model is called
        existing.text, existing.created_at = text, m.now()
        ev0 = ctxmod.latest_public_evidence(db, sess)
        existing.evidence = {"run_id": ev0.get("run_id"), "failing_public": [f["test"] for f in ev0.get("failures", [])], "code_revision": sess.code_revision}
        emit(db, sess.id, "prompt.draft_saved", {"ordinal": existing.ordinal})
        return existing
    ev = ctxmod.latest_public_evidence(db, sess)
    ordinal = (db.execute(select(func.max(m.PromptMessage.ordinal)).where(m.PromptMessage.session_id == sess.id)).scalar() or 0) + 1
    msg = m.PromptMessage(session_id=sess.id, ordinal=ordinal, role="candidate", kind="DRAFT", stage=sess.stage, text=text,
                          evidence={"run_id": ev.get("run_id"), "failing_public": [f["test"] for f in ev.get("failures", [])],
                                    "code_revision": sess.code_revision})
    db.add(msg)
    emit(db, sess.id, "prompt.draft_saved", {"ordinal": ordinal})
    return msg


# ------------------------------------------------------------------ runs

def create_run(db, sess: m.Session, kind: str) -> m.ExecutionRun:
    require_active(db, sess)
    if sess.stage == "BUILD" and not db.execute(select(m.PromptMessage.id).where(
            m.PromptMessage.session_id == sess.id, m.PromptMessage.role == "candidate", m.PromptMessage.kind == "SENT")).first():
        raise DomainError(409, "prompt_first", "Send your first prompt before running tests: in BUILD the code comes from your prompts.")
    s = get_settings()
    quota = s.public_run_quota if kind == "PUBLIC" else s.check_quota
    used = db.execute(select(func.count()).select_from(m.ExecutionRun).where(
        m.ExecutionRun.session_id == sess.id, m.ExecutionRun.kind == kind)).scalar()
    if False and used >= quota:   # v2: tests are repeatable within the time limit; only rate limiting protects the runner
        raise DomainError(429, "run_quota", f"You have used all {quota} {'public test runs' if kind == 'PUBLIC' else 'submission checks'} for this session.")
    busy = db.execute(select(m.ExecutionRun.id).where(m.ExecutionRun.session_id == sess.id,
                                                      m.ExecutionRun.status.in_(["QUEUED", "RUNNING"]))).first()
    if busy:
        raise DomainError(409, "run_busy", "A test run is already in progress.")
    snap = db.get(m.CodeSnapshot, sess.current_snapshot_id)
    run = m.ExecutionRun(session_id=sess.id, snapshot_id=snap.id, code_sha=snap.sha256,
                         challenge_version_id=sess.challenge_version_id, suite=sess.stage, kind=kind, stage=sess.stage)
    db.add(run)
    db.flush()
    emit(db, sess.id, "run.queued", {"run_id": run.id, "kind": kind})
    return run


def run_view(db, run: m.ExecutionRun, private: bool = False) -> dict:
    """Candidate view: full detail for PUBLIC tests, aggregate only for hidden tests."""
    tests = {t.id: t for t in db.execute(select(m.TestCase).where(
        m.TestCase.challenge_version_id == run.challenge_version_id, m.TestCase.suite == run.suite)).scalars()}
    public, hidden, hp = [], [], 0
    for r in sorted(run.results, key=lambda r: tests[r.test_case_id].ordinal):
        t = tests[r.test_case_id]
        if t.visibility == "PUBLIC":
            public.append({"key": t.key, "name": t.name, "outcome": r.outcome, "input": t.input, "expected": t.expected,
                           "actual": r.actual, "stdout": r.stdout, "stderr": r.stderr, "duration_ms": r.duration_ms})
        else:
            hp += r.outcome == "PASS"
            hidden.append({"key": t.key, "name": t.name, "outcome": r.outcome, "weight": t.weight} if private
                          else None)
    out = {"id": run.id, "kind": run.kind, "suite": run.suite, "stage": run.stage, "status": run.status,
           "code_sha": run.code_sha[:12], "snapshot_id": run.snapshot_id, "created_at": run.created_at.isoformat(),
           "public": public, "is_synthetic": run.is_synthetic,
           "infra_error": "The test service was unavailable. This is a platform problem, not a failed test; please retry."
           if run.status == "INFRA_ERROR" else None}
    if run.kind != "PUBLIC" and run.status == "COMPLETED":
        out["hidden_aggregate"] = {"passed": hp, "total": len(hidden)}
        out["all_passed"] = run.passed_count == run.total_count
    if private:
        out["hidden"] = hidden
        out["passed_weight"], out["total_weight"] = run.passed_weight, run.total_weight
    return out


# ------------------------------------------------------------------ stage / submit

def start_debug(db, sess: m.Session):
    if sess.stage == "DEBUG" or sess.status == "TRANSITIONING":
        return False   # Submit BUILD already moved the session on; this call is a harmless repeat
    require_active(db, sess)
    if sess.stage != "BUILD" or not sess.build_frozen_snapshot_id:
        raise DomainError(409, "build_incomplete", "The debug round opens after a submission check passes every build test.")
    sess.status = "TRANSITIONING"
    emit(db, sess.id, "stage.transitioning", {})


def submit(db, sess: m.Session, reflection: dict | None):
    require_active(db, sess)
    sess.status = "SUBMITTED"
    sess.submitted_at = utcnow()
    sess.final_snapshot_id = sess.current_snapshot_id
    if reflection:
        sess.reflection = {k: str(v)[:1000] for k, v in reflection.items() if k in ("what_failed", "what_changed", "regression_check")}
    emit(db, sess.id, "session.submitted", {"final_snapshot_id": sess.final_snapshot_id})
