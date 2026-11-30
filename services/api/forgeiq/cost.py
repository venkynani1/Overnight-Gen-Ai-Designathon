"""Cost Intelligence: exact decimal arithmetic for token cost, the planning simulator and benchmark comparison.

Every figure produced here is either CALCULATED from recorded token counts with a named pricing profile, or a
PLANNING ESTIMATE from editable assumptions. Nothing here is a provider invoice."""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from statistics import median

M = Decimal(1_000_000)
PAISA = Decimal("0.01")
VOLUMES = [100, 1_000, 5_000, 10_000, 50_000]
BENCHMARKS = [300, 350, 400]

# Illustrative planning profile supplied in the Phase 4 brief. NOT a verified rate for any provider or model.
PLANNING_PROFILE = {"id": "planning-inr-10-50", "label": "Planning profile (illustrative)", "currency": "INR",
                    "input_per_mtok": "10", "output_per_mtok": "50", "cache_read_per_mtok": "1", "cache_write_per_mtok": "12.5",
                    "verified": False, "note": "Illustrative planning assumption from the project brief. Replace with the provider's published rate for the chosen model."}

# Prices for the models HexaIQ compares, checked against AICredits' published catalogue (GET /api/models, INR fields).
# The dated snapshot below is what the server checked on that day; admins can re-check live with "Refresh prices".
# These are the gateway's list prices; they are not reconciled with an invoice.
import json as _json
from pathlib import Path as _Path

_SNAPSHOT_FILE = next((p for p in (_Path(__file__).resolve().parents[1] / "fixtures" / "aicredits_prices.json",
                                   _Path(__file__).resolve().parents[3] / "fixtures" / "aicredits_prices.json") if p.exists()), None)
PRICE_SNAPSHOT = _json.loads(_SNAPSHOT_FILE.read_text()) if _SNAPSHOT_FILE else {"fetched": None, "models": []}
SELECTABLE_MODELS = [m["model"] for m in PRICE_SNAPSHOT["models"]]
CATALOGUE_URL = "https://api.aicredits.in/api/models"


def profile_from(m: dict, fetched: str, live: bool) -> dict:
    return {"id": "aicredits-" + m["model"].split("/")[-1], "label": m["label"] + (f" ({m['role']})" if m.get("role") else ""),
            "model": m["model"], "currency": "INR",
            "input_per_mtok": str(m["input"]), "output_per_mtok": str(m["output"]),
            "cache_read_per_mtok": str(m.get("cache_read") or m["input"]), "cache_write_per_mtok": str(m["input"]),
            "verified": True, "verified_on": fetched,
            "note": f"AICredits published price, checked {'live' if live else 'from the catalogue'} on {fetched}. List price, not an invoice."}


CATALOGUE_PROFILES = [profile_from(m, PRICE_SNAPSHOT["fetched"], False) for m in PRICE_SNAPSHOT["models"]]


def fetch_catalogue_profiles() -> tuple[list[dict], dict]:
    """Live re-check against the AICredits catalogue for the compared models. Raises on network/format problems."""
    import datetime as _dt

    import httpx
    r = httpx.get(CATALOGUE_URL, timeout=20)
    r.raise_for_status()
    live = {m["id"]: m for m in r.json().get("data", [])}
    today = _dt.date.today().isoformat()
    out, changes = [], []
    for old in PRICE_SNAPSHOT["models"]:
        m = live.get(old["model"])
        if not m or not m.get("is_active", True):
            changes.append(f"{old['label']}: no longer listed")
            continue
        cur = {**old, "input": round(m["input_cost_per_token_inr"] * 1e6, 4), "output": round(m["output_cost_per_token_inr"] * 1e6, 4),
               "cache_read": round((m.get("cached_input_cost_per_token_inr") or 0) * 1e6, 4)}
        if (cur["input"], cur["output"]) != (old["input"], old["output"]):
            changes.append(f"{old['label']}: input {old['input']} -> {cur['input']}, output {old['output']} -> {cur['output']} INR per million")
        out.append(profile_from(cur, today, True))
    return out, {"checked_on": today, "models": len(out), "changes": changes, "source": CATALOGUE_URL}


# Every value below is an EDITABLE PLACEHOLDER so that no cost line is silently treated as free. They are not measurements.
DEFAULT_ASSUMPTIONS = {
    "candidates": 1000, "attempts_per_candidate": 1, "avg_prompts": 20,
    "avg_input_tokens_per_prompt": 2500, "avg_output_tokens_per_prompt": 600,
    "input_price_per_mtok": "10", "output_price_per_mtok": "50",
    "cached_input_share": "0", "cache_write_price_per_mtok": "12.5", "cache_read_price_per_mtok": "1",
    "grading_cost_per_attempt": "0.50", "internal_calls_cost_per_attempt": "0.10",
    "runner_cost_per_attempt": "2.00", "hosting_db_cost_per_attempt": "1.50",
    "ops_support_cost_per_attempt": "10.00", "monitoring_cost_per_attempt": "0.50",
    "contingency_percent": "15", "proposed_price_per_attempt": "150", "benchmark_price_per_attempt": "350",
}
VERIFICATION_EXAMPLES = [(50_000, 17_000, "1.35"), (250_000, 50_000, "5.00"), (500_000, 100_000, "10.00"), (1_000_000, 150_000, "17.50")]


def D(v) -> Decimal:
    return v if isinstance(v, Decimal) else Decimal(str(v if v not in (None, "") else 0))


def money(v: Decimal) -> str:
    return str(v.quantize(PAISA, rounding=ROUND_HALF_UP))


def token_cost(uncached_in: int, output: int, cache_read: int = 0, cache_write: int = 0, profile: dict | None = None) -> Decimal:
    p = profile or PLANNING_PROFILE
    return (D(uncached_in) * D(p["input_per_mtok"]) + D(output) * D(p["output_per_mtok"])
            + D(cache_read) * D(p.get("cache_read_per_mtok", 0)) + D(cache_write) * D(p.get("cache_write_per_mtok", 0))) / M


def verify_examples() -> list[dict]:
    out = []
    for i, o, expected in VERIFICATION_EXAMPLES:
        got = money(token_cost(i, o))
        out.append({"input_tokens": i, "output_tokens": o, "expected_inr": expected, "calculated_inr": got, "ok": got == expected})
    return out


def simulate(raw: dict) -> dict:
    a = {**DEFAULT_ASSUMPTIONS, **{k: v for k, v in (raw or {}).items() if k in DEFAULT_ASSUMPTIONS and v not in (None, "")}}
    for k, v in a.items():
        if D(v) < 0:
            raise ValueError(f"{k} cannot be negative")
    share = D(a["cached_input_share"])
    if share > 1:
        raise ValueError("cached_input_share is a fraction between 0 and 1")
    prompts = D(a["avg_prompts"])
    in_total = prompts * D(a["avg_input_tokens_per_prompt"])
    out_total = prompts * D(a["avg_output_tokens_per_prompt"])
    cacheable = in_total * share
    # of the cacheable input, one prompt's worth is written once and the rest is read back
    write = cacheable / prompts if prompts > 0 else Decimal(0)
    read = cacheable - write
    uncached = in_total - cacheable
    lines = {
        "ai_input": uncached * D(a["input_price_per_mtok"]) / M,
        "ai_cache_write": write * D(a["cache_write_price_per_mtok"]) / M,
        "ai_cache_read": read * D(a["cache_read_price_per_mtok"]) / M,
        "ai_output": out_total * D(a["output_price_per_mtok"]) / M,
        "grading": D(a["grading_cost_per_attempt"]), "internal_calls": D(a["internal_calls_cost_per_attempt"]),
        "runner": D(a["runner_cost_per_attempt"]), "hosting_db": D(a["hosting_db_cost_per_attempt"]),
        "ops_support": D(a["ops_support_cost_per_attempt"]), "monitoring": D(a["monitoring_cost_per_attempt"]),
    }
    ai = lines["ai_input"] + lines["ai_cache_write"] + lines["ai_cache_read"] + lines["ai_output"]
    no_cache_ai = (in_total * D(a["input_price_per_mtok"]) + out_total * D(a["output_price_per_mtok"])) / M
    subtotal = sum(lines.values(), Decimal(0))
    contingency = subtotal * D(a["contingency_percent"]) / 100
    total = subtotal + contingency
    attempts = D(a["candidates"]) * D(a["attempts_per_candidate"])
    price, bench = D(a["proposed_price_per_attempt"]), D(a["benchmark_price_per_attempt"])
    zero_lines = [k for k in ("grading", "runner", "hosting_db", "ops_support", "monitoring") if lines[k] == 0]
    return {
        "assumptions": {k: str(v) for k, v in a.items()},
        "per_attempt": {**{k: money(v) for k, v in lines.items()}, "ai_total": money(ai), "ai_total_exact": str(ai.normalize()),
                        "subtotal": money(subtotal), "contingency": money(contingency), "total": money(total)},
        "tokens_per_attempt": {"input": int(in_total), "output": int(out_total), "cache_write": int(write), "cache_read": int(read)},
        "caching_effect_per_attempt": money(no_cache_ai - ai),   # can be zero or negative: writes cost more than plain input
        "cohort": {"attempts": int(attempts), "total_cost": money(total * attempts), "ai_cost": money(ai * attempts)},
        "pricing": {"proposed_price": money(price), "margin_per_attempt": money(price - total),
                    "margin_percent": (str(((price - total) / price * 100).quantize(Decimal("0.1"))) if price > 0 else None)},
        "benchmarks": [{"benchmark": b, "difference_per_attempt": money(D(b) - total),
                        "savings": [{"assessments": n, "amount": money((D(b) - total) * n)} for n in VOLUMES]} for b in sorted({*BENCHMARKS, int(bench)})],
        "warnings": ([f"These cost lines are set to zero and are NOT free in practice: {', '.join(zero_lines)}."] if zero_lines else []),
        "label": "PLANNING ESTIMATE from editable assumptions. Not measured usage and not a provider invoice.",
    }


def compare_models(profiles: list[dict], input_tokens: int, output_tokens: int) -> list[dict]:
    return [{"id": p.get("id"), "label": p.get("label") or p.get("id"), "currency": p.get("currency", "INR"), "verified": bool(p.get("verified")),
             "verified_on": p.get("verified_on"), "model": p.get("model"),
             "input_per_mtok": p.get("input_per_mtok"), "output_per_mtok": p.get("output_per_mtok"),
             "cost_per_attempt": money(token_cost(input_tokens, output_tokens, profile=p)),
             "note": "Same token assumptions for every model. Coding quality is NOT assumed equal; no benchmark results exist yet."} for p in profiles]


def stats(values: list[Decimal]) -> dict:
    if not values:
        return {"count": 0, "total": None, "average": None, "median": None, "p90": None, "max": None}
    s = sorted(values)
    p90 = s[min(len(s) - 1, max(0, -(-9 * len(s) // 10) - 1))]   # nearest-rank
    return {"count": len(s), "total": money(sum(s, Decimal(0))), "average": money(sum(s, Decimal(0)) / len(s)),
            "median": money(D(median(s))), "p90": money(p90), "max": money(s[-1])}
