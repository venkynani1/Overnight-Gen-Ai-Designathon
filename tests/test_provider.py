"""AICredits adapter, verified against recorded-shape FIXTURES only (httpx.MockTransport). No network and no
paid request is made here; live behaviour stays unverified until a real key is connected."""
import json
from decimal import Decimal

import httpx
import pytest

from conftest import VAGUE, apply_last, ask, run, started
from forgeiq import providers
from forgeiq.config import get_settings
from forgeiq.providers import AICreditsProvider, ProviderConfigError, ProviderRejected, normalize_openai_usage


def sse(*chunks, done=True):
    body = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + ("data: [DONE]\n\n" if done else "")
    return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=body.encode())


def chunk(text=None, usage=None, finish=None):
    c = {"id": "chatcmpl-fixture-1", "choices": [{"index": 0, "delta": ({"content": text} if text else {}), "finish_reason": finish}]}
    if usage:
        c["usage"] = usage
    return c


@pytest.fixture
def configured(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "aicredits_api_key", "sk-" + "0" * 64)
    monkeypatch.setattr(s, "aicredits_model", "anthropic/claude-sonnet-5.5")
    seen = []

    def use(handler):
        def wrapped(request):
            seen.append(request)
            return handler(request)
        monkeypatch.setattr(AICreditsProvider, "transport", httpx.MockTransport(wrapped))
        return seen
    return use


def test_missing_credentials_is_not_configured_and_makes_no_request(monkeypatch):
    monkeypatch.setattr(get_settings(), "aicredits_api_key", "")
    monkeypatch.setattr(AICreditsProvider, "transport", httpx.MockTransport(lambda r: pytest.fail("no request may be sent")))
    p = AICreditsProvider()
    assert p.validate_configuration() == {"ready": False, "state": "not_configured", "reason": "AICREDITS_API_KEY is not set."}
    with pytest.raises(ProviderConfigError):
        list(p.stream_completion("s", [{"role": "user", "content": "hi"}], 50))
    monkeypatch.setattr(get_settings(), "ai_mode", "live")
    st = providers.provider_state()
    assert st["mode"] == "LIVE" and st["ready"] is False and st["state"] == "not_configured"     # never a silent REPLAY


def test_request_shape_auth_streaming_and_final_usage(configured):
    seen = configured(lambda r: sse(chunk("def solve"), chunk("(p): pass"), chunk(usage={"prompt_tokens": 900, "completion_tokens": 40, "total_tokens": 940}, finish="stop")))
    p = AICreditsProvider()
    evs = list(p.stream_completion("SYSTEM", [{"role": "user", "content": "write it"}], 300))
    req = seen[0]
    body = json.loads(req.content)
    assert str(req.url) == "https://api.aicredits.in/v1/chat/completions" and req.headers["authorization"] == "Bearer sk-" + "0" * 64
    assert body["model"] == "anthropic/claude-sonnet-5.5" and body["stream"] is True and body["max_tokens"] == 300
    assert body["messages"][0] == {"role": "system", "content": "SYSTEM"} and "cache" not in body        # caching is off unless enabled
    assert [e["type"] for e in evs] == ["start", "delta", "delta", "final"] and "".join(e.get("text", "") for e in evs) == "def solve(p): pass"
    assert evs[-1]["usage"]["prompt_tokens"] == 900 and "usage_source" not in evs[-1]
    assert p.normalize_usage(evs[-1]["usage"]) == {"uncached_input_tokens": 900, "cache_write_input_tokens": 0, "cache_read_input_tokens": 0, "output_tokens": 40, "processed_tokens": 940}


def test_cache_option_is_sent_only_when_enabled_for_a_claude_model(configured, monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_prompt_caching", True)
    assert AICreditsProvider().build_request("S", [], 10)["cache"] is True
    assert "cache" not in AICreditsProvider("openai/gpt-5").build_request("S", [], 10)
    assert AICreditsProvider().capabilities()["prompt_caching"] == "implemented, not verified"


def test_cached_tokens_are_a_subset_of_prompt_tokens_never_double_counted():
    n = normalize_openai_usage({"prompt_tokens": 1000, "completion_tokens": 100, "prompt_tokens_details": {"cached_tokens": 600}})
    assert n == {"uncached_input_tokens": 400, "cache_write_input_tokens": 0, "cache_read_input_tokens": 600, "output_tokens": 100, "processed_tokens": 1100}
    assert normalize_openai_usage({"prompt_tokens": 10, "completion_tokens": 1, "prompt_tokens_details": {"cached_tokens": 99}})["uncached_input_tokens"] == 0


def test_missing_usage_is_labelled_unknown_estimate_not_zero(configured):
    configured(lambda r: sse(chunk("x" * 300), chunk(finish="stop")))
    final = list(AICreditsProvider().stream_completion("S" * 30, [{"role": "user", "content": "q"}], 300))[-1]
    assert final["usage_source"] == "unknown_estimated" and final["usage"]["completion_tokens"] == 100 and final["usage"]["prompt_tokens"] > 0


@pytest.mark.parametrize("status,kind,retryable", [(401, "authentication_error", False), (402, "insufficient_quota", False), (429, "rate_limit_error", True),
                                                   (503, "service_unavailable", False), (504, "gateway_timeout", True)])
def test_documented_errors_become_structured_rejections(configured, status, kind, retryable):
    configured(lambda r: httpx.Response(status, json={"error": {"message": "secret detail sk-should-not-leak", "type": kind, "code": status}}))
    with pytest.raises(ProviderRejected) as e:
        list(AICreditsProvider().stream_completion("S", [{"role": "user", "content": "q"}], 50))
    assert (e.value.status, e.value.kind, e.value.retryable) == (status, kind, retryable) and "sk-" not in str(e.value)


def test_interrupted_stream_is_ambiguous_not_a_clean_rejection(configured):
    configured(lambda r: sse(chunk("partial"), {"error": {"message": "upstream reset"}}, done=False))
    with pytest.raises(RuntimeError):
        list(AICreditsProvider().stream_completion("S", [{"role": "user", "content": "q"}], 50))


def test_connection_verification_uses_free_endpoints_only(configured):
    def handler(r):
        if r.url.path == "/health":
            return httpx.Response(200, json={"status": "ok"})
        if r.url.path == "/api/models":
            return httpx.Response(200, json={"data": [{"id": "anthropic/claude-sonnet-5.5", "endpoints": ["/v1/chat/completions", "/v1/messages"]}]})
        if r.url.path == "/v1/credits":
            return httpx.Response(200, json={"balance": 100})
        pytest.fail(f"unexpected paid or unknown call: {r.url.path}")
    seen = configured(handler)
    v = AICreditsProvider().verify_connection()
    assert v["ok"] and [c["check"] for c in v["checks"]] == ["gateway_health", "model_available", "credentials"]
    assert all(r.method == "GET" for r in seen)
    bad = AICreditsProvider("anthropic/not-a-model").verify_connection()
    assert not bad["ok"] and "not in the catalogue" in next(c["detail"] for c in bad["checks"] if c["check"] == "model_available")


def test_live_launch_requires_a_passing_connection_check(admin, configured, monkeypatch):
    configured(lambda r: httpx.Response(401, json={"error": {"message": "bad key", "type": "authentication_error", "code": 401}}) if r.url.path == "/v1/credits"
               else httpx.Response(200, json={"data": [{"id": "anthropic/claude-sonnet-5.5"}]}))
    monkeypatch.setattr(get_settings(), "ai_mode", "live")
    vid = next(c for c in admin.get("/api/challenges").json() if c["slug"] == "payment-settlement")["versions"][0]["id"]
    r = admin.post("/api/assessments", {"title": "live", "challenge_version_id": vid, "token_budget": 15000, "time_limit_s": 2700, "warn_thresholds": [0.7, 0.9], "candidate_emails": ["v@test.invalid"]})
    assert r.status_code == 503 and "connection check failed" in r.json()["error"]["message"] and "invalid, expired" in r.json()["error"]["message"]


def test_test_mode_fixtures_follow_the_reservation_policy(admin, monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_mode", "test")
    _, cand, sid = started(admin, prompts=5)
    st = cand.get(f"/api/sessions/{sid}").json()
    assert st["mode"] == "TEST"
    assert ask(cand, sid, VAGUE + " [fixture:rate_limit]").json()["state"] == "FAILED_PRE_PROVIDER"
    assert cand.get(f"/api/sessions/{sid}").json()["prompts"]["used"] == 0            # definite rejection: prompt returned
    assert ask(cand, sid, VAGUE + " [fixture:timeout]").json()["state"] == "PENDING_RECONCILIATION"
    assert cand.get(f"/api/sessions/{sid}").json()["prompts"]["used"] == 1            # ambiguous: stays counted, no auto-refund
    assert ask(cand, sid, VAGUE + " [fixture:cache_read]").json()["state"] == "COMPLETED"
    assert ask(cand, sid, VAGUE + " [fixture:no_usage]").json()["state"] == "COMPLETED"
    apply_last(cand, sid)
    assert run(cand, sid, "PUBLIC")["status"] == "COMPLETED"                           # fixture code still runs on the REAL runner
    assert cand.get(f"/api/sessions/{sid}").json()["prompts"] == {"limit": 5, "used": 3, "pending": 0, "remaining": 2}


def test_test_mode_is_refused_on_hosted_deployments(monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_mode", "test")
    monkeypatch.setenv("VERCEL", "1")
    st = providers.provider_state()
    assert st["ready"] is False and st["state"] == "refused"
    with pytest.raises(ProviderConfigError):
        providers.default_provider_for_new_assessment()


def test_a_second_model_can_score_prompts_and_both_models_are_checked(configured, monkeypatch):
    from types import SimpleNamespace

    from forgeiq import scoring
    monkeypatch.setattr(get_settings(), "aicredits_eval_model", "openai/gpt-6-luna")
    live = SimpleNamespace(provider="aicredits", model_id="anthropic/claude-haiku-5.5")
    assert scoring.evaluator_model(live) == "openai/gpt-6-luna" and isinstance(scoring.get_grader(live), scoring.ClaudeGrader)
    assert isinstance(scoring.get_grader(SimpleNamespace(provider="replay", model_id="replay-script-1")), scoring.HeuristicGrader)   # replay never claims a model score
    monkeypatch.setattr(get_settings(), "aicredits_eval_model", "")
    assert scoring.evaluator_model(live) == "anthropic/claude-haiku-5.5"
    monkeypatch.setattr(get_settings(), "aicredits_eval_model", "openai/gpt-6-luna")
    configured(lambda r: httpx.Response(200, json={"data": [{"id": "anthropic/claude-sonnet-5.5", "endpoints": ["/v1/chat/completions"]}], "balance": 5}))
    checks = {c["check"]: c["ok"] for c in AICreditsProvider().verify_connection()["checks"]}
    assert checks["model_available"] is True and checks["evaluator_model_available"] is False     # a missing evaluator model fails the check
