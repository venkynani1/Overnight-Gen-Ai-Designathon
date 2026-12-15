"""Live checks and proctor alerts.

Live check: the proctor (an admin or evaluator of the company) joins a running attempt and sees the candidate's camera
and shared screen and hears the microphone; the candidate sees and hears the proctor. Media goes browser to browser
(WebRTC), relayed through Cloudflare TURN when a direct path is blocked; nothing is recorded. This server only passes
the connection set-up messages, which both browsers poll for. With evidence, the proctor can stop the attempt with a
note: every problem is submitted as it stands and the note goes to the evaluator.

Alerts: when an attempt's risk turns high, the person who created the assessment gets an in-app alert and an email
(at most once per attempt every 15 minutes).
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import os
from datetime import timedelta
from types import SimpleNamespace

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select

from . import auth, objectstore, service
from . import models as m
from .auth import Ctx, current, role
from .db import get_db
from .events import emit, integrity
from .service import DomainError

router = APIRouter()
SIGNAL_KINDS = ("offer", "answer", "ice", "message", "bye", "state")
ALERT_EVERY = timedelta(minutes=15)


# ------------------------------------------------------------------ network relay (Cloudflare TURN)

def ice_servers() -> dict:
    """Short-lived TURN credentials when TURN_KEY_ID and TURN_KEY_API_TOKEN are set; otherwise public STUN only, which
    connects most home and office networks but not the strictest corporate ones."""
    key, token = os.environ.get("TURN_KEY_ID"), os.environ.get("TURN_KEY_API_TOKEN")
    stun = {"urls": ["stun:stun.cloudflare.com:3478"]}
    if not (key and token):
        return {"iceServers": [stun], "relay": False}
    try:
        r = httpx.post(f"https://rtc.live.cloudflare.com/v1/turn/keys/{key}/credentials/generate-ice-servers", timeout=8,
                       headers={"Authorization": f"Bearer {token}"}, json={"ttl": 7200})
        servers = r.json().get("iceServers") if r.status_code in (200, 201) else None
    except (httpx.HTTPError, ValueError):
        servers = None
    if not servers:
        return {"iceServers": [stun], "relay": False, "warning": "The relay service did not answer; trying a direct connection."}
    servers = servers if isinstance(servers, list) else [servers]
    return {"iceServers": [stun] + servers, "relay": True}


# ------------------------------------------------------------------ calls

def _staff_session(db, ctx: Ctx, sid: str) -> m.Session:
    sess = auth.authorize_session(db, ctx, sid)
    return sess


def _call(db, ctx: Ctx, cid: str, lock: bool = False) -> tuple[m.LiveCall, str]:
    q = select(m.LiveCall).where(m.LiveCall.id == cid)
    call = db.execute(q.with_for_update() if lock else q).scalar_one_or_none()
    if call is None:
        raise DomainError(404, "not_found", "Live check not found.")
    auth.authorize_session(db, ctx, call.session_id)   # same company, or the candidate's own attempt
    return call, ("candidate" if ctx.user.role == "CANDIDATE" else "admin")


def _view(call: m.LiveCall | None, ice: dict | None = None) -> dict | None:
    if call is None:
        return None
    return {"id": call.id, "session_id": call.session_id, "status": call.status, "created_at": call.created_at.isoformat(),
            **({"ice": ice} if ice else {})}


def _end_open(db, sid: str, why: str):
    for c in db.execute(select(m.LiveCall).where(m.LiveCall.session_id == sid, m.LiveCall.status != "ENDED")).scalars():
        c.status, c.ended_at = "ENDED", m.now()
        c.note = c.note or why


@router.post("/api/review/sessions/{sid}/live-call")
def start_call(sid: str, ctx: Ctx = Depends(role("ADMIN", "EVALUATOR")), db=Depends(get_db)):
    sess = _staff_session(db, ctx, sid)
    p = sess.proctoring or {}
    if not (p.get("enabled") and p.get("webcam")):
        raise DomainError(409, "not_monitored", "Live checks need an assessment with the camera turned on.")
    if sess.status not in ("ACTIVE", "TRANSITIONING", "INTERRUPTED"):
        raise DomainError(409, "not_active", "This attempt is not in progress.")
    auth.rate_limit(db, f"live-call:{ctx.user.id}", 30, 600)
    _end_open(db, sid, "replaced by a new live check")
    call = m.LiveCall(session_id=sid, admin_id=ctx.user.id)
    db.add(call)
    integrity(db, sid, "live_check_started", {"by": ctx.user.display_name[:40] if getattr(ctx.user, "display_name", None) else "proctor"})
    emit(db, sid, "live.requested", {})
    db.commit()
    return _view(call, ice_servers())


@router.get("/api/sessions/{sid}/live-call")
def my_call(sid: str, ctx: Ctx = Depends(role("CANDIDATE")), db=Depends(get_db)):
    """The candidate's page asks every few seconds whether a proctor has joined."""
    auth.authorize_session(db, ctx, sid)
    call = db.execute(select(m.LiveCall).where(m.LiveCall.session_id == sid, m.LiveCall.status != "ENDED")
                      .order_by(m.LiveCall.created_at.desc())).scalars().first()
    if call and m.now() - call.created_at > timedelta(hours=2):
        call = None
    return {"call": _view(call, ice_servers() if call else None)}


class SignalIn(BaseModel):
    kind: str = Field(pattern="^(" + "|".join(SIGNAL_KINDS) + ")$")
    payload: dict = Field(default_factory=dict)


@router.post("/api/live-calls/{cid}/signals")
def send_signal(cid: str, body: SignalIn, ctx: Ctx = Depends(current), db=Depends(get_db)):
    call, sender = _call(db, ctx, cid, lock=True)
    if call.status == "ENDED":
        raise DomainError(409, "ended", "This live check has ended.")
    if len(str(body.payload)) > 40_000:
        raise DomainError(413, "too_large", "Signal too large.")
    auth.rate_limit(db, f"live-sig:{cid}:{sender}", 400, 60)
    if body.kind == "message" and sender == "admin":
        body.payload = {"text": str(body.payload.get("text") or "")[:300]}
    call.signal_seq += 1
    db.add(m.LiveSignal(call_id=cid, seq=call.signal_seq, sender=sender, kind=body.kind, payload=body.payload))
    if body.kind == "answer":
        call.status = "ACTIVE"
    if body.kind == "bye":
        call.status, call.ended_at = "ENDED", m.now()
    db.commit()
    return {"seq": call.signal_seq, "status": call.status}


@router.get("/api/live-calls/{cid}/signals")
def read_signals(cid: str, after: int = 0, ctx: Ctx = Depends(current), db=Depends(get_db)):
    call, me = _call(db, ctx, cid)
    rows = db.execute(select(m.LiveSignal).where(m.LiveSignal.call_id == cid, m.LiveSignal.seq > after, m.LiveSignal.sender != me)
                      .order_by(m.LiveSignal.seq).limit(200)).scalars().all()
    sess = db.get(m.Session, call.session_id)
    return {"status": call.status, "attempt": sess.status, "signals": [{"seq": r.seq, "kind": r.kind, "payload": r.payload} for r in rows],
            "last": max([after] + [r.seq for r in rows])}


class EndIn(BaseModel):
    note: str | None = Field(default=None, max_length=1000)


@router.post("/api/live-calls/{cid}/end")
def end_call(cid: str, body: EndIn, ctx: Ctx = Depends(current), db=Depends(get_db)):
    call, me = _call(db, ctx, cid, lock=True)
    if call.status != "ENDED":
        call.status, call.ended_at = "ENDED", m.now()
        if me == "admin" and body.note:
            call.note = body.note.strip()[:1000]
            integrity(db, call.session_id, "live_check_note", {"note": call.note[:300]})
        call.signal_seq += 1
        db.add(m.LiveSignal(call_id=cid, seq=call.signal_seq, sender=me, kind="bye", payload={}))
    db.commit()
    return {"status": call.status}


class EvidenceIn(BaseModel):
    image: str = Field(max_length=1_500_000)
    label: str = Field(default="camera", pattern="^(camera|screen)$")
    note: str | None = Field(default=None, max_length=300)


@router.post("/api/live-calls/{cid}/evidence")
def save_evidence(cid: str, body: EvidenceIn, ctx: Ctx = Depends(role("ADMIN", "EVALUATOR")), db=Depends(get_db)):
    """A still the proctor takes from the candidate's camera or screen during a live check, kept with the attempt."""
    call, _ = _call(db, ctx, cid)
    if not body.image.startswith("data:image/jpeg;base64,"):
        raise DomainError(422, "bad_image", "Only JPEG frames are accepted.")
    try:
        data = base64.b64decode(body.image.split(",", 1)[1], validate=True)
    except (ValueError, binascii.Error) as e:
        raise DomainError(422, "bad_image", "The frame could not be read.") from e
    if not data.startswith(b"\xff\xd8"):
        raise DomainError(422, "bad_image", "Only JPEG frames are accepted.")
    auth.rate_limit(db, f"live-ev:{cid}", 40, 600)
    sess = db.get(m.Session, call.session_id)
    snap = m.ProctorSnapshot(session_id=sess.id, kind="event", event_type="live_evidence",
                             meta={"source": body.label, "call": cid[:12], **({"note": body.note.strip()[:300]} if body.note else {})})
    st = objectstore.store()
    if st is None:
        snap.image = body.image
    else:
        db.add(snap)
        db.flush()
        a = db.get(m.Assessment, sess.assessment_id)
        snap.object_key = f"proctor/{a.org_id}/{sess.assessment_id}/{sess.id}/{snap.id}.jpg"
        snap.size_bytes, snap.sha256 = len(data), hashlib.sha256(data).hexdigest()
        try:
            st.put(snap.object_key, data, "image/jpeg")
        except objectstore.StoreError as e:
            db.rollback()
            raise DomainError(503, "store_unavailable", "The photo could not be stored. Try again.") from e
    db.add(snap)
    integrity(db, sess.id, "live_evidence", {"source": body.label, "snapshot_id": snap.id, **({"note": body.note.strip()[:120]} if body.note else {})})
    db.commit()
    return {"id": snap.id}


class StopIn(BaseModel):
    note: str = Field(min_length=10, max_length=1000)
    call_id: str | None = None


@router.post("/api/review/sessions/{sid}/stop")
def stop_attempt(sid: str, body: StopIn, ctx: Ctx = Depends(role("ADMIN", "EVALUATOR")), db=Depends(get_db)):
    """The proctor ends the attempt: every problem is submitted as it stands, marked as stopped, with the note."""
    from .tasks import enqueue
    sess = _staff_session(db, ctx, sid)
    sess = service.lock_session(db, sid)
    if sess.status not in ("ACTIVE", "TRANSITIONING", "INTERRUPTED"):
        raise DomainError(409, "not_active", "This attempt has already ended.")
    note = body.note.strip()
    done = service.finish_group(db, sess, "stopped_by_proctor")
    for x in service.group_sessions(db, sess) if sess.group_id else [sess]:
        x.interruption_note = "Stopped by the proctor during a live check."
    integrity(db, sid, "stopped_by_proctor", {"note": note[:300], "by": (getattr(ctx.user, "display_name", None) or "proctor")[:40]})
    emit(db, sid, "attempt.stopped", {})
    _end_open(db, sid, "attempt stopped")
    db.commit()
    for x in done:
        enqueue("finalize", x)
    return {"status": "SUBMITTED", "stopped": len(done)}


# ------------------------------------------------------------------ alerts

def _email(to: str, subject: str, text: str):
    """Best effort; an alert is never lost because email failed (it is also in the app)."""
    from . import mailer
    inv = SimpleNamespace(email=to, status=None, error=None, provider=None, provider_message_id=None, sent_at=None, attempts=0)
    html = "<p>" + text.replace("&", "&amp;").replace("<", "&lt;").replace("\n", "<br>") + "</p>"
    try:
        mailer.send(inv, {"subject": subject, "text": text, "html": html})
    except Exception:   # noqa: BLE001 - mail is a convenience here
        pass


def maybe_alert(db, sid: str, background: BackgroundTasks | None = None) -> bool:
    """After a new signal: when the attempt's risk is high, tell the assessment's creator (in the app and by email)."""
    from .config import get_settings
    from .integrity_guard import session_risk
    sess = db.get(m.Session, sid)
    if sess is None or sess.status not in ("ACTIVE", "TRANSITIONING", "INTERRUPTED"):
        return False
    db.refresh(sess)
    r = session_risk(sess)
    if r["risk_level"] != "high":
        return False
    a = db.get(m.Assessment, sess.assessment_id)
    if not a or not a.created_by:
        return False
    recent = db.execute(select(m.Alert.id).where(m.Alert.session_id == sid, m.Alert.user_id == a.created_by,
                                                 m.Alert.created_at > m.now() - ALERT_EVERY)).first()
    if recent:
        return False
    cand = db.get(m.User, sess.candidate_id)
    who = (sess.identity_name or (cand.display_name if cand else None) or (cand.email if cand else "A candidate"))
    latest = db.execute(select(m.IntegrityEvent.type).where(m.IntegrityEvent.session_id == sid).order_by(m.IntegrityEvent.created_at.desc()).limit(3)).scalars().all()
    title = f"High risk: {who} in {a.title}"[:200]
    body = (f"{who}'s attempt reached high risk ({r['high']} high-severity signals, risk score {r['risk_score']}). "
            f"Latest signals: {', '.join(x.replace('_', ' ') for x in latest)}. Open the live view to join a live check, or stop the attempt with a note.")
    db.add(m.Alert(org_id=a.org_id, user_id=a.created_by, session_id=sid, assessment_id=a.id, kind="high_risk", title=title, body=body))
    db.commit()
    admin = db.get(m.User, a.created_by)
    if admin and admin.email:
        link = f"{get_settings().public_url.rstrip('/')}/admin/live?assessment={a.id}"
        text = body + (f"\n\nLive view: {link}" if link else "")
        if background is not None:
            background.add_task(_email, admin.email, title, text)
        else:
            _email(admin.email, title, text)
    return True


@router.get("/api/alerts")
def my_alerts(ctx: Ctx = Depends(role("ADMIN", "EVALUATOR", "SUPER_ADMIN")), db=Depends(get_db)):
    rows = db.execute(select(m.Alert).where(m.Alert.user_id == ctx.user.id).order_by(m.Alert.created_at.desc()).limit(30)).scalars().all()
    return {"unread": sum(1 for x in rows if x.read_at is None),
            "alerts": [{"id": x.id, "kind": x.kind, "title": x.title, "body": x.body, "session_id": x.session_id, "assessment_id": x.assessment_id,
                        "read": x.read_at is not None, "created_at": x.created_at.isoformat()} for x in rows]}


class ReadIn(BaseModel):
    ids: list[str] = Field(default_factory=list, max_length=100)


@router.post("/api/alerts/read")
def read_alerts(body: ReadIn, ctx: Ctx = Depends(role("ADMIN", "EVALUATOR", "SUPER_ADMIN")), db=Depends(get_db)):
    q = select(m.Alert).where(m.Alert.user_id == ctx.user.id, m.Alert.read_at.is_(None))
    if body.ids:
        q = q.where(m.Alert.id.in_(body.ids))
    n = 0
    for x in db.execute(q).scalars():
        x.read_at, n = m.now(), n + 1
    db.commit()
    return {"read": n}
