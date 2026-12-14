"""Business features: data requests, audit log, similarity, decisions, analytics, question bank, webhooks, share links,
status page and SSO sign-in."""
import hashlib
import hmac
import json

from conftest import REFINE, VAGUE, Api, apply_last, ask, run


def _launch(admin, slug="payment-settlement", **extra):
    vid = [v for v in next(c for c in admin.get("/api/challenges").json() if c["slug"] == slug)["versions"] if v["status"] == "PUBLISHED"][-1]["id"]
    r = admin.post("/api/assessments", {"title": f"Biz {slug}", "challenge_version_id": vid, "token_budget": 15000, "time_limit_s": 2700,
                                        "warn_thresholds": [0.7, 0.9], **extra})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _join(admin, aid, email, name="Person"):
    r = admin.post(f"/api/assessments/{aid}/candidates", {"candidates": [{"email": email, "name": name}]}).json()
    cand = Api()
    return cand, cand.join(r["sessions"][0]["join_token"])


def _finish(cand, sid, first=VAGUE, second=REFINE):
    cand.post(f"/api/sessions/{sid}/start")
    ask(cand, sid, first)
    apply_last(cand, sid)
    ask(cand, sid, second)
    apply_last(cand, sid)
    assert run(cand, sid, "CHECK")["all_passed"]
    assert cand.post(f"/api/sessions/{sid}/submit", {}).status_code == 200


def test_candidate_data_export_and_erasure_are_logged(admin):
    aid = _launch(admin)
    cand, sid = _join(admin, aid, "erase-me@example.com", "Erase Me")
    _finish(cand, sid)
    out = admin.post("/api/admin/privacy/requests", {"email": "Erase-Me@example.com", "kind": "export"}).json()
    att = out["data"]["attempts"][0]
    assert out["status"] == "DONE" and out["data"]["candidate"]["email"] == "erase-me@example.com"
    assert att["prompts"] and att["code_versions"] and att["score"]["total"] is not None
    gone = admin.post("/api/admin/privacy/requests", {"email": "erase-me@example.com", "kind": "erase", "note": "Asked by email"}).json()
    assert gone["status"] == "DONE" and gone["result"]["attempts_deleted"] >= 1 and gone["result"]["account_deleted"] is True
    assert admin.get(f"/api/review/sessions/{sid}").status_code == 404
    assert admin.post("/api/admin/privacy/requests", {"email": "erase-me@example.com", "kind": "export"}).json()["status"] == "NO_DATA"
    log = admin.get("/api/admin/privacy/requests").json()
    assert [r["kind"] for r in log[:3]] == ["EXPORT", "ERASE", "EXPORT"] and "erase-me" not in json.dumps(log) and log[1]["by"]


def test_audit_log_records_staff_changes_and_signins_without_bodies(admin):
    aid = _launch(admin)
    admin.patch(f"/api/assessments/{aid}", {"title": "Audited title"})
    rows = admin.get("/api/admin/audit").json()
    actions = [r["action"] for r in rows[:10]]
    assert "Edited an assessment" in actions and "Created an assessment" in actions
    edit = next(r for r in rows if r["action"] == "Edited an assessment")
    assert edit["target"] == {"aid": aid} and "Audited title" not in json.dumps([r["target"] for r in rows])   # only ids are stored
    assert edit["about"] == "Audited title" and edit["ok"]                                   # ...and shown by name
    found = admin.get("/api/admin/audit?q=edited").json()
    assert found and all("edited" in r["action"].lower() for r in found)                       # one search box
    assert any(r["action"] == "Signed in with password" for r in rows)
    csv = admin.get("/api/admin/audit.csv")
    assert csv.status_code == 200 and "Edited an assessment" in csv.text
    cand, sid = _join(admin, aid, "audit-cand@example.com")
    cand.post(f"/api/sessions/{sid}/start")
    assert not any(r["actor"] == "audit-cand@example.com" for r in admin.get("/api/admin/audit").json())   # candidate work is not staff audit
    assert cand.get("/api/admin/audit").status_code == 403


def test_similarity_flags_shared_prompts_not_independent_work(admin):
    aid = _launch(admin)
    shared = ("Write solve(payload) for settlement reconciliation: sum amount_paise of SETTLED events with settled_at_s at or before cutoff_s, "
              "count each transaction_id once, return net_paise, count and transaction_ids sorted ascending.")
    c1, s1 = _join(admin, aid, "sim-a@example.com", "Sim A")
    c2, s2 = _join(admin, aid, "sim-b@example.com", "Sim B")
    c3, s3 = _join(admin, aid, "sim-c@example.com", "Sim C")
    for c, s in ((c1, s1), (c2, s2)):
        _finish(c, s, shared, REFINE)
    _finish(c3, s3)
    r = admin.get(f"/api/assessments/{aid}/similarity").json()
    assert r["compared"] == 3
    top = r["pairs"][0]
    assert {top["a"]["candidate"], top["b"]["candidate"]} == {"Sim A", "Sim B"} and top["level"] == "high" and top["shared_phrase"]
    assert not any({p["a"]["candidate"], p["b"]["candidate"]} == {"Sim A", "Sim C"} and p["level"] == "high" for p in r["pairs"])


def test_decisions_analytics_and_question_bank(admin):
    aid = _launch(admin)
    c1, s1 = _join(admin, aid, "an-1@example.com")
    _finish(c1, s1)
    _join(admin, aid, "an-2@example.com")
    assert admin.patch(f"/api/sessions/{s1}/decision", {"decision": "HIRED"}).json()["decision"] == "HIRED"
    assert admin.patch(f"/api/sessions/{s1}/decision", {"decision": "MAYBE"}).status_code == 422
    row = next(x for x in admin.get("/api/admin/analytics").json()["by_assessment"] if x["key"] == aid)
    assert row["invited"] == 2 and row["started"] == 1 and row["finished"] == 1 and row["hires"] == 1 and row["completion_rate"] == 0.5
    assert row["average_score"] is not None and row["pass_rate"] in (0.0, 1.0)
    c = admin.post("/api/challenges", {"slug": "bank-tagged", "title": "Bank tagged"}).json()
    r = admin.patch(f"/api/challenges/{c['id']}/bank", {"role": "Backend", "level": "senior"})
    assert r.status_code == 200
    ch = next(x for x in admin.get("/api/challenges").json() if x["id"] == c["id"])
    assert (ch["role"], ch["level"]) == ("Backend", "senior")
    assert admin.patch(f"/api/challenges/{c['id']}/bank", {"level": "guru"}).status_code == 422


def test_webhooks_are_signed_and_logged_and_private_addresses_refused(admin, monkeypatch):
    from forgeiq import integrations
    got = []

    class R:
        status_code = 200

    def fake_post(url, content, headers):
        got.append((url, content, headers))
        return R()
    monkeypatch.setattr(integrations, "_http_post", fake_post)
    hook = admin.get("/api/admin/integrations/webhook").json()
    assert hook["secret"].startswith("whsec_") and hook["enabled"] is False
    assert admin.put("/api/admin/integrations/webhook", {"url": "ftp://x", "enabled": True}).status_code == 422
    h = admin.put("/api/admin/integrations/webhook", {"url": "http://localhost:9/hook", "enabled": True, "events": ["attempt.scored", "candidate.decision"]}).json()
    t = admin.post("/api/admin/integrations/webhook/test").json()
    assert t["ok"] and got[-1][2]["x-hexaiq-event"] == "test"
    url, body, headers = got[-1]
    assert headers["x-hexaiq-signature"] == "sha256=" + hmac.new(h["secret"].encode(), body, hashlib.sha256).hexdigest()
    aid = _launch(admin)
    cand, sid = _join(admin, aid, "hook@example.com")
    _finish(cand, sid)
    scored = [json.loads(b) for _, b, hd in got if hd["x-hexaiq-event"] == "attempt.scored"]
    assert scored and scored[-1]["data"]["session_id"] == sid and "total" in scored[-1]["data"]
    admin.patch(f"/api/sessions/{sid}/decision", {"decision": "SHORTLISTED"})
    assert json.loads(got[-1][1])["data"]["decision"] == "SHORTLISTED"
    d = admin.get("/api/admin/integrations/webhook").json()["deliveries"]
    assert d and all(x["ok"] for x in d[:3])
    admin.put("/api/admin/integrations/webhook", {"url": "", "enabled": False})


def test_share_links_show_the_scorecard_only_until_revoked_or_expired(admin):
    aid = _launch(admin)
    cand, sid = _join(admin, aid, "share@example.com", "Share Person")
    _finish(cand, sid)
    link = admin.post(f"/api/sessions/{sid}/share", {"days": 3}).json()
    tok = link["url"].rsplit("/", 1)[1]
    pub = Api().get(f"/api/share/{tok}")
    body = pub.json()
    assert pub.status_code == 200 and body["candidate"] == "Share Person" and body["problems"][0]["criteria"]
    assert "share@example.com" not in pub.text
    assert admin.c.delete(f"/api/share-links/{link['id']}", headers={"x-csrf-token": admin.csrf}).status_code == 200
    assert Api().get(f"/api/share/{tok}").status_code == 404
    assert Api().get("/api/share/not-a-token").status_code == 404


def test_status_page_reports_components_and_records_uptime():
    r = Api().get("/api/status")
    assert r.status_code == 200
    s = r.json()
    names = {c["name"]: c["state"] for c in s["components"]}
    assert names["Database"] == "operational" and "Code runner" in names and s["uptime"]["24h"] is not None and len(s["history"]) == 30


def test_sso_signs_in_existing_staff_only(admin, monkeypatch):
    from forgeiq import sso
    from forgeiq.config import get_settings
    st = get_settings()
    monkeypatch.setattr(st, "google_client_id", "cid")
    monkeypatch.setattr(st, "google_client_secret", "sec")
    assert Api().get("/api/auth/sso/providers").json() == [{"id": "google", "label": "Google"}]
    email = {"v": admin.get("/api/auth/me").json()["user"]["email"]}

    class Resp:
        def __init__(self, d, code=200):
            self._d, self.status_code = d, code

        def json(self):
            return self._d
    sent = []
    monkeypatch.setattr(sso.httpx, "post", lambda *a, **k: (sent.append(k.get("data") or {}), Resp({"access_token": "at"}))[1])
    monkeypatch.setattr(sso.httpx, "get", lambda *a, **k: Resp({"email": email["v"], "email_verified": True}))
    c = Api()
    r = c.c.get("/api/auth/sso/google/start", follow_redirects=False)
    assert r is not None and r.status_code == 302 and "accounts.google.com" in r.headers["location"]
    state = r.headers["location"].split("state=")[1].split("&")[0]
    bad = c.c.get("/api/auth/sso/google/callback", params={"code": "x", "state": "wrong"}, follow_redirects=False)
    assert "sso_error=state" in bad.headers["location"]
    r = c.c.get("/api/auth/sso/google/start", follow_redirects=False)
    state = r.headers["location"].split("state=")[1].split("&")[0]
    ok = c.c.get("/api/auth/sso/google/callback", params={"code": "x", "state": state}, follow_redirects=False)
    assert ok.status_code == 302 and ok.headers["location"] in ("/admin", "/super", "/admin/results")
    from urllib.parse import parse_qs, urlparse
    challenge = parse_qs(urlparse(r.headers["location"]).query)["code_challenge"][0]
    assert parse_qs(urlparse(r.headers["location"]).query)["code_challenge_method"] == ["S256"]
    assert sso._challenge(sent[-1]["code_verifier"]) == challenge          # PKCE: the exchange proves it started the sign-in
    assert c.get("/api/auth/me").status_code == 200
    email["v"] = "nobody-here@example.com"
    c2 = Api()
    r = c2.c.get("/api/auth/sso/google/start", follow_redirects=False)
    state = r.headers["location"].split("state=")[1].split("&")[0]
    no = c2.c.get("/api/auth/sso/google/callback", params={"code": "x", "state": state}, follow_redirects=False)
    assert "sso_error=no_account" in no.headers["location"]


def test_contact_form_feeds_the_enquiry_pipeline_and_a_won_sale_becomes_a_company(admin):
    from test_billing import _super
    sup = _super()
    body = {"kind": "SALES", "name": "Meera Iyer", "email": "Meera@Acme-Hiring.example", "company": "Acme Hiring Pvt", "team_size": "51–200",
            "message": "We hire 80 backend developers a year and want a demo.", "consent": True}
    assert Api().post("/api/contact", {**body, "consent": False}).status_code == 422
    before = sup.get("/api/super/leads/new-count").json()["new"]
    r = Api().post("/api/contact", body)
    assert sup.get("/api/super/leads/new-count").json()["new"] == before + 1      # the number on the Enquiries menu item
    assert admin.get("/api/super/leads/new-count").status_code == 403            # super admins only
    assert r.status_code == 200 and r.json()["ref"].startswith("HXQ-") and len(r.json()["next_steps"]) == 4
    bot = Api().post("/api/contact", {**body, "website": "spam.example"})
    assert bot.status_code == 200                                     # answered normally, but nothing is kept
    leads = sup.get("/api/super/leads?kind=SALES").json()["leads"]
    mine = [x for x in leads if x["email"] == "meera@acme-hiring.example"]
    assert len(mine) == 1 and mine[0]["status"] == "NEW" and mine[0]["company"] == "Acme Hiring Pvt"
    lid = mine[0]["id"]
    x = sup.patch(f"/api/super/leads/{lid}", {"status": "DEMO", "note": "Demo on Thursday"}).json()
    assert x["status"] == "DEMO" and [n["text"] for n in x["notes"]][-2:] == ["Status: NEW → DEMO", "Demo on Thursday"]
    assert sup.patch(f"/api/super/leads/{lid}", {"status": "RESOLVED"}).status_code == 422          # not a sales status
    from forgeiq.billing import DEFAULT_PLAN
    made = sup.post("/api/super/companies", {"name": "Acme Hiring Pvt", "contact_name": "Meera Iyer", "contact_email": "meera@acme-hiring.example",
                                             "plan": DEFAULT_PLAN, "admin_name": "Meera Iyer", "admin_email": "meera@acme-hiring.example", "lead_id": lid})
    assert made.status_code == 200, made.text
    won = next(x for x in sup.get("/api/super/leads?kind=SALES").json()["leads"] if x["id"] == lid)
    assert won["status"] == "WON" and won["customer"]["name"] == "Acme Hiring Pvt"
    # a signed-in admin's support request is linked to their company and listed for them
    me = admin.get("/api/auth/me").json()["user"]
    admin.post("/api/contact", {"kind": "SUPPORT", "name": me["display_name"], "email": me["email"], "message": "A candidate cannot open the link.", "consent": True})
    reqs = admin.get("/api/support/my-requests").json()
    assert reqs and reqs[0]["kind_label"] == "Customer support" and reqs[0]["status"] == "NEW"
    assert admin.get("/api/super/leads").status_code == 403


def test_failed_webhook_is_retried_with_the_same_id_then_resent(admin, monkeypatch):
    from datetime import timedelta

    from forgeiq import integrations
    from forgeiq import models as m
    from forgeiq.db import session_scope
    got, answer = [], [500]

    class R:
        @property
        def status_code(self):
            return answer[0]

    def fake_post(url, content, headers):
        got.append((json.loads(content), headers))
        raw.append(content)
        return R()
    raw = []
    monkeypatch.setattr(integrations, "_http_post", fake_post)
    h = admin.put("/api/admin/integrations/webhook", {"url": "http://localhost:9/hook", "enabled": True}).json()
    from sqlalchemy import select
    with session_scope() as db:
        oid = db.execute(select(m.User.org_id).where(m.User.email == "admin@forgeiq.demo")).scalar_one()
        integrations.fire(db, oid, "candidate.decision", {"session_id": "x", "decision": "HIRED"})
    first, hd = got[-1]
    assert hd["x-hexaiq-delivery"] == first["id"] and hd["x-hexaiq-attempt"] == "1"
    with session_scope() as db:
        d = db.get(m.WebhookDelivery, first["id"])
        assert not d.ok and d.next_attempt_at is not None and "Retry 1 of 5" in d.error
        d.next_attempt_at = d.next_attempt_at - timedelta(minutes=2)   # its retry time has come
        db.commit()
        answer[0] = 200
        assert integrations.retry_due(db) == 1
    again, hd2 = got[-1]
    assert again == first and hd2["x-hexaiq-attempt"] == "2"          # same id, same signed body: receivers can drop repeats
    assert hd2["x-hexaiq-signature"] == "sha256=" + hmac.new(h["secret"].encode(), raw[-1], hashlib.sha256).hexdigest()
    rows = admin.get("/api/admin/integrations/webhook").json()["deliveries"]
    mine = next(x for x in rows if x["id"] == first["id"])
    assert mine["ok"] and mine["attempts"] == 2 and mine["next_attempt_at"] is None
    r = admin.post(f"/api/admin/integrations/webhook/deliveries/{first['id']}/resend", {})
    assert r.status_code == 200 and r.json()["attempts"] == 3
    assert admin.get("/api/cron/webhooks").status_code == 404           # the sweep needs the cron secret
    admin.put("/api/admin/integrations/webhook", {"url": "", "enabled": False})


def test_reply_cut_off_by_length_is_free_and_flagged(admin):
    from conftest import started
    from forgeiq import providers

    class CutOff(providers.ReplayProvider):
        def stream_completion(self, system, messages, max_tokens, meta=None):
            yield {"type": "delta", "text": "Here is the code:\n\n```python\ndef solve(p):\n    x = ["}
            yield {"type": "final", "request_id": "cut", "stop_reason": "length", "usage": {"input_tokens": 50, "output_tokens": 4000}}
    aid, cand, sid = started(admin)
    before = cand.get(f"/api/sessions/{sid}").json()["prompts"]["used"]
    prev = providers._override
    providers.set_provider_override(CutOff())
    try:
        r = cand.post(f"/api/sessions/{sid}/ai/requests", {"text": "Write solve(payload) for the settlement problem.", "idempotency_key": "cut-off-001"})
        assert r.status_code == 200 and r.json()["state"] == "COMPLETED", r.text
    finally:
        providers.set_provider_override(prev)
    st = cand.get(f"/api/sessions/{sid}").json()
    assert st["prompts"]["used"] == before and st["code_revision"] == 1           # not counted, editor untouched
    msg = [x for x in cand.get(f"/api/sessions/{sid}/messages").json() if x["role"] == "assistant"][-1]
    assert msg["evidence"]["truncated"] is True and msg["code_artifact"] is None
