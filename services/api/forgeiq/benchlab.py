"""Optimisation benchmark laboratory: the same prompt sequence under five request-construction strategies.

  A  full history, full-file answers          D  C + adaptive patches (only when the file is long enough)
  B  compact context                          E  D + provider caching option
  C  B + reuse-first assistant policy

The harness is provider-agnostic. In FIXTURE mode it uses the labelled replay script, so OUTPUT tokens are the same
for every strategy and only the INPUT side (which is really constructed here) differs; nothing is tuned to look good.
With a live provider the same code measures real usage, latency, patch success and correctness."""
from __future__ import annotations

import json
import math
import pathlib
import time

from . import context as ctxmod
from . import cost as costmod
from . import patching
from .providers import ProviderConfigError, ProviderRejected, ReplayProvider, char_estimate, extract_code

STRATEGIES = {
    "A": {"label": "Full history + full code", "compact": False, "policy": False, "patch": False, "cache": False},
    "B": {"label": "Compact context", "compact": True, "policy": False, "patch": False, "cache": False},
    "C": {"label": "Compact + reuse-first policy", "compact": True, "policy": True, "patch": False, "cache": False},
    "D": {"label": "Compact + policy + adaptive patches", "compact": True, "policy": True, "patch": True, "cache": False},
    "E": {"label": "Compact + policy + patches + provider caching", "compact": True, "policy": True, "patch": True, "cache": True},
}
SEQUENCE = [   # deterministic prompt sequence for Payment Settlement Reconciliation
    "Write solve(payload) that sums settled events up to the cutoff and returns net_paise, count and transaction_ids.",
    "P1 fails: T1 is duplicated and counted twice. Count each transaction_id once; keep the cutoff rule unchanged. Verify against P1.",
    "Hidden tests still fail. transaction_ids must be sorted in plain string order (T10 before T2). Only change the ordering; keep deduplication.",
]
POLICY_LINE = "- Reuse the existing working code."


def _system(statement: str, policy: bool) -> str:
    from .languages import CONTRACT
    s = ctxmod.SYSTEM_TEMPLATE.format(contract=CONTRACT["python"], lang="Python", fence="python")
    return s if policy else "\n".join(l for l in s.splitlines() if not l.startswith(POLICY_LINE))


def build_request(flags: dict, statement: str, code: str, history: list[tuple[str, str]], request: str) -> tuple[str, list[dict]]:
    sha = __import__("hashlib").sha256(code.encode()).hexdigest()
    block = f"<current_code sha=\"{sha[:12]}\">\n{code}\n</current_code>"
    mode = patching.response_mode_for(code) if flags["patch"] else "FULL_REPLACEMENT"
    tail = "\n\n".join([block, patching.instruction(mode, sha[:12], "python"), "Candidate request:\n" + request])
    msgs = []
    kept = history[-ctxmod.KEEP_EXCHANGES:] if flags["compact"] else history
    if flags["compact"] and len(history) > ctxmod.KEEP_EXCHANGES:
        earlier = [{"n": i + 1, "excerpt": c[:ctxmod.EXCERPT]} for i, (c, _) in enumerate(history[:-ctxmod.KEEP_EXCHANGES])]
        tail = "<session_state>\n" + json.dumps({"earlier_candidate_requests": earlier}, indent=1) + "\n</session_state>\n\n" + tail
    for c, a in kept:
        msgs += [{"role": "user", "content": c}, {"role": "assistant", "content": ctxmod._elide_code(a, "see current code") if flags["compact"] else a}]
    return _system(statement, flags["policy"]), msgs + [{"role": "user", "content": tail}]


def run_strategy(key: str, provider, doc: dict, check, profile: dict | None = None, slug: str = "payment-settlement") -> dict:
    flags, code, history = STRATEGIES[key], doc["starter_code"], []
    tot = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    calls = patches_ok = patches_failed = repair_calls = 0
    latency, error = [], None
    for i, prompt in enumerate(SEQUENCE):
        system, messages = build_request(flags, doc["statement_md"], code, history, prompt)
        meta = {"slug": slug, "language": "python", "stage": "BUILD", "candidate_texts": SEQUENCE[: i + 1], "current_request": prompt, "delay": 0}
        if flags["cache"] and hasattr(provider, "caching"):
            provider.caching = "claude" in (provider.model or "").lower()
        t0, text, final = time.monotonic(), "", None
        try:
            for ev in provider.stream_completion(system, messages, 1500, meta):
                if ev["type"] == "delta":
                    text += ev["text"]
                elif ev["type"] == "final":
                    final = ev
        except (ProviderConfigError, ProviderRejected, Exception) as e:  # noqa: BLE001 - a benchmark records the failure and stops this strategy
            error = f"{type(e).__name__}: {str(e)[:160]}"
            break
        calls += 1
        latency.append(int((time.monotonic() - t0) * 1000))
        n = provider.normalize_usage((final or {}).get("usage") or {})
        tot["input"] += n["uncached_input_tokens"]; tot["output"] += n["output_tokens"]
        tot["cache_read"] += n["cache_read_input_tokens"]; tot["cache_write"] += n["cache_write_input_tokens"]
        new = extract_code(text)
        if new is None and (p := patching.extract_patch(text)):
            try:
                new = patching.apply_patch(code, p, __import__("hashlib").sha256(code.encode()).hexdigest())
                patches_ok += 1
            except patching.PatchError:
                patches_failed += 1
        code = new or code
        history.append((prompt, text))
    passed, total = check(code)
    c = costmod.token_cost(tot["input"], tot["output"], tot["cache_read"], tot["cache_write"], profile)
    return {"strategy": key, "label": flags["label"], "model_calls": calls, "repair_calls": repair_calls, "input_tokens": tot["input"], "output_tokens": tot["output"],
            "cache_read_tokens": tot["cache_read"], "cache_write_tokens": tot["cache_write"], "avg_latency_ms": round(sum(latency) / len(latency)) if latency else None,
            "patches_applied": patches_ok, "patches_failed": patches_failed, "tests_passed": passed, "tests_total": total, "correct": passed == total and total > 0,
            "ai_cost_inr": str(c.quantize(costmod.D("0.0001"))), "error": error}


def run_all(provider=None, check=None, mode: str = "FIXTURE") -> dict:
    doc = json.loads((pathlib.Path(__file__).resolve().parents[1] / "fixtures" / "challenges" / "payment-settlement.json").read_text())
    provider = provider or ReplayProvider()
    cache: dict = {}

    def checked(code):
        if code not in cache:
            cache[code] = check(code, [t for t in doc["tests"] if t["suite"] == "BUILD"])
        return cache[code]
    rows = [run_strategy(k, provider, doc, checked) for k in STRATEGIES]
    base = rows[0]
    for r in rows:
        r["input_vs_A_percent"] = round(100 * (r["input_tokens"] - base["input_tokens"]) / base["input_tokens"], 1) if base["input_tokens"] else None
    fixture = mode != "LIVE"
    return {"mode": mode, "challenge": doc["title"], "prompts": len(SEQUENCE), "pricing_profile": costmod.PLANNING_PROFILE["id"], "rows": rows,
            "label": ("FIXTURE RUN — the answers come from the labelled replay script, so output tokens are identical across strategies and token figures are estimates "
                      "(ceil(chars/3)). Only the request construction differs. This demonstrates the report; it is not a measurement of any model. Patches are not used because "
                      "this solution is shorter than the patch threshold, and caching cannot be exercised without a live provider."
                      if fixture else "LIVE RUN — measured with the configured provider. Compare cost with the provider's billing before quoting it."),
            "notes": ["Input difference versus A can be zero or positive (worse); it is reported as measured.", "No saving percentage is hard-coded anywhere in this harness."]}


def runner_check(code: str, tests: list[dict]) -> tuple[int, int]:
    from .runner import get_runner, run_batch, run_one
    r = get_runner()
    if hasattr(r, "run_many"):
        out = run_batch(r, code, [(t["input"], t["expected"]) for t in tests], "python")
    else:
        out = [run_one(r, code, t["input"], t["expected"]) for t in tests]
    return sum(1 for o in out if o["outcome"] == "PASS"), len(tests)
