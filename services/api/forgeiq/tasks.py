"""Background jobs (Celery + Redis). Durable job state and idempotency live in PostgreSQL:
every task re-checks the row state under a lock, so retries and duplicate deliveries are no-ops."""
from __future__ import annotations

import logging
import random
from datetime import timedelta
import time
import zlib

from celery import Celery
from sqlalchemy import delete, select

from . import ledger, mutation, service, slots
from . import models as m
from .config import get_settings
from .db import session_scope
from .events import emit, integrity
from .providers import ProviderConfigError, ProviderRejected, extract_code, get_provider
from .runner import RunnerBusy, RunnerUnavailable, get_runner, run_batch, run_one

log = logging.getLogger("forgeiq.tasks")
celery_app = Celery("forgeiq", broker=get_settings().redis_url)
celery_app.conf.update(task_acks_late=True, worker_prefetch_multiplier=1, task_ignore_result=True,
                       broker_connection_retry_on_startup=True)
INFRA_RETRIES = 3
# Fewer, larger delta events when every event is a remote transaction (serverless/inline mode).
FLUSH_CHARS, FLUSH_SECONDS = (900, 1.5) if get_settings().tasks_eager else (240, 0.25)


def enqueue(name: str, *args):
    fn = {"execute_run": execute_run, "generate": generate, "prepare_debug": prepare_debug, "finalize": finalize}[name]
    if get_settings().tasks_eager:
        # Call the plain function: Celery's Task.__call__ keeps a per-task request stack that is not safe when one
        # serverless instance handles many candidates' requests at the same time.
        fn.run(*args)
    else:
        celery_app.send_task(f"forgeiq.{name}", args=list(args))


STALE_RUN_S = 150


def recover_stale_runs(session_id: str) -> int:
    """Automatic recovery: a run left QUEUED or RUNNING by a lost worker (crash, cold-start timeout, deploy) is re-queued,
    up to INFRA_RETRIES attempts, then closed as an infrastructure error the candidate can simply re-run. Never scores it."""
    cutoff = m.now() - timedelta(seconds=STALE_RUN_S)
    requeue = []
    with session_scope() as db:
        stuck = db.execute(select(m.ExecutionRun).where(m.ExecutionRun.session_id == session_id, m.ExecutionRun.status.in_(["QUEUED", "RUNNING"]),
                                                        m.ExecutionRun.created_at < cutoff).with_for_update(skip_locked=True)).scalars().all()
        for run in stuck:
            if run.attempts < INFRA_RETRIES:
                run.status, run.created_at = "QUEUED", m.now()   # fresh clock so concurrent pollers do not re-queue it again
                db.execute(delete(m.TestResult).where(m.TestResult.run_id == run.id))   # drop any partial results
                requeue.append(run.id)
            else:
                run.status, run.infra_error, run.completed_at = "INFRA_ERROR", "Interrupted repeatedly; run the tests again.", m.now()
            log.warning("recovered stale run %s (attempts %s)", run.id, run.attempts)
    for rid in requeue:
        enqueue("execute_run", rid)
    return len(stuck)


def run_suite(code: str, tests: list[m.TestCase], language: str = "python") -> list[dict]:
    """Run each test separately (one input per sandbox execution). Bounded retries on infra errors only."""
    runner = get_runner()
    if hasattr(runner, "run_many"):
        return _with_retries(lambda: [{"test": t, **r} for t, r in zip(tests, run_batch(runner, code, [(t.input, t.expected) for t in tests], language))])
    return [_with_retries(lambda t=t: {"test": t, **run_one(runner, code, t.input, t.expected, language)}) for t in tests]


BUSY_WAIT_S = 90


def _with_retries(fn):
    """Infrastructure errors: INFRA_RETRIES attempts. A busy runner (capacity) waits with jittered backoff for up to
    BUSY_WAIT_S without using up those attempts, so a burst of candidates queues instead of failing."""
    attempt, waited = 0, 0.0
    while True:
        try:
            return fn()
        except RunnerBusy:
            if waited >= BUSY_WAIT_S:
                raise
            d = min(5.0, 0.5 * 2 ** min(attempt, 4)) * (0.5 + random.random())
            time.sleep(d)
            waited += d
        except RunnerUnavailable:
            attempt += 1
            if attempt >= INFRA_RETRIES:
                raise
            time.sleep(0.5 * attempt)


def weights(results: list[dict]) -> tuple[float, float, int]:
    total = sum(r["test"].weight for r in results)
    passed = sum(r["test"].weight for r in results if r["outcome"] == "PASS")
    return passed, total, sum(1 for r in results if r["outcome"] == "PASS")


def _store_run(db, run: m.ExecutionRun, results: list[dict]):
    for r in results:
        db.add(m.TestResult(run_id=run.id, test_case_id=r["test"].id, outcome=r["outcome"], actual=r["actual"],
                            stdout=r["stdout"], stderr=r["stderr"], duration_ms=r["duration_ms"]))
    run.passed_weight, run.total_weight, run.passed_count = weights(results)
    run.total_count = len(results)
    run.status = "COMPLETED"
    run.completed_at = m.now()


def _tests_for(db, run: m.ExecutionRun) -> list[m.TestCase]:
    q = select(m.TestCase).where(m.TestCase.challenge_version_id == run.challenge_version_id,
                                 m.TestCase.suite == run.suite).order_by(m.TestCase.ordinal)
    if run.kind == "PUBLIC":
        q = q.where(m.TestCase.visibility == "PUBLIC")
    return list(db.execute(q).scalars())


@celery_app.task(name="forgeiq.execute_run")
def execute_run(run_id: str):
    with session_scope() as db:
        run = db.execute(select(m.ExecutionRun).where(m.ExecutionRun.id == run_id).with_for_update()).scalar_one()
        if run.status != "QUEUED":
            return
        run.status = "RUNNING"
        run.attempts += 1
        code = db.get(m.CodeSnapshot, run.snapshot_id).content
        tests = _tests_for(db, run)
        lang = db.get(m.Session, run.session_id).language
        db.expunge_all()
    advance = None
    try:
        with slots.slot("sandbox", wait_s=240):   # at most MAX_CONCURRENT_SANDBOXES microVMs; later runs wait their turn
            results = run_suite(code, tests, lang)
        infra = None
    except slots.Busy:
        results, infra = None, "Every code runner was busy for four minutes. Run again; this is not counted against you."
    except RunnerUnavailable as e:
        results, infra = None, str(e)
    with session_scope() as db:
        run = db.get(m.ExecutionRun, run_id)
        sess = db.execute(select(m.Session).where(m.Session.id == run.session_id).with_for_update()).scalar_one()
        if infra:
            run.status, run.infra_error, run.completed_at = "INFRA_ERROR", infra[:500], m.now()
            log.warning("run %s infra error: %s", run_id, infra)
        else:
            _store_run(db, run, results)
            if (run.kind == "CHECK" and run.stage == "BUILD" and run.passed_count == run.total_count
                    and not sess.build_frozen_snapshot_id):
                # Freeze the successful build snapshot and its 30-point component.
                sess.build_frozen_snapshot_id = run.snapshot_id
                sess.build_passed_at = m.now()
                emit(db, sess.id, "build.passed", {"snapshot_id": run.snapshot_id, "run_id": run.id})
                if sess.status == "ACTIVE":   # Submit BUILD passed: no extra click, prepare the debug round now
                    sess.status = "TRANSITIONING"
                    emit(db, sess.id, "stage.transitioning", {"run_id": run.id})
                    advance = sess.id
        emit(db, sess.id, "run.completed", {"run_id": run.id, "kind": run.kind, "status": run.status})
    if advance:
        prepare_debug.run(advance)


@celery_app.task(name="forgeiq.generate")
def generate(request_id: str):
    with session_scope() as db:
        req = db.execute(select(m.ModelRequest).where(m.ModelRequest.id == request_id).with_for_update()).scalar_one()
        if req.state != "RESERVED":
            return  # already claimed: a retry must never start a second paid generation
        req.state = "STREAMING"
        sess = db.get(m.Session, req.session_id)
        cv = db.get(m.ChallengeVersion, sess.challenge_version_id)
        ctx = db.get(m.ContextSnapshot, req.context_snapshot_id)
        outbound, max_out, session_id = ctx.outbound, req.max_output, sess.id
        cand = [x.text for x in db.execute(select(m.PromptMessage).where(
            m.PromptMessage.session_id == sess.id, m.PromptMessage.role == "candidate",
            m.PromptMessage.kind == "SENT").order_by(m.PromptMessage.ordinal)).scalars()]
        # Stateless assistant: the scripted replay sees only the current prompt, exactly like the live model.
        meta = {"slug": cv.challenge.slug, "language": sess.language, "stage": sess.stage, "candidate_texts": cand[-1:], "current_request": cand[-1] if cand else ""}
        asm = db.get(m.Assessment, sess.assessment_id)
        provider = get_provider(req.provider, req.model, asm.org_id if asm else None)
    parts, final, reached, error, pre_provider = [], None, False, None, False
    buf, last_flush = "", time.monotonic()

    def flush(force=False):
        nonlocal buf, last_flush
        if buf and (force or len(buf) >= FLUSH_CHARS or time.monotonic() - last_flush > FLUSH_SECONDS):
            with session_scope() as db:
                emit(db, session_id, "ai.delta", {"request_id": request_id, "text": buf})
            buf, last_flush = "", time.monotonic()

    ai_slot = slots.slot("ai", wait_s=90)
    try:
        ai_slot.__enter__()   # at most MAX_CONCURRENT_AI live generations; later prompts wait their turn
    except slots.Busy:
        ai_slot = None
        error, pre_provider = "The assistant is very busy right now. Nothing was charged; send your prompt again in a minute.", True
    try:
        for ev in ([] if ai_slot is None else provider.stream_completion(outbound["system"], outbound["messages"], max_out, meta)):
            reached = True
            if ev["type"] == "delta":
                parts.append(ev["text"])
                buf += ev["text"]
                flush()
            elif ev["type"] in ("start", "usage"):
                if ev["type"] == "usage" and get_settings().tasks_eager and time.monotonic() - last_flush < FLUSH_SECONDS:
                    continue  # provisional figures are informational; skip some writes in inline mode
                with session_scope() as db:
                    r = db.get(m.ModelRequest, request_id)
                    if ev.get("request_id"):
                        r.provider_request_id = ev["request_id"]
                    # cumulative figure REPLACES the provisional count; it is informational inside Reserved
                    r.provisional_output = int(ev["usage"].get("output_tokens") or 0)
                    emit(db, session_id, "budget.updated", {"provisional": True})
            elif ev["type"] == "final":
                final = ev
        flush(force=True)
    except (ProviderConfigError, ProviderRejected) as e:
        error, pre_provider = str(e), True
    except Exception as e:  # ambiguous: the provider may have consumed tokens
        log.exception("generation %s failed", request_id)
        error = f"{type(e).__name__}: {str(e)[:300]}"
    finally:
        if ai_slot is not None:
            ai_slot.__exit__(None, None, None)
    with session_scope() as db:
        req = db.execute(select(m.ModelRequest).where(m.ModelRequest.id == request_id).with_for_update()).scalar_one()
        sess = db.execute(select(m.Session).where(m.Session.id == req.session_id).with_for_update()).scalar_one()
        req.completed_at = m.now()
        if error and pre_provider and not reached:
            req.state, req.error = "FAILED_PRE_PROVIDER", error
            ledger.release(db, req, "Request did not reach the provider; reservation released.")
            emit(db, sess.id, "ai.failed", {"request_id": req.id, "charged": False,
                                             "message": "The assistant could not be reached. Nothing was charged. " + error})
        elif error or final is None:
            # Unknown consumption: keep a conservative reservation; never claim zero cost.
            req.state, req.error = "PENDING_RECONCILIATION", (error or "stream ended without final usage")
            emit(db, sess.id, "ai.failed", {"request_id": req.id, "charged": "pending",
                                             "message": "The assistant's answer was interrupted. Its token usage is unknown, so the "
                                                        "reserved tokens stay held pending reconciliation. Do not resend automatically."})
        else:
            text = "".join(parts)
            norm = provider.normalize_usage(final["usage"])
            ordinal = (db.execute(select(m.PromptMessage.ordinal).where(m.PromptMessage.session_id == sess.id)
                                  .order_by(m.PromptMessage.ordinal.desc())).scalars().first() or 0) + 1
            late = sess.status != "ACTIVE" or (sess.deadline_at and m.now() > sess.deadline_at)
            artifact, ev_extra = extract_code(text), {"response_mode": "FULL_REPLACEMENT"}
            if artifact is None:
                from . import patching
                patch = patching.extract_patch(text)
                ctx_snap = db.get(m.ContextSnapshot, req.context_snapshot_id)
                base = db.execute(select(m.CodeSnapshot).where(m.CodeSnapshot.session_id == sess.id, m.CodeSnapshot.sha256 == ctx_snap.code_sha)
                                  .order_by(m.CodeSnapshot.revision.desc())).scalars().first() if (patch and ctx_snap) else None
                if patch and base:
                    try:   # the patch becomes a complete file here, against exactly the code that was sent to the model
                        artifact = patching.apply_patch(base.content, patch, base.sha256)
                        ev_extra = {"response_mode": "PATCH", "base_sha": base.sha256, "base_revision": base.revision, "hunks": len(patch["hunks"])}
                    except patching.PatchError as pe:
                        ev_extra = {"response_mode": "PATCH", "patch_error": str(pe)}
                else:
                    ev_extra = {"response_mode": None}
            amsg = m.PromptMessage(session_id=sess.id, ordinal=ordinal, role="assistant", kind="SENT", stage=sess.stage,
                                   text=text, code_artifact=artifact, model_request_id=req.id,
                                   parent_id=req.candidate_message_id, evidence={"late": bool(late), "stop_reason": final.get("stop_reason"), **ev_extra})
            db.add(amsg)
            db.flush()
            req.assistant_message_id, req.state = amsg.id, "COMPLETED"
            req.provisional_output = norm["output_tokens"]
            req.provider_request_id = final.get("request_id") or req.provider_request_id
            req.latency_ms = final.get("latency_ms") or int((m.now() - req.requested_at).total_seconds() * 1000)
            req.response_mode = ev_extra.get("response_mode")
            truncated = final.get("stop_reason") in ("length", "max_tokens") and not amsg.code_artifact
            if truncated:   # cut off by our length limit before any usable code: the prompt is not counted against the candidate
                req.response_mode = "TRUNCATED"
                amsg.evidence = {**(amsg.evidence or {}), "truncated": True}
            before = ledger.balance(db, sess.id, sess.token_budget)
            ledger.settle(db, req, final["usage"], norm, final.get("usage_source") or provider.usage_source)
            db.flush()
            after = ledger.balance(db, sess.id, sess.token_budget)
            if norm["processed_tokens"] > req.reserved_tokens:
                emit(db, sess.id, "budget.exception", {"request_id": req.id, "actual": norm["processed_tokens"], "reserved": req.reserved_tokens})
            from .service import warn_level
            lvl = lambda b: warn_level(sess, {**b, "reserved": 0})["level"]
            if lvl(after) > lvl(before) or after["available"] <= 0:
                emit(db, sess.id, "budget.warning", warn_level(sess, after))
            applied = None
            if amsg.code_artifact and not late and sess.stage == "BUILD":
                # The generated code goes straight into the editor: there is no separate approval step.
                cur = db.get(m.CodeSnapshot, sess.current_snapshot_id)
                if cur.sha256 != mutation.sha(amsg.code_artifact):
                    from .service import add_snapshot
                    snap = add_snapshot(db, sess, amsg.code_artifact, "GENERATED", source_message_id=amsg.id)
                    old, new = cur.content.splitlines(), amsg.code_artifact.splitlines()
                    import difflib
                    d = [l for l in difflib.unified_diff(old, new, lineterm="", n=0) if l[:1] in "+-" and not l.startswith(("+++", "---"))]
                    applied = {"revision": snap.revision, "added": sum(l.startswith("+") for l in d), "removed": sum(l.startswith("-") for l in d)}
                    emit(db, sess.id, "code.saved", {"revision": snap.revision, "origin": "GENERATED", "sha": snap.sha256[:12], "auto": True})
                    integrity(db, sess.id, "generated_code_applied", {"message_id": amsg.id, "revision": snap.revision, "auto": True})
                else:
                    applied = {"revision": cur.revision, "added": 0, "removed": 0}
            if applied:   # kept on the message so the prompt history can show "+added −removed"
                amsg.evidence = {**(amsg.evidence or {}), "applied": applied}
            emit(db, sess.id, "ai.completed", {"request_id": req.id, "message_id": amsg.id, "has_code": bool(amsg.code_artifact),
                                                "usage": norm, "late": bool(late), "applied": applied, "truncated": truncated})
        emit(db, sess.id, "budget.updated", {})


@celery_app.task(name="forgeiq.prepare_debug")
def prepare_debug(session_id: str):
    """Validate a reproducible mutation while TRANSITIONING; enter DEBUG only after validation."""
    with session_scope() as db:
        sess = db.execute(select(m.Session).where(m.Session.id == session_id).with_for_update()).scalar_one()
        if sess.status != "TRANSITIONING" or sess.stage != "BUILD":
            return
        cv = db.get(m.ChallengeVersion, sess.challenge_version_id)
        source = db.get(m.CodeSnapshot, sess.build_frozen_snapshot_id).content
        recipes = [{"operator": r.operator, "params": r.params, "variant_code": r.variant_code, "ordinal": r.ordinal} for r in cv.bug_recipes]
        tests = list(db.execute(select(m.TestCase).where(m.TestCase.challenge_version_id == cv.id, m.TestCase.suite == "DEBUG")
                                .order_by(m.TestCase.ordinal)).scalars())
        lang = sess.language
        statement = cv.statement_md
        # Never switch a candidate to a different exercise: only defects in THEIR code are used. If nothing applies,
        # the session goes to technical review.
        # An author-written buggy version (template "debug_buggy_code") is never given to the candidate; it tells the AI
        # which kind of bug to plant in the candidate's own code.
        ref = cv.reference.code if cv.reference else ""
        bug_hint = next((mutation.unified(ref, r["variant_code"]) for r in recipes if r["operator"] == "prepared_variant" and r.get("variant_code") and ref), None)
        recipes = [r for r in recipes if r["operator"] != "prepared_variant"]
        author_rule = bool(recipes)
        db.expunge_all()
    seed = zlib.crc32(session_id.encode()) & 0x7FFFFFFF
    chosen, attempts, infra = None, 0, None
    tally = {"crashed": 0, "no_effect": 0, "ai_proposed": 0, "ai_error": None, "deterministic": 0}
    deadline = time.monotonic() + DEBUG_SEARCH_BUDGET_S
    best, best_rank = None, None
    effective: list = []   # single defects confirmed to break at least one test, without crashing
    tried: set = set()

    def consider(op, recipe, mutated, fallback, base_ok):
        """Run one candidate defect. Returns True when it is good enough to use at once; otherwise keeps the best
        non-crashing defect seen so far. Validity is judged only on tests the candidate's own code passed."""
        nonlocal attempts, best, best_rank, chosen
        attempts += 1
        tried.add(mutated)
        res = run_suite(mutated, tests, lang)
        scoped = [r for r in res if r["test"].key in base_ok]
        v = validate_mutant(scoped)
        summary = {r["test"].key: r["outcome"] for r in res}
        if v["crashed"]:
            tally["crashed"] += 1
            return False
        if not v["defect_fail"]:
            tally["no_effect"] += 1
            return False
        if fallback == "NONE":
            effective.append((op, recipe, mutated))
        if v["valid"]:
            chosen = (op, recipe, mutated, fallback, summary, v)
            return True
        rank = mutant_rank(scoped, v)
        if best_rank is None or rank < best_rank:
            best, best_rank = (op, {**recipe, "rank": round(rank, 2)}, mutated, fallback, summary, v), rank
        return False

    def plant_more(first, base_ok):
        """Grow the chosen defect into BUG_TARGET defects of mixed kinds, each confirmed on its own, then confirm the
        combined code runs and fails a public test. Keeps the single defect if fewer than two can be combined."""
        nonlocal attempts, deadline
        target = mutation.BUG_TARGET
        deadline = max(deadline, time.monotonic() + PLANT_BUDGET_S)
        mine = [(first[0], first[1], first[2])] + [c for c in effective if c[2] != first[2]]
        for op, recipe, mutated in mutation.bug_pool(source, seed, lang):
            kinds = {mutation.kind_of(c[0]) for c in mutation.pick_set(source, mine, target)}
            if len(mutation.pick_set(source, mine, target)) >= target and len(kinds) >= 3 or time.monotonic() > deadline:
                break
            if mutated in tried:
                continue
            if consider(op, recipe, mutated, "NONE", base_ok) is not None and effective and effective[-1][2] == mutated:
                mine.append(effective[-1])
        picks = mutation.pick_set(source, mine, target)
        while len(picks) >= 2 and time.monotonic() <= deadline + 30:
            code = mutation.combine(source, picks)
            attempts += 1
            res = run_suite(code, tests, lang)
            scoped = [r for r in res if r["test"].key in base_ok]
            crashed = [r["test"].key for r in scoped if r["outcome"] not in ("PASS", "FAIL")]
            public_failing = next((r["test"].key for r in scoped if r["test"].visibility == "PUBLIC" and r["outcome"] == "FAIL"), None)
            if not crashed and public_failing:
                bugs = []
                for c in picks:
                    st, en, new = mutation.edit_of(source, c[2])
                    bugs.append({**c[1], "operator": c[0], "kind_group": mutation.kind_of(c[0]), "line": mutation._line(source, st) + 1,
                                 "edit": [st, en, new]})
                v = {"valid": True, "defect_fail": [r["test"].key for r in scoped if r["outcome"] == "FAIL"], "stable_broken": [],
                     "crashed": [], "public_failing": public_failing}
                return ("multi_bug", {"operator": "multi_bug", "auto": True, "count": len(picks), "bugs": bugs, "language": lang}, code, "NONE",
                        {r["test"].key: r["outcome"] for r in res}, v)
            picks = picks[:-1]   # two defects can interact (one makes the other crash): drop the last and retry
        return None

    def ai_candidates():
        from . import aibug
        report: dict = {}
        out = aibug.propose(session_id, source, lang, statement, report=report, hint=bug_hint)
        tally["ai_proposed"] += len(out)
        tally["ai_error"] = report.get("error")
        return [("ai_bug", {"operator": "ai_bug", "auto": True, "summary": summary}, mutated) for summary, mutated in out]

    try:
        clean = run_suite(source, tests, lang)
        clean_summary = {r["test"].key: r["outcome"] for r in clean}
        base_ok = {r["test"].key for r in clean if r["outcome"] == "PASS"}
        clean_ok = len(base_ok) == len(clean)
        if base_ok:
            # Order of preference: the problem author's own bug rule; then, for problems without one, a realistic defect
            # proposed by the AI; then deterministic defects in the candidate's code; then the AI (if not asked yet).
            # Every candidate is confirmed by real test runs; the first that meets the bar is used, otherwise the
            # best-ranked non-crashing defect. Only when nothing at all applies is the session paused.
            stages = []
            if author_rule:
                stages.append(lambda: [(op, r, mu, fb) for op, r, mu, fb in mutation.candidates(source, recipes, seed, lang)
                                       if clean_ok or op != "cmp_swap"])
            ai_first = not author_rule
            if ai_first:
                stages.append(lambda: [(op, r, mu, "NONE") for op, r, mu in ai_candidates()])
            stages.append(lambda: [(op, r, mu, "NONE") for op, r, mu in mutation.auto_candidates(source, seed, lang)])
            if not ai_first:
                stages.append(lambda: [(op, r, mu, "NONE") for op, r, mu in ai_candidates()])
            for stage in stages:
                if chosen or time.monotonic() > deadline:
                    break
                for op, recipe, mutated, fallback in stage():
                    if op != "ai_bug":
                        tally["deterministic"] += 1
                    if consider(op, recipe, mutated, fallback, base_ok) or time.monotonic() > deadline:
                        break
            chosen = chosen or best
            if chosen and chosen[3] == "NONE":
                first = chosen
                chosen = plant_more(first, base_ok) or first
    except RunnerUnavailable as e:
        infra = str(e)
    with session_scope() as db:
        sess = db.execute(select(m.Session).where(m.Session.id == session_id).with_for_update()).scalar_one()
        if sess.status != "TRANSITIONING":
            return
        if chosen is None:
            # Never penalise the candidate for a platform problem: interrupt for an explicit reviewed resume.
            sess.status, sess.debug_state = "INTERRUPTED", "UNAVAILABLE"
            sess.interruption_note = ("Debug round could not be prepared: " + (f"runner unavailable ({infra})" if infra else
                                      f"no defect could be confirmed in this code ({attempts} tried: {tally['crashed']} crashed, "
                                      f"{tally['no_effect']} changed no result; {tally['ai_proposed']} proposed by the AI"
                                      + (f", AI error: {tally['ai_error']}" if tally['ai_error'] else "") + ")") + f" at {m.now().isoformat()}")
            emit(db, sess.id, "session.interrupted", {"reason": "debug_unavailable"})
            return
        op, recipe, mutated, fallback, mut_summary, v = chosen
        from .service import add_snapshot
        sess.stage = "DEBUG"
        snap = add_snapshot(db, sess, mutated, "PREPARED_VARIANT" if fallback != "NONE" else "MUTATED")
        db.add(m.MutationEvent(session_id=sess.id, seed=seed, operator=op, recipe=recipe, source_sha=mutation.sha(source),
                               mutated_sha=mutation.sha(mutated), private_diff=mutation.unified(source, mutated),
                               clean_validation=clean_summary, mutated_validation=mut_summary, fallback_type=fallback,
                               attempts=attempts, public_failing_key=v["public_failing"]))
        sess.status, sess.debug_state = "ACTIVE", "ATTEMPTED"
        started = db.execute(select(m.SessionEvent).where(m.SessionEvent.session_id == sess.id, m.SessionEvent.type == "stage.transitioning")
                             .order_by(m.SessionEvent.seq.desc())).scalars().first()
        if started is not None and sess.deadline_at is not None:   # the clock is paused while the platform prepares the debug round
            paused = m.now() - started.created_at
            sess.deadline_at = sess.deadline_at + paused
            integrity(db, sess.id, "clock_paused", {"seconds": round(paused.total_seconds(), 1), "reason": "debug preparation"})

        emit(db, sess.id, "stage.changed", {"stage": "DEBUG", "revision": snap.revision,
                                             "variant": "Prepared debug variant" if fallback != "NONE" else (f"Your accepted code, with {recipe['count']} injected defects"
                                                                     if op == "multi_bug" else "Your accepted code, with one injected defect"),
                                             "bug_count": recipe.get("count", 1) if op == "multi_bug" else 1,
                                             "public_failing_test": v["public_failing"]})
        integrity(db, sess.id, "stage_change", {"to": "DEBUG", "fallback": fallback})


DEBUG_SEARCH_BUDGET_S = 150
PLANT_BUDGET_S = 60   # extra time to confirm the further defects of the multi-bug round


def mutant_rank(results: list[dict], v: dict) -> float:
    """Lower is better: a defect a public test reveals, that breaks few tests and keeps regression tests passing."""
    n = max(1, len(results))
    failing = sum(1 for r in results if r["outcome"] != "PASS")
    return (failing / n) * 10 + (4 if failing == n else 0) + (3 if not v["public_failing"] else 0) + (2 if v["stable_broken"] else 0)


def validate_mutant(results: list[dict]) -> dict:
    """A mutant is valid when it runs, fails >=1 designated defect test and keeps every 'stable' regression test passing.
    A suite without roles (BUILD tests reused for DEBUG) needs a failing PUBLIC test, no crash, and at least one test still
    passing. On small suites a realistic bug breaks most tests, so that is the bar; narrower defects are still preferred."""
    if not any(set(r["test"].tags or []) & {"defect", "stable"} for r in results):
        failing = [r["test"].key for r in results if r["outcome"] == "FAIL"]
        crashed = [r["test"].key for r in results if r["outcome"] not in ("PASS", "FAIL")]
        public_failing = next((r["test"].key for r in results if r["test"].visibility == "PUBLIC" and r["outcome"] == "FAIL"), None)
        return {"valid": public_failing is not None and not crashed and 0 < len(failing) < len(results),
                "defect_fail": failing, "stable_broken": [], "crashed": crashed, "public_failing": public_failing}
    defect_fail = [r["test"].key for r in results if "defect" in (r["test"].tags or []) and r["outcome"] == "FAIL"]
    stable_broken = [r["test"].key for r in results if "stable" in (r["test"].tags or []) and r["outcome"] != "PASS"]
    crashed = [r["test"].key for r in results if r["outcome"] not in ("PASS", "FAIL")]
    public_failing = next((r["test"].key for r in results if r["test"].visibility == "PUBLIC" and r["outcome"] == "FAIL"), None)
    return {"valid": bool(defect_fail) and not stable_broken and not crashed and public_failing is not None,
            "defect_fail": defect_fail, "stable_broken": stable_broken, "crashed": crashed, "public_failing": public_failing}


@celery_app.task(name="forgeiq.finalize")
def finalize(session_id: str):
    """Evaluate the exact frozen final snapshot and produce a provisional scorecard."""
    closed: list[str] = []
    with session_scope() as db:
        sess = db.execute(select(m.Session).where(m.Session.id == session_id).with_for_update()).scalar_one()
        if sess.status not in ("SUBMITTED", "EXPIRED", "SCORING"):
            return
        if sess.group_id:   # multi-problem: open the next problem, or (time up) close the ones never reached
            service.advance_group(db, sess)
            closed = [x.id for x in service.group_sessions(db, sess) if x.id != sess.id and x.status in ("SUBMITTED", "EXPIRED")]
        sess.status = "SCORING"
        run = db.execute(select(m.ExecutionRun).where(m.ExecutionRun.session_id == session_id, m.ExecutionRun.kind == "FINAL")).scalar_one_or_none()
        if run is None:
            snap = db.get(m.CodeSnapshot, sess.final_snapshot_id)
            run = m.ExecutionRun(session_id=sess.id, snapshot_id=snap.id, code_sha=snap.sha256, kind="FINAL",
                                 challenge_version_id=sess.challenge_version_id, suite=sess.stage, stage=sess.stage)
            db.add(run)
            db.flush()
        elif run.status == "INFRA_ERROR":
            run.status = "QUEUED"
        run_id, status = run.id, run.status
    for x in closed:   # after the lock above is released
        enqueue("finalize", x)
    if status != "COMPLETED":
        with session_scope() as db:
            run = db.get(m.ExecutionRun, run_id)
            code = db.get(m.CodeSnapshot, run.snapshot_id).content
            tests = _tests_for(db, run)
            lang = db.get(m.Session, session_id).language
            db.expunge_all()
        try:
            results, infra = run_suite(code, tests, lang), None
        except RunnerUnavailable as e:
            results, infra = None, str(e)
        with session_scope() as db:
            run = db.get(m.ExecutionRun, run_id)
            if infra:
                sess = db.get(m.Session, session_id)
                run.status, run.infra_error = "INFRA_ERROR", infra[:500]
                sess.status = "INTERRUPTED"
                sess.interruption_note = f"Final evaluation could not run (runner unavailable). No score was produced. {infra[:200]}"
                emit(db, session_id, "session.interrupted", {"reason": "final_evaluation_unavailable"})
                return
            _store_run(db, run, results)
    from .scoring import build_scorecard
    with session_scope() as db:
        sess = db.execute(select(m.Session).where(m.Session.id == session_id).with_for_update()).scalar_one()
        if sess.status != "SCORING":
            return
        card = build_scorecard(db, sess)
        sess.status = "REVIEW_REQUIRED" if card.status == "REVIEW_REQUIRED" else "COMPLETED"
        emit(db, session_id, "score.ready", {"scorecard_id": card.id, "status": card.status})
        from .integrations import fire, scored_payload
        _hook = (db.get(m.Assessment, sess.assessment_id).org_id, scored_payload(db, sess, card))
    # after the score is committed: tell the company's other systems (never blocks or fails the scoring)
    with session_scope() as db:
        fire(db, _hook[0], "attempt.scored", _hook[1])
