"""Assessment lifecycle, invitations/email, proctoring, credits and dashboard statistics."""
import httpx
import pytest

from conftest import Api, ask, launch, started
from forgeiq import mailer
from forgeiq.config import get_settings

VID = lambda admin: next(c for c in admin.get("/api/challenges").json() if c["slug"] == "payment-settlement")["versions"][-1]["id"]
BASE = lambda admin, **kw: {"title": "Lifecycle test", "challenge_version_id": VID(admin), "token_budget": 15000, "time_limit_s": 2700,
                            "warn_thresholds": [0.7, 0.9], **kw}


def test_lifecycle_duplicate_archive_delete_and_preview(admin):
    r = admin.post("/api/assessments", BASE(admin, candidates=[{"email": "life1@test.invalid", "name": "Life One"}], pass_mark=70,
                                            skill_tags=["python", "debugging"], difficulty="hard")).json()
    aid, sid = r["id"], r["sessions"][0]["session_id"]
    row = next(a for a in admin.get("/api/assessments").json() if a["id"] == aid)
    assert row["pass_mark"] == 70 and row["skill_tags"] == ["python", "debugging"] and row["difficulty"] == "hard" and not row["archived"]
    copy = admin.post(f"/api/assessments/{aid}/duplicate").json()
    crow = next(a for a in admin.get("/api/assessments").json() if a["id"] == copy["id"])
    assert crow["sessions"] == 0 and crow["pass_mark"] == 70 and crow["title"].endswith("(copy)")
    more = admin.post(f"/api/assessments/{copy['id']}/candidates", {"candidates": [{"email": "life2@test.invalid", "name": "Two"}, {"email": "life2@test.invalid"}]}).json()
    assert len(more["sessions"]) == 1                                   # duplicates in an upload are collapsed
    assert admin.post(f"/api/assessments/{copy['id']}/candidates", {"candidates": [{"email": "not-an-email"}]}).status_code == 422
    # archive blocks new starts; un-archive allows them
    assert admin.post(f"/api/assessments/{aid}/archive").json() == {"archived": True}
    cand = Api()
    cand.join(r["sessions"][0]["join_token"])
    assert cand.post(f"/api/sessions/{sid}/start").json()["error"]["code"] == "archived"
    assert admin.post(f"/api/assessments/{aid}/archive").json() == {"archived": False}
    assert cand.post(f"/api/sessions/{sid}/start").status_code == 200
    # evidence exists now -> cannot delete; the untouched copy can be deleted
    assert admin.c.delete(f"/api/assessments/{aid}", headers={"x-csrf-token": admin.csrf}).status_code == 409
    assert admin.c.delete(f"/api/assessments/{copy['id']}", headers={"x-csrf-token": admin.csrf}).json() == {"deleted": True}
    pv = admin.get(f"/api/challenge-versions/{VID(admin)}/preview").json()
    assert pv["hidden_counts"] == {"BUILD": 11, "DEBUG": 3} and all(t["key"][0] in "PD" for t in pv["public_tests"])
    assert "reference" not in str(pv) and "Z9" not in str(pv)          # candidate view: no hidden data
    assert cand.get(f"/api/challenge-versions/{VID(admin)}/preview").status_code == 403
    assert admin.post("/api/assessments", BASE(admin, candidates=[{"email": "x@test.invalid"}], deadline_at="2020-01-01T00:00:00Z")).status_code == 422


def test_email_templates_placeholders_and_preview(admin):
    d = admin.get("/api/email-templates").json()
    default = next(t for t in d["templates"] if t["is_default"])
    assert {"candidate_name", "assessment_link", "assessment_deadline", "company_name"} <= set(d["placeholders"])
    assert d["provider"]["ready"] is False and "No email provider is configured" in d["provider"]["reason"] and d["provider"]["missing"] == ["SMTP_USER", "SMTP_PASSWORD"]
    body = {"name": "Custom", "subject": "Hello {{candidate_name}} - {{assessment_name}}", "body": "Hi {{candidate_name}},\n\nLink:\n{{assessment_link}}\n\n{{unknown_field}} <script>alert(1)</script>",
            "support_contact": "talent@example.test", "footer": "Confidential - {{company_name}}"}
    pv = admin.post("/api/email-templates/preview", body).json()
    assert pv["subject"] == "Hello Priya Sharma - Backend Engineer Assessment" and pv["unresolved_placeholders"] == ["unknown_field"]
    assert "<script>" not in pv["html"] and "&lt;script&gt;" in pv["html"] and "Open your assessment" in pv["html"] and "Hexaware Technologies" in pv["html"]
    t = admin.post("/api/email-templates", body).json()
    upd = admin.put(f"/api/email-templates/{t['id']}", {**body, "subject": "Changed {{assessment_name}}"}).json()
    assert upd["subject"].startswith("Changed")
    assert admin.c.delete(f"/api/email-templates/{default['id']}", headers={"x-csrf-token": admin.csrf}).status_code == 409
    assert admin.c.delete(f"/api/email-templates/{t['id']}", headers={"x-csrf-token": admin.csrf}).json() == {"deleted": True}


class FakeResp:
    def __init__(self, code, data):
        self.status_code, self._d, self.text = code, data, str(data)

    def json(self):
        return self._d


def test_invitations_are_never_reported_sent_unless_the_provider_accepted(admin, monkeypatch):
    # 1) no provider configured -> logged as NOT_CONFIGURED, nothing sent
    r = admin.post("/api/assessments", BASE(admin, candidates=[{"email": "inv1@test.invalid", "name": "Inv One"}], send_email=True)).json()
    assert r["sessions"][0]["email_status"] == "NOT_CONFIGURED"
    log = admin.get(f"/api/assessments/{r['id']}/invitations").json()
    inv = log["invitations"][0]
    assert inv["email_status"] == "NOT_CONFIGURED" and inv["sent_at"] is None and inv["participation"] == "READY" and inv["name"] == "Inv One"
    # 2) provider configured and accepts -> SENT with provider id; old link revoked on resend
    s = get_settings()
    monkeypatch.setattr(s, "resend_api_key", "re_test"); monkeypatch.setattr(s, "email_from", "assessments@example.test")
    sent = []
    monkeypatch.setattr(mailer.httpx, "post", lambda url, **kw: (sent.append(kw["json"]), FakeResp(200, {"id": "msg_123"}))[1])
    out = admin.post(f"/api/invitations/{inv['id']}/resend", {}).json()
    assert out["email_status"] == "SENT" and sent[0]["to"] == ["inv1@test.invalid"] and out["join_url"].split("join=")[1] in sent[0]["html"]
    assert "Inv One" in sent[0]["text"] and "45 minutes" in sent[0]["text"]
    assert Api().c.post("/api/auth/join", json={"token": r["sessions"][0]["join_token"]}).status_code == 401      # first link revoked
    assert Api().c.post("/api/auth/join", json={"token": out["join_url"].split("join=")[1]}).status_code == 200
    # 3) provider rejects / unreachable -> FAILED, with the reason
    r2 = admin.post("/api/assessments", BASE(admin, candidates=[{"email": "inv2@test.invalid"}])).json()
    inv2 = admin.get(f"/api/assessments/{r2['id']}/invitations").json()["invitations"][0]
    assert inv2["email_status"] == "NOT_SENT"
    monkeypatch.setattr(mailer.httpx, "post", lambda url, **kw: FakeResp(403, {"message": "domain not verified"}))
    assert admin.post(f"/api/invitations/{inv2['id']}/resend", {}).json()["email_status"] == "FAILED"

    def boom(url, **kw):
        raise httpx.ConnectError("down")
    monkeypatch.setattr(mailer.httpx, "post", boom)
    again = admin.post(f"/api/invitations/{inv2['id']}/resend", {}).json()
    assert again["email_status"] == "FAILED" and "could not reach" in again["email_error"]


@pytest.mark.parametrize("policy,expected", [("flag", "flagged"), ("auto_submit", "submitted")])
def test_proctoring_requires_consent_counts_violations_and_applies_policy(admin, evaluator, policy, expected):
    r = admin.post("/api/assessments", BASE(admin, candidates=[{"email": f"proc-{policy}@test.invalid"}],
                                            proctoring={"enabled": True, "tab_switch": True, "fullscreen": True, "paste": False, "max_warnings": 2, "policy": policy})).json()
    cand = Api()
    sid = cand.join(r["sessions"][0]["join_token"])
    assert cand.post(f"/api/sessions/{sid}/start").json()["error"]["code"] == "consent_required"
    st = cand.post(f"/api/sessions/{sid}/start", {"consent": True}).json()
    assert st["status"] == "ACTIVE" and st["proctoring"]["enabled"] and st["proctoring"]["violations"] == 0
    assert cand.post(f"/api/sessions/{sid}/integrity", {"type": "large_paste", "meta": {"chars": 900}}).json() == {"ok": True}  # paste monitoring is off
    a = cand.post(f"/api/sessions/{sid}/integrity", {"type": "tab_hidden", "meta": {}}).json()
    b = cand.post(f"/api/sessions/{sid}/integrity", {"type": "fullscreen_exit", "meta": {}}).json()
    assert (a["violations"], a["action"], b["violations"], b["action"]) == (1, "warned", 2, "warned")
    c = cand.post(f"/api/sessions/{sid}/integrity", {"type": "tab_hidden", "meta": {}}).json()
    assert c["violations"] == 3 and c["action"] == expected
    status = cand.get(f"/api/sessions/{sid}/result").json()["status"]
    assert (status == "ACTIVE") == (policy == "flag")
    types = [i["type"] for i in evaluator.get(f"/api/review/sessions/{sid}").json()["integrity"]]
    assert "proctoring_consent" in types and types.count("tab_hidden") == 2 and (("proctoring_auto_submit" in types) == (policy == "auto_submit"))


def test_non_proctored_assessment_needs_no_consent_and_never_enforces(admin):
    _, cand, sid = started(admin)
    st = cand.get(f"/api/sessions/{sid}").json()
    assert st["proctoring"] == {"enabled": False}
    for _ in range(6):
        assert cand.post(f"/api/sessions/{sid}/integrity", {"type": "tab_hidden", "meta": {}}).json() == {"ok": True}
    assert cand.get(f"/api/sessions/{sid}").json()["status"] == "ACTIVE"


def test_credit_percentages_follow_real_usage_and_dashboard_stats(admin):
    _, cand, sid = started(admin, budget=5000)
    ask(cand, sid, "Write solve(payload) returning net_paise, count and transaction_ids.")
    b = cand.get(f"/api/sessions/{sid}").json()["budget"]
    used_pct = round(100 * b["consumed"] / b["budget"], 1)
    assert 0 < used_pct < 100 and round(100 * b["available"] / b["budget"], 1) == round(100 - used_pct, 1) and b["reserved"] == 0
    cand.post(f"/api/sessions/{sid}/submit", {})
    stats = admin.get("/api/admin/overview").json()["stats"]
    assert stats["assessments_total"] >= 1 and stats["candidates_scored"] >= 1 and stats["passed"] + stats["failed"] == stats["candidates_scored"]
    assert 0 <= stats["average_score"] <= 100 and stats["completion_rate"] is not None


def test_gmail_smtp_delivery_path(admin, monkeypatch):
    import smtplib
    s = get_settings()
    monkeypatch.setattr(s, "smtp_user", "sender@gmail.test"); monkeypatch.setattr(s, "smtp_password", "abcd efgh ijkl mnop")
    calls = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout=None): calls["server"] = (host, port)
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def ehlo(self): calls["ehlo"] = calls.get("ehlo", 0) + 1
        def starttls(self): calls["tls"] = True
        def login(self, u, p): calls["login"] = (u, p)
        def send_message(self, msg):
            calls["msg"] = msg
            return calls.get("refuse", {})

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    r = admin.post("/api/assessments", BASE(admin, candidates=[{"email": "smtp1@test.invalid", "name": "Smtp One"}], send_email=True)).json()
    assert r["sessions"][0]["email_status"] == "SENT"
    assert calls["server"] == ("smtp.gmail.com", 587) and calls["tls"] and calls["login"] == ("sender@gmail.test", "abcdefghijklmnop")
    assert calls["msg"]["To"] == "smtp1@test.invalid" and "Hexaware Technologies" in calls["msg"]["Subject"]
    assert admin.get("/api/email-templates").json()["provider"] == {"ready": True, "provider": "smtp", "from": "sender@gmail.test", "host": "smtp.gmail.com"}

    class BadLogin(FakeSMTP):
        def login(self, u, p): raise smtplib.SMTPAuthenticationError(535, b"bad credentials")

    class Closed(FakeSMTP):   # Gmail blocking a cloud server: the connection is closed while sending
        def send_message(self, msg): raise smtplib.SMTPServerDisconnected("Connection unexpectedly closed")

    monkeypatch.setattr(smtplib, "SMTP", Closed)
    r = admin.post("/api/assessments", BASE(admin, candidates=[{"email": "smtp0@test.invalid", "name": "Smtp Zero"}], send_email=True)).json()
    s0 = r["sessions"][0]
    assert s0["email_status"] == "FAILED" and "during send" in s0["email_error"] and "office365" in s0["email_error"], s0

    monkeypatch.setattr(smtplib, "SMTP", BadLogin)
    r2 = admin.post("/api/assessments", BASE(admin, candidates=[{"email": "smtp2@test.invalid"}], send_email=True)).json()
    assert r2["sessions"][0]["email_status"] == "FAILED" and "rejected the sign-in" in r2["sessions"][0]["email_error"]


def test_resend_is_used_only_with_a_sender_on_your_own_domain(monkeypatch):
    from forgeiq import mailer
    from forgeiq.config import get_settings
    s = get_settings()
    monkeypatch.setattr(s, "resend_api_key", "re_test"); monkeypatch.setattr(s, "smtp_user", "sender@gmail.test")
    monkeypatch.setattr(s, "smtp_password", "x"); monkeypatch.setattr(s, "smtp_host", "smtp-relay.brevo.com")
    monkeypatch.setattr(s, "email_from", "HexaIQ <someone@gmail.com>")
    assert mailer.provider_status()["provider"] == "smtp"            # Gmail sender: Resend would refuse it
    monkeypatch.setattr(s, "email_from", "HexaIQ <assessments@company.example>")
    assert mailer.provider_status()["provider"] == "resend"
