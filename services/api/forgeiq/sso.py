"""Staff sign-in with Google or Microsoft (OpenID Connect authorization-code flow).
Only existing HexaIQ staff accounts can sign in this way: the verified email from the provider must match an admin or
evaluator account (accounts are never created by SSO). Candidates keep using their invitation links."""
from __future__ import annotations

import base64
import hashlib
import secrets
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select

from . import auth
from . import models as m
from .config import get_settings
from .db import get_db

router = APIRouter()
STATE_COOKIE = "fq_sso_state"
PKCE_COOKIE = "fq_sso_pkce"


def _challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


def providers() -> dict:
    s = get_settings()
    out = {}
    if s.google_client_id and s.google_client_secret:
        out["google"] = {"label": "Google", "client_id": s.google_client_id, "secret": s.google_client_secret,
                         "authorize": "https://accounts.google.com/o/oauth2/v2/auth", "token": "https://oauth2.googleapis.com/token",
                         "userinfo": "https://openidconnect.googleapis.com/v1/userinfo"}
    if s.microsoft_client_id and s.microsoft_client_secret:
        t = s.microsoft_tenant or "organizations"
        out["microsoft"] = {"label": "Microsoft", "client_id": s.microsoft_client_id, "secret": s.microsoft_client_secret,
                            "authorize": f"https://login.microsoftonline.com/{t}/oauth2/v2.0/authorize",
                            "token": f"https://login.microsoftonline.com/{t}/oauth2/v2.0/token",
                            "userinfo": "https://graph.microsoft.com/oidc/userinfo"}
    return out


def _redirect_uri(p: str) -> str:
    return f"{get_settings().public_url}/api/auth/sso/{p}/callback"


@router.get("/api/auth/sso/providers")
def list_providers():
    return [{"id": k, "label": v["label"]} for k, v in providers().items()]


@router.get("/api/auth/sso/{p}/start")
def start(p: str):
    prov = providers().get(p)
    if prov is None:
        return RedirectResponse("/login?sso_error=not_configured", status_code=302)
    state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)   # PKCE (S256): a stolen code is useless without the verifier
    url = prov["authorize"] + "?" + urlencode({"client_id": prov["client_id"], "response_type": "code", "scope": "openid email profile",
                                              "redirect_uri": _redirect_uri(p), "state": state, "prompt": "select_account",
                                              "code_challenge": _challenge(verifier), "code_challenge_method": "S256"})
    r = RedirectResponse(url, status_code=302)
    r.set_cookie(STATE_COOKIE, state, httponly=True, samesite="lax", secure=get_settings().cookie_secure, max_age=600, path="/api/auth/sso")
    r.set_cookie(PKCE_COOKIE, verifier, httponly=True, samesite="lax", secure=get_settings().cookie_secure, max_age=600, path="/api/auth/sso")
    return r


def _fail(reason: str) -> RedirectResponse:
    r = RedirectResponse(f"/login?sso_error={reason}", status_code=302)
    r.delete_cookie(STATE_COOKIE, path="/api/auth/sso")
    r.delete_cookie(PKCE_COOKIE, path="/api/auth/sso")
    return r


@router.get("/api/auth/sso/{p}/callback")
def callback(p: str, request: Request, code: str = "", state: str = "", db=Depends(get_db)):
    prov = providers().get(p)
    if prov is None:
        return _fail("not_configured")
    expected = request.cookies.get(STATE_COOKIE, "")
    if not code or not state or not expected or not secrets.compare_digest(state, expected):
        return _fail("state")
    try:
        tok = httpx.post(prov["token"], timeout=10, data={"grant_type": "authorization_code", "code": code, "redirect_uri": _redirect_uri(p),
                                                          "client_id": prov["client_id"], "client_secret": prov["secret"],
                                                          "code_verifier": request.cookies.get(PKCE_COOKIE, "")})
        access = tok.json().get("access_token") if tok.status_code == 200 else None
        if not access:
            return _fail("token")
        info = httpx.get(prov["userinfo"], timeout=10, headers={"Authorization": f"Bearer {access}"}).json()
    except (httpx.HTTPError, ValueError):
        return _fail("provider")
    email = (info.get("email") or info.get("preferred_username") or "").strip().lower()
    if not email or (p == "google" and info.get("email_verified") is False):
        return _fail("email")
    u = db.execute(select(m.User).where(m.User.email == email)).scalar_one_or_none()
    if u is None or u.is_synthetic or u.role not in ("ADMIN", "EVALUATOR", "SUPER_ADMIN"):
        return _fail("no_account")
    if u.role in ("ADMIN", "EVALUATOR"):
        from .billing import org_active
        if not org_active(db, u.org_id):
            return _fail("suspended")
    tok_, _ = auth.create_auth_session(db, u)
    from .audit import record
    record(db, u, f"Signed in with {prov['label']}", request)
    db.commit()
    home = "/super" if u.role == "SUPER_ADMIN" else "/admin/results" if u.role == "EVALUATOR" else "/admin"
    r = RedirectResponse(home, status_code=302)
    auth.set_cookie(r, tok_)
    r.delete_cookie(STATE_COOKIE, path="/api/auth/sso")
    r.delete_cookie(PKCE_COOKIE, path="/api/auth/sso")
    return r
