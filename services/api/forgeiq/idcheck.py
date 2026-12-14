"""Government ID check at entry (like Pearson VUE's check-in, adapted to Indian law).

The candidate chooses which ID to show: Aadhaar, PAN, passport, driving licence or voter ID. Aadhaar is never compulsory
(Aadhaar Act s.8A/s.57 as read down by the Supreme Court in 2018). In the browser:
  * the printed text is read (OCR) and the name line that best matches the candidate is picked,
  * the ID number is masked on the image (Aadhaar: only the last 4 digits stay visible, as UIDAI requires),
  * a face descriptor is computed from the photo on the card,
  * for Aadhaar, the Secure QR is decoded when it is readable.
Only the masked image, the name line, the last 4 characters of the number, the card-photo descriptor and the QR digits
reach the server. The full ID number never does.

On the server:
  * the name on the ID is compared with the invited name and the name the candidate typed,
  * the card photo is compared with the enrolled selfie descriptor,
  * the Aadhaar Secure QR is parsed and, when UIDAI's public certificate is configured (AADHAAR_QR_CERT_PEM), its digital
    signature is verified: an edited card fails here. Only the QR's name, last 4 digits and the verification result are
    kept; address, date of birth and the QR's own photo are discarded.
Everything becomes review evidence; a mismatch never blocks the attempt or changes a score."""
from __future__ import annotations

import base64
import binascii
import difflib
import hashlib
import re
import unicodedata
import zlib

from pydantic import BaseModel, Field

from . import identity, objectstore
from . import models as m
from .config import get_settings
from .events import integrity
from .service import DomainError, utcnow

ID_TYPES = {"AADHAAR": "Aadhaar", "PAN": "PAN card", "PASSPORT": "Passport", "DL": "Driving licence", "VOTER": "Voter ID"}
NAME_OK, NAME_REVIEW = 0.80, 0.60          # similarity of the name on the ID to the expected name
ID_FACE_THRESHOLD = 0.60                   # card photos are older and lower quality than a live selfie: looser than 0.5


class IdCheckIn(BaseModel):
    id_type: str = Field(pattern="^(AADHAAR|PAN|PASSPORT|DL|VOTER)$")
    name_on_id: str = Field(default="", max_length=120)
    number_last4: str = Field(default="", max_length=4)
    masked_image: str = Field(max_length=600_000)
    id_face_embedding: list[float] | None = Field(default=None, max_length=128)
    qr_data: str | None = Field(default=None, max_length=12_000)
    ocr_confidence: float | None = Field(default=None, ge=0, le=100)


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z ]+", " ", s).split())


def name_similarity(a: str, b: str) -> float:
    """Order-insensitive similarity of two names (initials and middle names count less than a wholesale difference)."""
    x, y = _norm(a), _norm(b)
    if not x or not y:
        return 0.0
    whole = difflib.SequenceMatcher(None, " ".join(sorted(x.split())), " ".join(sorted(y.split()))).ratio()
    tx, ty = x.split(), y.split()
    def covered(src, dst):   # share of tokens in src that appear (or as an initial) in dst
        hit = 0
        for t in src:
            if any(t == u or (len(t) == 1 and u.startswith(t)) or (len(u) == 1 and t.startswith(u)) or
                   difflib.SequenceMatcher(None, t, u).ratio() >= 0.85 for u in dst):
                hit += 1
        return hit / len(src)
    return round(max(whole, (covered(tx, ty) + covered(ty, tx)) / 2), 3)


# ------------------------------------------------------------------ Aadhaar Secure QR (UIDAI offline verification)

def parse_secure_qr(digits: str) -> dict:
    """Decode the numeric Aadhaar Secure QR: base-10 big integer -> bytes -> gzip -> fields separated by 0xFF, followed
    by a 256-byte RSA-SHA256 signature over everything before it."""
    digits = (digits or "").strip()
    if not digits.isdigit() or len(digits) < 100:
        raise ValueError("not an Aadhaar Secure QR")
    n = int(digits)
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
    data = zlib.decompress(raw, 16 + zlib.MAX_WBITS)
    if len(data) < 300:
        raise ValueError("QR too short")
    signed, signature = data[:-256], data[-256:]
    parts = signed.split(b"\xff")
    version = parts[0].decode("latin-1") if parts and parts[0][:1] == b"V" else ""
    o = 1 if version else 0                      # V2+ start with a version field; the first release does not
    fields = [p.decode("latin-1", "replace") for p in parts[o:o + 16]]
    if len(fields) < 4:
        raise ValueError("QR fields missing")
    ref = fields[1]
    return {"version": version or "V1", "name": fields[2].strip(), "last4": ref[:4] if ref[:4].isdigit() else "",
            "signed": signed, "signature": signature}


def verify_qr_signature(signed: bytes, signature: bytes, pem: str | None = None) -> bool | None:
    """True/False with UIDAI's certificate; None when no certificate is configured."""
    pem = pem if pem is not None else get_settings().aadhaar_qr_cert_pem
    if not pem:
        return None
    from cryptography import x509
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    data = pem.encode()
    try:
        key = x509.load_pem_x509_certificate(data).public_key()
    except ValueError:
        key = serialization.load_pem_public_key(data)
    try:
        key.verify(signature, signed, padding.PKCS1v15(), hashes.SHA256())
        return True
    except InvalidSignature:
        return False


# ------------------------------------------------------------------ the check

AADHAAR_FULL = re.compile(r"\d{4}\s?\d{4}\s?\d{4}")


def _store_image(sess: m.Session, data_url: str) -> str:
    if not data_url.startswith("data:image/jpeg;base64,"):
        raise DomainError(422, "bad_image", "The ID photo could not be read. Take it again.")
    try:
        data = base64.b64decode(data_url.split(",", 1)[1], validate=True)
    except (ValueError, binascii.Error):
        raise DomainError(422, "bad_image", "The ID photo could not be read. Take it again.")
    st = objectstore.store()
    if st is None:
        return data_url
    key = f"identity/{sess.id[:2]}/{sess.id}/id-{hashlib.sha256(data).hexdigest()[:12]}.jpg"
    st.put(key, data, "image/jpeg")
    return "obj:" + key


def run(db, sess: m.Session, body: IdCheckIn, typed_name: str, selfie_embedding: list[float] | None) -> dict:
    if AADHAAR_FULL.search(body.name_on_id) or AADHAAR_FULL.search(body.number_last4):
        raise DomainError(422, "unmasked_number", "Only the last 4 digits of the ID number may be sent.")
    last4 = re.sub(r"[^0-9A-Za-z]", "", body.number_last4)[-4:].upper()
    cand = db.get(m.User, sess.candidate_id)
    expected = [n for n in {cand.display_name or "", typed_name or ""} if n.strip()]
    name_score = max((name_similarity(body.name_on_id, n) for n in expected), default=0.0)
    out: dict = {"id_type": body.id_type, "id_label": ID_TYPES[body.id_type], "name_on_id": body.name_on_id.strip()[:120],
                 "number_last4": last4, "name_score": name_score, "ocr_confidence": body.ocr_confidence,
                 "checked_at": utcnow().isoformat()}
    out["name_result"] = "match" if name_score >= NAME_OK else "review" if name_score >= NAME_REVIEW else "mismatch"

    vec = identity.valid(body.id_face_embedding) if body.id_face_embedding else None
    if vec is not None and selfie_embedding is not None:
        d = identity.distance(vec, selfie_embedding)
        out["face_distance"], out["face_result"] = round(d, 3), "match" if d <= ID_FACE_THRESHOLD else "mismatch"
    else:
        out["face_result"] = "not_checked"
        out["face_reason"] = "No face was found on the ID photo." if vec is None else "No selfie descriptor to compare with."

    if body.id_type == "AADHAAR" and body.qr_data:
        try:
            q = parse_secure_qr(body.qr_data)
            ok = verify_qr_signature(q["signed"], q["signature"])
            out["qr"] = {"read": True, "version": q["version"], "signature": {True: "valid", False: "INVALID", None: "not_checked"}[ok],
                         "name_score": max((name_similarity(q["name"], n) for n in expected + [body.name_on_id] if n), default=0.0),
                         "last4_matches": bool(q["last4"]) and q["last4"] == last4}
            if ok is None:
                out["qr"]["note"] = "UIDAI's certificate is not configured (AADHAAR_QR_CERT_PEM), so the signature was not verified."
        except (ValueError, zlib.error, OverflowError) as e:
            out["qr"] = {"read": False, "reason": str(e)[:80]}
    elif body.id_type == "AADHAAR":
        out["qr"] = {"read": False, "reason": "QR not captured"}

    sess.id_check = out
    sess.id_image = _store_image(sess, body.masked_image)
    # review signals (never block, never score)
    if out["name_result"] != "match":
        integrity(db, sess.id, "id_name_mismatch", {"score": name_score, "id_type": body.id_type})
    if out["face_result"] == "mismatch":
        integrity(db, sess.id, "id_face_mismatch", {"distance": out["face_distance"], "id_type": body.id_type})
    qr = out.get("qr") or {}
    if qr.get("signature") == "INVALID":
        integrity(db, sess.id, "id_qr_invalid", {"id_type": "AADHAAR"})
    elif qr.get("read") and (not qr.get("last4_matches") or qr.get("name_score", 0) < NAME_REVIEW):
        integrity(db, sess.id, "id_qr_mismatch", {"last4_matches": qr.get("last4_matches"), "name_score": qr.get("name_score")})
    return out


def copy_to(src: m.Session, dst: m.Session) -> None:
    dst.id_check, dst.id_image = src.id_check, src.id_image


def evidence(sess: m.Session) -> dict | None:
    if not sess.id_check:
        return None
    return {**sess.id_check, "image": identity.photo_src(sess.id_image)}
