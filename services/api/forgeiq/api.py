"""ForgeIQ REST API. All business rules are enforced here; the frontend is never authoritative."""
from __future__ import annotations

import logging
import asyncio
import json
import time
from contextlib import asynccontextmanager
from datetime import timedelta

from fastapi import BackgroundTasks, Depends, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from starlette.concurrency import run_in_threadpool

from . import auth, ledger, service
from . import models as m
from .auth import Ctx, authorize_session, current, role
from .config import get_settings
from .db import get_db, session_scope
from .events import emit, integrity
from .providers import ProviderConfigError, default_provider_for_new_assessment, get_provider
from .runner import get_runner
from .service import DomainError, utcnow
from .tasks import enqueue
from .runner import shared_validate as _shared_validate
from . import tasks as _tasks
from . import integrity_guard as guard
from . import idcheck, identity
from . import event_hub

@asynccontextmanager
async def _lifespan(_app):
    from .config import serverless
    if not serverless():
        # A request can hold its own session and open one more (events, inline jobs). Capping worker threads at half
        # the pool means every thread can always get both, so a full pool queues requests instead of deadlocking.
        from anyio import to_thread
        st = get_settings()
        to_thread.current_default_thread_limiter().total_tokens = max(4, (st.db_pool_size + st.db_max_overflow) // 2)
    yield


app = FastAPI(title="ForgeIQ API", version="1.0.0", lifespan=_lifespan,
              description="AI-assisted coding challenge assessment platform. See docs/API.md.")
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in get_settings().allowed_origins.split(",") if o.strip()],
                   allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
MAX_BODY = 512 * 1024


@app.middleware("http")
async def limit_body(request: Request, call_next):
    cl = request.headers.get("content-length")
    # challenge authoring (administrators only) may carry a contract-sized test input such as 10,000 events
    if cl and int(cl) > (8 * MAX_BODY if request.url.path.startswith(("/api/challenge-versions/", "/api/problems/upload", "/api/builder/")) else MAX_BODY):
        return JSONResponse({"error": {"code": "too_large", "message": "Request body is too large."}}, status_code=413)
    return await call_next(request)


@app.exception_handler(Exception)
async def unhandled(request: Request, e: Exception):
    # One searchable line per failure (the platform log viewer truncates long tracebacks).
    import traceback
    where = " < ".join(f"{f.filename.rsplit('/', 2)[-1]}:{f.lineno} {f.name}" for f in reversed(traceback.extract_tb(e.__traceback__)[-4:]))
    logging.getLogger("forgeiq.api").error("UNHANDLED %s %s -> %s: %s | at %s", request.method, request.url.path, type(e).__name__, str(e)[:400], where)
    return JSONResponse({"error": {"code": "server_error", "message": "Something went wrong on our side. Please try again."}}, status_code=500)


@app.exception_handler(DomainError)
async def domain_error(_: Request, e: DomainError):
    return JSONResponse({"error": {"code": e.code, "message": e.message, **e.extra}}, status_code=e.status)


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, e: RequestValidationError):
    first = e.errors()[0] if e.errors() else {}
    return JSONResponse({"error": {"code": "invalid_request", "message": f"Invalid request: {first.get('msg', '')} ({'.'.join(str(x) for x in first.get('loc', []))})"}}, status_code=422)


@app.get("/api/health")
def health(db=Depends(get_db)):
    db.execute(select(1))
    return {"ok": True, "time": utcnow().isoformat()}


@app.post("/api/setup")
def setup(request: Request):
    """One-time hosted bootstrap (schema + demo seed). Disabled unless SETUP_TOKEN is configured. Idempotent."""
    import hmac
    import io
    from contextlib import redirect_stdout
    s = get_settings()
    if not s.setup_token or not hmac.compare_digest(request.headers.get("x-setup-token", "").encode(), s.setup_token.encode()):
        raise DomainError(404, "not_found", "Not found.")
    from .db import Base, engine
    from .seed import seed_core, seed_synthetic
    buf = io.StringIO()
    Base.metadata.create_all(engine())
    from sqlalchemy import text as _text

    from .schema_updates import STATEMENTS
    with engine().begin() as conn:
        for stmt in STATEMENTS:
            conn.execute(_text(stmt))
    step = request.query_params.get("step", "all")
    if step == "clean":
        from .seed import clean_platform
        with session_scope() as db:
            log = clean_platform(db)
        return {"ok": True, "log": log}
    if step == "platform":
        from .seed import make_platform
        with session_scope() as db:
            log = make_platform(db, request.query_params.get("email"), request.headers.get("x-super-password"))
        return {"ok": True, "log": log}
    if step == "curate":
        from .seed import curate_platform
        with session_scope() as db:
            log = curate_platform(db)
        return {"ok": True, "log": log}
    if step == "schema":
        return {"ok": True, "log": [f"applied {len(STATEMENTS)} idempotent schema statements"]}
    if step == "remove-assessments":   # named assessments of the platform's own organisation, with all their attempts
        from .manage import purge_assessments
        drop = {x for x in request.query_params.get("ids", "").split(",") if x}
        with session_scope() as db:
            org = db.execute(select(m.Organization).where(m.Organization.is_platform.is_(True))).scalars().first()
            mine = {a.id: a.title for a in db.execute(select(m.Assessment).where(m.Assessment.org_id == org.id)).scalars()}
            unknown = drop - set(mine)
            if unknown:
                raise DomainError(404, "not_found", f"Not assessments of the platform organisation: {sorted(unknown)}")
            n = purge_assessments(db, org.id, keep=set(mine) - drop)
        return {"ok": True, "log": [f"removed {n} assessments: " + "; ".join(mine[i] for i in sorted(drop))]}
    if step == "toolchain-keep":   # copy the compiled-language image to a snapshot that never expires
        from datetime import timedelta as _td

        from vercel.sandbox import sync as sandbox
        src = request.query_params.get("snapshot") or get_settings().toolchain_snapshot_id
        if not src.startswith("snap_"):
            raise DomainError(422, "bad_snapshot", "Pass ?snapshot=snap_... or set TOOLCHAIN_SNAPSHOT_ID.")
        box = sandbox.create_sandbox(persistent=False, execution_time_limit=_td(minutes=5), source=sandbox.SnapshotSource(snapshot_id=src),
                                     region=get_settings().toolchain_region or None)
        check = box.run_command("bash", ["-c", "test -x /opt/jdk/bin/javac && test -x /opt/go/bin/go && test -x /opt/dotnet/dotnet && "
                                               "command -v g++ >/dev/null && test -f /opt/fq/cjson/cJSON.o && echo ok"], capture_output=True)
        if (check.stdout or b"").strip() != b"ok":
            box.stop()
            raise DomainError(409, "toolchain_incomplete", "The source snapshot does not contain the full toolchain; nothing was copied.")
        snap = box.snapshot(expiration=0)
        return {"ok": True, "log": [f"copied {src} -> {snap.id} (no expiry). Set TOOLCHAIN_SNAPSHOT_ID to it and redeploy."],
                "snapshot_id": snap.id}
    if step == "synthetic":   # five labelled sample histories, attached to the platform's own assessment on the same problem
        with redirect_stdout(buf), session_scope() as db:
            org = db.execute(select(m.Organization).where(m.Organization.is_platform.is_(True))).scalars().first()
            got = seed_synthetic(db, org)
            print(f"attached to: {got.title}" if got else "nothing added (already present, or the problem is not available)")
        return {"ok": True, "log": buf.getvalue().splitlines()}
    with redirect_stdout(buf), session_scope() as db:
        from sqlalchemy import select as _sel
        org = db.execute(_sel(m.Organization).where(m.Organization.name == "ForgeIQ Demo Org")).scalar_one_or_none()
        if step in ("all", "core") or org is None:
            org = seed_core(db, validate=request.query_params.get("validate", "1") == "1", only=request.query_params.get("only"))
    return {"ok": True, "log": buf.getvalue().splitlines(), "runner": get_runner().validate()}


# ============================================================ auth

class LoginIn(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)


class JoinIn(BaseModel):
    token: str = Field(max_length=200)


def _me(ctx: Ctx, db=None):
    u = ctx.user
    o = db.get(m.Organization, u.org_id) if db is not None else None
    org = {"id": o.id, "name": o.name, "status": o.status, "is_platform": o.is_platform} if o else None
    return {"user": {"id": u.id, "email": u.email, "display_name": u.display_name, "role": u.role, "is_synthetic": u.is_synthetic,
                     "must_change_password": bool(u.must_change_password)}, "org": org if u.role != "CANDIDATE" else None,
            "csrf_token": ctx.auth.csrf_token, "demo_mode": get_settings().demo_mode, "server_time": utcnow().isoformat()}


@app.post("/api/auth/login")
def login(body: LoginIn, request: Request, response: Response, db=Depends(get_db)):
    auth.rate_limit(db, f"login:{auth.client_ip(request)}", 60, 60)
    auth.rate_limit(db, f"login-email:{body.email.lower()}", 10, 300)
    u = db.execute(select(m.User).where(m.User.email == body.email.lower().strip())).scalar_one_or_none()
    if u is None or u.is_synthetic or not auth.verify_password(u.password_hash, body.password):
        if u is not None and u.role in ("ADMIN", "EVALUATOR", "SUPER_ADMIN"):
            from .audit import record
            record(db, u, "Failed sign-in (wrong password)", request, status=401)
            db.commit()
        raise DomainError(401, "bad_credentials", "Email or password is incorrect.")
    if u.role in ("ADMIN", "EVALUATOR"):
        from .billing import org_active
        if not org_active(db, u.org_id):
            raise DomainError(403, "company_suspended", "Your company's HexaIQ account is suspended. Contact HexaIQ to restore access.")
    tok, a = auth.create_auth_session(db, u)
    if u.role in ("ADMIN", "EVALUATOR", "SUPER_ADMIN"):
        from .audit import record
        record(db, u, "Signed in with password", request)
    db.commit()
    auth.set_cookie(response, tok)
    return _me(Ctx(u, a), db)


@app.post("/api/auth/join")
def join(body: JoinIn, request: Request, response: Response, db=Depends(get_db)):
    """Single-use, expiring join token bound to exactly one candidate session."""
    auth.rate_limit(db, f"join:{auth.client_ip(request)}", 1200, 60)   # a whole campus can sit behind one NAT IP; tokens are 256-bit
    jt = db.execute(select(m.JoinToken).where(m.JoinToken.token_hash == auth.hash_token(body.token.strip())).with_for_update()).scalar_one_or_none()
    if jt is None or jt.used_at is not None or jt.expires_at < utcnow():
        raise DomainError(401, "bad_join_token", "This join link is invalid, expired or has already been used. Ask your administrator for a new one.")
    jt.used_at = utcnow()
    sess = db.get(m.Session, jt.session_id)
    u = db.get(m.User, sess.candidate_id)
    tok, a = auth.create_auth_session(db, u)
    db.commit()
    auth.set_cookie(response, tok)
    return {**_me(Ctx(u, a), db), "session_id": sess.id}


@app.get("/api/auth/me")
def me(ctx: Ctx = Depends(current), db=Depends(get_db)):
    return _me(ctx, db)


@app.post("/api/auth/logout")
def logout(response: Response, ctx: Ctx = Depends(current), db=Depends(get_db)):
    db.delete(db.get(m.AuthSession, ctx.auth.id))
    db.commit()
    response.delete_cookie(auth.COOKIE, path="/")
    return {"ok": True}


@app.get("/api/auth/demo-accounts")
def demo_accounts(db=Depends(get_db)):
    """Only in an explicitly marked demo environment: lists seeded account emails (never passwords)."""
    if not get_settings().demo_mode:
        return {"demo_mode": False, "accounts": []}
    plat = [o.id for o in db.execute(select(m.Organization).where(m.Organization.is_platform.is_(True))).scalars()]
    us = db.execute(select(m.User).where(m.User.is_synthetic.is_(False), m.User.password_hash.is_not(None), m.User.role.in_(["ADMIN", "CANDIDATE", "EVALUATOR"]),
                                         m.User.org_id.in_(plat) if plat else True).order_by(m.User.role)).scalars()
    return {"demo_mode": True, "accounts": [{"email": u.email, "role": u.role} for u in us],
            "buttons": [{"label": label, "email": email} for label, email in DEMO_BUTTONS
                        if db.execute(select(m.User.id).where(m.User.email == email)).first()]}


# One-click sign-in on the sign-in page. Only while DEMO_MODE is on, and only for these fixed demo accounts:
# no password travels to the browser. Turn DEMO_MODE off before real customers use the site.
DEMO_BUTTONS = [("Super admin", "hexaiqsuper@hexaware.com"), ("HexaIQ admin", "hexaiqadmin@hexaware.com"), ("Candidate", "demo@hexaware.com"),
                ("Nvidia admin", "admin@nvidia-demo.test"), ("Google admin", "admin@google-demo.test"), ("TCS admin", "admin@tcs-demo.test")]


class DemoLoginIn(BaseModel):
    email: str = Field(max_length=200)


@app.post("/api/auth/demo-login")
def demo_login(body: DemoLoginIn, request: Request, response: Response, db=Depends(get_db)):
    if not get_settings().demo_mode:
        raise DomainError(404, "not_found", "Not found.")
    auth.rate_limit(db, f"demo-login:{auth.client_ip(request)}", 30, 60)
    email = body.email.lower().strip()
    if email not in {e for _, e in DEMO_BUTTONS}:
        raise DomainError(403, "not_demo", "Only the demo accounts can sign in this way.")
    u = db.execute(select(m.User).where(m.User.email == email)).scalar_one_or_none()
    if u is None or u.is_synthetic:
        raise DomainError(404, "no_demo_account", "That demo account does not exist on this site.")
    if u.role in ("ADMIN", "EVALUATOR"):
        from .billing import org_active
        if not org_active(db, u.org_id):
            raise DomainError(403, "company_suspended", "This demo company is suspended.")
    tok, a = auth.create_auth_session(db, u)
    if u.role in ("ADMIN", "EVALUATOR", "SUPER_ADMIN"):
        from .audit import record
        record(db, u, "Signed in with a demo button", request)
    db.commit()
    auth.set_cookie(response, tok)
    return _me(Ctx(u, a), db)


# ============================================================ candidate session

def _cv(db, sess) -> m.ChallengeVersion:
    return db.get(m.ChallengeVersion, sess.challenge_version_id)


def _proctoring_view(db, sess: m.Session, asm: m.Assessment) -> dict:
    from . import seb
    p = {k: v for k, v in (sess.proctoring or {}).items() if k != "seb_keys"}   # never send Config Keys to the browser
    p["violations"] = __import__("forgeiq.extras", fromlist=["x"]).violation_count(db, sess)
    if p.get("seb"):
        req = seb.current_request.get()
        p["in_seb"] = bool(req is not None and seb.request_ok(req, seb.keys_for(asm, db, sess)))
        if p["in_seb"]:
            p["fullscreen"] = False   # SEB is itself a locked full-screen window that allows one display only
    return p


def session_state(db, sess: m.Session, staff: bool = False) -> dict:
    cv = _cv(db, sess)
    asm = db.get(m.Assessment, sess.assessment_id)
    snap = db.get(m.CodeSnapshot, sess.current_snapshot_id) if sess.current_snapshot_id else None
    mut = db.execute(select(m.MutationEvent).where(m.MutationEvent.session_id == sess.id)).scalar_one_or_none()
    public = [{"key": t.key, "name": t.name, "input": t.input, "expected": t.expected, "suite": t.suite}
              for t in cv.tests if t.visibility == "PUBLIC" and t.suite == sess.stage]
    counts = dict(db.execute(select(m.ExecutionRun.kind, func.count()).where(m.ExecutionRun.session_id == sess.id)
                             .group_by(m.ExecutionRun.kind)).all())
    s = get_settings()
    active_req = db.execute(select(m.ModelRequest).where(m.ModelRequest.session_id == sess.id, m.ModelRequest.purpose == "WORKSPACE",
                                                         m.ModelRequest.state.in_(["RESERVED", "STREAMING"]))).scalar_one_or_none()
    return {
        "id": sess.id, "title": asm.title, "stage": sess.stage, "status": sess.status, "mode": sess.mode,
        "invited_name": (db.get(m.User, sess.candidate_id).display_name if sess.status == "READY" else None),   # for the ID check name match
        "provider": sess.provider, "model": sess.model_id, "runtime_label": (sess.runtime_snapshot or {}).get("runtime_label"),
        "server_time": utcnow().isoformat(), "started_at": sess.started_at.isoformat() if sess.started_at else None,
        "deadline_at": sess.deadline_at.isoformat() if sess.deadline_at else None, "time_limit_s": sess.time_limit_s,
        "code": snap.content if snap else None, "code_revision": sess.code_revision, "code_origin": snap.origin if snap else None,
        "build_passed": bool(sess.build_frozen_snapshot_id), "debug_state": sess.debug_state,
        "debug": ({"variant_label": "Prepared debug variant" if mut.fallback_type != "NONE" else
                   (f"Your accepted code with {mut.recipe.get('count')} planted bugs" if mut.operator == "multi_bug" else "Your accepted code with one injected defect"),
                   "bug_count": mut.recipe.get("count", 1) if mut.operator == "multi_bug" else 1,
                   "public_failing_test": mut.public_failing_key,
                   "note": (f"{mut.recipe.get('count')} bugs were planted after your build passed: wrong operators, wrong output text or logic slips. "
                            "Each one breaks at least one test. Find and fix them all by hand, then submit. The assistant and earlier versions are not available in this stage."
                            if mut.operator == "multi_bug" else
                            "A defect was introduced after your build passed. Find it and repair it by hand, then resubmit. The assistant and earlier versions are not available in this stage.")}
                  if mut and sess.stage == "DEBUG" else None),
        "challenge": {"slug": cv.challenge.slug, "title": cv.challenge.title, "version": cv.version, "difficulty": cv.challenge.difficulty,
                      "statement_md": __import__("forgeiq.languages", fromlist=["x"]).statement_for(cv.statement_md, sess.language), "language": sess.language, "public_tests": public,
                      "ai_policy": cv.ai_policy, "scoring": {"Prompt Quality": 40, "Prompt Improvement": 10, "Test Cases": 30, "Debug Test Cases": 20}},
        "budget": service.budget_view(db, sess) if sess.status != "READY" else
        {"budget": sess.token_budget, "consumed": 0, "reserved": 0, "available": sess.token_budget, "history": [],
         "warning": {"level": 0, "thresholds": sess.warn_thresholds, "text": None}},
        "quotas": {"public_runs": {"used": counts.get("PUBLIC", 0), "limit": s.public_run_quota},
                   "checks": {"used": counts.get("CHECK", 0), "limit": s.check_quota}},
        "active_request_id": active_req.id if active_req else None,
        "interruption_note": sess.interruption_note if staff else ("The platform interrupted this session. Your time is not being penalised; an administrator will resume it." if sess.status == "INTERRUPTED"
                                                                   else sess.interruption_note if (sess.interruption_note or "").startswith("Stopped by the proctor") else None),
        "last_event_seq": sess.event_seq,
        "language": sess.language, "languages": asm.languages or ["python"],
        "prompts": service.prompt_usage(db, sess),
        "token_intel": service.token_intel(db, sess) if sess.status != "READY" else None,
        "rules": {"build": "Read-only editor. Describe the full requirement in each prompt; the generated code goes straight into the editor. Run tests, then submit BUILD.",
                  "debug": "The assistant is off. Edit the code yourself, run tests as often as you need, then finish."},
        "proctoring": _proctoring_view(db, sess, asm) if (sess.proctoring or {}).get("enabled") else {"enabled": False},
        "deadline_to_start": asm.deadline_at.isoformat() if asm.deadline_at else None,
        "group": group_view(db, sess), "attempt": sess.attempt,
        "prompt_alert_every": 5,
        "policy": {"expiry": "At expiry the last version saved to the server before the deadline is submitted. Later local edits and late AI answers are not accepted.",
                   "retention_days": asm.retention_days,
                   "recorded": "Prompts, AI answers, code versions, test runs, token usage and workspace events (focus changes, large pastes, restores) are recorded for evaluators."
                               + (" Camera snapshots are taken about once a minute and whenever a possible issue is detected (no face, another person, a phone)."
                                  if (sess.proctoring or {}).get("enabled") and (sess.proctoring or {}).get("webcam") else " No camera capture.")
                               + (" The microphone is checked for sustained talking; no audio is recorded."
                                  if (sess.proctoring or {}).get("enabled") and (sess.proctoring or {}).get("microphone") else "")
                               + " Clipboard contents are never captured."},
    }


def _touch(db, sess: m.Session):
    """Called when one attempt is opened: expire it if its time is up, and score it if it expired unscored."""
    if service.expire_if_due(db, sess):
        db.commit()
        enqueue("finalize", sess.id)
    elif sess.status == "EXPIRED":
        db.commit()
        enqueue("finalize", sess.id)   # idempotent: expired by a list view or by an earlier interrupted request


@app.get("/api/my/sessions")
def my_sessions(ctx: Ctx = Depends(role("CANDIDATE")), db=Depends(get_db)):
    rows = db.execute(select(m.Session, m.Assessment).join(m.Assessment, m.Assessment.id == m.Session.assessment_id)
                      .where(m.Session.candidate_id == ctx.user.id).order_by(m.Session.created_at.desc(), m.Session.problem_index)).all()
    groups: dict[str, list] = {}
    for s, _ in rows:
        if s.group_id:
            groups.setdefault(s.group_id, []).append(s)
    out = []
    for s, a in rows:
        if s.problem_index != 0:
            continue
        status = group_status(groups[s.group_id]) if s.group_id else s.status
        out.append({"id": s.id, "title": a.title + (f" · Attempt {s.attempt}" if s.attempt > 1 else ""), "attempt": s.attempt, "status": status,
                    "stage": s.stage, "mode": s.mode, "time_limit_s": s.time_limit_s, "token_budget": s.token_budget, "problem_count": s.problem_count,
                    "prompt_limit": s.prompt_limit, "languages": a.languages or ["python"]})
    return out


GROUP_STATUS_ORDER = ("ACTIVE", "TRANSITIONING", "INTERRUPTED", "READY", "SCORING", "SUBMITTED", "EXPIRED", "REVIEW_REQUIRED", "COMPLETED")


def group_status(sessions: list) -> str:
    """One status for a multi-problem attempt: the most 'live' status among its problems."""
    st = {x.status for x in sessions}
    return next((k for k in GROUP_STATUS_ORDER if k in st), sessions[0].status)


def group_view(db, sess: m.Session) -> dict | None:
    if not sess.group_id:
        return None
    sibs = service.group_sessions(db, sess)
    changed = [x for x in sibs if x.id != sess.id and service.expire_if_due(db, x)]
    if changed:
        db.commit()
        for x in changed:
            enqueue("finalize", x.id)
    probs = []
    for x in sibs:
        cv = db.get(m.ChallengeVersion, x.challenge_version_id)
        probs.append({"id": x.id, "index": x.problem_index, "title": cv.challenge.title, "difficulty": cv.challenge.difficulty,
                      "status": x.status, "stage": x.stage, "build_passed": bool(x.build_frozen_snapshot_id), "debug_state": x.debug_state,
                      "prompts_used": service.prompt_usage(db, x)["used"]})
    live = [x for x in sibs if x.status in ("ACTIVE", "TRANSITIONING", "INTERRUPTED")]
    if any(x.status == "READY" for x in sibs):
        rnd = "NOT_STARTED"
    elif any(x.status == "TRANSITIONING" for x in sibs):
        rnd = "PREPARING"
    elif any(x.stage == "DEBUG" for x in live):
        rnd = "DEBUG"
    elif any(x.stage == "BUILD" and x.status == "ACTIVE" for x in sibs):
        rnd = "BUILD"
    else:
        rnd = "DONE"
    cur = next((x for x in sibs if x.status in ("ACTIVE", "TRANSITIONING", "INTERRUPTED")), None)
    dl = service.group_deadline(sibs)
    started = min([x.started_at for x in sibs if x.started_at], default=None)
    return {"id": sess.group_id, "problem_index": sess.problem_index, "problem_count": sess.problem_count, "round": rnd,
            "status": group_status(sibs), "problems": probs, "current": cur.id if cur else None,
            "deadline_at": dl.isoformat() if dl else None, "started_at": started.isoformat() if started else None,
            "total_s": int((dl - started).total_seconds()) if dl and started else None}


@app.get("/api/sessions/{sid}")
def get_session(sid: str, ctx: Ctx = Depends(current), db=Depends(get_db)):
    sess = authorize_session(db, ctx, sid)
    _touch(db, sess)
    return session_state(db, sess, staff=ctx.user.role != "CANDIDATE")


class StartIn(BaseModel):
    consent: bool = False
    language: str | None = Field(default=None, max_length=20)
    identity_name: str | None = Field(default=None, max_length=200)
    identity_photo: str | None = Field(default=None, max_length=400_000)
    identity_embedding: list[float] | None = Field(default=None, max_length=128)
    liveness: dict | None = None
    id_check: idcheck.IdCheckIn | None = None


@app.post("/api/sessions/{sid}/start")
def start(sid: str, body: StartIn | None = None, ctx: Ctx = Depends(role("CANDIDATE")), db=Depends(get_db)):
    authorize_session(db, ctx, sid)
    db.commit()   # hand the connection back before the readiness check opens its own: never hold one while waiting for another
    rv = _shared_validate()
    sess = service.lock_session(db, sid)
    if sess.status == "READY":
        asm = db.get(m.Assessment, sess.assessment_id)
        from .billing import org_active
        if not org_active(db, asm.org_id):
            raise DomainError(409, "company_suspended", "This assessment is not available at the moment. Contact the company that invited you.")
        if asm.archived_at is not None:
            raise DomainError(409, "archived", "This assessment has been closed by the administrator.")
        if asm.deadline_at is not None and utcnow() > asm.deadline_at:
            raise DomainError(409, "deadline_passed", "The deadline for starting this assessment has passed.")
        if sess.group_id and any(x.started_at for x in service.group_sessions(db, sess) if x.id != sess.id):
            raise DomainError(409, "in_order", "Problems open one at a time. This one opens when you submit or finish the current problem.")
        lang = (body.language if body and body.language else None) or (asm.languages or ["python"])[0]
        if lang not in (asm.languages or ["python"]):
            raise DomainError(422, "bad_language", f"Choose one of the languages enabled for this assessment: {', '.join(asm.languages)}.")
        sess.language = lang
        if (sess.proctoring or {}).get("enabled") and sess.proctoring.get("identity"):
            photo = (body.identity_photo if body else None) or ""
            if not (body and body.consent) or not photo.startswith("data:image/jpeg;base64,") or len((body.identity_name or "").strip()) < 2:
                raise DomainError(422, "identity_required", "This assessment requires identity confirmation: your full name and a photo taken with your camera, with your consent.")
            sess.identity_name, sess.identity_photo = body.identity_name.strip(), identity.store_photo(db, sess, photo)
            identity.enrol(db, sess, body.identity_embedding, body.liveness)
        if (sess.proctoring or {}).get("enabled") and sess.proctoring.get("id_check"):
            if not (body and body.consent):
                raise DomainError(422, "consent_required", "This assessment checks a government ID. You must give consent before starting.")
            if body.id_check is None:   # an ID photographed with the phone counts
                from . import checkin
                done = checkin.completed(db, sess) or checkin._latest(db, sess.id)
                if done is not None and done.id_check:
                    body.id_check = idcheck.IdCheckIn(**done.id_check)
            if body.id_check is None:
                raise DomainError(422, "id_check_required", "This assessment requires a government ID check. Show your ID to the camera or photograph it with your phone first.")
            idcheck.run(db, sess, body.id_check, body.identity_name or "", identity.valid(body.identity_embedding) if body.identity_embedding else None)
        if (sess.proctoring or {}).get("enabled") and sess.proctoring.get("room_scan"):
            from . import checkin
            if checkin.completed(db, sess) is None:
                raise DomainError(422, "room_scan_required", "This assessment needs a room scan with your phone first. Scan the QR code and follow the steps on your phone.")
        if (sess.proctoring or {}).get("enabled"):
            if not (body and body.consent):
                raise DomainError(422, "consent_required", "This assessment is monitored. You must give consent to the described monitoring before starting.")
            sess.consent_at = utcnow()
            integrity(db, sid, "proctoring_consent", {"monitors": ",".join(k for k in ("tab_switch", "fullscreen", "paste", "webcam", "microphone", "identity") if sess.proctoring.get(k))})
        if not rv.get("ready"):
            raise DomainError(503, "runner_unavailable", "The code execution service is not ready, so the assessment cannot start yet. Your time has not started.")
        service.start_session(db, sess, _cv(db, sess), rv.get("runtime_label"))
        # Multi-problem: only this (the first) problem opens now. The timer covers the whole assessment; the next
        # problem opens when this one is submitted or finished (service.advance_group).
    db.commit()
    return session_state(db, sess)


class CodeIn(BaseModel):
    content: str = Field(max_length=60_000)
    expected_revision: int


@app.put("/api/sessions/{sid}/code")
def autosave(sid: str, body: CodeIn, ctx: Ctx = Depends(role("CANDIDATE")), db=Depends(get_db)):
    authorize_session(db, ctx, sid)
    sess = service.lock_session(db, sid)
    before = db.get(m.CodeSnapshot, sess.current_snapshot_id).content if sess.current_snapshot_id else ""
    snap = service.save_code(db, sess, body.content, body.expected_revision)
    guard.check_large_edit(db, sess, before, body.content)
    guard.check_monitoring(db, sess)
    db.commit()
    return {"revision": sess.code_revision, "sha": snap.sha256[:12], "saved_at": utcnow().isoformat()}


class ApplyIn(BaseModel):
    message_id: str
    expected_revision: int


@app.post("/api/sessions/{sid}/apply")
def apply_generated(sid: str, body: ApplyIn, ctx: Ctx = Depends(role("CANDIDATE")), db=Depends(get_db)):
    """Explicit Apply: creates the next code snapshot from an assistant proposal, labelled GENERATED."""
    authorize_session(db, ctx, sid)
    sess = service.lock_session(db, sid)
    msg = db.get(m.PromptMessage, body.message_id)
    if msg is None or msg.session_id != sid or msg.role != "assistant" or not msg.code_artifact:
        raise DomainError(404, "not_found", "That assistant proposal has no code to apply.")
    ev = msg.evidence or {}
    if ev.get("response_mode") == "PATCH" and ev.get("base_sha") != db.get(m.CodeSnapshot, sess.current_snapshot_id).sha256:
        raise DomainError(409, "stale_patch", "This patch was written for an earlier version of your code and can no longer be applied. Ask the assistant again.")
    cur = db.get(m.CodeSnapshot, sess.current_snapshot_id)
    if cur.sha256 == service.sha(msg.code_artifact):   # already in the editor (generated code is applied automatically)
        return {"revision": sess.code_revision, "content": cur.content, "sha": cur.sha256[:12]}
    snap = service.save_code(db, sess, msg.code_artifact, body.expected_revision, origin="GENERATED", source_message_id=msg.id)
    integrity(db, sid, "generated_code_applied", {"message_id": msg.id, "revision": snap.revision})
    db.commit()
    return {"revision": sess.code_revision, "content": snap.content, "sha": snap.sha256[:12]}


class RestoreIn(BaseModel):
    snapshot_id: str
    expected_revision: int


@app.post("/api/sessions/{sid}/restore")
def restore(sid: str, body: RestoreIn, ctx: Ctx = Depends(role("CANDIDATE")), db=Depends(get_db)):
    authorize_session(db, ctx, sid)
    sess = service.lock_session(db, sid)
    old = db.get(m.CodeSnapshot, body.snapshot_id)
    if old is None or old.session_id != sid:
        raise DomainError(404, "not_found", "Snapshot not found.")
    snap = service.save_code(db, sess, old.content, body.expected_revision, origin="RESTORED", restored_from_id=old.id)
    db.commit()
    return {"revision": sess.code_revision, "content": snap.content}


class PromptIn(BaseModel):
    text: str = Field(max_length=8000)


class AiIn(PromptIn):
    idempotency_key: str = Field(min_length=8, max_length=80)
    keys: int | None = Field(default=None, ge=0, le=100_000)   # keys typed for this prompt (typed-vs-inserted check)
    kept: int = Field(default=0, ge=0, le=8000)                # characters of the previous prompt kept and extended


@app.post("/api/sessions/{sid}/ai/preview")
def ai_preview(sid: str, body: PromptIn, ctx: Ctx = Depends(role("CANDIDATE")), db=Depends(get_db)):
    sess = authorize_session(db, ctx, sid)
    service.require_active(db, sess)
    auth.rate_limit(db, f"preview:{sid}", 60, 60)
    return service.preview_ai(db, sess, _cv(db, sess), body.text)


def _req_view(db, r: m.ModelRequest) -> dict:
    return {"id": r.id, "state": r.state, "reserved": r.reserved_tokens, "input_estimate": r.input_estimate,
            "max_output": r.max_output, "processed_tokens": r.processed_tokens, "error": r.error,
            "candidate_message_id": r.candidate_message_id, "assistant_message_id": r.assistant_message_id}


@app.post("/api/sessions/{sid}/ai/requests")
def ai_submit(sid: str, body: AiIn, ctx: Ctx = Depends(role("CANDIDATE")), db=Depends(get_db)):
    authorize_session(db, ctx, sid)
    auth.rate_limit(db, f"ai:{sid}", 12, 60)
    req, created = service.submit_ai(db, sid, body.text, body.idempotency_key)
    if created:
        sess = db.get(m.Session, sid)
        guard.check_prompt_typed(db, sess, body.text, body.keys, body.kept)
        guard.check_monitoring(db, sess)
    db.commit()
    if created:
        enqueue("generate", req.id)
        db.refresh(req)
    return {**_req_view(db, req), "created": created}


@app.get("/api/sessions/{sid}/ai/requests/{rid}")
def ai_status(sid: str, rid: str, ctx: Ctx = Depends(current), db=Depends(get_db)):
    authorize_session(db, ctx, sid)
    r = db.get(m.ModelRequest, rid)
    if r is None or r.session_id != sid:
        raise DomainError(404, "not_found", "Request not found.")
    return _req_view(db, r)


@app.post("/api/sessions/{sid}/drafts")
def draft(sid: str, body: PromptIn, ctx: Ctx = Depends(role("CANDIDATE")), db=Depends(get_db)):
    authorize_session(db, ctx, sid)
    sess = service.lock_session(db, sid)
    msg = service.save_draft(db, sess, body.text)
    db.commit()
    return {"id": msg.id, "ordinal": msg.ordinal}


def _msg_view(x: m.PromptMessage, applied: dict) -> dict:
    return {"id": x.id, "ordinal": x.ordinal, "role": x.role, "kind": x.kind, "stage": x.stage, "text": x.text,
            "code_artifact": x.code_artifact, "request_id": x.model_request_id, "evidence": x.evidence,
            "applied_revision": applied.get(x.id), "created_at": x.created_at.isoformat()}


def messages_view(db, sid: str) -> list[dict]:
    applied = {s.source_message_id: s.revision for s in db.execute(select(m.CodeSnapshot).where(
        m.CodeSnapshot.session_id == sid, m.CodeSnapshot.origin == "GENERATED")).scalars()}
    return [_msg_view(x, applied) for x in db.execute(select(m.PromptMessage).where(m.PromptMessage.session_id == sid)
                                                      .order_by(m.PromptMessage.ordinal)).scalars()]


@app.get("/api/sessions/{sid}/messages")
def messages(sid: str, ctx: Ctx = Depends(current), db=Depends(get_db)):
    sess = authorize_session(db, ctx, sid)
    out = messages_view(db, sid)
    if guard.debug_locked(ctx, sess):   # the BUILD code would reveal the planted bug
        out = [{**x, "code_artifact": None, "text": x["text"] if x["role"] != "assistant" else ""} if x["stage"] == "BUILD" else x
               for x in out]
    return out


def snapshots_view(db, sid: str, with_content: bool = False) -> list[dict]:
    return [{"id": s.id, "revision": s.revision, "origin": s.origin, "stage": s.stage, "sha": s.sha256[:12],
             "source_message_id": s.source_message_id, "restored_from_id": s.restored_from_id,
             "created_at": s.created_at.isoformat(), **({"content": s.content} if with_content else {})}
            for s in db.execute(select(m.CodeSnapshot).where(m.CodeSnapshot.session_id == sid).order_by(m.CodeSnapshot.revision)).scalars()]


@app.get("/api/sessions/{sid}/snapshots")
def snapshots(sid: str, ctx: Ctx = Depends(current), db=Depends(get_db)):
    sess = authorize_session(db, ctx, sid)
    out = snapshots_view(db, sid)
    return [x for x in out if x["stage"] == "DEBUG"] if guard.debug_locked(ctx, sess) else out


@app.get("/api/sessions/{sid}/snapshots/{snap_id}")
def snapshot(sid: str, snap_id: str, ctx: Ctx = Depends(current), db=Depends(get_db)):
    sess = authorize_session(db, ctx, sid)
    s = db.get(m.CodeSnapshot, snap_id)
    if s is None or s.session_id != sid or (guard.debug_locked(ctx, sess) and s.stage != "DEBUG"):
        raise DomainError(404, "not_found", "Snapshot not found.")
    return {"id": s.id, "revision": s.revision, "origin": s.origin, "stage": s.stage, "content": s.content, "sha": s.sha256[:12]}


class RunIn(BaseModel):
    kind: str = Field(pattern="^(PUBLIC|CHECK)$")


@app.post("/api/sessions/{sid}/runs")
def create_run(sid: str, body: RunIn, ctx: Ctx = Depends(role("CANDIDATE")), db=Depends(get_db)):
    authorize_session(db, ctx, sid)
    auth.rate_limit(db, f"run:{sid}", 20, 60)
    sess = service.lock_session(db, sid)
    run = service.create_run(db, sess, body.kind)
    guard.check_monitoring(db, sess)
    db.commit()
    enqueue("execute_run", run.id)
    db.refresh(run)
    return service.run_view(db, run)


@app.get("/api/sessions/{sid}/runs")
def list_runs(sid: str, ctx: Ctx = Depends(current), db=Depends(get_db)):
    authorize_session(db, ctx, sid)
    db.commit()   # release this request's connection before recovery opens its own
    _tasks.recover_stale_runs(sid)
    runs = db.execute(select(m.ExecutionRun).where(m.ExecutionRun.session_id == sid, m.ExecutionRun.kind.in_(["PUBLIC", "CHECK", "FINAL"]))
                      .order_by(m.ExecutionRun.created_at.desc()).limit(40)).scalars()
    return [service.run_view(db, r, private=ctx.user.role != "CANDIDATE") for r in runs]


@app.get("/api/sessions/{sid}/runs/{rid}")
def get_run(sid: str, rid: str, ctx: Ctx = Depends(current), db=Depends(get_db)):
    authorize_session(db, ctx, sid)
    r = db.get(m.ExecutionRun, rid)
    if r is None or r.session_id != sid:
        raise DomainError(404, "not_found", "Run not found.")
    return service.run_view(db, r, private=ctx.user.role != "CANDIDATE")


@app.post("/api/sessions/{sid}/debug/start")
def debug_start(sid: str, ctx: Ctx = Depends(role("CANDIDATE")), db=Depends(get_db)):
    authorize_session(db, ctx, sid)
    sess = service.lock_session(db, sid)
    started = service.start_debug(db, sess)
    db.commit()
    if started is not False:
        enqueue("prepare_debug", sid)
    db.refresh(sess)
    return session_state(db, sess)


@app.post("/api/sessions/{sid}/debug-round")
def debug_round(sid: str, ctx: Ctx = Depends(role("CANDIDATE")), db=Depends(get_db)):
    """Multi-problem attempt: close BUILD for every problem. Passed problems move on to have one defect planted
    (each is then prepared in its own /debug/prepare request); problems that did not pass are returned so the
    client submits them as they are."""
    sess = authorize_session(db, ctx, sid)
    if not sess.group_id:
        raise DomainError(409, "not_a_group", "This assessment has a single problem: submit BUILD to open its debug round.")
    sibs = [service.lock_session(db, x.id) for x in service.group_sessions(db, sess)]
    for x in sibs:
        if service.expire_if_due(db, x):
            db.commit()
            enqueue("finalize", x.id)
            raise DomainError(409, "expired", "Time has expired. Your last saved code was submitted automatically.")
    if not any(x.build_frozen_snapshot_id for x in sibs):
        raise DomainError(409, "build_incomplete", "Submit BUILD on at least one problem (all its tests must pass) before starting the debug round, or finish the assessment.")
    prepare, submit_as_is = [], []
    for x in sibs:
        if x.status == "ACTIVE" and x.stage == "BUILD":
            if x.build_frozen_snapshot_id:
                x.status = "TRANSITIONING"
                emit(db, x.id, "stage.transitioning", {})
                prepare.append(x.id)
            else:
                submit_as_is.append(x.id)
        elif x.status == "TRANSITIONING":
            prepare.append(x.id)
    integrity(db, sess.id, "debug_round_started", {"prepare": len(prepare), "not_passed": len(submit_as_is)})
    db.commit()
    return {"prepare": prepare, "submit_as_is": submit_as_is}


@app.post("/api/sessions/{sid}/debug/prepare")
def debug_prepare(sid: str, ctx: Ctx = Depends(current), db=Depends(get_db)):
    """Plant and validate this problem's defect. Idempotent and safe to repeat: a session already being prepared
    by another request is skipped, so a reload resumes a preparation that was cut off."""
    sess = authorize_session(db, ctx, sid)
    if sess.status == "TRANSITIONING":
        busy = db.execute(select(m.Session.id).where(m.Session.id == sid).with_for_update(skip_locked=True)).first() is None
        db.commit()
        if not busy:
            from .tasks import prepare_debug
            prepare_debug.run(sid)
            sync_group_deadline(db, sid)
    db.expire_all()
    sess = db.get(m.Session, sid)
    return session_state(db, sess, staff=ctx.user.role != "CANDIDATE")


def sync_group_deadline(db, sid: str):
    """One timer per attempt: after a problem's debug preparation paused its clock, every problem gets the longest
    pause. Rows another preparation still holds are skipped (that one syncs when it finishes), so this never waits."""
    db.expire_all()
    sess = db.get(m.Session, sid)
    if not sess or not sess.group_id:
        return
    rows = list(db.execute(select(m.Session).where(m.Session.group_id == sess.group_id).with_for_update(skip_locked=True)).scalars())
    latest = max([x.deadline_at for x in rows if x.deadline_at], default=None)
    for x in rows:
        if latest and x.deadline_at and x.status in ("ACTIVE", "TRANSITIONING", "INTERRUPTED") and x.deadline_at < latest:
            x.deadline_at = latest
    db.commit()


class SubmitIn(BaseModel):
    reflection: dict | None = None


@app.post("/api/sessions/{sid}/submit")
def submit(sid: str, body: SubmitIn, ctx: Ctx = Depends(role("CANDIDATE")), db=Depends(get_db)):
    """Submit this problem (from BUILD, \"Finish this problem\", or from DEBUG). In a multi-problem assessment the
    next problem opens on the same timer; `next` is its id (None when this was the last)."""
    authorize_session(db, ctx, sid)
    sess = service.lock_session(db, sid)
    if sess.status == "TRANSITIONING":   # finishing while its debug round is being prepared: submit what passed
        sess.status, sess.submitted_at, sess.final_snapshot_id = "SUBMITTED", utcnow(), sess.current_snapshot_id
        emit(db, sess.id, "session.submitted", {"final_snapshot_id": sess.final_snapshot_id})
    else:
        service.submit(db, sess, body.reflection)
    nxt = service.advance_group(db, sess)
    db.commit()
    enqueue("finalize", sid)
    for x in service.group_sessions(db, sess):   # problems closed as not attempted (time up) are scored too
        if x.id != sid and x.status in ("SUBMITTED", "EXPIRED"):
            enqueue("finalize", x.id)
    db.refresh(sess)
    return {"status": sess.status, "next": nxt}


@app.post("/api/sessions/{sid}/finish-assessment")
def finish_assessment(sid: str, body: SubmitIn, ctx: Ctx = Depends(role("CANDIDATE")), db=Depends(get_db)):
    """End the whole assessment now: the current problem is submitted and any problem not reached is recorded as not
    attempted, so the attempt is complete and scored."""
    sess = authorize_session(db, ctx, sid)
    done = service.finish_group(db, sess, "finished_by_candidate", body.reflection)
    db.commit()
    for x in done:
        enqueue("finalize", x)
    return {"status": "SUBMITTED", "finalized": len(done)}


class IntegrityIn(BaseModel):
    type: str = Field(pattern="^(focus_lost|focus_gained|large_paste|reconnect|tab_hidden|fullscreen_exit|camera_off|mic_off|paste_blocked|drop_blocked"
                            "|phone_detected|multiple_faces|face_missing|looking_away|looking_down|voice_detected|device_detected|background_noise|monitoring_degraded|screen_share_stopped|screen_share_started|eyes_off_screen|head_turning|lip_movement)|second_screen|fullscreen_return|devtools_suspected|virtual_camera|multiple_tabs$")
    meta: dict = Field(default_factory=dict)


@app.post("/api/sessions/{sid}/integrity")
def integrity_event(sid: str, body: IntegrityIn, background: BackgroundTasks, ctx: Ctx = Depends(role("CANDIDATE")), db=Depends(get_db)):
    """Review signals only (never automatic penalties). Paste CONTENT is never accepted, only its size."""
    authorize_session(db, ctx, sid)
    auth.rate_limit(db, f"integrity:{sid}", 120, 60)
    meta = {k: v for k, v in body.meta.items() if k in ("chars", "lines", "target", "seconds", "faces", "score", "device", "snapshot_id", "label", "screens", "keys", "yaw", "pitch", "direction",
                                                       "turns", "spread", "detector", "people")
            and isinstance(v, (int, float, str)) and len(str(v)) < 40}
    from .extras import enforce_proctoring
    from sqlalchemy.exc import OperationalError
    for attempt in range(3):
        # two signals from the same candidate can arrive together and lock the same rows in opposite order; Postgres
        # aborts one of them, which is simply retried
        try:
            integrity(db, sid, body.type, meta)
            out = enforce_proctoring(db, sid, body.type)
            db.commit()
            break
        except OperationalError as e:
            db.rollback()
            if "deadlock" not in str(e).lower() or attempt == 2:
                raise
            time.sleep(0.05 * (attempt + 1))
    for x in out.pop("finalize", []) if out.get("action") == "submitted" else []:
        enqueue("finalize", x)
    if guard.severity_of(body.type) == "high":
        from .livecall import maybe_alert
        maybe_alert(db, sid, background)
    return {"ok": True, **out}


class HeartbeatIn(BaseModel):
    visible: bool | None = None
    focused: bool | None = None
    fullscreen: bool | None = None
    extended: bool | None = None      # window.screen.isExtended (more than one display)
    camera: bool | None = None
    devtools: bool | None = None


@app.post("/api/sessions/{sid}/heartbeat")
def heartbeat(sid: str, body: HeartbeatIn, background: BackgroundTasks, ctx: Ctx = Depends(role("CANDIDATE")), db=Depends(get_db)):
    """The page's monitoring reports its state every 20 s. Silence while the candidate keeps working is flagged."""
    sess = authorize_session(db, ctx, sid)
    auth.rate_limit(db, f"hb:{sid}", 12, 60)
    if sess.status != "ACTIVE":
        return {"ok": True}
    flagged = guard.record_heartbeat(db, sess, body.model_dump())
    db.commit()
    if flagged and any(guard.severity_of(t) == "high" for t in (flagged if isinstance(flagged, list) else [])):
        from .livecall import maybe_alert
        maybe_alert(db, sid, background)
    return {"ok": True, "flagged": flagged, "every_s": guard.HEARTBEAT_S}


def _events_after(sid: str, after: int, limit: int = 200, redact: bool = False) -> list[dict]:
    with session_scope() as db:
        rows = db.execute(select(m.SessionEvent).where(m.SessionEvent.session_id == sid, m.SessionEvent.seq > after)
                          .order_by(m.SessionEvent.seq).limit(limit)).scalars().all()
        out = [{"seq": e.seq, "type": e.type, "payload": e.payload, "at": e.created_at.isoformat()} for e in rows]
    if redact:   # debug round: replayed AI text from BUILD would reveal the code before the bug was planted
        out = [{**e, "payload": {k: v for k, v in (e["payload"] or {}).items() if k != "text"}} if e["type"] == "ai.delta" else e for e in out]
    return out


@app.get("/api/sessions/{sid}/events/poll")
def poll_events(sid: str, after: int = 0, ctx: Ctx = Depends(current), db=Depends(get_db)):
    """Bounded polling fallback. Reads the same persisted events; it is not a second state store."""
    sess = authorize_session(db, ctx, sid)
    _touch(db, sess)
    return {"events": _events_after(sid, after, redact=guard.debug_locked(ctx, sess)), "server_time": utcnow().isoformat()}


@app.get("/api/sessions/{sid}/events")
async def stream_events(sid: str, request: Request, ctx: Ctx = Depends(current), db=Depends(get_db)):
    """Server-sent events with persisted IDs. Reconnecting with Last-Event-ID replays only THIS session's
    events and never triggers another model request."""
    def _authorise() -> bool:   # blocking database work stays off the event loop
        try:
            return guard.debug_locked(ctx, authorize_session(db, ctx, sid))
        finally:
            db.close()   # never hold a pooled connection for the life of a stream

    redact = await run_in_threadpool(_authorise)
    last = int(request.headers.get("last-event-id") or request.query_params.get("after") or 0)

    async def gen():
        nonlocal last
        hub = event_hub.hub()
        token, wake = hub.subscribe(sid)
        cap = get_settings().stream_max_s
        ends = time.monotonic() + cap if cap else float("inf")
        try:
            yield "retry: 2000\n\n"
            fetch = True
            while not await request.is_disconnected() and time.monotonic() < ends:
                if fetch:
                    wake.clear()
                    evs = await run_in_threadpool(_events_after, sid, last, 200, redact)
                    for e in evs:
                        last = e["seq"]
                        yield f"id: {e['seq']}\nevent: {e['type']}\ndata: {json.dumps(e)}\n\n"
                    if len(evs) == 200:
                        continue
                try:
                    await asyncio.wait_for(wake.wait(), timeout=12)
                    fetch = True
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
                    fetch = False
        finally:
            hub.unsubscribe(sid, token)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/sessions/{sid}/result")
def result(sid: str, ctx: Ctx = Depends(current), db=Depends(get_db)):
    """Candidate-permitted result: status and component totals only (no hidden test detail, no reviewer notes).
    A multi-problem attempt also lists every problem and the average of their totals."""
    sess = authorize_session(db, ctx, sid)
    out = _result_one(db, sess)
    if sess.group_id:
        probs = []
        for x in service.group_sessions(db, sess):
            r = out if x.id == sess.id else _result_one(db, x)
            probs.append({**r, "id": x.id, "index": x.problem_index, "title": db.get(m.ChallengeVersion, x.challenge_version_id).challenge.title})
        totals = [p["scorecard"]["total"] for p in probs if p["scorecard"]]
        out["group"] = {"problems": probs, "problem_count": len(probs),
                        "average": round(sum(totals) / len(probs), 1) if len(totals) == len(probs) else None,
                        "pending": len(totals) < len(probs)}
    if ctx.user.role == "CANDIDATE":   # candidates see that the assessment is complete, never their scores
        return _candidate_view(out)
    return out


def _candidate_view(out: dict) -> dict:
    def one(r: dict) -> dict:
        return {k: r.get(k) for k in ("status", "stage", "submitted_at", "interruption_note", "id", "index", "title")} | {
            "completed": r.get("status") in ("COMPLETED", "REVIEW_REQUIRED", "REVIEWED") or bool(r.get("scorecard")), "scorecard": None}
    v = one(out)
    if out.get("group"):
        probs = [one(p) for p in out["group"]["problems"]]
        v["group"] = {"problems": probs, "problem_count": len(probs), "pending": not all(p["completed"] or p["status"] == "INTERRUPTED" for p in probs)}
    return v


def _result_one(db, sess: m.Session) -> dict:
    _touch(db, sess)
    card = db.execute(select(m.Scorecard).where(m.Scorecard.session_id == sess.id, m.Scorecard.is_current)).scalar_one_or_none()
    out = {"status": sess.status, "stage": sess.stage, "mode": sess.mode, "submitted_at": sess.submitted_at.isoformat() if sess.submitted_at else None,
           "debug_state": sess.debug_state, "budget": service.budget_view(db, sess) if sess.started_at else None, "prompts": service.prompt_usage(db, sess), "scorecard": None,
           "interruption_note": "The platform could not finish evaluating your submission. This is not a failed result; an administrator will resume it." if sess.status == "INTERRUPTED" else None}
    if card:
        comp: dict = {}
        for c in card.criteria:
            d = comp.setdefault(c.component, {"points": 0.0, "max": 0.0})
            d["points"] += c.points
            d["max"] += c.max_points
        out["scorecard"] = {"status": card.status, "total": round(card.total, 1),
                            "components": {k: {"points": round(v["points"], 1), "max": v["max"]} for k, v in comp.items()},
                            "note": "Provisional until an evaluator has reviewed it." if card.status != "REVIEWED" else "Reviewed by an evaluator."}
    return out


# ============================================================ admin: challenges

def _cv_admin(cv: m.ChallengeVersion) -> dict:
    return {"id": cv.id, "challenge_id": cv.challenge_id, "slug": cv.challenge.slug, "title": cv.challenge.title,
            "difficulty": cv.challenge.difficulty, "version": cv.version, "status": cv.status, "statement_md": cv.statement_md,
            "starter_code": cv.starter_code, "language": cv.language, "time_limit_s": cv.time_limit_s, "token_budget": cv.token_budget,
            "warn_thresholds": cv.warn_thresholds, "rubric": cv.rubric, "rubric_version": cv.rubric_version, "ai_policy": cv.ai_policy,
            "validation_report": cv.validation_report, "published_at": cv.published_at.isoformat() if cv.published_at else None,
            "tests": [{"suite": t.suite, "visibility": t.visibility, "key": t.key, "name": t.name, "input": t.input,
                       "expected": t.expected, "weight": t.weight, "tags": t.tags} for t in cv.tests],
            "reference_code": cv.reference.code if cv.reference else "",
            "bug_recipes": [{"operator": r.operator, "params": r.params, "description_private": r.description_private,
                             "variant_code": r.variant_code} for r in cv.bug_recipes]}


@app.get("/api/challenges")
def challenges(ctx: Ctx = Depends(role("ADMIN", "EVALUATOR")), db=Depends(get_db)):
    out = []
    from sqlalchemy import or_ as _or
    for c in db.execute(select(m.Challenge).where(_or(m.Challenge.org_id == ctx.user.org_id, m.Challenge.shared.is_(True))).order_by(m.Challenge.created_at)).scalars():
        lib = c.org_id != ctx.user.org_id
        if lib and not any(v.status == "PUBLISHED" for v in c.versions):
            continue
        out.append({"id": c.id, "slug": c.slug, "title": c.title, "difficulty": c.difficulty, "library": lib, "role": c.role, "level": c.level,
                    "languages": __import__("forgeiq.languages", fromlist=["x"]).supported(c.slug),
                    "versions": [{"id": v.id, "version": v.version, "status": v.status, "language": v.language,
                                  "tests": len(v.tests), "validated": bool((v.validation_report or {}).get("ok"))}
                                 for v in c.versions if not lib or v.status == "PUBLISHED"]})
    return out


def _own_cv(db, ctx: Ctx, vid: str) -> m.ChallengeVersion:
    cv = db.get(m.ChallengeVersion, vid)
    if cv is None or cv.challenge.org_id != ctx.user.org_id:
        raise DomainError(404, "not_found", "Challenge version not found.")
    return cv


def _usable_cv(db, ctx: Ctx, vid: str) -> m.ChallengeVersion:
    """Launchable: the company's own problem, or a published problem from the shared HexaIQ library."""
    cv = db.get(m.ChallengeVersion, vid)
    if cv is not None and cv.challenge.org_id != ctx.user.org_id and cv.challenge.shared and cv.status == "PUBLISHED":
        return cv
    return _own_cv(db, ctx, vid)


def _changes(db, cv: m.ChallengeVersion, private: bool) -> dict | None:
    """What changed from the previous version of the same problem, in plain terms (None for version 1)."""
    import difflib
    q = select(m.ChallengeVersion).where(m.ChallengeVersion.challenge_id == cv.challenge_id, m.ChallengeVersion.version < cv.version)
    if not private:   # library problems: compare only with what HexaIQ published, never with its drafts
        q = q.where(m.ChallengeVersion.status == "PUBLISHED")
    prev = db.execute(q.order_by(m.ChallengeVersion.version.desc())).scalars().first()
    if prev is None:
        return None
    vis = (lambda t: True) if private else (lambda t: t.visibility == "PUBLIC")
    old = {(t.suite, t.key): t for t in prev.tests if vis(t)}
    new = {(t.suite, t.key): t for t in cv.tests if vis(t)}
    same = lambda a, b: (a.input, a.expected, a.visibility, a.name, a.tags) == (b.input, b.expected, b.visibility, b.name, b.tags)
    lab = lambda k: f"{k[0].title()} {k[1]}"
    diff = "\n".join(difflib.unified_diff(prev.statement_md.splitlines(), cv.statement_md.splitlines(), f"version {prev.version}", f"version {cv.version}", lineterm="", n=1))
    out = {"from_version": prev.version, "from_id": prev.id,
           "statement_changed": prev.statement_md != cv.statement_md, "statement_diff": diff[:12000],
           "starter_changed": prev.starter_code != cv.starter_code,
           "tests_added": [lab(k) for k in new if k not in old], "tests_removed": [lab(k) for k in old if k not in new],
           "tests_changed": [lab(k) for k in new if k in old and not same(old[k], new[k])],
           "limits_changed": [x for x, a, b in [("time limit", prev.time_limit_s, cv.time_limit_s), ("token budget", prev.token_budget, cv.token_budget)] if a != b],
           "rubric_changed": (prev.rubric or {}).get("anchors") != (cv.rubric or {}).get("anchors")}
    if private:
        out["reference_changed"] = (prev.reference.code if prev.reference else "") != (cv.reference.code if cv.reference else "")
        out["bug_changed"] = [(r.operator, r.params, r.variant_code) for r in prev.bug_recipes] != [(r.operator, r.params, r.variant_code) for r in cv.bug_recipes]
    return out


@app.get("/api/challenge-versions/{vid}")
def challenge_version(vid: str, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    cv = db.get(m.ChallengeVersion, vid)
    if cv is not None and cv.challenge.org_id != ctx.user.org_id and cv.challenge.shared and cv.status == "PUBLISHED":
        # A HexaIQ library problem: readable so a company can see what it is choosing and what changed between versions.
        # Its hidden tests, reference solution and debug bug stay private to HexaIQ.
        v = _cv_admin(cv)
        hidden = sum(t["visibility"] == "HIDDEN" for t in v["tests"])
        v.update({"library": True, "read_only": True, "reference_code": "", "bug_recipes": [], "hidden_tests": hidden,
                  "tests": [t for t in v["tests"] if t["visibility"] == "PUBLIC"], "changes": _changes(db, cv, private=False)})
        return v
    cv = _own_cv(db, ctx, vid)
    return {**_cv_admin(cv), "library": False, "read_only": cv.status != "DRAFT", "changes": _changes(db, cv, private=True)}


class TestIn(BaseModel):
    suite: str = Field(pattern="^(BUILD|DEBUG)$")
    visibility: str = Field(pattern="^(PUBLIC|HIDDEN)$")
    key: str = Field(max_length=12)
    name: str = Field(max_length=200)
    input: dict
    expected: dict | list | int | str | bool | None
    weight: float = Field(gt=0, default=1.0)
    tags: list[str] = Field(default_factory=list)


class RecipeIn(BaseModel):
    operator: str = Field(pattern="^(cmp_swap|prepared_variant)$")
    params: dict = Field(default_factory=dict)
    description_private: str = ""
    variant_code: str | None = None


class VersionIn(BaseModel):
    statement_md: str = Field(min_length=20, max_length=20000)
    starter_code: str = Field(max_length=20000)
    time_limit_s: int = Field(ge=300, le=4 * 3600)
    token_budget: int = Field(ge=1000, le=500_000)
    warn_thresholds: list[float] = Field(min_length=1, max_length=3)
    tests: list[TestIn]
    reference_code: str = Field(max_length=20000)
    bug_recipes: list[RecipeIn]
    language: str = Field(default="python", pattern="^python$")  # only implemented languages are selectable
    rubric_anchors: dict | None = None   # wording of the four prompt-quality dimensions (other stored keys are sent back and ignored)


class ChallengeIn(BaseModel):
    slug: str = Field(pattern="^[a-z0-9-]{3,60}$")
    title: str = Field(min_length=3, max_length=200)
    difficulty: str = Field(default="medium", pattern="^(easy|medium|hard)$")


DEFAULT_RUBRIC_REF = "payment-settlement"


@app.post("/api/challenges")
def create_challenge(body: ChallengeIn, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    if db.execute(select(m.Challenge).where(m.Challenge.slug == body.slug)).first():
        raise DomainError(409, "slug_taken", "A challenge with this slug already exists.")
    c = m.Challenge(org_id=ctx.user.org_id, slug=body.slug, title=body.title, difficulty=body.difficulty)
    db.add(c)
    db.flush()
    from .seed import DEFAULT_RUBRIC
    cv = m.ChallengeVersion(challenge_id=c.id, version=1, statement_md="Describe the task, the `solve(payload)` input/output contract, rules and examples here.",
                            starter_code="def solve(payload):\n    raise NotImplementedError\n", rubric=DEFAULT_RUBRIC,
                            ai_policy={"BUILD": True, "DEBUG": True}, contract={"function": "solve", "io": "json"})
    db.add(cv)
    db.commit()
    return {"id": c.id, "version_id": cv.id}


class ChallengePatch(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=200)
    difficulty: str | None = Field(default=None, pattern="^(easy|medium|hard)$")


@app.patch("/api/challenges/{cid}")
def edit_challenge(cid: str, body: ChallengePatch, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    """A problem's name and difficulty are labels, not content, so they can change at any time (every version)."""
    c = db.get(m.Challenge, cid)
    if c is None or c.org_id != ctx.user.org_id:
        raise DomainError(404, "not_found", "Problem not found (shared library problems cannot be renamed).")
    if body.title:
        c.title = body.title.strip()
    if body.difficulty:
        c.difficulty = body.difficulty
    db.commit()
    return {"id": c.id, "title": c.title, "difficulty": c.difficulty}


@app.put("/api/challenge-versions/{vid}")
def update_version(vid: str, body: VersionIn, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    cv = _own_cv(db, ctx, vid)
    if cv.status != "DRAFT":
        raise DomainError(409, "immutable", "Published versions are immutable. Create a new version to make changes.")
    keys = [(t.suite, t.key) for t in body.tests]
    if len(keys) != len(set(keys)):
        raise DomainError(422, "duplicate_test", "Test keys must be unique within a suite.")
    cv.statement_md, cv.starter_code = body.statement_md, body.starter_code
    if body.rubric_anchors is not None:
        from .scoring import PQ_DIMS
        dims = {k for k, _ in PQ_DIMS}
        rub = dict(cv.rubric or {})
        # Only the four dimension wordings can be edited. Seeded problems also keep structured anchor data (for example
        # score levels) that the editor sends back unchanged; it is ignored here, not rejected.
        rub["anchors"] = {**(rub.get("anchors") or {}), **{k: v.strip()[:600] for k, v in body.rubric_anchors.items()
                                                            if k in dims and isinstance(v, str) and v.strip()}}
        cv.rubric = rub
    cv.time_limit_s, cv.token_budget, cv.warn_thresholds = body.time_limit_s, body.token_budget, sorted(body.warn_thresholds)
    cv.tests.clear()
    cv.bug_recipes.clear()
    db.flush()
    for i, t in enumerate(body.tests):
        cv.tests.append(m.TestCase(suite=t.suite, visibility=t.visibility, key=t.key, name=t.name, input=t.input,
                                   expected=t.expected, weight=t.weight, tags=t.tags, ordinal=i))
    for i, r in enumerate(body.bug_recipes):
        cv.bug_recipes.append(m.BugRecipe(ordinal=i, operator=r.operator, params=r.params,
                                          description_private=r.description_private, variant_code=r.variant_code))
    if cv.reference:
        cv.reference.code = body.reference_code
    else:
        cv.reference = m.ReferenceSolution(code=body.reference_code)
    cv.validation_report = None
    db.commit()
    return _cv_admin(cv)


@app.post("/api/challenge-versions/{vid}/validate")
def validate(vid: str, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    from .validation import validate_version
    cv = _own_cv(db, ctx, vid)
    if cv.status != "DRAFT":
        raise DomainError(409, "immutable", "This version is already published.")
    cv.validation_report = validate_version(cv)
    db.commit()
    return cv.validation_report


@app.post("/api/challenge-versions/{vid}/publish")
def publish(vid: str, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    from .validation import content_hash
    cv = _own_cv(db, ctx, vid)
    rep = cv.validation_report or {}
    if cv.status != "DRAFT":
        raise DomainError(409, "immutable", "This version is already published.")
    if not rep.get("ok") or rep.get("content_hash") != content_hash(cv):
        raise DomainError(409, "not_validated", "Run validation successfully on the current content before publishing.")
    cv.status, cv.published_at = "PUBLISHED", utcnow()
    db.commit()
    return _cv_admin(cv)


@app.delete("/api/challenge-versions/{vid}")
def discard_version(vid: str, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    """Discard an unpublished draft. Published versions, and any version an assessment or attempt uses, are kept."""
    from .privacy import delete_tree
    cv = _own_cv(db, ctx, vid)
    if cv.status != "DRAFT":
        raise DomainError(409, "immutable", "Only a draft can be discarded. Published versions are kept for the record.")
    used = db.execute(select(m.Session.id).where(m.Session.challenge_version_id == vid)).first() or any(
        a.challenge_version_id == vid or vid in (a.problem_version_ids or [])
        for a in db.execute(select(m.Assessment).where(m.Assessment.org_id == ctx.user.org_id)).scalars())
    if used:
        raise DomainError(409, "in_use", "An assessment uses this draft, so it cannot be discarded.")
    cid, version = cv.challenge_id, cv.version
    db.expunge(cv)
    delete_tree(db, "challenge_versions", {vid})
    db.commit()
    return {"discarded": True, "challenge_id": cid, "version": version}


@app.post("/api/challenges/{cid}/versions")
def new_version(cid: str, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    c = db.get(m.Challenge, cid)
    if c is None or c.org_id != ctx.user.org_id:
        raise DomainError(404, "not_found", "Challenge not found.")
    if any(v.status == "DRAFT" for v in c.versions):
        raise DomainError(409, "draft_exists", "This challenge already has a draft version.")
    src = c.versions[-1]
    cv = m.ChallengeVersion(challenge_id=c.id, version=src.version + 1, statement_md=src.statement_md, contract=src.contract,
                            starter_code=src.starter_code, rubric=src.rubric, rubric_version=src.rubric_version,
                            time_limit_s=src.time_limit_s, token_budget=src.token_budget, warn_thresholds=src.warn_thresholds,
                            ai_policy=src.ai_policy, debug_policy=src.debug_policy)
    for t in src.tests:
        cv.tests.append(m.TestCase(suite=t.suite, visibility=t.visibility, key=t.key, name=t.name, input=t.input,
                                   expected=t.expected, weight=t.weight, tags=t.tags, ordinal=t.ordinal))
    for r in src.bug_recipes:
        cv.bug_recipes.append(m.BugRecipe(ordinal=r.ordinal, operator=r.operator, params=r.params,
                                          description_private=r.description_private, variant_code=r.variant_code))
    if src.reference:
        cv.reference = m.ReferenceSolution(code=src.reference.code)
    db.add(cv)
    db.commit()
    return {"version_id": cv.id, "version": cv.version}


# ============================================================ admin: assessments & operations

class CandidateIn(BaseModel):
    email: str = Field(min_length=3, max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    name: str = Field(default="", max_length=200)


class ProctoringIn(BaseModel):
    enabled: bool = False
    tab_switch: bool = True
    fullscreen: bool = False
    paste: bool = True
    webcam: bool = False       # camera must stay on; no video is recorded or uploaded
    microphone: bool = False   # microphone must stay on; no audio is recorded or uploaded
    identity: bool = False     # one photo + typed name captured at start, with consent, for the evaluator
    id_check: bool = False     # government ID shown to the camera at entry, checked against the name and the selfie (needs identity)
    seb: bool = False          # require Safe Exam Browser (kiosk mode); candidate requests are verified by Config Key
    screen_share: bool = False # the whole screen must be shared at the start; the proctor sees it in live checks (needs webcam)
    room_scan: bool = False    # strict: before starting, a phone photographs the room (4 sides) and the desk; nobody else, no phones
    evidence_clips: bool = False  # save a short camera clip (5-15 s, with sound if the microphone is on) when a high-severity signal fires
    seb_keys: list[str] = Field(default_factory=list, max_length=5)   # extra Config Keys for SEB files an admin edited
    max_warnings: int = Field(default=3, ge=1, le=50)
    policy: str = Field(default="flag", pattern="^(flag|auto_submit)$")


class AssessmentIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    challenge_version_id: str
    token_budget: int = Field(ge=1000, le=500_000)
    time_limit_s: int = Field(ge=300, le=4 * 3600)
    warn_thresholds: list[float] = Field(min_length=1, max_length=3)
    candidate_emails: list[str] = Field(default_factory=list, max_length=200)
    candidates: list[CandidateIn] = Field(default_factory=list, max_length=200)
    pass_mark: float = Field(default=60, ge=0, le=100)
    difficulty: str | None = Field(default=None, pattern="^(easy|medium|hard)$")
    skill_tags: list[str] = Field(default_factory=list, max_length=12)
    proctoring: ProctoringIn = Field(default_factory=ProctoringIn)
    deadline_at: str | None = None
    invite_valid_hours: int = Field(default=72, ge=1, le=24 * 60)
    send_email: bool = False
    template_id: str | None = None
    languages: list[str] = Field(default_factory=lambda: ["python"], min_length=1, max_length=8)
    model_id: str | None = Field(default=None, max_length=100)
    prompt_limit: int = Field(default=50, ge=1, le=200)
    token_target: int | None = Field(default=None, ge=1000, le=5_000_000)
    # Several problems in one sitting (first = challenge_version_id); the debug round comes after the last one.
    problem_version_ids: list[str] | None = Field(default=None, max_length=10)
    scoring: dict | None = None      # {"weights": {...}, "anchors": {...}}; see manage.clean_scoring


@app.post("/api/assessments")
def create_assessment(body: AssessmentIn, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    from datetime import datetime

    from .extras import add_candidates
    pv = list(dict.fromkeys(body.problem_version_ids or [])) or [body.challenge_version_id]
    if body.problem_version_ids and body.challenge_version_id not in pv:
        pv = [body.challenge_version_id] + pv
    cvs = [_usable_cv(db, ctx, v) for v in pv]
    cv = cvs[0]
    if any(c.status != "PUBLISHED" for c in cvs):
        raise DomainError(409, "not_published", "Only published problems can be launched.")
    if any(not 0 < t < 1 for t in body.warn_thresholds):
        raise DomainError(422, "bad_threshold", "Warning thresholds must be fractions between 0 and 1.")
    deadline = None
    if body.deadline_at:
        try:
            deadline = datetime.fromisoformat(body.deadline_at.replace("Z", "+00:00"))
            deadline = deadline if deadline.tzinfo else deadline.replace(tzinfo=utcnow().tzinfo)
        except ValueError:
            raise DomainError(422, "bad_deadline", "The deadline is not a valid date and time.")
        if deadline <= utcnow():
            raise DomainError(422, "bad_deadline", "The deadline must be in the future.")
    from . import languages as _langs
    allowed = set.intersection(*[set(_langs.supported(c.challenge.slug)) for c in cvs])
    if any(l not in allowed for l in body.languages):
        raise DomainError(422, "bad_language", f"This challenge supports: {', '.join(allowed)}.")
    try:
        provider, model, mode = default_provider_for_new_assessment(db.get(m.Organization, ctx.user.org_id))
    except ProviderConfigError as e:
        raise DomainError(503, "ai_not_configured", str(e))
    if body.model_id and provider == "aicredits":
        from .cost import SELECTABLE_MODELS
        if body.model_id not in SELECTABLE_MODELS:
            raise DomainError(422, "bad_model", "Choose one of the listed models.")
        model = body.model_id
    from .providers import REPLAY_SCRIPTS
    if mode in ("REPLAY", "TEST") and any(c.challenge.slug not in REPLAY_SCRIPTS for c in cvs):
        raise DomainError(409, "no_replay_script", "Replay responses are authored only for Payment Settlement Reconciliation. "
                          "This challenge is validated and ready, but it needs the live AI provider (AI_MODE=live) to be launched.")
    a = m.Assessment(languages=list(dict.fromkeys(body.languages)), prompt_limit=body.prompt_limit, token_target=body.token_target, org_id=ctx.user.org_id, challenge_version_id=cv.id, title=body.title, provider=provider, model_id=model,
                     mode=mode, token_budget=body.token_budget, time_limit_s=body.time_limit_s,
                     warn_thresholds=sorted(body.warn_thresholds), created_by=ctx.user.id, pass_mark=body.pass_mark,
                     difficulty=body.difficulty or cv.challenge.difficulty, skill_tags=[t.strip()[:40] for t in body.skill_tags if t.strip()],
                     proctoring=body.proctoring.model_dump(), deadline_at=deadline, invite_valid_hours=body.invite_valid_hours,
                     problem_version_ids=[c.id for c in cvs] if len(cvs) > 1 else None)
    from .manage import clean_scoring
    a.scoring = clean_scoring(body.scoring)
    db.add(a)
    db.flush()
    people = [c.model_dump() for c in body.candidates] + [{"email": e, "name": ""} for e in body.candidate_emails if e.strip()]
    from .billing import check_quota
    check_quota(db, db.get(m.Organization, ctx.user.org_id), len(people))
    links = add_candidates(db, ctx, a, people, body.send_email, body.template_id)
    db.commit()
    return {"id": a.id, "mode": mode, "provider": provider, "model": model, "sessions": links,
            "note": f"Join links are shown once, are single-use and expire in {a.invite_valid_hours} hours."}


def _session_row(db, s: m.Session) -> dict:
    u = db.get(m.User, s.candidate_id)
    card = db.execute(select(m.Scorecard).where(m.Scorecard.session_id == s.id, m.Scorecard.is_current)).scalar_one_or_none()
    comp = {"PROMPT_QUALITY": None, "PROMPT_IMPROVEMENT": None, "TEST_CASES": None, "DEBUG_TEST_CASES": None}
    if card:
        for c in card.criteria:
            comp[c.component] = (comp[c.component] or 0.0) + c.points
    led = db.execute(select(m.TokenLedger).where(m.TokenLedger.session_id == s.id, m.TokenLedger.entry_type.in_(["SETTLE", "ADJUST"]))).scalars().all()
    ws = [e for e in led if e.purpose == "WORKSPACE"]
    costs = [e.estimated_cost for e in led]
    bal = ledger.balance(db, s.id, s.token_budget)
    return {"session_id": s.id, "candidate": u.display_name, "email": u.email, "attempt": s.attempt, "is_synthetic": s.mode == "SYNTHETIC",
            "group_id": s.group_id, "problem_index": s.problem_index, "problem_count": s.problem_count,
            "problem_title": db.get(m.ChallengeVersion, s.challenge_version_id).challenge.title,
            "mode": s.mode, "stage": s.stage, "status": s.status, "debug_state": s.debug_state, "decision": s.decision,
            "scores": {k: (round(v, 2) if v is not None else None) for k, v in comp.items()},
            "total": round(card.total, 2) if card else None, "review_status": card.status if card else None,
            "correctness": round((comp["TEST_CASES"] or 0) + (comp["DEBUG_TEST_CASES"] or 0), 2) if card else None,
            "token_budget": s.token_budget, "tokens_used": bal["consumed"], "tokens_reserved": bal["reserved"],
            "ai_calls": sum(1 for e in ws if e.entry_type == "SETTLE"), "prompts": service.prompt_usage(db, s),
            "input_tokens": sum(e.uncached_input_tokens + e.cache_read_input_tokens + e.cache_write_input_tokens for e in ws),
            "output_tokens": sum(e.output_tokens for e in ws),
            "cache_read_tokens": sum(e.cache_read_input_tokens for e in ws),
            "platform_tokens": sum(e.processed_tokens for e in led if e.purpose != "WORKSPACE"),
            "estimated_cost": round(sum(c for c in costs if c is not None), 6) if costs and all(c is not None for c in costs) else None,
            "pricing_version": next((e.pricing_version for e in led if e.pricing_version), None),
            "started_at": s.started_at.isoformat() if s.started_at else None}


@app.get("/api/assessments")
def assessments(ctx: Ctx = Depends(role("ADMIN", "EVALUATOR")), db=Depends(get_db)):
    __import__("forgeiq.privacy", fromlist=["x"]).purge_now_and_then(db)
    out = []
    for a in db.execute(select(m.Assessment).where(m.Assessment.org_id == ctx.user.org_id).order_by(m.Assessment.created_at.desc())).scalars():
        cv = db.get(m.ChallengeVersion, a.challenge_version_id)
        ss = db.execute(select(m.Session).where(m.Session.assessment_id == a.id)).scalars().all()
        if a.archived_at is None:
            # A list view only records expiry (cheap). Scoring is never done here: with many expired attempts it would
            # run every hidden-test suite inside this one request. Each attempt is scored when it is opened.
            if [s for s in ss if s.status in ("ACTIVE", "TRANSITIONING") and service.expire_if_due(db, s)]:   # every one, not just the first
                db.commit()
        st: dict = {}
        groups: dict = {}
        for s in ss:
            if s.group_id:
                groups.setdefault(s.group_id, []).append(s)
        ss = [s for s in ss if s.problem_index == 0]   # one row per attempt, however many problems it has
        n_sample = sum(1 for s in ss if s.mode == "SYNTHETIC")
        if not a.is_synthetic:   # sample attempts shown inside a real assessment are not counted as candidates
            ss = [s for s in ss if s.mode != "SYNTHETIC"]
        for s in ss:
            k = group_status(groups[s.group_id]) if s.group_id else s.status
            st[k] = st.get(k, 0) + 1
        pv = a.problem_version_ids or [a.challenge_version_id]
        out.append({"problems": [db.get(m.ChallengeVersion, v).challenge.title for v in pv], "problem_version_ids": pv, "supported_languages": __import__("forgeiq.languages", fromlist=["x"]).supported(cv.challenge.slug), "id": a.id, "title": a.title, "challenge": cv.challenge.title, "challenge_version": cv.version, "mode": a.mode,
                    "provider": a.provider, "model": a.model_id, "token_budget": a.token_budget, "time_limit_s": a.time_limit_s,
                    "warn_thresholds": a.warn_thresholds, "is_synthetic": a.is_synthetic, "sessions": len(ss), "sample_sessions": n_sample, "status_counts": st,
                    "prompt_limit": a.prompt_limit, "token_target": a.token_target, "pass_mark": a.pass_mark, "difficulty": a.difficulty, "skill_tags": a.skill_tags, "archived": a.archived_at is not None, "languages": a.languages,
                    "proctoring": a.proctoring, "deadline_at": a.deadline_at.isoformat() if a.deadline_at else None,
                    "challenge_version_id": a.challenge_version_id, "challenge_slug": cv.challenge.slug, "invite_valid_hours": a.invite_valid_hours,
                    "started": sum(1 for x in ss if x.status != "READY"),
                    "scoring": __import__("forgeiq.manage", fromlist=["x"]).scoring_view(a, db),
                    "problem_versions": [{"id": v, "challenge_id": db.get(m.ChallengeVersion, v).challenge_id, "version": db.get(m.ChallengeVersion, v).version} for v in pv],
                    "created_at": a.created_at.isoformat()})
    return out


def _own_assessment(db, ctx: Ctx, aid: str) -> m.Assessment:
    a = db.get(m.Assessment, aid)
    if a is None or a.org_id != ctx.user.org_id:
        raise DomainError(404, "not_found", "Assessment not found.")
    return a


@app.get("/api/assessments/{aid}")
def assessment_detail(aid: str, ctx: Ctx = Depends(role("ADMIN", "EVALUATOR")), db=Depends(get_db)):
    """Cohort analytics. Candidates in one assessment share task version, runtime, model, budget and policy,
    so they are comparable. No overall ranking is produced."""
    a = _own_assessment(db, ctx, aid)
    cv = db.get(m.ChallengeVersion, a.challenge_version_id)
    ss = db.execute(select(m.Session).where(m.Session.assessment_id == a.id).order_by(m.Session.created_at)).scalars().all()
    rows = sorted((_session_row(db, s) for s in ss), key=lambda r: r["candidate"])
    # integrity summary per attempt from the pre-aggregated counters on the session row (no scan of the event log)
    by_id = {s.id: s for s in ss}
    for r in rows:
        s_ = by_id[r["session_id"]]
        r["integrity"] = {**guard.session_risk(s_), "review": s_.integrity_review}
    pricing = ledger.pricing_for(db, a.provider, a.model_id)
    return {"id": a.id, "title": a.title, "challenge": cv.challenge.title, "challenge_version": cv.version, "mode": a.mode,
            "is_synthetic": a.is_synthetic, "provider": a.provider, "model": a.model_id, "token_budget": a.token_budget,
            "time_limit_s": a.time_limit_s, "warn_thresholds": a.warn_thresholds, "rows": rows, "pass_mark": a.pass_mark,
            "archived": a.archived_at is not None, "proctoring": a.proctoring,
            "pricing": ({"id": pricing.id, "currency": pricing.currency, "effective_date": pricing.effective_date,
                         "is_synthetic": pricing.is_synthetic, "note": pricing.note} if pricing else None),
            "comparability": "Same task version, runtime, model/tokenizer, budget and policies. Raw tokens are not comparable across providers.",
            "note": "Correctness (Test Cases + Debug Test Cases, /50) is shown against workspace tokens. Token usage never changes the 100-point score."}


@app.get("/api/admin/overview")
def overview(ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    ss = db.execute(select(m.Session).join(m.Assessment, m.Assessment.id == m.Session.assessment_id)
                    .where(m.Assessment.org_id == ctx.user.org_id)).scalars().all()
    led = db.execute(select(m.TokenLedger.purpose, func.sum(m.TokenLedger.processed_tokens), func.sum(m.TokenLedger.estimated_cost),
                            func.count()).where(m.TokenLedger.entry_type == "SETTLE",
                                                m.TokenLedger.session_id.in_([s.id for s in ss] or [""]))
                     .group_by(m.TokenLedger.purpose)).all()
    pending = db.execute(select(func.count()).select_from(m.ModelRequest).where(m.ModelRequest.state == "PENDING_RECONCILIATION")).scalar()
    st: dict = {}
    for s in ss:
        st[s.status] = st.get(s.status, 0) + 1
    from .extras import dashboard_stats
    return {"stats": dashboard_stats(db, ctx.user.org_id), "sessions_total": len(ss), "status_counts": st, "live_sessions": sum(1 for s in ss if s.mode != "SYNTHETIC"),
            "synthetic_sessions": sum(1 for s in ss if s.mode == "SYNTHETIC"),
            "usage_by_purpose": [{"purpose": p, "processed_tokens": int(t or 0), "estimated_cost": round(c, 6) if c is not None else None,
                                  "requests": n} for p, t, c, n in led],
            "pending_reconciliation": pending,
            "interrupted": [{"session_id": s.id, "note": s.interruption_note} for s in ss if s.status == "INTERRUPTED"]}


def _language_status(s) -> list[dict]:
    """Every language the platform knows and whether candidates can use it on this deployment."""
    from .languages import COMPILED, supported
    on = set(supported("status"))
    out = [{"id": "python", "status": "ready"},
           {"id": "javascript", "status": "ready" if "javascript" in on else "off (ENABLE_JAVASCRIPT)"}]
    out += [{"id": l, "status": "ready" if l in on else "needs the compiler runner image (TOOLCHAIN_SNAPSHOT_ID)"} for l in COMPILED]
    return out


@app.get("/api/admin/status")
def status(probe: bool = False, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    s = get_settings()
    out = {"database": {"ready": True}, "demo_mode": s.demo_mode, "ai_mode": s.ai_mode,
           "languages": _language_status(s)}
    try:
        if s.tasks_eager:
            raise LookupError
        import redis
        redis.Redis.from_url(s.redis_url, socket_timeout=2).ping()
        out["redis"] = {"ready": True}
    except LookupError:
        out["redis"] = {"ready": True, "reason": "No Celery worker here: jobs run inline in the API. Admission control uses "
                        + ("Upstash Redis." if s.upstash_redis_rest_url else "Postgres slots (set the Upstash variables to use Redis).")}
    except Exception as e:
        out["redis"] = {"ready": False, "reason": f"{type(e).__name__}"}
    from .providers import provider_state
    out["ai"] = provider_state(probe=probe)
    out["runner"] = get_runner().validate()
    out["runner"]["configured_kind"] = s.runner_kind
    from . import slots
    out["capacity"] = slots.usage()
    return out


class ResumeIn(BaseModel):
    reason: str = Field(min_length=5, max_length=500)


@app.post("/api/admin/sessions/{sid}/resume")
def resume(sid: str, body: ResumeIn, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    """Explicit, recorded operational correction for a platform interruption. The lost time is returned visibly."""
    authorize_session(db, ctx, sid)
    sess = service.lock_session(db, sid)
    if sess.status != "INTERRUPTED":
        raise DomainError(409, "not_interrupted", "Only interrupted sessions can be resumed.")
    last = db.execute(select(m.SessionEvent).where(m.SessionEvent.session_id == sid, m.SessionEvent.type == "session.interrupted")
                      .order_by(m.SessionEvent.seq.desc())).scalars().first()
    lost = (utcnow() - last.created_at) if last else timedelta(0)
    job = None
    if sess.final_snapshot_id:  # final evaluation failed
        sess.status, job = "SCORING", "finalize"
    else:
        sess.deadline_at = sess.deadline_at + lost
        sess.status, sess.debug_state, job = "TRANSITIONING", "NOT_REACHED", "prepare_debug"
    integrity(db, sid, "admin_resume", {"by": ctx.user.email, "reason": body.reason, "seconds_returned": int(lost.total_seconds())})
    emit(db, sid, "session.resumed", {"deadline_at": sess.deadline_at.isoformat() if sess.deadline_at else None,
                                       "seconds_returned": int(lost.total_seconds())})
    sess.interruption_note = None
    db.commit()
    enqueue(job, sid)
    return {"status": sess.status, "seconds_returned": int(lost.total_seconds())}


class ReconcileIn(BaseModel):
    actual_processed_tokens: int = Field(ge=0, le=1_000_000)
    reason: str = Field(min_length=5, max_length=500)


@app.post("/api/admin/requests/{rid}/reconcile")
def reconcile(rid: str, body: ReconcileIn, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    """Resolve a request whose usage was unknown, with an explicit reasoned ledger adjustment."""
    req = db.execute(select(m.ModelRequest).where(m.ModelRequest.id == rid).with_for_update()).scalar_one_or_none()
    if req is None:
        raise DomainError(404, "not_found", "Request not found.")
    authorize_session(db, ctx, req.session_id)
    if req.state != "PENDING_RECONCILIATION":
        raise DomainError(409, "not_pending", "This request is not pending reconciliation.")
    ledger.adjust(db, req, body.actual_processed_tokens, -req.reserved_tokens, f"{body.reason} (by {ctx.user.email})")
    req.state, req.processed_tokens, req.usage_source = "COMPLETED", body.actual_processed_tokens, "manual_adjustment"
    emit(db, req.session_id, "budget.updated", {})
    db.commit()
    return {"ok": True}


# ============================================================ evaluator review

def scorecard_view(db, sess: m.Session) -> dict | None:
    card = db.execute(select(m.Scorecard).where(m.Scorecard.session_id == sess.id, m.Scorecard.is_current)).scalar_one_or_none()
    if card is None:
        return None
    versions = db.execute(select(m.Scorecard).where(m.Scorecard.session_id == sess.id).order_by(m.Scorecard.version)).scalars().all()
    acts = db.execute(select(m.ReviewAction, m.User).join(m.User, m.User.id == m.ReviewAction.reviewer_id)
                      .where(m.ReviewAction.session_id == sess.id).order_by(m.ReviewAction.created_at)).all()
    comp: dict = {}
    for c in card.criteria:
        d = comp.setdefault(c.component, {"points": 0.0, "max": 0.0, "criteria": []})
        d["points"] += c.points
        d["max"] += c.max_points
        d["criteria"].append({"id": c.id, "dimension": c.dimension, "points": round(c.points, 2), "max": c.max_points,
                              "original_points": c.original_points, "rationale": c.rationale, "evidence": c.evidence,
                              "state": c.state_label, "source": c.source, "needs_review": c.needs_review})
    for d in comp.values():
        d["points"], d["max"] = round(d["points"], 2), round(d["max"], 2)
    from .scoring import weights_of
    W = weights_of(sess.scoring)
    return {"id": card.id, "version": card.version, "status": card.status, "total": round(card.total, 2),
            "rubric_version": card.rubric_version, "evaluator_meta": card.evaluator_meta, "components": comp,
            "created_at": card.created_at.isoformat(),
            "history": [{"version": v.version, "status": v.status, "total": round(v.total, 2), "created_at": v.created_at.isoformat()} for v in versions],
            "review_actions": [{"action": a.action, "reviewer": u.display_name, "component": a.component, "dimension": a.dimension,
                                "old_points": a.old_points, "new_points": a.new_points, "reason": a.reason,
                                "at": a.created_at.isoformat()} for a, u in acts],
            "formula": f"Total = Prompt Quality (0–{W['PROMPT_QUALITY']:g}) + Prompt Improvement (0–{W['PROMPT_IMPROVEMENT']:g}) + Test Cases (0–{W['TEST_CASES']:g}) + Debug Test Cases (0–{W['DEBUG_TEST_CASES']:g}). "
                       "Token usage, integrity signals, reflections and cost are separate analytics and never change the total."}


from .scoring import MAX as MAXES  # noqa: E402


@app.get("/api/review/sessions/{sid}")
def review_session(sid: str, ctx: Ctx = Depends(role("ADMIN", "EVALUATOR")), db=Depends(get_db)):
    """Full evidence for authorised reviewers: scorecard, prompts, code versions, private test results,
    mutation record, token ledger, integrity signals and the ordered event timeline."""
    sess = authorize_session(db, ctx, sid)
    _touch(db, sess)
    cv = _cv(db, sess)
    runs = db.execute(select(m.ExecutionRun).where(m.ExecutionRun.session_id == sid).order_by(m.ExecutionRun.created_at)).scalars().all()
    mut = db.execute(select(m.MutationEvent).where(m.MutationEvent.session_id == sid)).scalar_one_or_none()
    led = db.execute(select(m.TokenLedger).where(m.TokenLedger.session_id == sid).order_by(m.TokenLedger.created_at)).scalars().all()
    ctxs = db.execute(select(m.ContextSnapshot).where(m.ContextSnapshot.session_id == sid).order_by(m.ContextSnapshot.created_at)).scalars().all()
    events = db.execute(select(m.SessionEvent).where(m.SessionEvent.session_id == sid, m.SessionEvent.type.not_in(["ai.delta", "budget.updated"]))
                        .order_by(m.SessionEvent.seq)).scalars().all()
    integ = db.execute(select(m.IntegrityEvent).where(m.IntegrityEvent.session_id == sid).order_by(m.IntegrityEvent.created_at)).scalars().all()
    return {
        "session": {**_session_row(db, sess), "title": db.get(m.Assessment, sess.assessment_id).title, "challenge": cv.challenge.title,
                    "challenge_version": cv.version, "provider": sess.provider, "model": sess.model_id,
                    "runtime": sess.runtime_snapshot, "reflection": sess.reflection, "language": sess.language,
                    "identity": {"name": sess.identity_name, "photo": identity.photo_src(sess.identity_photo)} if sess.identity_photo else None, "interruption_note": sess.interruption_note,
                    "build_frozen_snapshot_id": sess.build_frozen_snapshot_id, "final_snapshot_id": sess.final_snapshot_id,
                    "deadline_at": sess.deadline_at.isoformat() if sess.deadline_at else None,
                    "submitted_at": sess.submitted_at.isoformat() if sess.submitted_at else None},
        "scorecard": scorecard_view(db, sess),
        "messages": messages_view(db, sid),
        "snapshots": snapshots_view(db, sid, with_content=True),
        "runs": [service.run_view(db, r, private=True) | {"passed_count": r.passed_count, "total_count": r.total_count} for r in runs],
        "mutation": ({"id": mut.id, "seed": mut.seed, "operator": mut.operator, "recipe": mut.recipe, "source_sha": mut.source_sha,
                      "mutated_sha": mut.mutated_sha, "private_diff": mut.private_diff, "clean_validation": mut.clean_validation,
                      "mutated_validation": mut.mutated_validation, "fallback_type": mut.fallback_type, "attempts": mut.attempts,
                      "public_failing_key": mut.public_failing_key, "is_synthetic": mut.is_synthetic} if mut else None),
        "ledger": [{"id": e.id, "request_id": e.model_request_id, "entry_type": e.entry_type, "purpose": e.purpose,
                    "reserved_delta": e.reserved_delta, "consumed_delta": e.consumed_delta,
                    "uncached_input_tokens": e.uncached_input_tokens, "cache_write_input_tokens": e.cache_write_input_tokens,
                    "cache_read_input_tokens": e.cache_read_input_tokens, "output_tokens": e.output_tokens,
                    "processed_tokens": e.processed_tokens, "usage_source": e.usage_source, "pricing_version": e.pricing_version,
                    "estimated_cost": e.estimated_cost, "reconciliation_status": e.reconciliation_status, "reason": e.reason,
                    "at": e.created_at.isoformat()} for e in led],
        "contexts": [{"id": c.id, "packer_version": c.packer_version, "counting_method": c.counting_method,
                      "full_history_estimate": c.full_history_estimate, "optimized_estimate": c.optimized_estimate,
                      "retained": len(c.retained_message_ids), "omitted": len(c.omitted_message_ids),
                      "outbound_hash": c.outbound_hash[:16], "at": c.created_at.isoformat()} for c in ctxs],
        "events": [{"seq": e.seq, "type": e.type, "payload": e.payload, "at": e.created_at.isoformat()} for e in events],
        "integrity": [{"type": i.type, "meta": i.meta, "at": i.created_at.isoformat()} for i in integ],
        "integrity_note": "Signals are for review only. A tab switch or paste is not proof of misconduct and never subtracts points. Applying AI-generated code is expected behaviour.",
    }


class OverrideIn(BaseModel):
    criterion_id: str
    points: float
    reason: str = Field(max_length=1000)


class ReviewIn(BaseModel):
    overrides: list[OverrideIn] = Field(default_factory=list)
    comment: str = Field(default="", max_length=2000)


@app.post("/api/review/sessions/{sid}/review")
def review(sid: str, body: ReviewIn, ctx: Ctx = Depends(role("ADMIN", "EVALUATOR")), db=Depends(get_db)):
    from .scoring import apply_review
    authorize_session(db, ctx, sid)
    sess = service.lock_session(db, sid)
    if sess.status not in ("REVIEW_REQUIRED", "COMPLETED"):
        raise DomainError(409, "not_scored", "This session has no scorecard to review yet.")
    try:
        apply_review(db, sess, ctx.user, [o.model_dump() for o in body.overrides], body.comment)
    except ValueError as e:
        db.rollback()
        raise DomainError(422, "bad_review", str(e))
    emit(db, sid, "review.updated", {"by": ctx.user.display_name})
    db.commit()
    return scorecard_view(db, sess)


@app.get("/api/assessments/{aid}/export.xlsx")
def export(aid: str, ctx: Ctx = Depends(role("ADMIN", "EVALUATOR")), db=Depends(get_db)):
    from .export import build_workbook
    a = _own_assessment(db, ctx, aid)
    data = build_workbook(db, a)
    import re
    slug = re.sub(r"[^a-z0-9]+", "-", a.title.lower()).strip("-")[:40] or "assessment"
    name = f"forgeiq-scorecards-{slug}.xlsx"
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


from .extras import router as _extras_router  # noqa: E402

app.include_router(_extras_router)
from .intel import router as _intel_router  # noqa: E402

app.include_router(_intel_router)
from .manage import router as _manage_router  # noqa: E402

app.include_router(_manage_router)
from .accounts import router as _accounts_router  # noqa: E402

app.include_router(_accounts_router)
from .calibration import router as _calibration_router  # noqa: E402

app.include_router(_calibration_router)
from .billing import router as _billing_router  # noqa: E402

app.include_router(_billing_router)
from .builder import router as _builder_router  # noqa: E402

app.include_router(_builder_router)
from .jd import router as _jd_router  # noqa: E402
app.include_router(_jd_router)
from .livecall import router as _live_call_router  # noqa: E402
app.include_router(_live_call_router)
from .demo import router as _demo_router  # noqa: E402
app.include_router(_demo_router)
from .portal import router as _portal_router  # noqa: E402
app.include_router(_portal_router)
from .checkin import router as _checkin_router  # noqa: E402
app.include_router(_checkin_router)
from .privacy import router as _privacy_router  # noqa: E402
app.include_router(_privacy_router)
from .leads import router as _leads_router  # noqa: E402
app.include_router(_leads_router)
from .own_ai import router as _own_ai_router  # noqa: E402
app.include_router(_own_ai_router)
from .status import router as _status_router  # noqa: E402
app.include_router(_status_router)
from .sso import router as _sso_router  # noqa: E402
app.include_router(_sso_router)
from .integrations import router as _integrations_router  # noqa: E402
app.include_router(_integrations_router)
from .insights import router as _insights_router  # noqa: E402
app.include_router(_insights_router)
from .seb import middleware as _seb_mw, router as _seb_router  # noqa: E402
app.include_router(_seb_router)
app.middleware("http")(_seb_mw)
from .study import router as _study_router  # noqa: E402
app.include_router(_study_router)
from .identity import router as _identity_router  # noqa: E402
app.include_router(_identity_router)
from .live import router as _live_router  # noqa: E402
app.include_router(_live_router)
from .audit import middleware as _audit_mw, router as _audit_router  # noqa: E402
app.include_router(_audit_router)
app.middleware("http")(_audit_mw)
