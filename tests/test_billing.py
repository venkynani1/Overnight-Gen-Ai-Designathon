"""Super admin, companies (tenants), isolation and billing."""
from conftest import Api, launch
from forgeiq import billing
from forgeiq import models as m
from forgeiq.db import session_scope
from forgeiq.seed import make_platform

SUPER = ("owner@hexaiq.test", "Super-pass-123")


def _super():
    with session_scope() as db:
        assert any("super admin ready" in x for x in make_platform(db, *SUPER))
    return Api(*SUPER)


def _company(sup, name, **plan):
    body = {"name": name, "contact_name": "Ravi", "contact_email": "ravi@" + name.lower().replace(" ", "") + ".test",
            "plan": {"model": "per_attempt", "price_per_attempt": 250, **plan},
            "admin_name": "Admin " + name, "admin_email": "admin@" + name.lower().replace(" ", "") + ".test"}
    r = sup.post("/api/super/companies", body)
    assert r.status_code == 200, r.text
    d = r.json()
    return d["company"]["id"], d["admin"]["email"], d["admin"]["temporary_password"]


def test_bill_maths_for_each_plan():
    u = {"attempts": 12, "ai_cost": 40.0, "tokens": 90000}
    b = billing.bill({"model": "per_attempt", "price_per_attempt": 250, "included_attempts": 2, "tax_pct": 18}, u)
    assert b["subtotal"] == 2500.0 and b["tax"] == 450.0 and b["total"] == 2950.0          # (12-2) x 250, +18% GST
    b = billing.bill({"model": "usage", "ai_markup_pct": 50, "tax_pct": 0}, u)
    assert b["subtotal"] == 60.0                                                              # 40 at cost + 50% margin
    b = billing.bill({"model": "hybrid", "platform_fee_per_attempt": 100, "ai_markup_pct": 25, "tax_pct": 18}, u)
    assert b["subtotal"] == 1250.0 and b["total"] == 1475.0                                   # 1200 fee + 40 + 10 margin
    b = billing.bill({"model": "per_attempt", "price_per_attempt": 250, "monthly_minimum": 10000, "tax_pct": 18}, u)
    assert b["subtotal"] == 10000.0 and any("minimum" in x["description"] for x in b["lines"])


def test_super_admin_creates_a_company_whose_admin_must_set_a_password_and_sees_only_its_own_data(admin, monkeypatch):
    monkeypatch.setattr(billing, "BILLABLE_MODES", ("LIVE", "REPLAY"))
    sup = _super()
    assert sup.get("/api/assessments").status_code == 403                                     # super admin is not a company admin
    oid, email, pw = _company(sup, "Acme Corp", included_attempts=0)
    acme = Api(email, pw)
    me = acme.get("/api/auth/me").json()
    assert me["user"]["must_change_password"] and me["org"]["name"] == "Acme Corp"
    assert acme.post("/api/auth/change-password", {"current_password": pw, "new_password": "Acme-own-pass-9"}).status_code == 200
    assert acme.get("/api/auth/me").json()["user"]["must_change_password"] is False
    # the platform's library is available, the platform's assessments are not
    lib = acme.get("/api/challenges").json()
    assert lib and all(c["library"] for c in lib)
    platform_asm = admin.get("/api/assessments").json()
    platform_ids = {a["id"] for a in (platform_asm if isinstance(platform_asm, list) else platform_asm.get("items", []))}
    mine = acme.get("/api/assessments").json()
    assert not ({a["id"] for a in (mine if isinstance(mine, list) else mine.get("items", []))} & platform_ids)
    assert all(acme.get(f"/api/assessments/{x}").status_code == 404 for x in list(platform_ids)[:3])
    # launch from the library; the same candidate can also be invited by another company
    aid, [(cand, sid)] = launch(acme, slug="payment-settlement")
    assert cand.post(f"/api/sessions/{sid}/start", {"consent": True}).status_code == 200
    u = acme.get("/api/billing").json()
    assert u["usage"]["attempts"] == 1 and u["estimate"]["subtotal"] == 250.0
    # invoice: draft is invisible to the company until issued; then paid
    month = u["usage"]["month"]
    inv = sup.post(f"/api/super/companies/{oid}/invoices", {"month": month}).json()
    assert inv["status"] == "DRAFT" and inv["total"] == 295.0 and inv["bill_to"]["name"] == "Acme Corp"
    assert acme.get(f"/api/invoices/{inv['id']}").status_code == 404
    assert sup.post(f"/api/super/invoices/{inv['id']}/issue", {}).json()["status"] == "ISSUED"
    assert acme.get(f"/api/invoices/{inv['id']}").json()["number"] == inv["number"]
    assert sup.post(f"/api/super/companies/{oid}/invoices", {"month": month}).status_code == 409    # never billed twice
    assert sup.post(f"/api/super/invoices/{inv['id']}/paid", {"payment_ref": "UTR123"}).json()["status"] == "PAID"
    # another company cannot see Acme's invoice
    oid2, email2, pw2 = _company(sup, "Beta Labs")
    assert Api(email2, pw2).get(f"/api/invoices/{inv['id']}").status_code == 404
    ov = sup.get("/api/super/overview").json()
    assert ov["companies"] >= 2 and ov["collected"] >= 295.0


def test_suspended_company_is_locked_out_and_attempt_cap_is_enforced(admin):
    sup = _super()
    oid, email, pw = _company(sup, "Gamma Inc", attempt_cap=1)
    g = Api(email, pw)
    aid, _ = launch(g)                                                                       # 1 invitation fits the cap
    r = g.post(f"/api/assessments/{aid}/candidates", {"candidates": [{"email": "second@gamma.test"}]})
    assert r.status_code == 402 and r.json()["error"]["code"] == "attempt_cap"
    assert sup.patch(f"/api/super/companies/{oid}", {"status": "SUSPENDED"}).json()["status"] == "SUSPENDED"
    assert g.get("/api/assessments").status_code in (401, 403)                                # signed out at once
    r = Api().c.post("/api/auth/login", json={"email": email, "password": pw})
    assert r.status_code == 403 and r.json()["error"]["code"] == "company_suspended"
    sup.patch(f"/api/super/companies/{oid}", {"status": "ACTIVE"})
    assert Api().c.post("/api/auth/login", json={"email": email, "password": pw}).status_code == 200


def test_company_admin_cannot_reach_super_admin_routes(admin):
    assert admin.get("/api/super/overview").status_code == 403
    assert admin.post("/api/super/companies", {}).status_code in (403, 422)


def test_removing_a_company_deletes_its_data_but_keeps_shared_candidates(admin):
    sup = _super()
    oid, email, pw = _company(sup, "Zeta Works")
    z = Api(email, pw)
    assert z.post("/api/auth/change-password", {"current_password": pw, "new_password": "Zeta-own-pass-9"}).status_code == 200
    z = Api(email, "Zeta-own-pass-9")
    _, [(zc, zsid)] = launch(z, slug="payment-settlement")
    assert zc.post(f"/api/sessions/{zsid}/start", {"consent": True}).status_code == 200
    shared = zc.get("/api/auth/me").json()["user"]["email"]
    # the same person is also invited by the platform's own team
    aid, _ = launch(admin, slug="payment-settlement")
    r = admin.post(f"/api/assessments/{aid}/candidates", {"candidates": [{"email": shared, "name": "Shared"}]}).json()
    psid = r["sessions"][0]["session_id"]
    delete = lambda body: sup.c.request("DELETE", f"/api/super/companies/{oid}", json=body, headers={"x-csrf-token": sup.csrf})
    assert delete({"confirm_name": "Zeta"}).status_code == 422                       # must type the exact name
    out = delete({"confirm_name": "zeta works"})
    assert out.status_code == 200, out.text
    d = out.json()
    assert d["candidates_kept"] == 1 and d["counts"]["sessions"] >= 1 and d["counts"]["assessments"] >= 1
    assert oid not in {c["id"] for c in sup.get("/api/super/companies").json()["companies"]}
    assert Api().c.post("/api/auth/login", json={"email": email, "password": "Zeta-own-pass-9"}).status_code == 401
    assert admin.get(f"/api/review/sessions/{psid}").status_code == 200           # the platform's own attempt is untouched
    with session_scope() as db:
        assert db.get(m.Session, zsid) is None
        assert db.query(m.Organization).filter_by(id=oid).count() == 0
    me_org = admin.get("/api/auth/me").json()["org"]["id"]
    assert sup.c.request("DELETE", f"/api/super/companies/{me_org}", json={"confirm_name": "x"}, headers={"x-csrf-token": sup.csrf}).status_code in (404, 409, 422)


def test_admin_email_clashes_are_explained_before_and_on_create(admin):
    sup = _super()
    _, [(cand, _sid)] = launch(admin, slug="payment-settlement")
    taken = cand.get("/api/auth/me").json()["user"]["email"]
    chk = sup.get(f"/api/super/email-check?email={taken.upper()}").json()
    assert chk["free"] is False and "candidate" in chk["reason"]
    assert sup.get("/api/super/email-check?email=brand-new-admin@fresh.test").json() == {"free": True, "reason": None}
    r = sup.post("/api/super/companies", {"name": "Clash Co", "plan": {"model": "per_attempt", "price_per_attempt": 250},
                                          "admin_name": "Clash Admin", "admin_email": taken, "send_email": False})
    assert r.status_code == 409 and "candidate" in r.json()["error"]["message"] and "different email" in r.json()["error"]["message"]
    assert "Clash Co" not in {c["name"] for c in sup.get("/api/super/companies").json()["companies"]}   # nothing half-created
