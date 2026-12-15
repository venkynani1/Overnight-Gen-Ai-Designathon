"""Phone check-in (like Pearson VUE's mobile check-in).

Before starting, the candidate scans a QR code on the laptop. Their phone opens a page (no app, no login: the link
carries a one-attempt token, valid 20 minutes) that:
  1. photographs a government ID with the rear camera and reads it ON THE PHONE (the same reader as the laptop check:
     only a copy with the numbers hidden is sent), and
  2. takes a room scan: front, left, right and behind the candidate, and the desk. Each photo is checked on the phone
     for people and electronics; a photo with a person or a phone in it must be retaken.
The laptop follows along and unlocks "Start" when the check-in is complete. The photos are kept with the attempt as
evidence for the reviewer and the proctor.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from . import auth, objectstore
from . import models as m
from .auth import Ctx, role
from .config import get_settings
from .db import get_db
from .events import integrity
from .idcheck import IdCheckIn
from .service import DomainError

router = APIRouter()
ROOM = ["room_front", "room_left", "room_right", "room_behind", "desk"]
LABEL = {"room_front": "In front of you", "room_left": "Your left", "room_right": "Your right", "room_behind": "Behind you", "desk": "Your desk"}
VALID = timedelta(minutes=20)


def required(p: dict) -> dict:
    """What the phone must capture for this assessment."""
    return {"id": bool(p.get("id_check")), "room": bool(p.get("room_scan"))}


def _view(c: m.MobileCheckin | None, p: dict, with_id: bool = False) -> dict | None:
    if c is None:
        return None
    need = required(p)
    room_done = all(k in (c.photos or {}) and c.photos[k].get("ok") for k in ROOM) if need["room"] else True
    return {"status": c.status, "expires_at": c.expires_at.isoformat(), "need": need, "id_done": c.id_check is not None,
            "room_done": room_done, "complete": c.status == "DONE",
            "photos": {k: {"label": LABEL[k], **{x: v for x, v in (c.photos or {}).get(k, {}).items() if x != "snapshot_id"}} for k in ROOM if k in (c.photos or {})},
            **({"id_check": c.id_check} if with_id and c.id_check else {}),
            **({"id_summary": {"id_type": c.id_check.get("id_type"), "name_on_id": c.id_check.get("name_on_id"), "last4": c.id_check.get("number_last4")}} if c.id_check else {})}


def _latest(db, sid: str) -> m.MobileCheckin | None:
    return db.execute(select(m.MobileCheckin).where(m.MobileCheckin.session_id == sid).order_by(m.MobileCheckin.created_at.desc())).scalars().first()


@router.post("/api/sessions/{sid}/checkin")
def new_checkin(sid: str, ctx: Ctx = Depends(role("CANDIDATE")), db=Depends(get_db)):
    """A fresh QR link for this attempt (the previous one stops working)."""
    sess = auth.authorize_session(db, ctx, sid)
    if sess.status != "READY":
        raise DomainError(409, "started", "The check-in is done before the attempt starts.")
    auth.rate_limit(db, f"checkin:{sid}", 20, 3600)
    old = _latest(db, sid)
    tok = secrets.token_urlsafe(24)
    c = m.MobileCheckin(session_id=sid, token_hash=hashlib.sha256(tok.encode()).hexdigest(), expires_at=m.now() + VALID,
                        # keep what an earlier phone link already captured, so a new QR does not restart the scan
                        id_check=old.id_check if old else None, photos=dict(old.photos or {}) if old else {})
    if old:
        old.expires_at = m.now()
    db.add(c)
    db.commit()
    return {"url": f"{get_settings().public_url.rstrip('/')}/m/{tok}", "checkin": _view(c, sess.proctoring or {})}


@router.get("/api/sessions/{sid}/checkin")
def checkin_status(sid: str, ctx: Ctx = Depends(role("CANDIDATE")), db=Depends(get_db)):
    sess = auth.authorize_session(db, ctx, sid)
    return {"checkin": _view(_latest(db, sid), sess.proctoring or {})}


# ------------------------------------------------------------------ the phone (token, no login)

def _by_token(db, tok: str, lock: bool = False) -> tuple[m.MobileCheckin, m.Session]:
    q = select(m.MobileCheckin).where(m.MobileCheckin.token_hash == hashlib.sha256(tok.encode()).hexdigest())
    c = db.execute(q.with_for_update() if lock else q).scalars().first()
    if c is None or c.expires_at < m.now():
        raise DomainError(410, "expired", "This link has expired. On your laptop, press “Show a new QR code” and scan it again.")
    sess = db.get(m.Session, c.session_id)
    if sess is None or sess.status != "READY":
        raise DomainError(409, "started", "This assessment has already started; the phone check-in is closed.")
    return c, sess


@router.get("/api/m/{tok}")
def phone_open(tok: str, request: Request, db=Depends(get_db)):
    auth.rate_limit(db, f"m-open:{auth.client_ip(request)}", 60, 600)
    c, sess = _by_token(db, tok)
    if c.status == "WAITING":
        c.status, c.device = "OPENED", (request.headers.get("user-agent") or "")[:200]
        db.commit()
    a = db.get(m.Assessment, sess.assessment_id)
    u = db.get(m.User, sess.candidate_id)
    return {"assessment": a.title, "candidate": u.display_name if u else "", "names": [u.display_name] if u and u.display_name else [],
            "rooms": [{"kind": k, "label": LABEL[k]} for k in ROOM], "checkin": _view(c, sess.proctoring or {})}


@router.post("/api/m/{tok}/id")
def phone_id(tok: str, body: IdCheckIn, db=Depends(get_db)):
    c, sess = _by_token(db, tok, lock=True)
    if not (sess.proctoring or {}).get("id_check"):
        raise DomainError(409, "not_needed", "This assessment does not ask for an ID.")
    c.id_check = body.model_dump()
    db.commit()
    return {"checkin": _view(c, sess.proctoring or {})}


class PhotoIn(BaseModel):
    kind: str = Field(pattern="^(room_front|room_left|room_right|room_behind|desk)$")
    image: str = Field(max_length=1_500_000)
    people: int = Field(ge=0, le=50)       # found on the phone by the same detector the laptop uses
    phones: int = Field(ge=0, le=50)
    screens: int = Field(ge=0, le=50)      # laptops, monitors and TVs
    books: int = Field(ge=0, le=50)


def _store(db, sess: m.Session, data: bytes, image: str, event_type: str, meta: dict) -> m.ProctorSnapshot:
    snap = m.ProctorSnapshot(session_id=sess.id, kind="event", event_type=event_type, meta=meta)
    st = objectstore.store()
    if st is None:
        snap.image = image
        db.add(snap)
        db.flush()
        return snap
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
    return snap


def photo_ok(kind: str, people: int, phones: int, screens: int) -> tuple[bool, str | None]:
    """Strict rules: nobody else in the room and no phone in view; the desk may show the exam laptop and one monitor."""
    if people:
        return False, "A person is in this photo. Make sure you are alone, point the phone away from yourself, and retake it."
    if phones:
        return False, "A mobile phone is in view. Move other phones out of the room (or out of reach behind you) and retake it."
    if kind == "desk" and screens > 2:
        return False, "More than one extra screen is on the desk. Only the laptop you use for the assessment may be there."
    return True, None


@router.post("/api/m/{tok}/photo")
def phone_photo(tok: str, body: PhotoIn, request: Request, db=Depends(get_db)):
    auth.rate_limit(db, f"m-photo:{auth.client_ip(request)}", 60, 600)
    c, sess = _by_token(db, tok, lock=True)
    if not body.image.startswith("data:image/jpeg;base64,"):
        raise DomainError(422, "bad_image", "Only JPEG photos are accepted.")
    try:
        data = base64.b64decode(body.image.split(",", 1)[1], validate=True)
    except (ValueError, binascii.Error) as e:
        raise DomainError(422, "bad_image", "The photo could not be read.") from e
    if not data.startswith(b"\xff\xd8"):
        raise DomainError(422, "bad_image", "Only JPEG photos are accepted.")
    ok, why = photo_ok(body.kind, body.people, body.phones, body.screens)
    meta = {"source": "phone", "view": LABEL[body.kind], "people": body.people, "phones": body.phones, "screens": body.screens, "books": body.books, "ok": ok}
    snap = _store(db, sess, data, body.image, f"checkin_{body.kind}", meta)
    photos = dict(c.photos or {})
    photos[body.kind] = {"snapshot_id": snap.id, "ok": ok, "people": body.people, "phones": body.phones, "screens": body.screens, "books": body.books,
                         **({"problem": why} if why else {})}
    c.photos = photos
    if not ok:
        integrity(db, sess.id, "room_scan_issue", {"view": LABEL[body.kind], "people": body.people, "phones": body.phones, "snapshot_id": snap.id})
    db.commit()
    return {"ok": ok, "problem": why, "checkin": _view(c, sess.proctoring or {})}


@router.post("/api/m/{tok}/done")
def phone_done(tok: str, db=Depends(get_db)):
    c, sess = _by_token(db, tok, lock=True)
    v = _view(c, sess.proctoring or {})
    if v["need"]["id"] and not v["id_done"]:
        raise DomainError(409, "id_missing", "Photograph your ID first.")
    if not v["room_done"]:
        missing = [LABEL[k] for k in ROOM if not (c.photos or {}).get(k, {}).get("ok")]
        raise DomainError(409, "room_missing", f"Retake or take these photos: {', '.join(missing)}.")
    c.status, c.completed_at = "DONE", m.now()
    integrity(db, sess.id, "room_scan_done" if v["need"]["room"] else "phone_checkin_done", {"photos": len(c.photos or {})})
    db.commit()
    return {"checkin": _view(c, sess.proctoring or {})}


def completed(db, sess: m.Session) -> m.MobileCheckin | None:
    c = _latest(db, sess.id)
    return c if c is not None and c.status == "DONE" else None
