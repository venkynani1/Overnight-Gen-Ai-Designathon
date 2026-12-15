"""Demo results portal: the company's webhook is pointed at a sample HR system that verifies signatures and stores results."""
from urllib.parse import urlparse

from conftest import Api, launch


def test_demo_portal_receives_signed_results_and_has_its_own_sign_in(admin, monkeypatch):
    from fastapi.testclient import TestClient
    from forgeiq import integrations
    from forgeiq.api import app
    web = TestClient(app)

    def via_app(url, content, headers):   # deliver to the portal's address through the app, as the real network would
        return web.post(urlparse(url).path, content=content, headers=headers)
    monkeypatch.setattr(integrations, "_http_post", via_app)

    r = admin.post("/api/admin/integrations/demo-portal", {})
    assert r.status_code == 200, r.text
    p = r.json()["portal"]
    assert p["url"].endswith("/portal") and p["receives_at"].endswith(f"/api/demo-portal/{p['id']}/receive")
    hook = admin.get("/api/admin/integrations/webhook").json()
    assert hook["url"] == p["receives_at"] and hook["enabled"]
    assert admin.get("/api/admin/integrations/demo-portal").json()["portal"]["connected"]
    # a test event arrives, signed
    t = admin.post("/api/admin/integrations/webhook/test", {}).json()
    assert t["ok"], t
    # the portal's own sign-in (not a HexaIQ login)
    portal = Api()
    assert portal.c.post("/api/demo-portal/login", json={"username": p["username"], "password": "wrong"}).status_code == 401
    tok = portal.c.post("/api/demo-portal/login", json={"username": p["username"], "password": p["password"]}).json()["token"]
    res = portal.c.get("/api/demo-portal/results", headers={"x-portal-token": tok}).json()
    assert res["events"][0]["event"] == "test" and res["events"][0]["signature_ok"] is True
    assert portal.c.get("/api/demo-portal/results").status_code == 401
    # a forged delivery is refused, and kept marked as unverified
    bad = web.post(f"/api/demo-portal/{p['id']}/receive", content=b'{"event":"attempt.scored"}', headers={"x-hexaiq-signature": "sha256=00", "x-hexaiq-event": "attempt.scored"})
    assert bad.status_code == 401
    res = portal.c.get("/api/demo-portal/results", headers={"x-portal-token": tok}).json()
    assert res["events"][0]["signature_ok"] is False and res["events"][1]["signature_ok"] is True
    # a real result: a scored attempt arrives with its scores
    from forgeiq.db import session_scope
    from forgeiq import models as m
    from forgeiq.integrations import fire
    with session_scope() as db:
        u = db.query(m.User).filter(m.User.email == "admin@forgeiq.demo").one()
        fire(db, u.org_id, "attempt.scored", {"candidate": {"name": "Asha", "email": "asha@test.invalid"}, "total": 82.5})
    res = portal.c.get("/api/demo-portal/results", headers={"x-portal-token": tok}).json()
    top = res["events"][0]
    assert top["event"] == "attempt.scored" and top["signature_ok"] and "82.5" in str(top["body"])
    # other companies' admins never see this portal
    portal.c.post("/api/demo-portal/logout", headers={"x-portal-token": tok})
    assert portal.c.get("/api/demo-portal/results", headers={"x-portal-token": tok}).status_code == 401
    admin.put("/api/admin/integrations/webhook", {"url": "", "enabled": False, "events": ["attempt.scored"]})   # leave the shared test company as it was


def test_demo_button_opens_the_demo_portal_only_in_demo_mode(admin, monkeypatch):
    from forgeiq import portal
    from forgeiq.config import get_settings
    monkeypatch.setattr(portal, "DEMO_PORTAL_ADMIN", "admin@forgeiq.demo")
    admin.post("/api/admin/integrations/demo-portal", {})
    anon = Api()
    monkeypatch.setattr(get_settings(), "demo_mode", False)
    assert anon.c.get("/api/demo-portal/demo").json() == {"available": False}
    assert anon.c.post("/api/demo-portal/demo-login").status_code == 404
    monkeypatch.setattr(get_settings(), "demo_mode", True)
    info = anon.c.get("/api/demo-portal/demo").json()
    assert info["available"] and info["username"].startswith("hr-") and "password" not in str(info)
    tok = anon.c.post("/api/demo-portal/demo-login").json()["token"]
    assert anon.c.get("/api/demo-portal/results", headers={"x-portal-token": tok}).status_code == 200
    admin.put("/api/admin/integrations/webhook", {"url": "", "enabled": False, "events": ["attempt.scored"]})
