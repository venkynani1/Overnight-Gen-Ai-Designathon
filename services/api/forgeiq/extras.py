"""Assessment lifecycle, candidate invitations, email templates, proctoring enforcement and dashboard statistics."""
from __future__ import annotations

import base64
import binascii
import hashlib

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from . import auth, mailer, objectstore, service
from . import models as m
from .auth import Ctx, role
from .config import get_settings
from .db import get_db
from .events import emit, integrity
from .service import DomainError, utcnow

router = APIRouter()
from . import integrity_guard as guard  # noqa: E402
VIOLATION_TYPES = {"tab_hidden": "tab_switch", "fullscreen_exit": "fullscreen", "large_paste": "paste", "camera_off": "webcam", "mic_off": "microphone",
                   "phone_detected": "webcam", "multiple_faces": "webcam", "face_missing": "webcam",
                   "second_screen": "fullscreen", "multiple_tabs": "tab_switch", "virtual_camera": "webcam",
                   "screen_share_stopped": "screen_share"}
# Recorded for the evaluator but never counted towards the warning limit (too easy to trigger innocently).
REVIEW_ONLY_TYPES = {"eyes_off_screen", "head_turning", "lip_movement", "id_qr_invalid", "id_name_mismatch", "id_face_mismatch", "id_qr_mismatch", "id_check_missing", "identity_mismatch", "identity_unverified", "liveness_failed", "looking_away", "looking_down", "voice_detected", "background_noise", "monitoring_degraded", "device_detected", "devtools_suspected", "prompt_not_typed", "large_edit",
                     "monitoring_silent", "fullscreen_return", "live_check_started", "live_check_note", "live_evidence", "stopped_by_proctor", "screen_share_started",
                "room_scan_issue", "room_scan_done", "phone_checkin_done", "evidence_clip"}


# ------------------------------------------------------------------ proctoring

def violation_count(db, sess: m.Session) -> int:
    p = sess.proctoring or {}
    types = [t for t, key in VIOLATION_TYPES.items() if p.get(key)]
    if not p.get("enabled") or not types:
        return 0
    ids = [x.id for x in service.group_sessions(db, sess)]   # warnings count across the whole assessment
    return db.execute(select(func.count()).select_from(m.IntegrityEvent).where(
        m.IntegrityEvent.session_id.in_(ids), m.IntegrityEvent.type.in_(types))).scalar()


def enforce_proctoring(db, sid: str, event_type: str) -> dict:
    """Server-side warning threshold. Signals are review evidence; only the configured policy can end a session."""
    sess = service.lock_session(db, sid)
    p = sess.proctoring or {}
    if not p.get("enabled") or not p.get(VIOLATION_TYPES.get(event_type, "")):
        return {}
    db.flush()
    n, mx = violation_count(db, sess), int(p.get("max_warnings", 3))
    out = {"violations": n, "max_warnings": mx, "action": "warned"}
    if n > mx and sess.status == "ACTIVE":
        if p.get("policy") == "auto_submit":
            done = service.finish_group(db, sess, "proctoring_auto_submit")   # every problem, not just this one
            integrity(db, sid, "proctoring_auto_submit", {"violations": n})
            out["action"], out["finalize"] = "submitted", done
        else:
            out["action"] = "flagged"
    return out


# ------------------------------------------------------------------ candidates & invitations

OPTED_OUT = "This person unsubscribed from assessment invitation emails, so nothing was sent. Copy the link and share it another way if they still want to take part."


def send_invitation(db, inv: m.Invitation, template, values: dict) -> None:
    """Invitation emails carry an unsubscribe link; an address that unsubscribed is never emailed again."""
    if mailer.opted_out(db, inv.email):
        inv.status, inv.error = "NOT_SENT", OPTED_OUT
        return
    mailer.send(inv, mailer.render(template, {**values, "unsubscribe_link": mailer.optout_link(inv.email)}))


def _values(asm: m.Assessment, name: str, link: str) -> dict:
    return {"candidate_name": name or "Candidate", "assessment_name": asm.title, "assessment_duration": f"{round(asm.time_limit_s / 60)} minutes",
            "assessment_link": link, "assessment_deadline": asm.deadline_at.strftime("%d %b %Y, %H:%M UTC") if asm.deadline_at else "no fixed deadline"}


def _template(db, ctx: Ctx, template_id: str | None) -> m.EmailTemplate:
    if template_id:
        t = db.get(m.EmailTemplate, template_id)
        if t is None or t.org_id != ctx.user.org_id:
            raise DomainError(404, "not_found", "Email template not found.")
        return t
    return mailer.ensure_default(db, ctx.user.org_id)


UNFINISHED = ("READY", "ACTIVE", "TRANSITIONING", "INTERRUPTED")


def problem_versions(asm: m.Assessment) -> list[str]:
    return list(asm.problem_version_ids or [asm.challenge_version_id])


def new_attempt(db, asm: m.Assessment, candidate_id: str, attempt: int) -> m.Session:
    """Create one attempt. A multi-problem assessment gets one session per problem, linked by group_id; the first is
    the one the invitation opens. Returns the first session."""
    import secrets as _s
    pv = problem_versions(asm)
    group = _s.token_hex(16) if len(pv) > 1 else None
    first = None
    for i, vid in enumerate(pv):
        s = m.Session(assessment_id=asm.id, candidate_id=candidate_id, challenge_version_id=vid, mode=asm.mode,
                      provider=asm.provider, model_id=asm.model_id, token_budget=asm.token_budget, warn_thresholds=asm.warn_thresholds,
                      time_limit_s=asm.time_limit_s, proctoring=asm.proctoring or {}, prompt_limit=asm.prompt_limit, token_target=asm.token_target,
                      attempt=attempt, group_id=group, problem_index=i, problem_count=len(pv), scoring=asm.scoring)
        db.add(s)
        db.flush()
        first = first or s
    return first


def add_candidates(db, ctx: Ctx, asm: m.Assessment, people: list[dict], send_email: bool, template_id: str | None) -> list[dict]:
    template = _template(db, ctx, template_id) if send_email else None
    links, seen = [], set()
    for p in people:
        email = p["email"].lower().strip()
        if not email or email in seen:
            continue
        seen.add(email)
        u = db.execute(select(m.User).where(m.User.email == email)).scalar_one_or_none()
        if u is None:
            u = m.User(org_id=ctx.user.org_id, email=email, display_name=(p.get("name") or email.split("@")[0])[:200], role="CANDIDATE")
            db.add(u)
            db.flush()
        elif u.role != "CANDIDATE":   # a candidate may be invited by several companies; staff accounts cannot be candidates
            raise DomainError(422, "bad_candidate", f"{email} is a staff account and cannot be invited as a candidate.")
        # Inviting someone again: an attempt that has not finished gets a fresh link (no duplicate attempt);
        # once every earlier attempt has finished, a new attempt is created. Earlier attempts and scores are kept.
        prior = list(db.execute(select(m.Session).where(m.Session.assessment_id == asm.id, m.Session.candidate_id == u.id)
                                .order_by(m.Session.attempt.desc(), m.Session.problem_index)).scalars())
        unfinished = {x.attempt for x in prior if x.status in UNFINISHED}
        s = next((x for x in prior if x.attempt in unfinished and x.problem_index == 0), None)
        reused = s is not None
        if s is None:
            s = new_attempt(db, asm, u.id, (prior[0].attempt + 1) if prior else 1)
        if reused:   # one live link per attempt: earlier unused links stop working
            for jt in db.execute(select(m.JoinToken).where(m.JoinToken.session_id == s.id, m.JoinToken.used_at.is_(None))).scalars():
                jt.used_at = utcnow()
        tok = auth.new_join_token(db, s.id, hours=asm.invite_valid_hours)
        url = f"{get_settings().public_url}/login?join={tok}"
        inv = db.execute(select(m.Invitation).where(m.Invitation.session_id == s.id).order_by(m.Invitation.created_at.desc())).scalars().first() if reused else None
        if inv is None:
            inv = m.Invitation(session_id=s.id, assessment_id=asm.id, email=email, candidate_name=u.display_name, status="NOT_SENT")
            db.add(inv)
        if send_email:
            send_invitation(db, inv, template, _values(asm, u.display_name, url))
        db.flush()
        links.append({"email": email, "session_id": s.id, "join_token": tok, "join_url": url, "email_status": inv.status, "email_error": inv.error,
                      "attempt": s.attempt, "reused_unfinished_attempt": reused})
    return links


def _own(db, ctx: Ctx, aid: str) -> m.Assessment:
    a = db.get(m.Assessment, aid)
    if a is None or a.org_id != ctx.user.org_id:
        raise DomainError(404, "not_found", "Assessment not found.")
    return a


class PeopleIn(BaseModel):
    candidates: list[dict] = Field(min_length=1, max_length=200)
    send_email: bool = False
    template_id: str | None = None


@router.post("/api/assessments/{aid}/candidates")
def add_more(aid: str, body: PeopleIn, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    a = _own(db, ctx, aid)
    if a.archived_at or a.is_synthetic:
        raise DomainError(409, "closed", "Candidates cannot be added to an archived or synthetic assessment.")
    people = []
    for c in body.candidates:
        email = str(c.get("email", "")).strip()
        if "@" not in email or len(email) > 200:
            raise DomainError(422, "bad_email", f"'{email[:60]}' is not a valid email address.")
        people.append({"email": email, "name": str(c.get("name", ""))[:200]})
    from .billing import check_quota
    check_quota(db, db.get(m.Organization, ctx.user.org_id), len(people))
    links = add_candidates(db, ctx, a, people, body.send_email, body.template_id)
    db.commit()
    return {"sessions": links}


@router.get("/api/assessments/{aid}/invitations")
def invitations(aid: str, ctx: Ctx = Depends(role("ADMIN", "EVALUATOR")), db=Depends(get_db)):
    a = _own(db, ctx, aid)
    rows = db.execute(select(m.Invitation, m.Session).join(m.Session, m.Session.id == m.Invitation.session_id)
                      .where(m.Invitation.assessment_id == a.id).order_by(m.Invitation.created_at)).all()
    return {"provider": mailer.provider_status(),
            "invitations": [{"id": i.id, "email": i.email, "name": i.candidate_name, "email_status": i.status, "error": i.error,
                             "attempts": i.attempts, "sent_at": i.sent_at.isoformat() if i.sent_at else None,
                             "participation": s.status, "session_id": s.id} for i, s in rows]}


class ResendIn(BaseModel):
    template_id: str | None = None


@router.post("/api/invitations/{iid}/resend")
def resend(iid: str, body: ResendIn, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    """Issues a fresh single-use link (older unused links for the session are revoked) and attempts delivery."""
    inv = db.get(m.Invitation, iid)
    if inv is None:
        raise DomainError(404, "not_found", "Invitation not found.")
    a = _own(db, ctx, inv.assessment_id)
    sess = db.get(m.Session, inv.session_id)
    if sess.status != "READY":
        raise DomainError(409, "already_started", "This candidate has already started; a new invitation is not needed.")
    for jt in db.execute(select(m.JoinToken).where(m.JoinToken.session_id == sess.id, m.JoinToken.used_at.is_(None))).scalars():
        jt.used_at = utcnow()
    tok = auth.new_join_token(db, sess.id, hours=a.invite_valid_hours)
    url = f"{get_settings().public_url}/login?join={tok}"
    send_invitation(db, inv, _template(db, ctx, body.template_id), _values(a, inv.candidate_name, url))
    db.commit()
    return {"email_status": inv.status, "email_error": inv.error, "join_url": url}


# ------------------------------------------------------------------ lifecycle

@router.post("/api/assessments/{aid}/duplicate")
def duplicate(aid: str, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    """Copies the configuration (not the candidates). Add candidates to the copy afterwards."""
    a = _own(db, ctx, aid)
    if a.is_synthetic:
        raise DomainError(409, "synthetic", "The synthetic demo cohort cannot be duplicated.")
    c = m.Assessment(org_id=a.org_id, challenge_version_id=a.challenge_version_id, title=f"{a.title} (copy)"[:200], provider=a.provider,
                     model_id=a.model_id, mode=a.mode, token_budget=a.token_budget, time_limit_s=a.time_limit_s,
                     warn_thresholds=a.warn_thresholds, created_by=ctx.user.id, pass_mark=a.pass_mark, difficulty=a.difficulty,
                     skill_tags=a.skill_tags, proctoring=a.proctoring, invite_valid_hours=a.invite_valid_hours, languages=a.languages, prompt_limit=a.prompt_limit, token_target=a.token_target,
                     problem_version_ids=a.problem_version_ids, scoring=a.scoring, deadline_at=a.deadline_at)
    db.add(c)
    db.commit()
    return {"id": c.id, "title": c.title}


@router.post("/api/assessments/{aid}/archive")
def archive(aid: str, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    """Toggle. Archived assessments accept no new starts; sessions already in progress continue."""
    a = _own(db, ctx, aid)
    a.archived_at = None if a.archived_at else utcnow()
    db.commit()
    return {"archived": a.archived_at is not None}


@router.delete("/api/assessments/{aid}")
def delete(aid: str, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    """Only assessments in which nobody has started can be deleted; anything with evidence must be archived instead."""
    a = _own(db, ctx, aid)
    ss = db.execute(select(m.Session).where(m.Session.assessment_id == a.id)).scalars().all()
    if a.is_synthetic or any(s.status != "READY" for s in ss):
        raise DomainError(409, "has_evidence", "Candidates have started this assessment, so it cannot be deleted. Archive it instead.")
    for s in ss:
        for model in (m.Invitation, m.JoinToken):
            for row in db.execute(select(model).where(model.session_id == s.id)).scalars():
                db.delete(row)
        db.flush()
        db.delete(s)
    db.flush()
    db.delete(a)
    db.commit()
    return {"deleted": True}


@router.get("/api/challenge-versions/{vid}/preview")
def preview(vid: str, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    """Exactly what a candidate is given: statement, starter code and PUBLIC tests only."""
    cv = db.get(m.ChallengeVersion, vid)
    if cv is None or (cv.challenge.org_id != ctx.user.org_id and not (cv.challenge.shared and cv.status == "PUBLISHED")):
        raise DomainError(404, "not_found", "Challenge version not found.")
    return {"title": cv.challenge.title, "version": cv.version, "status": cv.status, "language": cv.language, "statement_md": cv.statement_md,
            "starter_code": cv.starter_code, "time_limit_s": cv.time_limit_s,
            "public_tests": [{"suite": t.suite, "key": t.key, "name": t.name, "input": t.input, "expected": t.expected}
                             for t in cv.tests if t.visibility == "PUBLIC"],
            "hidden_counts": {su: sum(1 for t in cv.tests if t.suite == su and t.visibility == "HIDDEN") for su in ("BUILD", "DEBUG")}}


# ------------------------------------------------------------------ email templates

class TemplateIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    subject: str = Field(min_length=3, max_length=300)
    body: str = Field(min_length=10, max_length=10000)
    support_contact: str = Field(default="", max_length=200)
    footer: str = Field(default="", max_length=2000)


def _tview(t: m.EmailTemplate) -> dict:
    return {"id": t.id, "name": t.name, "subject": t.subject, "body": t.body, "support_contact": t.support_contact, "footer": t.footer,
            "is_default": t.is_default, "updated_at": t.updated_at.isoformat()}


@router.get("/api/email-templates")
def templates(ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    mailer.ensure_default(db, ctx.user.org_id)
    db.commit()
    ts = db.execute(select(m.EmailTemplate).where(m.EmailTemplate.org_id == ctx.user.org_id).order_by(m.EmailTemplate.is_default.desc(), m.EmailTemplate.name)).scalars()
    return {"templates": [_tview(t) for t in ts], "placeholders": mailer.PLACEHOLDERS, "provider": mailer.provider_status()}


@router.post("/api/email-templates")
def create_template(body: TemplateIn, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    t = m.EmailTemplate(org_id=ctx.user.org_id, **body.model_dump())
    db.add(t)
    db.commit()
    return _tview(t)


@router.put("/api/email-templates/{tid}")
def update_template(tid: str, body: TemplateIn, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    t = _template(db, ctx, tid)
    for k, v in body.model_dump().items():
        setattr(t, k, v)
    t.updated_at = utcnow()
    db.commit()
    return _tview(t)


@router.delete("/api/email-templates/{tid}")
def delete_template(tid: str, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    t = _template(db, ctx, tid)
    if t.is_default:
        raise DomainError(409, "default_template", "The default template can be edited but not deleted.")
    db.delete(t)
    db.commit()
    return {"deleted": True}


@router.post("/api/email-templates/preview")
def preview_template(body: TemplateIn, ctx: Ctx = Depends(role("ADMIN"))):
    sample = {"candidate_name": "Priya Sharma", "assessment_name": "Backend Engineer Assessment", "assessment_duration": "45 minutes",
              "assessment_link": f"{get_settings().public_url}/login?join=SAMPLE-LINK", "assessment_deadline": "30 Nov 2026, 18:00 UTC"}
    return mailer.render(body.model_dump(), sample)


# ------------------------------------------------------------------ dashboard

def dashboard_stats(db, org_id: str) -> dict:
    asms = db.execute(select(m.Assessment).where(m.Assessment.org_id == org_id, m.Assessment.is_synthetic.is_(False))).scalars().all()
    by_id = {a.id: a for a in asms}
    ss = db.execute(select(m.Session).where(m.Session.assessment_id.in_(list(by_id) or [""]), m.Session.mode != "SYNTHETIC")).scalars().all()
    cards = dict(db.execute(select(m.Scorecard.session_id, m.Scorecard.total).where(m.Scorecard.is_current, m.Scorecard.session_id.in_([s.id for s in ss] or [""]))).all())
    started = [s for s in ss if s.status != "READY"]
    done = [s for s in ss if s.id in cards]
    passed = sum(1 for s in done if cards[s.id] >= by_id[s.assessment_id].pass_mark)
    return {"assessments_total": len(asms), "assessments_active": sum(1 for a in asms if a.archived_at is None),
            "candidates_invited": len(ss), "candidates_started": len(started), "candidates_scored": len(done),
            "completion_rate": round(100 * len(done) / len(started), 1) if started else None,
            "passed": passed, "failed": len(done) - passed, "average_score": round(sum(cards.values()) / len(cards), 1) if cards else None,
            "note": "Excludes synthetic sample attempts. Pass/fail uses each assessment's pass mark."}


# ------------------------------------------------------------------ camera evidence

MAX_SNAPSHOT_CHARS = 160_000          # a 320 px JPEG is ~15-30 KB; this leaves room but rejects video-sized uploads
MAX_SNAPSHOTS_PER_SESSION = 400


class SnapshotIn(BaseModel):
    kind: str = Field(pattern="^(periodic|event)$")
    event_type: str | None = Field(default=None, pattern="^(phone_detected|multiple_faces|face_missing|looking_away|looking_down|voice_detected|background_noise|device_detected|camera_off|eyes_off_screen|head_turning|lip_movement)$")
    image: str = Field(min_length=100, max_length=MAX_SNAPSHOT_CHARS)
    meta: dict = Field(default_factory=dict)


@router.post("/api/sessions/{sid}/proctor/snapshot")
def proctor_snapshot(sid: str, body: SnapshotIn, ctx: Ctx = Depends(role("CANDIDATE")), db=Depends(get_db)):
    """A single still frame, only for monitored assessments with the camera enabled and only while the attempt is open."""
    sess = auth.authorize_session(db, ctx, sid)
    p = sess.proctoring or {}
    if not (p.get("enabled") and p.get("webcam")):
        raise DomainError(409, "not_monitored", "This assessment does not use the camera.")
    if sess.status not in ("ACTIVE", "TRANSITIONING"):
        raise DomainError(409, "not_active", "The attempt is not open.")
    if not body.image.startswith("data:image/jpeg;base64,"):
        raise DomainError(422, "bad_image", "Only JPEG frames are accepted.")
    auth.rate_limit(db, f"snap:{sid}", 30, 60)
    n = db.execute(select(func.count()).select_from(m.ProctorSnapshot).where(m.ProctorSnapshot.session_id == sid)).scalar()
    if n >= MAX_SNAPSHOTS_PER_SESSION:
        return {"ok": False, "stored": False, "reason": "snapshot limit reached"}
    meta = {k: v for k, v in body.meta.items() if k in ("faces", "phone", "yaw", "pitch", "direction", "brightness", "seconds", "device", "level")
            and isinstance(v, (int, float, str)) and len(str(v)) < 40}
    snap = m.ProctorSnapshot(session_id=sid, kind=body.kind, event_type=body.event_type, meta=meta)
    st = objectstore.store()
    if st is None:
        snap.image = body.image
    else:
        try:
            data = base64.b64decode(body.image.split(",", 1)[1], validate=True)
        except (ValueError, binascii.Error):
            raise DomainError(422, "bad_image", "The frame could not be read.")
        if not data.startswith(b"\xff\xd8"):
            raise DomainError(422, "bad_image", "Only JPEG frames are accepted.")
        db.add(snap)
        db.flush()   # assigns the id used in the key
        a = db.get(m.Assessment, sess.assessment_id)
        snap.object_key = f"proctor/{a.org_id}/{sess.assessment_id}/{sid}/{snap.id}.jpg"
        snap.size_bytes, snap.sha256 = len(data), hashlib.sha256(data).hexdigest()
        try:
            st.put(snap.object_key, data, "image/jpeg")
        except objectstore.StoreError:
            db.rollback()
            raise DomainError(503, "store_unavailable", "The photo could not be stored. It will be retried.")
    db.add(snap)
    db.commit()
    return {"ok": True, "stored": True, "id": snap.id}


@router.get("/api/review/sessions/{sid}/proctor")
def proctor_evidence(sid: str, ctx: Ctx = Depends(role("ADMIN", "EVALUATOR")), db=Depends(get_db)):
    sess = auth.authorize_session(db, ctx, sid)
    snaps = db.execute(select(m.ProctorSnapshot).where(m.ProctorSnapshot.session_id == sid).order_by(m.ProctorSnapshot.created_at)).scalars().all()
    events = db.execute(select(m.IntegrityEvent).where(m.IntegrityEvent.session_id == sid).order_by(m.IntegrityEvent.created_at)).scalars().all()
    counts: dict = {}
    for e in events:
        counts[e.type] = counts.get(e.type, 0) + 1
    from . import idcheck, identity
    return {"proctoring": sess.proctoring or {}, "id_check": idcheck.evidence(sess), "identity": {"name": sess.identity_name, "photo": identity.photo_src(sess.identity_photo),
                                                              "face_enrolled": bool(sess.identity_embedding), "liveness": sess.identity_liveness,
                                                              "last_check": sess.last_identity_check_at.isoformat() if sess.last_identity_check_at else None},
            "counts": counts, "counted_types": sorted(VIOLATION_TYPES), "review_only_types": sorted(REVIEW_ONLY_TYPES),
            "violations": violation_count(db, sess),
            "severity": guard.summarise([e.type for e in events]),
            "events": [{"type": e.type, "meta": e.meta, "at": e.created_at.isoformat(),
                        "severity": None if e.type in guard.NOT_SIGNALS else guard.severity_of(e.type)} for e in events],
            "snapshots": [{"id": s.id, "kind": s.kind, "event_type": s.event_type, "image": _still_src(s), "meta": s.meta,
                           "at": s.created_at.isoformat()} for s in snaps]}


def _still_src(s: m.ProctorSnapshot) -> str | None:
    """A legacy inline image, or a short-lived signed link to the private object (never a public URL)."""
    if s.object_key:
        st = objectstore.store()
        return st.url(s.object_key, get_settings().signed_url_ttl_s) if st else None
    return s.image


@router.get("/api/evidence/{key:path}")
def evidence_object(key: str, exp: int, sig: str):
    """Serves an object from the development 'local' store when the signed link is valid and unexpired."""
    st = objectstore.store()
    if not isinstance(st, objectstore.LocalStore):
        raise DomainError(404, "not_found", "Not found.")
    data = st.read_signed(key, exp, sig)
    if data is None:
        raise DomainError(403, "link_expired", "This image link has expired. Reopen the review page.")
    return Response(content=data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=60"})


# ------------------------------------------------------------------ evidence clips
CLIP_MAX = 10                       # per attempt
CLIP_TYPES = {"phone_detected", "multiple_faces", "voice_detected", "face_missing", "identity_mismatch", "background_noise", "head_turning", "lip_movement"}


class ClipIn(BaseModel):
    video: str = Field(max_length=3_000_000)            # data:video/webm;base64,...  (about 5-17 s at 360p)
    event_type: str = Field(max_length=40)
    seconds: int = Field(ge=1, le=60)


@router.post("/api/sessions/{sid}/proctor/clip")
def upload_clip(sid: str, body: ClipIn, ctx: Ctx = Depends(role("CANDIDATE")), db=Depends(get_db)):
    """A short camera clip around a high-severity signal (only when the assessment saves clips). The browser keeps
    a rolling ~12 s recording in memory and uploads it only when such a signal fires; nothing else is uploaded."""
    import base64
    import binascii
    import hashlib
    sess = auth.authorize_session(db, ctx, sid)
    p = sess.proctoring or {}
    if not (p.get("enabled") and p.get("webcam") and p.get("evidence_clips")):
        raise DomainError(409, "clips_off", "This assessment does not save video clips.")
    if body.event_type not in CLIP_TYPES:
        raise DomainError(422, "bad_type", "Clips are only saved for high-severity signals.")
    if not body.video.startswith("data:video/webm"):
        raise DomainError(422, "bad_video", "Only WebM clips are accepted.")
    n = db.execute(select(func.count()).select_from(m.ProctorSnapshot).where(m.ProctorSnapshot.session_id == sid, m.ProctorSnapshot.kind == "clip")).scalar()
    if n >= CLIP_MAX:
        return {"saved": False, "reason": "limit"}
    try:
        data = base64.b64decode(body.video.split(",", 1)[1], validate=True)
    except (ValueError, binascii.Error, IndexError) as e:
        raise DomainError(422, "bad_video", "The clip could not be read.") from e
    if not data.startswith(b"\x1a\x45\xdf\xa3"):          # the WebM/Matroska signature
        raise DomainError(422, "bad_video", "Only WebM clips are accepted.")
    snap = m.ProctorSnapshot(session_id=sid, kind="clip", event_type=body.event_type, meta={"seconds": body.seconds, "audio": bool(p.get("microphone"))})
    st = objectstore.store()
    db.add(snap)
    db.flush()
    if st is None:
        snap.image = body.video
    else:
        a = db.get(m.Assessment, sess.assessment_id)
        snap.object_key = f"proctor/{a.org_id}/{sess.assessment_id}/{sid}/{snap.id}.webm"
        snap.size_bytes, snap.sha256 = len(data), hashlib.sha256(data).hexdigest()
        try:
            st.put(snap.object_key, data, "video/webm")
        except objectstore.StoreError as e:
            db.rollback()
            raise DomainError(503, "store_unavailable", "The clip could not be stored.") from e
    integrity(db, sid, "evidence_clip", {"for": body.event_type, "seconds": body.seconds, "snapshot_id": snap.id})
    db.commit()
    return {"saved": True, "id": snap.id}
