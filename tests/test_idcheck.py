"""Government ID check at entry: name match, card photo vs selfie, Aadhaar Secure QR signature, masking, evidence."""
import gzip

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID
from datetime import datetime, timedelta, timezone

from conftest import Api
from forgeiq import idcheck
from forgeiq.config import get_settings
from test_identity import JPEG, PROCTOR, _near, _types, _vec

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _cert_pem(key):
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Test UIDAI signer")])
    now = datetime.now(timezone.utc)
    c = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(1)
         .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=30)).sign(key, hashes.SHA256()))
    return c.public_bytes(serialization.Encoding.PEM).decode()


def secure_qr(name, last4, key=KEY, tamper=None):
    """A Secure QR in UIDAI's V2 layout: fields separated by 0xFF, then an RSA-SHA256 signature; gzip; base-10 digits."""
    fields = ["V2", "3", f"{last4}20261214120000123", name, "01-01-2000", "M", "S/O Test", "Chennai", "", "1", "", "600001",
              "Chennai", "Tamil Nadu", "Main Road", "Chennai", "Chennai", "1234"]
    signed = b"\xff".join(f.encode("latin-1") for f in fields) + b"\xff" + b"\x00" * 40   # photo bytes stand-in
    sig = key.sign(signed, padding.PKCS1v15(), hashes.SHA256())
    if tamper:
        signed = signed.replace(name.encode(), tamper.encode())
    data = gzip.compress(signed + sig)
    return str(int.from_bytes(data, "big"))


def test_name_similarity_handles_order_initials_and_typos():
    s = idcheck.name_similarity
    assert s("RAGIPATI VENKATESH", "Venkatesh Ragipati") >= 0.95
    assert s("Venkatesh R", "Venkatesh Ragipati") >= 0.8
    assert s("Venkatesh Ragipathi", "Venkatesh Ragipati") >= 0.8
    assert s("Priya Sharma", "Venkatesh Ragipati") < 0.6


def test_qr_parse_and_signature():
    q = idcheck.parse_secure_qr(secure_qr("Asha Rao", "4321"))
    assert q["name"] == "Asha Rao" and q["last4"] == "4321" and q["version"] == "V2"
    pem = _cert_pem(KEY)
    assert idcheck.verify_qr_signature(q["signed"], q["signature"], pem) is True
    bad = idcheck.parse_secure_qr(secure_qr("Asha Rao", "4321", tamper="Ravi Kum"))   # edited after signing
    assert bad["name"] == "Ravi Kum" and idcheck.verify_qr_signature(bad["signed"], bad["signature"], pem) is False
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    forged = idcheck.parse_secure_qr(secure_qr("Asha Rao", "4321", key=other))           # signed by someone else
    assert idcheck.verify_qr_signature(forged["signed"], forged["signature"], pem) is False
    assert idcheck.verify_qr_signature(q["signed"], q["signature"], "") is None         # no certificate configured


def _attempt(admin, email, name):
    vid = next(c for c in admin.get("/api/challenges").json() if c["slug"] == "payment-settlement")["versions"][-1]["id"]
    r = admin.post("/api/assessments", {"title": "ID check test", "challenge_version_id": vid, "token_budget": 15000, "time_limit_s": 2700,
                                        "warn_thresholds": [0.7, 0.9], "candidates": [{"email": email, "name": name}],
                                        "proctoring": {**PROCTOR, "id_check": True}})
    assert r.status_code == 200, r.text
    cand = Api()
    return cand, cand.join(r.json()["sessions"][0]["join_token"])


def _start(cand, sid, me, idc):
    return cand.post(f"/api/sessions/{sid}/start", {"consent": True, "identity_name": "Asha Rao", "identity_photo": JPEG, "identity_embedding": me,
                                                    "liveness": {"required": ["eyes", "turn"], "passed": ["eyes", "turn"]}, "id_check": idc})


def test_matching_aadhaar_with_valid_qr_passes_clean(admin, evaluator, monkeypatch):
    monkeypatch.setattr(get_settings(), "aadhaar_qr_cert_pem", _cert_pem(KEY))
    cand, sid = _attempt(admin, "idc-1@test.invalid", "Asha Rao")
    me = _vec(7)
    idc = {"id_type": "AADHAAR", "name_on_id": "ASHA RAO", "number_last4": "4321", "masked_image": JPEG,
           "id_face_embedding": _near(me, 0.45), "qr_data": secure_qr("Asha Rao", "4321"), "ocr_confidence": 88}
    r = _start(cand, sid, me, idc)
    assert r.status_code == 200, r.text
    ev = evaluator.get(f"/api/review/sessions/{sid}/proctor").json()["id_check"]
    assert ev["name_result"] == "match" and ev["face_result"] == "match" and ev["qr"]["signature"] == "valid" and ev["qr"]["last4_matches"]
    assert ev["number_last4"] == "4321" and ev["image"]
    assert not {t for t in _types(sid) if t.startswith("id_")}


def test_edited_card_and_wrong_person_are_flagged_not_blocked(admin, evaluator, monkeypatch):
    monkeypatch.setattr(get_settings(), "aadhaar_qr_cert_pem", _cert_pem(KEY))
    cand, sid = _attempt(admin, "idc-2@test.invalid", "Asha Rao")
    me = _vec(8)
    idc = {"id_type": "AADHAAR", "name_on_id": "Ravi Kumar", "number_last4": "4321", "masked_image": JPEG,
           "id_face_embedding": _near(me, 0.9), "qr_data": secure_qr("Asha Rao", "4321", tamper="Ravi Kum")}
    r = _start(cand, sid, me, idc)
    assert r.status_code == 200 and r.json()["status"] == "ACTIVE"          # review evidence only: the attempt goes on
    t = set(_types(sid))
    assert {"id_name_mismatch", "id_face_mismatch", "id_qr_invalid"} <= t


def test_id_check_required_and_full_number_refused(admin):
    cand, sid = _attempt(admin, "idc-3@test.invalid", "Asha Rao")
    me = _vec(9)
    r = cand.post(f"/api/sessions/{sid}/start", {"consent": True, "identity_name": "Asha Rao", "identity_photo": JPEG, "identity_embedding": me})
    assert r.status_code == 422 and r.json()["error"]["code"] == "id_check_required"
    r = _start(cand, sid, me, {"id_type": "PAN", "name_on_id": "Asha Rao 1234 5678 9012", "number_last4": "9012", "masked_image": JPEG})
    assert r.status_code == 422 and r.json()["error"]["code"] == "unmasked_number"
    r = _start(cand, sid, me, {"id_type": "PAN", "name_on_id": "ASHA RAO", "number_last4": "234F", "masked_image": JPEG})
    assert r.status_code == 200, r.text   # PAN: no QR, no card face found -> face not checked, name matches
    assert "id_name_mismatch" not in _types(sid)


def test_deleting_assessments_removes_their_photos_from_the_bucket(admin, monkeypatch, tmp_path):
    from forgeiq import manage, objectstore
    from forgeiq import models as m
    from forgeiq.db import session_scope
    from sqlalchemy import select
    s = get_settings()
    monkeypatch.setattr(s, "object_store", "local"); monkeypatch.setattr(s, "local_store_dir", str(tmp_path))
    monkeypatch.setattr(objectstore, "_store", None)
    cand, sid = _attempt(admin, "idc-del@test.invalid", "Asha Rao")
    me = _vec(11)
    r = _start(cand, sid, me, {"id_type": "PAN", "name_on_id": "Asha Rao", "number_last4": "234F", "masked_image": JPEG, "id_face_embedding": me})
    assert r.status_code == 200, r.text
    assert len([p for p in tmp_path.rglob("*") if p.is_file()]) == 2          # selfie + masked ID photo in the store
    with session_scope() as db:
        aid = db.get(m.Session, sid).assessment_id
        org = db.get(m.Assessment, aid).org_id
        keep = {a.id for a in db.execute(select(m.Assessment).where(m.Assessment.org_id == org)).scalars()} - {aid}
        manage.purge_assessments(db, org, keep=keep)
        db.commit()
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == []              # nothing left behind
