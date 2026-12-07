"""Option 1: a company brings its own AI key. Fixtures only (httpx.MockTransport): no network, nothing charged."""
import json

import httpx

from conftest import Api, VAGUE, ask, launch
from forgeiq import billing, providers
from forgeiq import models as m
from forgeiq.db import session_scope
from forgeiq.providers import AICreditsProvider
from test_billing import _company, _super

KEY = "sk-own-" + "7" * 40


def _service(seen, key_ok=True):
    def handler(r: httpx.Request):
        seen.append(r)
        if r.headers.get("authorization") != f"Bearer {KEY}" or not key_ok:
            return httpx.Response(401, json={"error": {"message": "bad key"}})
        if r.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "gpt-own-1"}, {"id": "gpt-own-eval"}]})
        body = "".join(f"data: {json.dumps(c)}\n\n" for c in [
            {"id": "x", "choices": [{"index": 0, "delta": {"content": "Here is a plan."}, "finish_reason": None}]},
            {"id": "x", "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 500, "completion_tokens": 20, "total_tokens": 520}}]) + "data: [DONE]\n\n"
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=body.encode())
    return httpx.MockTransport(handler)


def _own_company(sup, name):
    oid, email, pw = _company(sup, name, model="own_key", licence_fee=20000, platform_fee_per_attempt=60)
    a = Api(email, pw)
    assert a.post("/api/auth/change-password", {"current_password": pw, "new_password": "Own-key-pass-9"}).status_code == 200
    return oid, Api(email, "Own-key-pass-9")


def test_company_connects_its_own_key_and_assessments_run_on_it(admin, monkeypatch):
    sup = _super()
    oid, co = _own_company(sup, "Own Key Ltd")
    st = co.get("/api/admin/own-ai").json()
    assert st["applies"] and not st["connected"] and {p["id"] for p in st["presets"]} >= {"openai", "aicredits"}
    # no key yet: assessments cannot be created on HexaIQ's AI by mistake
    vid = next(c for c in co.get("/api/challenges").json() if c["slug"] == "payment-settlement")["versions"][-1]["id"]
    r = co.post("/api/assessments", {"title": "Needs key", "challenge_version_id": vid, "token_budget": 15000, "time_limit_s": 2700, "warn_thresholds": [0.7, 0.9]})
    assert r.status_code == 503 and "own AI key" in r.json()["error"]["message"]

    seen = []
    monkeypatch.setattr(AICreditsProvider, "transport", _service(seen))
    bad = co.put("/api/admin/own-ai", {"preset": "openai", "api_key": "sk-wrong", "model": "gpt-own-1"})
    assert bad.status_code == 422 and not co.get("/api/admin/own-ai").json()["connected"]          # a refused key is never saved
    ok = co.put("/api/admin/own-ai", {"preset": "openai", "api_key": KEY, "model": "gpt-own-1", "eval_model": "gpt-own-eval"})
    assert ok.status_code == 200, ok.text
    v = ok.json()
    assert v["connected"] and v["key_hint"].endswith("7777") and KEY not in ok.text and v["base_url"] == "https://api.openai.com/v1"
    with session_scope() as db:
        stored = db.get(m.Organization, oid).ai_settings
        assert KEY not in json.dumps(stored) and stored["key_sealed"].startswith("v1:")            # sealed at rest
    assert KEY not in sup.get(f"/api/super/companies/{oid}").text
    assert sup.get(f"/api/super/companies/{oid}").json()["own_ai"]["connected"]

    # new assessments use the company's key; the candidate's assistant calls the company's AI service
    aid, [(cand, sid)] = launch(co, slug="payment-settlement")
    a = co.get(f"/api/assessments/{aid}").json()
    assert a["provider"] == "own_key" and a["model"] == "gpt-own-1" and a["mode"] == "LIVE"
    assert cand.post(f"/api/sessions/{sid}/start", {"consent": True}).status_code == 200
    seen.clear()
    ask(cand, sid, VAGUE)
    chat = [r for r in seen if r.url.path.endswith("/chat/completions")]
    assert chat and chat[0].url.host == "api.openai.com" and chat[0].headers["authorization"] == f"Bearer {KEY}"
    assert "max_completion_tokens" in json.loads(chat[0].content)                                   # OpenAI's parameter name

    # the key can be kept while the model changes; another company and the platform never use it
    assert co.put("/api/admin/own-ai", {"preset": "openai", "model": "gpt-own-eval"}).json()["model"] == "gpt-own-eval"
    assert providers.own_ai_for(admin.get("/api/auth/me").json()["org"]["id"]) is None
    assert co.delete("/api/admin/own-ai").json()["connected"] is False


def test_own_key_plan_bills_licence_and_platform_fee_but_no_ai():
    b = billing.bill({"model": "own_key", "licence_fee": 20000, "platform_fee_per_attempt": 60, "included_attempts": 100, "tax_pct": 18},
                     {"attempts": 600, "ai_cost": 5000.0, "tokens": 9_000_000})
    assert b["subtotal"] == 50000.0 and b["total"] == 59000.0                                      # 20,000 + 500 x 60, +18% GST
    assert not any("AI usage" in x["description"] or "margin" in x["description"] for x in b["lines"])


def test_companies_on_hexaiqs_ai_cannot_store_a_key(admin):
    sup = _super()
    oid, email, pw = _company(sup, "Platform AI Co")
    co = Api(email, pw)
    co.post("/api/auth/change-password", {"current_password": pw, "new_password": "Plat-ai-pass-9"})
    co = Api(email, "Plat-ai-pass-9")
    assert co.get("/api/admin/own-ai").json()["applies"] is False
    assert co.put("/api/admin/own-ai", {"preset": "openai", "api_key": KEY, "model": "gpt-own-1"}).status_code == 409
