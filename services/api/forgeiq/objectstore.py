"""Object storage for proctoring evidence (camera stills).

The database keeps only metadata and an object key; the image bytes live in a private bucket and reviewers get a
short-lived signed URL. Backends:

* ``s3``    any S3-compatible store: Cloudflare R2, Backblaze B2, MinIO, Supabase Storage (S3 endpoint), Wasabi.
            Requests are signed with AWS Signature V4; no SDK dependency.
* ``local`` a directory on the API server, served through an HMAC-signed, expiring URL. Development and tests only.
* ``""``    not configured: stills stay in the database column as before (legacy; kept for existing data).
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import hmac
import os
import time
from urllib.parse import quote

import httpx

from .config import get_settings


class StoreError(RuntimeError):
    pass


def _h(data: bytes | str) -> str:
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


def _hm(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode(), hashlib.sha256).digest()


class S3Store:
    name = "s3"

    def __init__(self, endpoint: str, bucket: str, region: str, access_key: str, secret_key: str, path_style: bool = True):
        self.endpoint = endpoint.rstrip("/")
        self.bucket, self.region, self.ak, self.sk = bucket, region or "auto", access_key, secret_key
        self.path_style = path_style
        self.host = self.endpoint.split("://", 1)[1]

    # --- Signature V4 -------------------------------------------------------------------------------------------
    def _path(self, key: str) -> str:
        return "/" + quote(f"{self.bucket}/{key}", safe="/-_.~")

    def _signing_key(self, day: str) -> bytes:
        k = _hm(("AWS4" + self.sk).encode(), day)
        k = _hm(k, self.region)
        k = _hm(k, "s3")
        return _hm(k, "aws4_request")

    def _sign(self, method: str, path: str, query: dict[str, str], headers: dict[str, str], payload_hash: str, amz_date: str) -> str:
        day = amz_date[:8]
        scope = f"{day}/{self.region}/s3/aws4_request"
        canon_q = "&".join(f"{quote(k, safe='-_.~')}={quote(v, safe='-_.~')}" for k, v in sorted(query.items()))
        names = sorted(h.lower() for h in headers)
        canon_h = "".join(f"{n}:{str(headers[next(h for h in headers if h.lower() == n)]).strip()}\n" for n in names)
        signed = ";".join(names)
        creq = "\n".join([method, path, canon_q, canon_h, signed, payload_hash])
        sts = "\n".join(["AWS4-HMAC-SHA256", amz_date, scope, _h(creq)])
        return hmac.new(self._signing_key(day), sts.encode(), hashlib.sha256).hexdigest()

    def _request(self, method: str, key: str, body: bytes = b"", extra: dict[str, str] | None = None) -> httpx.Response:
        now = _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        ph = _h(body)
        headers = {"host": self.host, "x-amz-content-sha256": ph, "x-amz-date": now, **(extra or {})}
        sig = self._sign(method, self._path(key), {}, headers, ph, now)
        scope = f"{now[:8]}/{self.region}/s3/aws4_request"
        headers["Authorization"] = (f"AWS4-HMAC-SHA256 Credential={self.ak}/{scope}, "
                                    f"SignedHeaders={';'.join(sorted(h.lower() for h in headers if h != 'Authorization'))}, Signature={sig}")
        send = {k: v for k, v in headers.items() if k != "host"}
        return httpx.request(method, self.endpoint + self._path(key), content=body or None, headers=send, timeout=15)

    def presign(self, method: str, key: str, ttl_s: int, now: _dt.datetime | None = None) -> str:
        amz = (now or _dt.datetime.now(_dt.timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
        scope = f"{amz[:8]}/{self.region}/s3/aws4_request"
        q = {"X-Amz-Algorithm": "AWS4-HMAC-SHA256", "X-Amz-Credential": f"{self.ak}/{scope}", "X-Amz-Date": amz,
             "X-Amz-Expires": str(ttl_s), "X-Amz-SignedHeaders": "host"}
        sig = self._sign(method, self._path(key), q, {"host": self.host}, "UNSIGNED-PAYLOAD", amz)
        qs = "&".join(f"{quote(k, safe='-_.~')}={quote(v, safe='-_.~')}" for k, v in sorted(q.items()))
        return f"{self.endpoint}{self._path(key)}?{qs}&X-Amz-Signature={sig}"

    # --- operations ---------------------------------------------------------------------------------------------
    def put(self, key: str, data: bytes, content_type: str) -> None:
        r = self._request("PUT", key, data, {"content-type": content_type})
        if r.status_code >= 300:
            raise StoreError(f"object store refused the upload ({r.status_code})")

    def delete(self, key: str) -> None:
        r = self._request("DELETE", key)
        if r.status_code >= 300 and r.status_code != 404:
            raise StoreError(f"object store refused the delete ({r.status_code})")

    def url(self, key: str, ttl_s: int) -> str:
        return self.presign("GET", key, ttl_s)


class LocalStore:
    name = "local"

    def __init__(self, root: str, secret: str):
        self.root, self.secret = root, (secret or "local-dev").encode()
        os.makedirs(root, exist_ok=True)

    def _file(self, key: str) -> str:
        p = os.path.normpath(os.path.join(self.root, key))
        if not p.startswith(os.path.normpath(self.root) + os.sep):
            raise StoreError("bad key")
        return p

    def put(self, key: str, data: bytes, content_type: str) -> None:
        p = self._file(key)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)

    def delete(self, key: str) -> None:
        try:
            os.remove(self._file(key))
        except FileNotFoundError:
            pass

    def sig(self, key: str, exp: int) -> str:
        return hmac.new(self.secret, f"{key}|{exp}".encode(), hashlib.sha256).hexdigest()

    def url(self, key: str, ttl_s: int) -> str:
        exp = int(time.time()) + ttl_s
        return f"/api/evidence/{quote(key, safe='/')}?exp={exp}&sig={self.sig(key, exp)}"

    def read_signed(self, key: str, exp: int, sig: str) -> bytes | None:
        if exp < time.time() or not hmac.compare_digest(sig, self.sig(key, exp)):
            return None
        try:
            with open(self._file(key), "rb") as f:
                return f.read()
        except (FileNotFoundError, StoreError):
            return None


_store = None


def store():
    """The configured store, or None when stills stay in the database."""
    global _store
    st = get_settings()
    kind = (st.object_store or "").lower()
    if _store is not None and _store.name == kind:
        return _store
    if kind == "s3":
        if not (st.s3_endpoint and st.s3_bucket and st.s3_access_key and st.s3_secret_key):
            raise StoreError("OBJECT_STORE=s3 needs S3_ENDPOINT, S3_BUCKET, S3_ACCESS_KEY and S3_SECRET_KEY.")
        _store = S3Store(st.s3_endpoint, st.s3_bucket, st.s3_region, st.s3_access_key, st.s3_secret_key)
    elif kind == "local":
        _store = LocalStore(st.local_store_dir, st.app_secret)
    else:
        _store = None
    return _store


def reset() -> None:
    global _store
    _store = None
