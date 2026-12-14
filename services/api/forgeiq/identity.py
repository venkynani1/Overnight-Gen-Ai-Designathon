"""Face matching for identity continuity: is the person working now the person who enrolled at the start?

* Enrolment (at Start): the browser computes a 128-number face descriptor from the consented selfie after a liveness
  challenge (blink, head turn). The server seals it with AES-256-GCM; it is never returned by any API.
* Re-verification: every 10 minutes and whenever a face comes back into view the browser sends a fresh descriptor; the
  server compares (Euclidean distance) and records `identity_mismatch` (high) when they differ, with a still.
* A page that stops re-verifying is noticed by the heartbeat check (`identity_unverified`).

Every result is review evidence for a person; nothing here changes a score or ends an attempt.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import math
from datetime import timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from . import auth, objectstore, secretbox
from . import models as m
from .auth import Ctx, role
from .config import get_settings
from .db import get_db
from .events import integrity
from .service import DomainError, utcnow

router = APIRouter()
DIM = 128


def _ctx(sid: str) -> str:
    return f"hexaiq-face|{sid}"


def valid(vec) -> list[float] | None:
    if not isinstance(vec, list) or len(vec) != DIM:
        return None
    try:
        out = [float(x) for x in vec]
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(x) and -2.0 < x < 2.0 for x in out) or math.sqrt(sum(x * x for x in out)) < 0.1:
        return None
    return out


def distance(a: list[float], b: list[float]) -> float:
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def store_photo(db, sess: m.Session, data_url: str) -> str:
    """The consented selfie goes to the private object store when one is configured; otherwise it stays inline."""
    st = objectstore.store()
    if st is None:
        return data_url
    try:
        data = base64.b64decode(data_url.split(",", 1)[1], validate=True)
    except (ValueError, binascii.Error, IndexError):
        raise DomainError(422, "bad_image", "The photo could not be read.")
    a = db.get(m.Assessment, sess.assessment_id)
    key = f"identity/{a.org_id}/{sess.assessment_id}/{sess.id}/selfie-{hashlib.sha256(data).hexdigest()[:12]}.jpg"
    st.put(key, data, "image/jpeg")
    return "obj:" + key


def photo_src(photo: str | None) -> str | None:
    if not photo or not photo.startswith("obj:"):
        return photo
    st = objectstore.store()
    return st.url(photo[4:], get_settings().signed_url_ttl_s) if st else None


def enrol(db, sess: m.Session, embedding, liveness: dict | None) -> None:
    vec = valid(embedding) if embedding is not None else None
    live = liveness if isinstance(liveness, dict) else {}
    checks = [str(c)[:20] for c in (live.get("passed") or [])][:5]
    sess.identity_liveness = {"passed": checks, "required": [str(c)[:20] for c in (live.get("required") or [])][:5]}
    if vec is None:
        integrity(db, sess.id, "identity_unverified", {"reason": "no face descriptor at enrolment"})
        return
    sess.identity_embedding = secretbox.seal(json.dumps([round(x, 6) for x in vec]), _ctx(sess.id))
    sess.last_identity_check_at = utcnow()
    required = set(sess.identity_liveness["required"])
    if not required or not required.issubset(set(checks)):
        integrity(db, sess.id, "liveness_failed", {"passed": ",".join(checks), "required": ",".join(sorted(required))})


def copy_to(src: m.Session, dst: m.Session) -> None:
    """Problems taken in one sitting share the enrolment (re-sealed for each attempt)."""
    if src.identity_embedding:
        dst.identity_embedding = secretbox.seal(secretbox.open_(src.identity_embedding, _ctx(src.id)), _ctx(dst.id))
        dst.identity_liveness, dst.last_identity_check_at = src.identity_liveness, src.last_identity_check_at


def due(sess: m.Session) -> bool:
    """True when an enrolled, active attempt has not been re-verified for longer than the recheck interval plus slack."""
    if not sess.identity_embedding or sess.status != "ACTIVE":
        return False
    last = sess.last_identity_check_at or sess.started_at
    return bool(last and utcnow() - last > timedelta(seconds=get_settings().face_recheck_s + 300))


class VerifyIn(BaseModel):
    embedding: list[float] = Field(min_length=DIM, max_length=DIM)
    reason: str = Field(default="periodic", pattern="^(periodic|face_returned)$")
    snapshot_id: str | None = Field(default=None, max_length=40)


@router.post("/api/sessions/{sid}/identity/verify")
def verify(sid: str, body: VerifyIn, ctx: Ctx = Depends(role("CANDIDATE")), db=Depends(get_db)):
    sess = auth.authorize_session(db, ctx, sid)
    auth.rate_limit(db, f"face:{sid}", 40, 3600)
    if sess.status != "ACTIVE":
        raise DomainError(409, "not_active", "This attempt is not in progress.")
    if not sess.identity_embedding:
        return {"enrolled": False}
    vec = valid(body.embedding)
    if vec is None:
        raise DomainError(422, "bad_descriptor", "The face check could not be read.")
    ref = json.loads(secretbox.open_(sess.identity_embedding, _ctx(sid)))
    d = distance(ref, vec)
    match = d <= get_settings().face_match_threshold
    sess.last_identity_check_at = utcnow()
    if not match:
        meta = {"distance": round(d, 3), "reason": body.reason}
        if body.snapshot_id:
            meta["snapshot_id"] = body.snapshot_id
        integrity(db, sid, "identity_mismatch", meta)
    db.commit()
    return {"enrolled": True, "match": match, "distance": round(d, 3)}
