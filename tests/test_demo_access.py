"""Demo access: a shareable login for a prospective company, with two ready-made assessments, that stops at the end date."""
import pytest
from conftest import Api


@pytest.fixture
def superadmin():
    from test_billing import _super
    return _super()


def test_super_admin_creates_a_demo_company_with_two_assessments(superadmin, monkeypatch):
    from forgeiq import providers
    monkeypatch.setattr(providers, "REPLAY_SCRIPTS", {**dict.fromkeys(providers.REPLAY_SCRIPTS), "inventory-ledger": None, "rate-limiter": None})
    r = superadmin.post("/api/super/demo-access", {"company": "Acme Analytics", "contact_name": "Priya", "contact_email": "priya@acme.example", "days": 7})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["assessments"] == 2 and d["demo"]["state"] == "ACTIVE" and d["login"]["email"].endswith("@hexaiq.demo")
    demo = Api(d["login"]["email"], d["login"]["password"])                       # the shared login works at once
    me = demo.get("/api/auth/me").json()
    assert me["user"]["role"] == "ADMIN" and not me["user"].get("must_change_password")
    mine = [a for a in demo.get("/api/assessments").json() if not a.get("is_synthetic")]
    assert len(mine) == 2 and any("2 problems" in a["title"] for a in mine)
    two = next(a for a in mine if "2 problems" in a["title"])
    assert two["proctoring"]["webcam"] and two["proctoring"]["screen_share"]
    # the demo company can create its own assessment from the library
    vid = next(c for c in demo.get("/api/challenges").json() if c["slug"] == "payment-settlement")["versions"][-1]["id"]
    own = demo.post("/api/assessments", {"title": "Our own test", "challenge_version_id": vid, "token_budget": 15000, "time_limit_s": 1800,
                                         "warn_thresholds": [0.7, 0.9], "candidate_emails": ["acme-cand@test.invalid"]})
    assert own.status_code == 200, own.text
    listed = superadmin.get("/api/super/demo-access").json()["demos"]
    row = next(x for x in listed if x["id"] == d["demo"]["id"])
    assert row["assessments"] == 3 and row["logins"] == [d["login"]["email"]]
    assert superadmin.post("/api/super/demo-access", {"company": "Acme Analytics"}).status_code == 409   # one demo per company
    # ending the demo stops the login; extending brings it back
    assert superadmin.post(f"/api/super/demo-access/{row['id']}/end", {}).json()["state"] == "ENDED"
    assert demo.get("/api/assessments").json()["error"]["code"] == "demo_ended"
    assert superadmin.post(f"/api/super/demo-access/{row['id']}/extend", {"days": 3}).json()["state"] == "ACTIVE"
    assert demo.get("/api/assessments").status_code == 200
    # a new password signs the old one out
    pw = superadmin.post(f"/api/super/demo-access/{row['id']}/password", {}).json()["login"]["password"]
    assert demo.get("/api/assessments").status_code == 401
    fresh = Api(d["login"]["email"], pw)
    assert fresh.get("/api/assessments").status_code == 200
    # only the super admin manages demos
    assert fresh.post("/api/super/demo-access", {"company": "Other"}).status_code == 403
