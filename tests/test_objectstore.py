"""Proctoring stills in a private object store: the database keeps the key and a hash, reviewers get expiring links,
and deletion removes the object as well as the row. The S3 signer is checked against botocore's reference signer."""
import base64
import datetime as dt
import os

import pytest

from conftest import Api
from forgeiq import models as m
from forgeiq import objectstore
from forgeiq.config import get_settings
from forgeiq.db import session_scope

JPEG = bytes.fromhex("ffd8ffe000104a464946000101") + b"\x00" * 600 + bytes.fromhex("ffd9")
DATA_URL = "data:image/jpeg;base64," + base64.b64encode(JPEG).decode()


def test_presigned_get_matches_the_reference_signer():
    pytest.importorskip("botocore")
    from botocore.auth import S3SigV4QueryAuth
    from botocore.awsrequest import AWSRequest
    from botocore.credentials import Credentials
    s = objectstore.S3Store("https://acct.r2.cloudflarestorage.com", "hexaiq-evidence", "auto", "AKIDEXAMPLE", "wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY")
    key = "proctor/org1/asmt-1/sess-9/abc.jpg"
    req = AWSRequest(method="GET", url=f"https://acct.r2.cloudflarestorage.com/hexaiq-evidence/{key}")
    S3SigV4QueryAuth(Credentials("AKIDEXAMPLE", "wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY"), "s3", "auto", expires=300).add_auth(req)
    amz = req.url.split("X-Amz-Date=")[1].split("&")[0]
    when = dt.datetime.strptime(amz, "%Y%m%dT%H%M%SZ").replace(tzinfo=dt.timezone.utc)   # sign at the same instant
    mine = s.presign("GET", key, 300, now=when)
    assert mine.split("X-Amz-Signature=")[1] == req.url.split("X-Amz-Signature=")[1]


def test_header_signature_matches_the_reference_signer():
    pytest.importorskip("botocore")
    from botocore.auth import S3SigV4Auth
    from botocore.awsrequest import AWSRequest
    from botocore.credentials import Credentials
    import hashlib
    s = objectstore.S3Store("https://s3.eu-central-003.backblazeb2.com", "evidence", "eu-central-003", "AKID", "SECRET")
    ph = hashlib.sha256(JPEG).hexdigest()
    req = AWSRequest(method="PUT", url=f"{s.endpoint}/evidence/a/b.jpg", data=JPEG, headers={"content-type": "image/jpeg", "x-amz-content-sha256": ph})
    S3SigV4Auth(Credentials("AKID", "SECRET"), "s3", "eu-central-003").add_auth(req)
    amz = req.headers["X-Amz-Date"]
    signed = req.headers["Authorization"].split("SignedHeaders=")[1].split(",")[0].split(";")
    hdrs = {"host": s.host, "x-amz-content-sha256": ph, "x-amz-date": amz, "content-type": "image/jpeg"}
    assert sorted(hdrs) == sorted(signed)
    mine = s._sign("PUT", s._path("a/b.jpg"), {}, hdrs, ph, amz)
    assert req.headers["Authorization"].split("Signature=")[1] == mine


def test_stills_go_to_the_store_and_reviewers_get_expiring_links(admin, evaluator, tmp_path, monkeypatch):
    st = get_settings()
    monkeypatch.setattr(st, "object_store", "local")
    monkeypatch.setattr(st, "local_store_dir", str(tmp_path))
    objectstore.reset()
    try:
        from test_enterprise import BASE
        proc = {"enabled": True, "webcam": True, "microphone": False, "tab_switch": True, "max_warnings": 5, "policy": "flag"}
        r = admin.post("/api/assessments", BASE(admin, candidates=[{"email": "store-snap@test.invalid"}], proctoring=proc)).json()
        cand = Api()
        sid = cand.join(r["sessions"][0]["join_token"])
        assert cand.post(f"/api/sessions/{sid}/start", {"consent": True}).status_code == 200
        bad = "data:image/jpeg;base64," + base64.b64encode(b"GIF89a" + b"\x00" * 300).decode()
        assert cand.post(f"/api/sessions/{sid}/proctor/snapshot", {"kind": "periodic", "image": bad}).status_code == 422
        snap = cand.post(f"/api/sessions/{sid}/proctor/snapshot", {"kind": "event", "event_type": "phone_detected", "image": DATA_URL}).json()
        assert snap["stored"]
        with session_scope() as db:
            row = db.get(m.ProctorSnapshot, snap["id"])
            assert row.image is None and row.object_key.endswith(f"{sid}/{row.id}.jpg") and row.size_bytes == len(JPEG)
            key = row.object_key
        assert os.path.exists(tmp_path / key)

        ev = evaluator.get(f"/api/review/sessions/{sid}/proctor").json()
        url = ev["snapshots"][0]["image"]
        assert url.startswith("/api/evidence/") and "sig=" in url and "base64" not in url
        got = evaluator.c.get(url)
        assert got.status_code == 200 and got.content == JPEG and got.headers["content-type"] == "image/jpeg"
        assert evaluator.c.get(url.replace("sig=", "sig=0")).status_code == 403          # tampered link
        exp_url = url.split("?")[0] + "?exp=1&sig=" + url.split("sig=")[1]
        assert evaluator.c.get(exp_url).status_code == 403                                 # expired link

        res = admin.post("/api/admin/privacy/requests", {"email": "store-snap@test.invalid", "kind": "erase"}).json()
        assert res["result"]["attempts_deleted"] >= 1
        assert not os.path.exists(tmp_path / key)                                              # the object went with the row
    finally:
        objectstore.reset()
