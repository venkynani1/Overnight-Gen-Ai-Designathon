"""Phase 4: adaptive patches, advisory token target, context inspector, cost engine, provider readiness."""
from decimal import Decimal

import pytest

from conftest import REFINE, VAGUE, apply_last, ask, launch, reference, run, save, started
from forgeiq import cost, patching
from forgeiq.config import get_settings


def test_cost_examples_are_exact_and_simulator_reconciles():
    assert all(e["ok"] for e in cost.verify_examples())
    assert [e["calculated_inr"] for e in cost.verify_examples()] == ["1.35", "5.00", "10.00", "17.50"]
    sim = cost.simulate({"avg_prompts": 50, "avg_input_tokens_per_prompt": 1000, "avg_output_tokens_per_prompt": 340, "contingency_percent": 0,
                         "grading_cost_per_attempt": 0, "internal_calls_cost_per_attempt": 0, "runner_cost_per_attempt": 0, "hosting_db_cost_per_attempt": 0,
                         "ops_support_cost_per_attempt": 0, "monitoring_cost_per_attempt": 0})
    assert sim["per_attempt"]["ai_total"] == "1.35" and sim["per_attempt"]["total"] == "1.35"
    assert "NOT free" in sim["warnings"][0]                                           # zeroed infrastructure is called out, never treated as free
    b350 = next(b for b in sim["benchmarks"] if b["benchmark"] == 350)
    assert b350["difference_per_attempt"] == "348.65" and [s["assessments"] for s in b350["savings"]] == [100, 1000, 5000, 10000, 50000]
    assert b350["savings"][1]["amount"] == "348650.00"
    full = cost.simulate({})
    p = full["per_attempt"]
    parts = sum(Decimal(p[k]) for k in ("grading", "internal_calls", "runner", "hosting_db", "ops_support", "monitoring"))
    assert abs(Decimal(p["subtotal"]) - parts - Decimal(p["ai_total"])) <= Decimal("0.02")
    with pytest.raises(ValueError):
        cost.simulate({"avg_prompts": -1})


def test_caching_effect_can_be_negative_and_is_reported_as_is():
    worse = cost.simulate({"avg_prompts": 1, "cached_input_share": "1", "cache_write_price_per_mtok": "12.5"})   # one prompt: only a cache WRITE, dearer than plain input
    assert Decimal(worse["caching_effect_per_attempt"]) <= 0
    better = cost.simulate({"avg_prompts": 40, "cached_input_share": "0.6"})
    assert Decimal(better["caching_effect_per_attempt"]) > 0
    assert cost.stats([Decimal(x) for x in (1, 2, 3, 4, 100)]) == {"count": 5, "total": "110.00", "average": "22.00", "median": "3.00", "p90": "100.00", "max": "100.00"}


def test_patch_rules():
    code = "def solve(p):\n    net = 0\n    return net\n"
    patch = patching.extract_patch("ok\n```patch base=abc123\n<<<<<<< SEARCH\n    net = 0\n=======\n    net = 1\n>>>>>>> REPLACE\n```")
    assert patching.apply_patch(code, patch, "abc123ffff") == "def solve(p):\n    net = 1\n    return net\n"
    with pytest.raises(patching.PatchError):
        patching.apply_patch(code, patch, "ffff")                                       # wrong base revision
    with pytest.raises(patching.PatchError):
        patching.apply_patch("def solve(p):\n    net = 0\n    net = 0\n", {"base": None, "hunks": [("    net = 0", "x")]}, "s")   # ambiguous anchor
    assert patching.response_mode_for(code) == "FULL_REPLACEMENT" and patching.response_mode_for("x\n" * 60) == "PATCH"   # never forced on short files


def test_patch_artifact_applies_and_stale_or_malformed_patches_are_rejected(admin, monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_mode", "test")
    _, cand, sid = started(admin)
    ask(cand, sid, VAGUE)
    apply_last(cand, sid)
    assert ask(cand, sid, "Only annotate the accumulator. [fixture:patch]").json()["state"] == "COMPLETED"
    msgs = cand.get(f"/api/sessions/{sid}/messages").json()
    patched = msgs[-1]
    assert patched["evidence"]["response_mode"] == "PATCH" and "net = 0  # patched" in patched["code_artifact"] and "def solve" in patched["code_artifact"]
    # another change lands first -> the stored patch is now stale and must not be applied
    ask(cand, sid, REFINE)
    apply_last(cand, sid)
    st = cand.get(f"/api/sessions/{sid}").json()
    r = cand.post(f"/api/sessions/{sid}/apply", {"message_id": patched["id"], "expected_revision": st["code_revision"]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "stale_patch"
    assert cand.get(f"/api/sessions/{sid}").json()["code_revision"] == st["code_revision"]
    assert ask(cand, sid, "Change something. [fixture:bad_patch]").json()["state"] == "COMPLETED"
    bad = cand.get(f"/api/sessions/{sid}/messages").json()[-1]
    assert bad["code_artifact"] is None and "does not match" in bad["evidence"]["patch_error"]


def test_advisory_token_target_never_blocks_or_scores(admin):
    vid = next(c for c in admin.get("/api/challenges").json() if c["slug"] == "payment-settlement")["versions"][0]["id"]
    a = admin.post("/api/assessments", {"title": "advisory", "challenge_version_id": vid, "token_budget": 15000, "time_limit_s": 2700, "warn_thresholds": [0.7, 0.9],
                                        "candidate_emails": ["adv@test.invalid"], "prompt_limit": 6, "token_target": 1000}).json()
    from conftest import Api
    cand = Api()
    j = cand.post("/api/auth/join", {"token": a["sessions"][0]["join_token"]}).json()
    cand.csrf, sid = j["csrf_token"], j["session_id"]
    cand.post(f"/api/sessions/{sid}/start")
    for _ in range(3):
        assert ask(cand, sid, VAGUE).json()["state"] == "COMPLETED"                      # far past 1,000 tokens: still accepted
    ti = cand.get(f"/api/sessions/{sid}").json()["token_intel"]
    assert ti["advisory_target"] == 1000 and ti["advisory_progress_percent"] > 100 and "does not block" in ti["advisory_notes"][0]
    assert ti["processed_tokens"] == ti["per_request"][-1]["cumulative"] == ti["input_tokens"] + ti["output_tokens"] and len(ti["per_request"]) == 3
    assert cand.get(f"/api/sessions/{sid}").json()["prompts"]["used"] == 3               # the target cost no extra prompts


def test_context_inspector_shows_construction_without_private_data(admin, evaluator):
    _, cand, sid = started(admin)
    for text in (VAGUE, "Also handle duplicates please.", "And sort the ids.", REFINE):
        ask(cand, sid, text)
        apply_last(cand, sid)
    run(cand, sid, "PUBLIC")
    lst = admin.get(f"/api/admin/sessions/{sid}/context").json()
    assert len(lst["requests"]) == 4 and "ESTIMATES" in lst["label"]
    first, last = lst["requests"][0], lst["requests"][-1]
    assert first["estimated_input_avoided"] <= 0 and first["removed_messages"] == 0      # nothing to remove on the first request: a zero or NEGATIVE result is reported as-is
    assert last["removed_messages"] >= 2 and last["full_history_estimate"] > last["optimized_estimate"] and last["reduction_percent"] > 0
    d = admin.get(f"/api/admin/sessions/{sid}/context/{last['request_id']}").json()
    assert d["estimate"]["before"] - d["estimate"]["after"] == d["estimate"]["avoided"]
    assert f'revision="{d["included_code"]["revision"]}"' in d["optimized"]["outbound"]["messages"][-1]["content"] and d["included_code"]["origin"] == "GENERATED"
    assert d["optimized"]["outbound"]["messages"][-1]["content"].endswith(REFINE)         # the candidate's prompt is sent unchanged
    assert d["cache"]["request_option_enabled"] is False and "NOT verified" not in d["cache"]["status"]
    blob = admin.get(f"/api/admin/sessions/{sid}/context/{last['request_id']}").text
    from forgeiq import models as m
    from forgeiq.db import session_scope
    with session_scope() as db:
        hidden = [t for t in db.query(m.TestCase).filter(m.TestCase.visibility == "HIDDEN").all()]
        assert hidden and not any(t.name in blob for t in hidden)
    assert "cmp_swap" not in blob and "recipe" not in blob
    assert cand.get(f"/api/admin/sessions/{sid}/context").status_code == 403               # candidates cannot open the inspector


def test_cost_analytics_separates_modes_and_reconciles_with_the_ledger(admin):
    _, cand, sid = started(admin)
    ask(cand, sid, VAGUE)
    ask(cand, sid, REFINE)
    a = admin.get("/api/admin/cost/analytics").json()
    assert a["currency"] == "INR" and a["has_live_usage"] is False and "No live provider usage exists yet" in a["label"]
    assert set(a["by_mode"]) <= {"REPLAY", "SYNTHETIC", "TEST"} and "ESTIMATED" in a["by_mode"]["REPLAY"]["provenance"]
    row = next(r for r in a["sessions"] if r["session_id"] == sid)
    ti = cand.get(f"/api/sessions/{sid}").json()["token_intel"]
    assert row["requests"] == 2 and row["input_tokens"] == ti["input_tokens"] and row["output_tokens"] == ti["output_tokens"]
    assert row["candidate_ai_cost"] == cost.money(cost.token_cost(ti["input_tokens"], ti["output_tokens"]))
    saved = admin.put("/api/admin/cost/assumptions", {"assumptions": {"runner_cost_per_attempt": "3.25"},
                                                      "pricing_profiles": [cost.PLANNING_PROFILE, {"id": "alt", "label": "Alt model", "input_per_mtok": "100", "output_per_mtok": "500"}]}).json()
    assert saved["assumptions"]["runner_cost_per_attempt"] == "3.25" and len(saved["pricing_profiles"]) == 2 + len(cost.CATALOGUE_PROFILES)
    assert any(p["id"] == "alt" and not p["verified"] for p in saved["pricing_profiles"])        # a custom rate is never shown as verified
    sim = admin.post("/api/admin/cost/simulate", {"assumptions": {"avg_prompts": 10}}).json()
    assert sim["per_attempt"]["runner"] == "3.25" and [x["id"] for x in sim["model_comparison"]] == ["planning-inr-10-50"] + [p["id"] for p in cost.CATALOGUE_PROFILES] + ["alt"]
    alt = next(x for x in sim["model_comparison"] if x["id"] == "alt")
    assert Decimal(alt["cost_per_attempt"]) == 10 * Decimal(sim["model_comparison"][0]["cost_per_attempt"])
    assert admin.put("/api/admin/cost/assumptions", {"assumptions": {"avg_prompts": "-5"}}).status_code == 422
    assert cand.get("/api/admin/cost/analytics").status_code == 403
    admin.put("/api/admin/cost/assumptions", {"assumptions": {}, "pricing_profiles": [cost.PLANNING_PROFILE]})


def test_provider_page_reports_not_configured_without_exposing_secrets(admin, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "ai_mode", "live")
    monkeypatch.setattr(s, "aicredits_api_key", "")
    p = admin.get("/api/admin/provider").json()
    assert p["state"]["mode"] == "LIVE" and p["state"]["ready"] is False and p["environment"]["AICREDITS_API_KEY"] == "missing"
    assert any(c["status"] == "Blocked only by credentials" for c in p["checklist"])
    assert admin.post("/api/admin/provider/live-test", {"confirm": True}).status_code == 503       # no paid call without credentials
    assert admin.post("/api/admin/provider/live-test", {"confirm": False}).status_code == 422
    monkeypatch.setattr(s, "aicredits_api_key", "sk-" + "a" * 64)
    assert "sk-" not in admin.get("/api/admin/provider").text and admin.get("/api/admin/provider").json()["environment"]["AICREDITS_API_KEY"] == "set"


def test_fifty_prompts_then_the_fifty_first_is_rejected(admin, monkeypatch):
    from forgeiq import auth
    monkeypatch.setattr(auth, "rate_limit", lambda *a, **k: None)   # the per-minute safeguard is separate from the allowance
    _, cand, sid = started(admin, prompts=50)
    for i in range(50):
        assert ask(cand, sid, f"{VAGUE} ({i})").status_code == 200
    r = ask(cand, sid, VAGUE)
    assert r.status_code == 402 and r.json()["error"]["code"] == "prompts_exhausted"
    assert cand.get(f"/api/sessions/{sid}").json()["prompts"] == {"limit": 50, "used": 50, "pending": 0, "remaining": 0}
    assert run(cand, sid, "PUBLIC")["status"] == "COMPLETED"


def test_benchmark_lab_fixture_run_is_labelled_and_invents_no_savings(admin):
    r = admin.post("/api/admin/benchmark/fixture-run").json()
    rows = {x["strategy"]: x for x in r["rows"]}
    assert r["mode"] == "FIXTURE" and "FIXTURE RUN" in r["label"] and list(rows) == ["A", "B", "C", "D", "E"]
    assert all(x["model_calls"] == 3 and x["correct"] and x["tests_total"] == 15 and x["error"] is None for x in rows.values())
    assert len({x["output_tokens"] for x in rows.values()}) == 1                    # same scripted answers: no invented output saving
    assert rows["A"]["input_vs_A_percent"] == 0 and rows["B"]["input_tokens"] < rows["A"]["input_tokens"]   # the real, constructed difference
    assert rows["C"]["input_tokens"] > rows["B"]["input_tokens"]                    # the policy line costs input tokens, and that is reported
    assert rows["D"]["patches_applied"] == rows["D"]["patches_failed"] == 0 and rows["D"]["input_tokens"] == rows["C"]["input_tokens"]   # patch mode is not forced on a short file
    assert all(x["cache_read_tokens"] == 0 and x["cache_write_tokens"] == 0 for x in rows.values())        # no cache hit is claimed
    from decimal import Decimal
    assert Decimal(rows["A"]["ai_cost_inr"]) == cost.token_cost(rows["A"]["input_tokens"], rows["A"]["output_tokens"]).quantize(Decimal("0.0001"))


def test_replay_mode_refuses_challenges_without_authored_responses_instead_of_failing_mid_session(admin):
    vid = next(c for c in admin.get("/api/challenges").json() if c["slug"] == "ticket-priority")["versions"][0]["id"]
    r = admin.post("/api/assessments", {"title": "no script", "challenge_version_id": vid, "token_budget": 15000, "time_limit_s": 2700, "warn_thresholds": [0.7, 0.9], "candidate_emails": ["n@test.invalid"]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "no_replay_script" and "live AI provider" in r.json()["error"]["message"]
