"""Privacy operations: invitation unsubscribe and automatic deletion of proctoring images after the retention period."""
from __future__ import annotations

import base64
import hmac
import time
from datetime import timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from . import mailer
from . import models as m
from .auth import Ctx, role
from .db import get_db
from .service import DomainError, utcnow

router = APIRouter()


class OptOutIn(BaseModel):
    e: str = Field(min_length=2, max_length=400)
    t: str = Field(min_length=8, max_length=64)
    subscribe: bool = False


def _email(body: OptOutIn) -> str:
    try:
        email = base64.urlsafe_b64decode(body.e + "=" * (-len(body.e) % 4)).decode()
    except (ValueError, UnicodeDecodeError):
        raise DomainError(422, "bad_link", "This unsubscribe link is not valid.")
    if "@" not in email or not hmac.compare_digest(mailer.optout_token(email), body.t):
        raise DomainError(422, "bad_link", "This unsubscribe link is not valid.")
    return email


@router.post("/api/email/opt-out")
def opt_out(body: OptOutIn, db=Depends(get_db)):
    """Public (the signed link is the proof). Unsubscribing stops invitation emails from every company on HexaIQ;
    an assessment link someone already has keeps working."""
    email = _email(body)
    row = db.get(m.EmailOptOut, mailer.email_hash(email))
    if body.subscribe:
        if row is not None:
            db.delete(row)
    elif row is None:
        db.add(m.EmailOptOut(email_hash=mailer.email_hash(email)))
    db.commit()
    masked = email[0] + "•••" + email[email.index("@"):]
    return {"email": masked, "unsubscribed": not body.subscribe}


# ------------------------------------------------------------------ retention

_last_run = 0.0


def purge(db) -> dict:
    """Delete proctoring stills and identity photos of attempts that finished more than the assessment's retention
    period ago (90 days by default), and sign-in sessions that expired over a day ago. Scores, prompts and code stay
    with the hiring company until it deletes the assessment."""
    now = utcnow()
    photos = stills = 0
    rows = db.execute(select(m.Session, m.Assessment.retention_days).join(m.Assessment, m.Assessment.id == m.Session.assessment_id)
                      .where(m.Session.started_at.is_not(None))).all()
    for s, days in rows:
        ended = s.submitted_at or (s.started_at + timedelta(seconds=(s.time_limit_s or 0) + 86400))
        if ended > now - timedelta(days=days or 90):
            continue
        if s.identity_photo:
            if s.identity_photo.startswith("obj:"):
                from . import objectstore
                st = objectstore.store()
                if st is not None:
                    st.delete(s.identity_photo[4:])
            s.identity_photo = None
            photos += 1
        s.identity_embedding = None   # the face descriptor goes with the photo
        _delete_objects(db, [s.id])
        if s.id_image or s.id_check:   # the masked ID photo and the ID check details go too
            s.id_image, s.id_check = None, None
            photos += 1
        stills += db.execute(delete(m.ProctorSnapshot).where(m.ProctorSnapshot.session_id == s.id)).rowcount or 0
    signins = db.execute(delete(m.AuthSession).where(m.AuthSession.expires_at < now - timedelta(days=1))).rowcount or 0
    db.commit()
    return {"identity_photos_deleted": photos, "camera_stills_deleted": stills, "expired_signins_deleted": signins}


def purge_now_and_then(db) -> None:
    """Called from busy admin pages: runs the retention clean-up at most once an hour per server instance."""
    global _last_run
    if time.time() - _last_run < 3600:
        return
    _last_run = time.time()
    try:
        purge(db)
    except Exception:   # never break the page that triggered it
        db.rollback()


@router.post("/api/admin/privacy/purge")
def run_purge(ctx: Ctx = Depends(role("SUPER_ADMIN")), db=Depends(get_db)):
    return purge(db)


# ------------------------------------------------------------------ candidate data requests (access and erasure)

class DataRequestIn(BaseModel):
    email: str = Field(min_length=3, max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    kind: str = Field(pattern="^(export|erase)$")
    note: str = Field(default="", max_length=1000)


def _mask(email: str) -> str:
    local, _, dom = email.partition("@")
    return (local[:1] + "•••" + local[-1:] if len(local) > 2 else local[:1] + "•••") + "@" + dom


def _candidate_sessions(db, org_id: str, email: str) -> tuple[m.User | None, list[m.Session]]:
    u = db.execute(select(m.User).where(m.User.email == email.strip().lower())).scalar_one_or_none()
    if u is None or u.role != "CANDIDATE":
        return u, []
    ss = db.execute(select(m.Session).join(m.Assessment, m.Assessment.id == m.Session.assessment_id)
                    .where(m.Session.candidate_id == u.id, m.Assessment.org_id == org_id).order_by(m.Session.created_at)).scalars().all()
    return u, list(ss)


def export_candidate(db, org_id: str, email: str) -> dict:
    """Everything this company holds about one candidate, as a portable document."""
    u, ss = _candidate_sessions(db, org_id, email)
    if not ss:
        return {"candidate": None, "attempts": []}
    out = []
    for s in ss:
        a = db.get(m.Assessment, s.assessment_id)
        cv = db.get(m.ChallengeVersion, s.challenge_version_id)
        prompts = db.execute(select(m.PromptMessage).where(m.PromptMessage.session_id == s.id).order_by(m.PromptMessage.ordinal)).scalars().all()
        snaps = db.execute(select(m.CodeSnapshot).where(m.CodeSnapshot.session_id == s.id).order_by(m.CodeSnapshot.revision)).scalars().all()
        events = db.execute(select(m.SessionEvent).where(m.SessionEvent.session_id == s.id).order_by(m.SessionEvent.seq)).scalars().all()
        card = db.execute(select(m.Scorecard).where(m.Scorecard.session_id == s.id, m.Scorecard.is_current)).scalar_one_or_none()
        stills = db.execute(select(m.ProctorSnapshot).where(m.ProctorSnapshot.session_id == s.id)).scalars().all()
        out.append({
            "assessment": a.title, "problem": cv.challenge.title, "attempt": s.attempt, "status": s.status, "stage": s.stage,
            "language": s.language, "started_at": s.started_at.isoformat() if s.started_at else None,
            "submitted_at": s.submitted_at.isoformat() if s.submitted_at else None, "decision": s.decision,
            "prompts": [{"role": p.role, "stage": p.stage, "kind": p.kind, "text": p.text, "at": p.created_at.isoformat()} for p in prompts],
            "code_versions": [{"revision": c.revision, "code": c.content, "origin": c.origin, "stage": c.stage, "at": c.created_at.isoformat()} for c in snaps],
            "events": [{"type": e.type, "at": e.created_at.isoformat()} for e in events],
            "score": None if card is None else {"total": round(card.total, 2), "status": card.status,
                                                "criteria": [{"component": c.component, "dimension": c.dimension, "points": round(c.points, 2),
                                                              "max": round(c.max_points, 2), "rationale": c.rationale} for c in card.criteria]},
            "identity_photo_held": bool(s.identity_photo), "camera_stills_held": len(stills),
        })
    return {"candidate": {"name": u.display_name, "email": u.email}, "attempts": out,
            "note": "Camera stills and identity photos are not included in this file; their number is listed per attempt and they can be shown on request."}


def delete_tree(db, root: str, root_ids: set[str]) -> dict[str, set]:
    """Delete these rows and every row that hangs off them (children first). Returns the ids removed per table."""
    from .db import Base
    ids = {root: set(root_ids)}
    tables = Base.metadata.sorted_tables
    keyless = []   # child tables without an id column: deleted by their link
    for t in tables:   # parent → child: collect every row that depends on the rows already collected
        if t.name == root:
            continue
        for fk in t.foreign_keys:
            parent = fk.column.table.name
            if parent in ids and ids[parent] and parent != t.name:
                if "id" not in t.c:
                    keyless.append((t, fk.parent, parent))
                    continue
                rows = db.execute(select(t.c.id).where(fk.parent.in_(ids[parent]))).scalars().all()
                if rows:
                    ids.setdefault(t.name, set()).update(rows)
    for t, col, parent in keyless:
        db.execute(delete(t).where(col.in_(ids[parent])))
    for t in reversed(tables):
        if t.name in ids and ids[t.name]:
            db.execute(delete(t).where(t.c.id.in_(ids[t.name])))
    return ids


def _delete_objects(db, session_ids: list[str]) -> int:
    """Removes stored still images from the object store. A failure stops the deletion so no row loses its key
    while the object still exists."""
    from . import objectstore
    keys = list(db.execute(select(m.ProctorSnapshot.object_key).where(m.ProctorSnapshot.session_id.in_(session_ids),
                                                                     m.ProctorSnapshot.object_key.is_not(None))).scalars().all())
    keys += [p[4:] for p in db.execute(select(m.Session.identity_photo).where(m.Session.id.in_(session_ids),
                                                                              m.Session.identity_photo.like("obj:%"))).scalars().all()]
    keys += [p[4:] for p in db.execute(select(m.Session.id_image).where(m.Session.id.in_(session_ids),
                                                                        m.Session.id_image.like("obj:%"))).scalars().all()]
    st = objectstore.store() if keys else None
    for k in keys:
        if st is not None:
            st.delete(k)
    return len(keys)


def erase_candidate(db, org_id: str, email: str) -> dict:
    """Delete every record this company holds about one candidate: attempts, prompts, code, runs, scores, events,
    stills, invitations and links. The person's sign-in account is removed too unless another company also invited them."""
    u, ss = _candidate_sessions(db, org_id, email)
    if not ss:
        return {"attempts_deleted": 0, "account_deleted": False}
    _delete_objects(db, [s.id for s in ss])   # the bucket copies first, then the rows that point at them
    ids = delete_tree(db, "sessions", {s.id for s in ss})
    others = db.execute(select(m.Session.id).where(m.Session.candidate_id == u.id)).first()
    account = False
    if others is None:
        db.execute(delete(m.AuthSession).where(m.AuthSession.user_id == u.id))
        db.delete(u)
        account = True
    return {"attempts_deleted": len(ids["sessions"]), "records_deleted": sum(len(v) for v in ids.values()), "account_deleted": account}


@router.post("/api/admin/privacy/requests")
def data_request(body: DataRequestIn, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    email = body.email.strip().lower()
    if body.kind == "export":
        data = export_candidate(db, ctx.user.org_id, email)
        result = {"attempts": len(data["attempts"])}
    else:
        data = None
        result = erase_candidate(db, ctx.user.org_id, email)
    req = m.DataRequest(org_id=ctx.user.org_id, email_masked=_mask(email), email_hash=mailer.email_hash(email), kind=body.kind.upper(),
                        status="DONE" if (result.get("attempts") or result.get("attempts_deleted")) else "NO_DATA",
                        result=result, note=body.note or None, handled_by=ctx.user.email)
    db.add(req)
    db.commit()
    return {"id": req.id, "status": req.status, "result": result, "data": data}


@router.get("/api/admin/privacy/requests")
def data_requests(ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    rows = db.execute(select(m.DataRequest).where(m.DataRequest.org_id == ctx.user.org_id).order_by(m.DataRequest.created_at.desc())).scalars().all()
    return [{"id": r.id, "email": r.email_masked, "kind": r.kind, "status": r.status, "result": r.result, "note": r.note,
             "by": r.handled_by, "at": r.created_at.isoformat()} for r in rows]
