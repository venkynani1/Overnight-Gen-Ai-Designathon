"""AC 5, 6, 7, 8: reservations, idempotency, streaming/cache normalisation, context packing, budget exhaustion."""
import threading

from sqlalchemy import func, select

import forgeiq.api as api_mod
from conftest import REFINE, VAGUE, apply_last, ask, run, save, started
from forgeiq import context as ctxmod
from forgeiq import ledger, providers, tasks
from forgeiq import models as m
from forgeiq.db import session_scope
from forgeiq.providers import ReplayProvider, normalize_anthropic_usage


def _ledger(sid):
    with session_scope() as db:
        rows = db.execute(select(m.TokenLedger.entry_type, func.count()).where(m.TokenLedger.session_id == sid).group_by(m.TokenLedger.entry_type)).all()
        sess = db.get(m.Session, sid)
        return dict(rows), ledger.balance(db, sid, sess.token_budget)


def test_same_idempotency_key_invokes_and_settles_once(admin):
    _, cand, sid = started(admin)
    a = ask(cand, sid, VAGUE, key="same-key-0001").json()
    b = ask(cand, sid, VAGUE, key="same-key-0001").json()
    assert a["id"] == b["id"] and a["created"] and not b["created"]
    tasks.generate(a["id"])  # duplicate worker delivery / retry is a no-op
    counts, bal = _ledger(sid)
    assert counts == {"RESERVE": 1, "SETTLE": 1}
    assert bal["reserved"] == 0 and bal["consumed"] == a["processed_tokens"] or bal["consumed"] > 0
    with session_scope() as db:
        req = db.get(m.ModelRequest, a["id"])
        assert ledger.settle(db, req, {"input_tokens": 1, "output_tokens": 1}, normalize_anthropic_usage({"input_tokens": 1, "output_tokens": 1}), "x") is False
        assert db.execute(select(func.count()).select_from(m.PromptMessage).where(m.PromptMessage.session_id == sid)).scalar() == 2


def test_simultaneous_sends_cannot_both_reserve(admin, monkeypatch):
    """Two concurrent requests with different keys: the session row lock serialises them and only one is accepted."""
    _, cand, sid = started(admin)
    monkeypatch.setattr(api_mod, "enqueue", lambda *a: None)  # keep the first request in-flight (RESERVED)
    results = []

    def send(i):
        results.append(ask(cand, sid, VAGUE, key=f"concurrent-{i:04d}").status_code)

    ts = [threading.Thread(target=send, args=(i,)) for i in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(results) == [200, 409, 409, 409, 409, 409]
    counts, bal = _ledger(sid)
    assert counts == {"RESERVE": 1}
    assert bal["consumed"] == 0 and bal["reserved"] > 0 and bal["available"] == bal["budget"] - bal["reserved"]
    st = cand.get(f"/api/sessions/{sid}").json()["budget"]
    assert st["reserved"] == bal["reserved"] and st["available"] + st["reserved"] + st["consumed"] == st["budget"]


class CacheStreamProvider(ReplayProvider):
    """Provider-shaped fixture: cumulative streamed usage and Anthropic cache categories."""
    usage_source = "provider_final"

    def stream_completion(self, system, messages, max_tokens, meta=None):
        yield {"type": "start", "request_id": "msg_test", "usage": {"input_tokens": 40, "cache_creation_input_tokens": 100, "cache_read_input_tokens": 300, "output_tokens": 1}}
        for cum in (10, 50, 120):  # cumulative figures: must replace, never sum (sum would be 180)
            yield {"type": "delta", "text": "x" * 10}
            yield {"type": "usage", "usage": {"output_tokens": cum}}
        yield {"type": "final", "request_id": "msg_test", "stop_reason": "end_turn",
               "usage": {"input_tokens": 40, "cache_creation_input_tokens": 100, "cache_read_input_tokens": 300, "output_tokens": 120,
                         "cache_creation": {"ephemeral_5m_input_tokens": 100, "ephemeral_1h_input_tokens": 0}}}


def test_cumulative_streaming_and_cache_categories_counted_once(admin):
    _, cand, sid = started(admin)
    providers.set_provider_override(CacheStreamProvider())
    r = ask(cand, sid, VAGUE).json()
    assert r["processed_tokens"] == 40 + 100 + 300 + 120
    with session_scope() as db:
        e = db.execute(select(m.TokenLedger).where(m.TokenLedger.session_id == sid, m.TokenLedger.entry_type == "SETTLE")).scalar_one()
        assert (e.uncached_input_tokens, e.cache_write_input_tokens, e.cache_read_input_tokens, e.output_tokens) == (40, 100, 300, 120)
        assert e.consumed_delta == 560 and e.reconciliation_status == "final" and e.estimated_cost is None
        assert db.get(m.ModelRequest, r["id"]).provisional_output == 120
    _, bal = _ledger(sid)
    assert bal == {"budget": 15000, "consumed": 560, "reserved": 0, "available": 14440, "overrun": 0}


def test_context_packer_reduces_repetitive_history_and_keeps_required_content(admin):
    _, cand, sid = started(admin)
    long = VAGUE + " " + ("Please remember everything we discussed before. " * 12)
    for i in range(4):
        assert ask(cand, sid, f"{long} (attempt {i})").json()["state"] == "COMPLETED"
        apply_last(cand, sid)
    run(cand, sid, "PUBLIC")
    final_req = "Count each transaction_id once. UNIQUE-MARKER-REQUEST"
    prev = cand.post(f"/api/sessions/{sid}/ai/preview", {"text": final_req}).json()
    cmp_ = prev["comparison"]
    assert cmp_["estimated_input_avoided"] > 0 and cmp_["estimated_reduction_percent"] > 20
    assert "Counterfactual" in cmp_["label"] and prev["omitted"]
    assert cmp_["estimated_input_avoided"] == cmp_["full_history_input_estimate"] - cmp_["optimized_input_estimate"]
    assert ask(cand, sid, final_req).json()["state"] == "COMPLETED"
    with session_scope() as db:
        sess = db.get(m.Session, sid)
        cs = db.execute(select(m.ContextSnapshot).where(m.ContextSnapshot.session_id == sid).order_by(m.ContextSnapshot.created_at.desc())).scalars().first()
        out = cs.outbound
        last = out["messages"][-1]["content"]
        code = db.execute(select(m.CodeSnapshot).where(m.CodeSnapshot.session_id == sid, m.CodeSnapshot.sha256 == cs.code_sha)).scalars().first().content
        assert "## Language contract" in out["system"] and "sorted lexicographically" not in out["system"]    # no problem statement
        assert "public_test_feedback" not in last and "expected" not in last                                     # no test details
        assert last.endswith(final_req)                                                                            # request unchanged
        assert last.count(code) == 1 and sum(mm["content"].count("def solve") for mm in out["messages"]) == 1       # code exactly once
        assert "<session_state>" in last                                                                           # state only
        assert len(out["messages"]) == 1                                                                           # stateless: no history sent
        assert len(cs.omitted_message_ids) == 8 and not cs.retained_message_ids
        assert cs.packer_version == ctxmod.PACKER_VERSION and cs.full_history_estimate > cs.optimized_estimate
        assert db.execute(select(func.count()).select_from(m.PromptMessage).where(m.PromptMessage.session_id == sid)).scalar() == 10  # full history kept


def test_zero_and_negative_savings_are_reported_honestly(admin):
    _, cand, sid = started(admin)
    cmp_ = cand.post(f"/api/sessions/{sid}/ai/preview", {"text": VAGUE}).json()["comparison"]
    assert cmp_["estimated_input_avoided"] <= 0 and cmp_["estimated_reduction_percent"] <= 0   # first request: nothing to reduce
    assert ctxmod.comparison(0, 0)["estimated_reduction_percent"] == 0.0
    assert ctxmod.comparison(100, 130) == {**ctxmod.comparison(100, 130), "estimated_input_avoided": -30, "estimated_reduction_percent": -30.0}


def test_hints_are_deterministic_resource_guidance(admin):
    _, cand, sid = started(admin)
    ask(cand, sid, VAGUE)
    code = apply_last(cand, sid)["content"]
    run(cand, sid, "PUBLIC")
    h = cand.post(f"/api/sessions/{sid}/ai/preview", {"text": "Rewrite this from scratch:\n" + code + "\nTraceback (most recent call last): boom"}).json()["hints"]
    ids = {x["id"] for x in h}
    assert {"dup_code", "long_log", "rewrite"} <= ids
    assert any("P1" in x["text"] for x in h)
    assert not any("seen" in x["text"] or "sorted(" in x["text"] for x in h)  # guidance only, no solutions


def test_prompt_allowance_is_a_count_not_a_token_quota(admin):
    """All prompts stay usable whatever the token use; the next one is rejected server-side without a provider call."""
    _, cand, sid = started(admin, budget=1000, prompts=3)   # a tiny internal token figure must NOT stop the candidate
    calls = []

    class Counting(ReplayProvider):
        def stream_completion(self, *a, **k):
            calls.append(1)
            yield from super().stream_completion(*a, **k)

    providers.set_provider_override(Counting())
    for i in range(3):
        r = ask(cand, sid, VAGUE + " " + "Please keep every earlier instruction in mind. " * 40)
        assert r.status_code == 200 and r.json()["state"] == "COMPLETED", r.text
    assert cand.get(f"/api/sessions/{sid}").json()["prompts"] == {"limit": 3, "used": 3, "pending": 0, "remaining": 0}
    r = ask(cand, sid, VAGUE)
    assert r.status_code == 402 and r.json()["error"]["code"] == "prompts_exhausted" and len(calls) == 3
    # applying a completed suggestion, the reflection note, tests and submission still work and cost nothing
    apply_last(cand, sid)
    assert run(cand, sid, "PUBLIC")["status"] == "COMPLETED"
    assert cand.post(f"/api/sessions/{sid}/drafts", {"text": "P1 fails on duplicates; I would ask to count each id once and re-check P1."}).status_code == 200
    assert cand.post(f"/api/sessions/{sid}/drafts", {"text": "Revised note."}).status_code == 200      # replaces, still one note
    for _ in range(3):
        assert run(cand, sid, "CHECK")["status"] == "COMPLETED"                                        # no run-count quota
    st = cand.get(f"/api/sessions/{sid}").json()
    assert st["prompts"]["used"] == 3 and sum(1 for x in cand.get(f"/api/sessions/{sid}/messages").json() if x["kind"] == "DRAFT") == 1
    assert cand.post(f"/api/sessions/{sid}/submit", {}).status_code == 200


def test_last_prompt_cannot_be_reserved_twice_and_key_reuse_with_new_payload_is_rejected(admin, monkeypatch):
    _, cand, sid = started(admin, prompts=1)
    monkeypatch.setattr(api_mod, "enqueue", lambda *a: None)
    results = []
    ts = [threading.Thread(target=lambda i=i: results.append(ask(cand, sid, VAGUE, key=f"last-slot-{i:03d}").status_code)) for i in range(5)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(results) == [200, 402, 402, 402, 402]
    assert cand.get(f"/api/sessions/{sid}").json()["prompts"] == {"limit": 1, "used": 0, "pending": 1, "remaining": 0}
    winner = next(i for i in range(5) if ask(cand, sid, VAGUE, key=f"last-slot-{i:03d}").status_code == 200)   # same key + same payload: replay, no new deduction
    r = ask(cand, sid, "a different prompt", key=f"last-slot-{winner:03d}")
    assert r.status_code == 409 and r.json()["error"]["code"] == "idempotency_mismatch"


def test_warning_fires_at_threshold_and_meter_reconciles(admin):
    _, cand, sid = started(admin, budget=4000, warn=(0.2, 0.9))
    ask(cand, sid, VAGUE)
    b = cand.get(f"/api/sessions/{sid}").json()["budget"]
    assert b["warning"]["level"] == 1 and "AI budget" in b["warning"]["text"]
    assert b["history"][0]["processed"] == b["consumed"] and b["available"] == 4000 - b["consumed"]
    evs = cand.get(f"/api/sessions/{sid}/events/poll?after=0").json()["events"]
    assert any(e["type"] == "budget.warning" for e in evs)


class DiesMidStream(ReplayProvider):
    def stream_completion(self, system, messages, max_tokens, meta=None):
        yield {"type": "start", "request_id": "msg_x", "usage": {"input_tokens": 500, "output_tokens": 1}}
        yield {"type": "delta", "text": "partial"}
        raise ConnectionError("stream dropped")


class NotConfigured(ReplayProvider):
    def stream_completion(self, *a, **k):
        raise providers.ProviderConfigError("no credentials")
        yield


def test_unknown_usage_is_pending_not_zero_and_known_pre_provider_failure_is_released(admin):
    _, cand, sid = started(admin)
    providers.set_provider_override(DiesMidStream())
    r = ask(cand, sid, VAGUE).json()
    assert r["state"] == "PENDING_RECONCILIATION"
    counts, bal = _ledger(sid)
    assert counts == {"RESERVE": 1} and bal["reserved"] == r["reserved"] > 0 and bal["consumed"] == 0   # held, not refunded
    hist = cand.get(f"/api/sessions/{sid}").json()["budget"]["history"]
    assert hist[0]["status"] == "pending reconciliation"
    assert cand.get(f"/api/sessions/{sid}").json()["prompts"]["used"] == 1     # uncertain acceptance keeps the prompt counted; no automatic refund
    # explicit reasoned adjustment resolves it
    assert admin.post(f"/api/admin/requests/{r['id']}/reconcile", {"actual_processed_tokens": 640, "reason": "Provider console shows 640 tokens."}).status_code == 200
    counts, bal = _ledger(sid)
    assert counts == {"RESERVE": 1, "ADJUST": 1} and bal["reserved"] == 0 and bal["consumed"] == 640

    providers.set_provider_override(NotConfigured())
    r2 = ask(cand, sid, VAGUE).json()
    assert r2["state"] == "FAILED_PRE_PROVIDER"
    counts, bal = _ledger(sid)
    assert counts["RELEASE"] == 1 and bal["reserved"] == 0 and bal["consumed"] == 640
    assert cand.get(f"/api/sessions/{sid}").json()["prompts"]["used"] == 1     # confirmed pre-acceptance failure consumed no prompt


class Overrun(ReplayProvider):
    def stream_completion(self, system, messages, max_tokens, meta=None):
        yield {"type": "delta", "text": "x"}
        yield {"type": "final", "request_id": "r", "stop_reason": "end_turn", "usage": {"input_tokens": 9000, "output_tokens": 5000}}


def test_overrun_is_recorded_but_never_blocks_the_candidate(admin):
    _, cand, sid = started(admin)
    providers.set_provider_override(Overrun())
    assert ask(cand, sid, VAGUE).json()["processed_tokens"] == 14000
    _, bal = _ledger(sid)
    assert bal["consumed"] == 14000  # the actual amount, not the reservation
    providers.set_provider_override(None)
    assert ask(cand, sid, REFINE).status_code == 200      # token use never blocks a candidate; only the prompt count does


def test_live_mode_without_credentials_is_a_setup_error_never_fixture_code(admin, monkeypatch):
    from forgeiq.config import get_settings
    monkeypatch.setattr(get_settings(), "ai_mode", "live")
    vid = next(c for c in admin.get("/api/challenges").json() if c["slug"] == "payment-settlement")["versions"][-1]["id"]
    r = admin.post("/api/assessments", {"title": "live attempt", "challenge_version_id": vid, "token_budget": 15000, "time_limit_s": 2700,
                                        "warn_thresholds": [0.7, 0.9], "candidate_emails": ["x@test.invalid"]})
    assert r.status_code == 503 and "AICREDITS_API_KEY is not set" in r.json()["error"]["message"]
    assert normalize_anthropic_usage({"input_tokens": 5, "cache_creation_input_tokens": 7, "cache_read_input_tokens": 11, "output_tokens": 13,
                                      "cache_creation": {"ephemeral_5m_input_tokens": 7}})["processed_tokens"] == 36
