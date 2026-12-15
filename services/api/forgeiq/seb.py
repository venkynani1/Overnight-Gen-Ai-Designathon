"""Safe Exam Browser (SEB) option for high-stakes assessments.

An admin switches on "Require Safe Exam Browser". HexaIQ then offers a .seb configuration file (kiosk mode, no other
applications, no screen capture, only this site reachable) and the server refuses candidate requests for that attempt
unless they carry a valid `X-SafeExamBrowser-ConfigKeyHash` header: SHA-256 of the request URL followed by the
configuration's Config Key. The Config Key is computed from the file HexaIQ generates; an admin can also paste the key
SEB's Config Tool shows (for a file they changed themselves).
"""
from __future__ import annotations

import contextvars
import hashlib
import json
import gzip
import plistlib

from fastapi import APIRouter, Depends, Request, Response

from . import auth
from . import models as m
from .auth import Ctx, role
from .config import get_settings
from .db import get_db
from .service import DomainError

router = APIRouter()
current_request: contextvars.ContextVar[Request | None] = contextvars.ContextVar("hexaiq_request", default=None)


def settings_for(title: str) -> dict:
    """SEB settings: kiosk mode, only this site, quitting needs the exam to end (or the admin's quit password)."""
    base = get_settings().public_url.rstrip("/")
    host = base.split("://", 1)[-1].split("/")[0]
    return {
        "originatorVersion": "HexaIQ",
        "startURL": f"{base}/login",
        "quitURL": f"{base}/seb/quit",
        "browserWindowTitleSuffix": f" — {title}"[:60],
        "sendBrowserExamKey": True,
        "allowQuit": True,
        "quitURLConfirm": True,
        "enableAppSwitcherCheck": True,
        "forceAppFolderInstall": False,
        "allowSpellCheck": False,
        "allowDictionaryLookup": False,
        "enablePrintScreen": False,
        "allowScreenSharing": False,
        "allowVirtualMachine": False,
        "allowDisplayMirroring": False,
        "allowedDisplaysMaxNumber": 1,
        "allowedDisplayBuiltin": True,
        "browserWindowAllowReload": True,
        "showReloadButton": True,
        "enableBrowserWindowToolbar": False,
        "allowDownUploads": False,
        "allowAudioCapture": True,
        "allowVideoCapture": True,
        "allowPreferencesWindow": False,
        "URLFilterEnable": True,
        "URLFilterEnableContentFilter": False,
        "URLFilterRules": [
            {"action": 1, "active": True, "expression": f"{host}/*", "regex": False},
            {"action": 0, "active": True, "expression": "*", "regex": False},
        ],
    }


def _sorted(o):
    if isinstance(o, dict):
        return {k: _sorted(o[k]) for k in sorted(o, key=str.lower)}
    if isinstance(o, list):
        return [_sorted(x) for x in o]
    return o


def config_key(settings: dict) -> str:
    """SEB Config Key: SHA-256 of the settings as compact JSON with keys sorted case-insensitively and
    originatorVersion removed (the method SEB and Moodle's SEB plugin use)."""
    s = {k: v for k, v in settings.items() if k != "originatorVersion"}
    raw = json.dumps(_sorted(s), separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def keys_for(a: m.Assessment) -> list[str]:
    p = a.proctoring or {}
    return [config_key(settings_for(a.title))] + [k.strip().lower() for k in (p.get("seb_keys") or []) if isinstance(k, str) and k.strip()]


def config_file(a: m.Assessment) -> bytes:
    # SEB file format: gzip( "plnd" + gzip(XML plist) ) for an unencrypted configuration. A bare plist is rejected
    # by Safe Exam Browser as an invalid settings file.
    xml = plistlib.dumps(settings_for(a.title), fmt=plistlib.FMT_XML)
    return gzip.compress(b"plnd" + gzip.compress(xml))


def request_ok(request: Request, keys: list[str]) -> bool:
    got = (request.headers.get("x-safeexambrowser-configkeyhash") or "").lower()
    if not got:
        return False
    path = request.url.path + (("?" + request.url.query) if request.url.query else "")
    url = get_settings().public_url.rstrip("/") + path
    return any(hashlib.sha256((url + k).encode()).hexdigest() == got for k in keys)


def enforce(db, sess: m.Session) -> None:
    """Called for every candidate request on an attempt. Raises unless the request came from the configured SEB."""
    if not (sess.proctoring or {}).get("seb"):
        return
    req = current_request.get()
    if req is None or (req.method == "GET" and req.url.path == f"/api/sessions/{sess.id}"):
        return   # the attempt page itself may load, so it can explain how to open the assessment in SEB
    a = db.get(m.Assessment, sess.assessment_id)
    if not request_ok(req, keys_for(a)):
        raise DomainError(403, "seb_required", "This assessment must be taken in Safe Exam Browser. Open the configuration file from your invitation, then sign in again.")


async def middleware(request: Request, call_next):
    tok = current_request.set(request)
    try:
        return await call_next(request)
    finally:
        current_request.reset(tok)


def _file(a: m.Assessment) -> Response:
    name = "".join(ch if ch.isalnum() else "-" for ch in a.title.lower())[:40].strip("-") or "assessment"
    return Response(config_file(a), media_type="application/seb", headers={
        "Content-Disposition": f'attachment; filename="hexaiq-{name}.seb"', "X-SEB-Config-Key": keys_for(a)[0]})


@router.get("/api/assessments/{aid}/seb-config")
def admin_config(aid: str, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    a = db.get(m.Assessment, aid)
    if a is None or a.org_id != ctx.user.org_id:
        raise DomainError(404, "not_found", "Assessment not found.")
    return _file(a)


@router.get("/api/sessions/{sid}/seb-config")
def candidate_config(sid: str, ctx: Ctx = Depends(role("CANDIDATE")), db=Depends(get_db)):
    sess = db.get(m.Session, sid)
    if sess is None or sess.candidate_id != ctx.user.id or not (sess.proctoring or {}).get("seb"):
        raise DomainError(404, "not_found", "Not found.")
    return _file(db.get(m.Assessment, sess.assessment_id))
