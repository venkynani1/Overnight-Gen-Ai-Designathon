"""AI provider adapter. Claude is the live provider; ReplayProvider is a visibly
labelled scripted assistant for deterministic integration runs. Neither is ever
given hidden tests, reference solutions or bug recipes."""
from __future__ import annotations

import math
import re
import time
from typing import Iterator

from .config import get_settings


class ProviderConfigError(Exception):
    """Known to have failed before any request reached the provider."""


class ProviderRejected(Exception):
    """Provider returned a definite error before any generation happened (nothing to reconcile)."""

    def __init__(self, message: str, status: int | None = None, kind: str = "provider_error", retryable: bool = False):
        super().__init__(message)
        self.status, self.kind, self.retryable = status, kind, retryable


def normalize_openai_usage(raw: dict) -> dict:
    """OpenAI-compatible usage (AICredits documents prompt_tokens / completion_tokens / total_tokens).
    Cached-token fields are NOT documented by AICredits; if a gateway returns the OpenAI-style
    prompt_tokens_details.cached_tokens it is treated as a SUBSET of prompt_tokens (never added twice)."""
    prompt = int(raw.get("prompt_tokens") or 0)
    out = int(raw.get("completion_tokens") or 0)
    det = raw.get("prompt_tokens_details") or {}
    cr = min(prompt, int(det.get("cached_tokens") or 0))
    cw = min(prompt - cr, int(det.get("cache_write_tokens") or det.get("cache_creation_tokens") or 0))
    u = prompt - cr - cw
    return {"uncached_input_tokens": u, "cache_write_input_tokens": cw, "cache_read_input_tokens": cr,
            "output_tokens": out, "processed_tokens": u + cw + cr + out}


def normalize_anthropic_usage(raw: dict) -> dict:
    """Anthropic: cache read/write are SEPARATE input categories (not included in input_tokens).
    Nested cache-duration breakdowns are intentionally ignored to avoid double counting."""
    u = int(raw.get("input_tokens") or 0)
    cw = int(raw.get("cache_creation_input_tokens") or 0)
    cr = int(raw.get("cache_read_input_tokens") or 0)
    out = int(raw.get("output_tokens") or 0)
    return {"uncached_input_tokens": u, "cache_write_input_tokens": cw, "cache_read_input_tokens": cr,
            "output_tokens": out, "processed_tokens": u + cw + cr + out}


def estimate_cost(norm: dict, pricing) -> float | None:
    if pricing is None:
        return None  # "Cost unavailable", never zero
    from decimal import Decimal

    from .cost import token_cost
    exact = token_cost(norm["uncached_input_tokens"], norm["output_tokens"], norm["cache_read_input_tokens"], norm["cache_write_input_tokens"],
                       {"input_per_mtok": pricing.input_per_mtok, "output_per_mtok": pricing.output_per_mtok,
                        "cache_read_per_mtok": pricing.cache_read_per_mtok, "cache_write_per_mtok": pricing.cache_write_per_mtok})
    return float(exact.quantize(Decimal("0.000001")))


def char_estimate(system: str, messages: list[dict]) -> int:
    chars = len(system) + sum(len(m["content"]) + 8 for m in messages)
    return math.ceil(chars / 3.0)


class AnthropicProvider:
    name = "anthropic"
    mode = "LIVE"
    usage_source = "provider_final"

    def __init__(self, model: str | None = None):
        s = get_settings()
        self.model = model or s.anthropic_model
        self._key = s.anthropic_api_key
        self._timeout = s.ai_timeout_s

    def _client(self):
        import anthropic
        # max_retries=0: never blindly re-send a paid generation after ambiguous acceptance.
        return anthropic.Anthropic(api_key=self._key, max_retries=0, timeout=self._timeout)

    def validate_configuration(self, probe: bool = False) -> dict:
        if not self._key:
            return {"ready": False, "reason": "ANTHROPIC_API_KEY is not set."}
        if not self.model:
            return {"ready": False, "reason": "ANTHROPIC_MODEL is not set (configure an enabled model ID)."}
        if probe:
            try:
                self._client().models.retrieve(self.model)
            except Exception as e:
                return {"ready": False, "reason": f"Model check failed: {type(e).__name__}: {str(e)[:200]}"}
        return {"ready": True, "provider": self.name, "model": self.model, "probed": probe}

    def count_input(self, system: str, messages: list[dict]) -> tuple[int, str, bool]:
        r = self._client().messages.count_tokens(model=self.model, system=system, messages=messages)
        return int(r.input_tokens), "anthropic.messages.count_tokens", True

    def stream_completion(self, system: str, messages: list[dict], max_tokens: int, meta: dict | None = None) -> Iterator[dict]:
        import anthropic
        v = self.validate_configuration()
        if not v["ready"]:
            raise ProviderConfigError(v["reason"])
        try:
            with self._client().messages.stream(model=self.model, max_tokens=max_tokens, system=system,
                                                messages=messages) as stream:
                usage: dict = {}
                for ev in stream:
                    t = getattr(ev, "type", "")
                    if t == "message_start":
                        usage = ev.message.usage.model_dump(exclude_none=True)
                        yield {"type": "start", "request_id": ev.message.id, "usage": dict(usage)}
                    elif t == "content_block_delta" and getattr(ev.delta, "type", "") == "text_delta":
                        yield {"type": "delta", "text": ev.delta.text}
                    elif t == "message_delta":
                        # Cumulative: REPLACE the provisional figures, never sum them.
                        usage.update(ev.usage.model_dump(exclude_none=True))
                        yield {"type": "usage", "usage": dict(usage)}
                final = stream.get_final_message()
                yield {"type": "final", "usage": final.usage.model_dump(exclude_none=True),
                       "request_id": final.id, "stop_reason": final.stop_reason}
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError, anthropic.NotFoundError,
                anthropic.BadRequestError, anthropic.RateLimitError) as e:
            raise ProviderRejected(f"{type(e).__name__}: {str(e)[:300]}") from e

    def normalize_usage(self, raw: dict) -> dict:
        return normalize_anthropic_usage(raw)


# --------------------------------------------------------------------------- AICredits (OpenAI-compatible gateway)

AICREDITS_ERRORS = {  # https://aicredits.in/docs/errors
    400: ("invalid_request_error", False, "The provider rejected the request as malformed."),
    401: ("authentication_error", False, "The AICredits key is invalid, expired or deactivated."),
    402: ("insufficient_quota", False, "The AICredits wallet balance or key budget is exhausted."),
    403: ("forbidden", False, "The AICredits key lacks permission for this request."),
    413: ("request_too_large", False, "The request is larger than the provider accepts."),
    429: ("rate_limit_error", True, "The provider rate limit was reached. Try again shortly."),
    500: ("internal_server_error", True, "The provider had an internal error."),
    502: ("upstream_error", True, "The provider's upstream models failed."),
    503: ("service_unavailable", False, "No provider is available for the configured model."),
    504: ("gateway_timeout", True, "The provider timed out before answering."),
}


class AICreditsProvider:
    """Adapter for https://aicredits.in (POST /v1/chat/completions, Bearer auth, SSE streaming).
    Only documented behaviour is relied on. Unverified until a real key is connected: usage in the
    final stream chunk, cached-token fields and the effect of the `cache` option."""
    name = "aicredits"
    mode = "LIVE"
    usage_source = "provider_final"
    transport = None   # tests inject an httpx.MockTransport; production uses the network

    def __init__(self, model: str | None = None):
        s = get_settings()
        self.model = model or s.aicredits_model
        self._key = s.aicredits_api_key
        self.base = s.aicredits_base_url.rstrip("/")
        self.root = self.base[:-3] if self.base.endswith("/v1") else self.base
        self._timeout = s.ai_timeout_s
        self.eval_model = s.aicredits_eval_model
        self.caching = bool(s.ai_prompt_caching) and "claude" in (self.model or "").lower()
        self.stream_usage = bool(s.ai_stream_usage)

    def _client(self):
        import httpx
        return httpx.Client(timeout=httpx.Timeout(self._timeout, connect=10.0), transport=self.transport)

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"}

    def capabilities(self) -> dict:
        return {"streaming": "documented", "usage_in_stream": "requested, not verified" if self.stream_usage else "off",
                "prompt_caching": ("implemented, not verified" if self.caching else "off"), "cached_token_fields": "not documented",
                "idempotency_header": "not documented (the platform never re-sends a paid request)"}

    def validate_configuration(self, probe: bool = False) -> dict:
        if not self._key:
            return {"ready": False, "state": "not_configured", "reason": "AICREDITS_API_KEY is not set."}
        if not self.model:
            return {"ready": False, "state": "not_configured", "reason": "AICREDITS_MODEL is not set (for example anthropic/claude-sonnet-5.5)."}
        out = {"ready": True, "state": "configured", "provider": self.name, "model": self.model, "probed": probe}
        if probe:
            v = self.verify_connection()
            out.update(ready=v["ok"], state="verified" if v["ok"] else "verification_failed", checks=v["checks"])
            if not v["ok"]:
                out["reason"] = "; ".join(c["detail"] for c in v["checks"] if not c["ok"])
        return out

    def verify_connection(self) -> dict:
        """Free checks only: public health, public model catalogue, authenticated wallet read. No generation."""
        checks = []

        def add(name, ok, detail):
            checks.append({"check": name, "ok": bool(ok), "detail": detail})
        try:
            with self._client() as c:
                try:
                    r = c.get(f"{self.root}/health")
                    add("gateway_health", r.status_code == 200, f"GET /health -> {r.status_code}")
                except Exception as e:
                    add("gateway_health", False, f"GET /health failed: {type(e).__name__}")
                try:
                    r = c.get(f"{self.root}/api/models")
                    body = r.json() if r.status_code == 200 else {}
                    items = body.get("data", body) if isinstance(body, dict) else body
                    ids = {str(x.get("id")): x for x in items if isinstance(x, dict)} if isinstance(items, list) else {}
                    for label, mid in [("model_available", self.model)] + ([("evaluator_model_available", self.eval_model)] if self.eval_model and self.eval_model != self.model else []):
                        found = ids.get(mid)
                        eps = (found or {}).get("endpoints")
                        ok = found is not None and (not eps or "/v1/chat/completions" in eps)
                        add(label, ok, f"{mid!r} " + ("is listed" + ("" if ok else " but does not accept /v1/chat/completions") if found else f"is not in the catalogue of {len(ids)} models"))
                except Exception as e:
                    add("model_available", False, f"GET /api/models failed: {type(e).__name__}")
                if not self._key:
                    add("credentials", False, "AICREDITS_API_KEY is not set.")
                else:
                    try:
                        r = c.get(f"{self.base}/credits", headers=self._headers())
                        kind = AICREDITS_ERRORS.get(r.status_code, ("", False, ""))[2]
                        add("credentials", r.status_code == 200, "Key accepted; wallet readable." if r.status_code == 200 else f"GET /v1/credits -> {r.status_code}. {kind}")
                    except Exception as e:
                        add("credentials", False, f"GET /v1/credits failed: {type(e).__name__}")
        except Exception as e:  # pragma: no cover
            add("client", False, type(e).__name__)
        return {"ok": all(c["ok"] for c in checks), "checks": checks}

    def count_input(self, system: str, messages: list[dict]) -> tuple[int, str, bool]:
        return char_estimate(system, messages), "estimate: ceil(chars/3) (no documented token-count endpoint)", False

    def build_request(self, system: str, messages: list[dict], max_tokens: int) -> dict:
        body = {"model": self.model, "max_tokens": max_tokens, "stream": True,
                "messages": [{"role": "system", "content": system}] + [{"role": m_["role"], "content": m_["content"]} for m_ in messages]}
        if self.stream_usage:
            body["stream_options"] = {"include_usage": True}
        if self.caching:
            body["cache"] = True   # documented top-level option for Claude models; stable context is placed first by the packer
        return body

    def stream_completion(self, system: str, messages: list[dict], max_tokens: int, meta: dict | None = None) -> Iterator[dict]:
        import json
        import logging

        import httpx
        log = logging.getLogger("forgeiq.provider")
        v = self.validate_configuration()
        if not v["ready"]:
            raise ProviderConfigError(v["reason"])
        body, t0 = self.build_request(system, messages, max_tokens), time.monotonic()
        try:
            client = self._client()
            ctx = client.stream("POST", f"{self.base}/chat/completions", headers=self._headers(), json=body)
            resp = ctx.__enter__()
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            raise ProviderRejected(f"Could not connect to the AI provider ({type(e).__name__}).", None, "connection_error", True) from e
        try:
            if resp.status_code != 200:
                resp.read()
                kind, retryable, text = AICREDITS_ERRORS.get(resp.status_code, ("provider_error", resp.status_code >= 500, "The provider returned an error."))
                log.warning("aicredits status=%s kind=%s model=%s latency_ms=%d", resp.status_code, kind, self.model, (time.monotonic() - t0) * 1000)
                raise ProviderRejected(f"{text} (HTTP {resp.status_code}, {kind})", resp.status_code, kind, retryable)
            rid, usage, text_chars, finish, started = None, None, 0, None, False
            for line in resp.iter_lines():
                if not line or not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    chunk = json.loads(data)
                except ValueError:
                    continue
                if chunk.get("error"):
                    raise RuntimeError(f"provider stream error: {str(chunk['error'])[:200]}")   # ambiguous: tokens may have been used
                rid = rid or chunk.get("id")
                if not started:
                    started = True
                    yield {"type": "start", "request_id": rid, "usage": {"output_tokens": 0}}
                if chunk.get("usage"):
                    usage = chunk["usage"]   # cumulative final figure: REPLACE, never sum
                for ch in chunk.get("choices") or []:
                    piece = (ch.get("delta") or {}).get("content")
                    if piece:
                        text_chars += len(piece)
                        yield {"type": "delta", "text": piece}
                    finish = ch.get("finish_reason") or finish
            latency = int((time.monotonic() - t0) * 1000)
            log.info("aicredits status=200 model=%s request_id=%s latency_ms=%d usage_reported=%s", self.model, rid, latency, usage is not None)
            if not started:
                raise RuntimeError("provider stream ended without any data")
            if usage is None:   # never report zero: label the figure as an estimate of unknown usage
                est = {"prompt_tokens": char_estimate(system, messages), "completion_tokens": math.ceil(text_chars / 3.0)}
                yield {"type": "final", "usage": est, "usage_source": "unknown_estimated", "request_id": rid, "stop_reason": finish, "latency_ms": latency}
            else:
                yield {"type": "final", "usage": usage, "request_id": rid, "stop_reason": finish, "latency_ms": latency}
        finally:
            ctx.__exit__(None, None, None)
            client.close()

    def normalize_usage(self, raw: dict) -> dict:
        return normalize_openai_usage(raw)


# --------------------------------------------------------------------------- replay

def _has(text: str, pattern: str) -> bool:
    return re.search(pattern, text, re.I) is not None


def _payment_script(meta: dict) -> str:
    """Scripted, prompt-sensitive assistant for the payment task. It only reacts to what the
    candidate asked for; it has no access to hidden tests, the reference or the bug recipe."""
    asked = "\n".join(meta.get("candidate_texts") or [])
    current = meta.get("current_request", "")
    whole = _has(asked, r"(all|every|each)\s+(of\s+)?(the\s+)?(rules|requirements|constraints)|pinned (statement|contract)|per the (statement|contract|spec)|follow the (statement|contract|spec)")
    dedup = whole or _has(asked, r"once|duplicat|dedup|unique|distinct|repeat")
    sort = whole or _has(asked, r"sort|lexicograph|alphabetical|ordered")
    if meta.get("stage") == "DEBUG" and not _has(current, r"cutoff|boundary|inclusive|<=|settled_at|exact|\bD1\b|\bD5\b|off[- ]by[- ]one"):
        return ("I can see the debug-round failure context, but your request does not say which behaviour is wrong. "
                "Point me at the failing public test or the condition you suspect, and say what must stay unchanged, "
                "and I will propose a focused change.")
    if meta.get("language") == "javascript":
        body = ["function solve(payload) {", "  const cutoff = payload.cutoff_s;", "  const seen = new Set();" if dedup else "  const ids = [];", "  let net = 0;",
                "  for (const event of payload.events) {", "    if (event.status !== \"SETTLED\") continue;", "    if (event.settled_at_s > cutoff) continue;"]
        body += (["    if (seen.has(event.transaction_id)) continue;", "    seen.add(event.transaction_id);"] if dedup else ["    ids.push(event.transaction_id);"])
        body += ["    net += event.amount_paise;", "  }",
                 "  const idsOut = " + (("[...seen]" if dedup else "ids") + (".sort()" if sort else "") if dedup or not sort else "[...ids].sort()") + ";",
                 "  return { net_paise: net, count: idsOut.length, transaction_ids: idsOut };", "}"]
        note = "Sums integer paise for SETTLED events at or before the cutoff." + ("" if dedup else " Repeated IDs are counted as given.") + ("" if sort else " No ordering was requested for transaction_ids.")
        return note + "\n\n```javascript\n" + "\n".join(body) + "\n```\n"
    lines = ["def solve(payload):", "    cutoff = payload[\"cutoff_s\"]"]
    lines += ["    seen = set()" if dedup else "    ids = []", "    net = 0", "    for event in payload[\"events\"]:",
              "        if event[\"status\"] != \"SETTLED\":", "            continue",
              "        if event[\"settled_at_s\"] > cutoff:", "            continue"]
    if dedup:
        lines += ["        tid = event[\"transaction_id\"]", "        if tid in seen:", "            continue",
                  "        seen.add(tid)", "        net += event[\"amount_paise\"]"]
        ids_expr = "sorted(seen)" if sort else "list(seen)"
    else:
        lines += ["        ids.append(event[\"transaction_id\"])", "        net += event[\"amount_paise\"]"]
        ids_expr = "sorted(ids)" if sort else "ids"
    lines += [f"    ids_out = {ids_expr}",
              "    return {\"net_paise\": net, \"count\": len(ids_out), \"transaction_ids\": ids_out}"]
    notes = ["Sums integer paise for SETTLED events at or before the cutoff (refunds are negative and reduce the net)."]
    notes.append("Each transaction_id is counted once." if dedup else "Note: you did not ask for duplicate handling, so repeated IDs are counted as given.")
    notes.append("IDs are returned in lexicographic order." if sort else "Note: you did not specify an ordering for transaction_ids.")
    if meta.get("stage") == "DEBUG":
        notes.insert(0, "The cutoff comparison must include events settled exactly at cutoff_s; this version excludes only settled_at_s > cutoff.")
    return "\n".join(notes) + "\n\n```python\n" + "\n".join(lines) + "\n```\n"


def _asked(meta: dict) -> tuple[str, bool]:
    asked = "\n".join(meta.get("candidate_texts") or [])
    whole = _has(asked, r"(all|every|each)\s+(of\s+)?(the\s+)?(rules|requirements|constraints)|per the (statement|contract|spec)|follow the (statement|contract|spec)")
    return asked, whole


def _ledger_script(meta: dict) -> str:
    """Inventory Ledger Reconciliation. Reacts only to what the candidate asked for (same policy as the payment script)."""
    asked, whole = _asked(meta)
    dedup = whole or _has(asked, r"once|duplicat|dedup|unique|repeat")
    neg = whole or _has(asked, r"negative|below zero|less than zero")
    if meta.get("language") == "javascript":
        js = ["function solve(payload) {", "  const as_of = payload.as_of_seq;", "  const balances = { ...payload.opening };"]
        js += (["  const seen = new Set();"] if dedup else []) + ["  let applied = 0;", "  for (const move of payload.movements) {", "    if (move.seq > as_of) continue;"]
        js += (["    if (seen.has(move.id)) continue;", "    seen.add(move.id);"] if dedup else [])
        js += ["    let qty = move.qty;", "    if (move.type === \"OUT\") qty = -qty;", "    balances[move.sku] = (balances[move.sku] || 0) + qty;", "    applied += 1;", "  }",
               "  const negative = Object.keys(balances).filter((sku) => balances[sku] < 0).sort();" if neg else "  const negative = [];",
               "  return { balances, negative_skus: negative, movements_applied: applied };", "}"]
        note = "Applies movements up to and including as_of_seq." + ("" if dedup else " Repeated movement ids are applied again.") + ("" if neg else " negative_skus is left empty.")
        return note + "\n\n```javascript\n" + "\n".join(js) + "\n```\n"
    lines = ["def solve(payload):", "    as_of = payload[\"as_of_seq\"]", "    balances = dict(payload[\"opening\"])"]
    lines += (["    seen = set()"] if dedup else []) + ["    applied = 0", "    for move in payload[\"movements\"]:", "        if move[\"seq\"] > as_of:", "            continue"]
    lines += (["        if move[\"id\"] in seen:", "            continue", "        seen.add(move[\"id\"])"] if dedup else [])
    lines += ["        qty = move[\"qty\"]", "        if move[\"type\"] == \"OUT\":", "            qty = -qty",
              "        balances[move[\"sku\"]] = balances.get(move[\"sku\"], 0) + qty", "        applied += 1",
              "    negative = sorted(sku for sku in balances if balances[sku] < 0)" if neg else "    negative = []",
              "    return {\"balances\": balances, \"negative_skus\": negative, \"movements_applied\": applied}"]
    notes = ["Applies IN, OUT and ADJUST movements up to and including as_of_seq; unknown SKUs start at zero."]
    notes.append("Each movement id is applied once." if dedup else "Note: you did not ask for duplicate handling, so a repeated movement id is applied again.")
    notes.append("negative_skus lists SKUs below zero in string order." if neg else "Note: you did not say how to fill negative_skus, so it is left empty.")
    return "\n".join(notes) + "\n\n```python\n" + "\n".join(lines) + "\n```\n"


def _usage_script(meta: dict) -> str:
    """API Usage Log Analysis. Reacts only to what the candidate asked for."""
    asked, whole = _asked(meta)
    sort = whole or _has(asked, r"sort|order|descending|tie|rank")
    fivexx = whole or _has(asked, r"5xx|\b500\b|server error|>= ?500")
    if meta.get("language") == "javascript":
        js = ["function solve(payload) {", "  const start = payload.window_start_s;", "  const end = payload.window_end_s;", "  const stats = new Map();", "  let slowest = null;", "  let total = 0;",
              "  for (const record of payload.records) {", "    const ts = record.ts_s;", "    if (ts < start) continue;", "    if (ts >= end) continue;", "    total += 1;",
              "    if (!stats.has(record.api_key)) stats.set(record.api_key, [0, 0]);", "    const entry = stats.get(record.api_key);", "    entry[0] += 1;",
              f"    if (record.status >= {500 if fivexx else 400}) entry[1] += 1;", "    if (slowest === null || record.latency_ms > slowest) slowest = record.latency_ms;", "  }",
              "  const rows = [...stats].map(([key, v]) => ({ api_key: key, requests: v[0], errors: v[1] }));"]
        js += (["  rows.sort((a, b) => b.requests - a.requests || (a.api_key < b.api_key ? -1 : a.api_key > b.api_key ? 1 : 0));"] if sort else [])
        js += ["  return { total_requests: total, by_key: rows, slowest_ms: slowest };", "}"]
        note = "Counts records with window_start_s <= ts_s < window_end_s per api_key." + ("" if fivexx else " Any status of 400 or higher is counted as an error.") + ("" if sort else " by_key follows the input order.")
        return note + "\n\n```javascript\n" + "\n".join(js) + "\n```\n"
    lines = ["def solve(payload):", "    start = payload[\"window_start_s\"]", "    end = payload[\"window_end_s\"]", "    stats = {}", "    slowest = None", "    total = 0",
             "    for record in payload[\"records\"]:", "        ts = record[\"ts_s\"]", "        if ts < start:", "            continue", "        if ts >= end:", "            continue",
             "        total += 1", "        entry = stats.setdefault(record[\"api_key\"], [0, 0])", "        entry[0] += 1",
             f"        if record[\"status\"] >= {500 if fivexx else 400}:", "            entry[1] += 1",
             "        if slowest is None or record[\"latency_ms\"] > slowest:", "            slowest = record[\"latency_ms\"]",
             "    rows = [{\"api_key\": key, \"requests\": value[0], \"errors\": value[1]} for key, value in stats.items()]"]
    lines += (["    rows.sort(key=lambda row: (-row[\"requests\"], row[\"api_key\"]))"] if sort else [])
    lines += ["    return {\"total_requests\": total, \"by_key\": rows, \"slowest_ms\": slowest}"]
    notes = ["Counts records with window_start_s <= ts_s < window_end_s per api_key and keeps the slowest latency (null when nothing is included)."]
    notes.append("Errors are statuses of 500 or higher." if fivexx else "Note: you did not define an error, so any status of 400 or higher is counted.")
    notes.append("by_key is sorted by requests (descending), then api_key." if sort else "Note: you did not specify an order for by_key, so it follows the input order.")
    return "\n".join(notes) + "\n\n```python\n" + "\n".join(lines) + "\n```\n"


REPLAY_SCRIPTS = {"payment-settlement": _payment_script, "inventory-ledger": _ledger_script, "api-usage-log": _usage_script}


class ReplayProvider:
    """Deterministic scripted assistant. ALWAYS surfaced to users as REPLAY, never as live AI."""
    name = "replay"
    mode = "REPLAY"
    usage_source = "replay_estimate"

    def __init__(self, model: str | None = None):
        self.model = model or "replay-script-1"

    def validate_configuration(self, probe: bool = False) -> dict:
        return {"ready": True, "provider": self.name, "model": self.model,
                "note": "Scripted replay assistant. Not a live model; token figures are estimates."}

    def count_input(self, system: str, messages: list[dict]) -> tuple[int, str, bool]:
        return char_estimate(system, messages), "estimate: ceil(chars/3) (conservative, replay)", False

    def stream_completion(self, system: str, messages: list[dict], max_tokens: int, meta: dict | None = None) -> Iterator[dict]:
        meta = meta or {}
        script = REPLAY_SCRIPTS.get(meta.get("slug", ""))
        if script is None:
            raise ProviderConfigError("No replay script exists for this challenge. Configure a live provider (AI_MODE=live).")
        text = script(meta)
        input_tokens = char_estimate(system, messages)
        yield {"type": "start", "request_id": f"replay-{int(time.time()*1000)}", "usage": {"input_tokens": input_tokens, "output_tokens": 0}}
        sent = 0
        delay = float(meta.get("delay", 0.0 if get_settings().tasks_eager else 0.03))
        for i in range(0, len(text), 60):
            chunk = text[i:i + 60]
            sent += len(chunk)
            yield {"type": "delta", "text": chunk}
            if (i // 60) % 4 == 3:
                yield {"type": "usage", "usage": {"input_tokens": input_tokens, "output_tokens": math.ceil(sent / 3.0)}}
            if delay:
                time.sleep(delay)
        out = min(max_tokens, math.ceil(len(text) / 3.0))
        yield {"type": "final", "usage": {"input_tokens": input_tokens, "cache_creation_input_tokens": 0,
                                           "cache_read_input_tokens": 0, "output_tokens": out},
               "request_id": f"replay-{int(time.time()*1000)}", "stop_reason": "end_turn"}

    def normalize_usage(self, raw: dict) -> dict:
        return normalize_anthropic_usage(raw)


class FixtureProvider(ReplayProvider):
    """TEST mode only: deterministic failure and usage fixtures chosen by a marker in the prompt
    ([fixture:rate_limit], [fixture:auth], [fixture:timeout], [fixture:no_usage], [fixture:cache_write],
    [fixture:cache_read]). Never offered to production candidates."""
    name = "fixture"
    mode = "TEST"
    usage_source = "test_fixture"

    def __init__(self, model: str | None = None):
        self.model = model or "fixture-1"

    def validate_configuration(self, probe: bool = False) -> dict:
        return {"ready": True, "provider": self.name, "model": self.model, "note": "Automated-test fixtures. Not a live model."}

    def stream_completion(self, system: str, messages: list[dict], max_tokens: int, meta: dict | None = None) -> Iterator[dict]:
        cur = (meta or {}).get("current_request", "")
        if "[fixture:rate_limit]" in cur:
            raise ProviderRejected("The provider rate limit was reached. Try again shortly. (HTTP 429, rate_limit_error)", 429, "rate_limit_error", True)
        if "[fixture:auth]" in cur:
            raise ProviderRejected("The AICredits key is invalid, expired or deactivated. (HTTP 401, authentication_error)", 401, "authentication_error", False)
        if "[fixture:patch]" in cur or "[fixture:bad_patch]" in cur:
            good = "[fixture:patch]" in cur
            text = ("Focused change only.\n\n```patch\n<<<<<<< SEARCH\n" + ("    net = 0" if good else "    this line does not exist")
                    + "\n=======\n    net = 0  # patched\n>>>>>>> REPLACE\n```\n")
            inp = char_estimate(system, messages)
            yield {"type": "start", "request_id": "fixture-patch", "usage": {"input_tokens": inp, "output_tokens": 0}}
            yield {"type": "delta", "text": text}
            yield {"type": "final", "usage": {"input_tokens": inp, "output_tokens": math.ceil(len(text) / 3.0)}, "request_id": "fixture-patch", "stop_reason": "end_turn"}
            return
        events = list(super().stream_completion(system, messages, max_tokens, meta))
        for ev in events[:-1]:
            yield ev
            if "[fixture:timeout]" in cur and ev["type"] == "delta":
                raise TimeoutError("fixture: stream interrupted after partial output")
        final = events[-1]
        inp, out = final["usage"]["input_tokens"], final["usage"]["output_tokens"]
        if "[fixture:no_usage]" in cur:
            final = {**final, "usage_source": "unknown_estimated"}
        elif "[fixture:cache_write]" in cur:
            final = {**final, "usage": {"input_tokens": inp // 4, "cache_creation_input_tokens": inp - inp // 4, "cache_read_input_tokens": 0, "output_tokens": out}}
        elif "[fixture:cache_read]" in cur:
            final = {**final, "usage": {"input_tokens": inp // 4, "cache_creation_input_tokens": 0, "cache_read_input_tokens": inp - inp // 4, "output_tokens": out}}
        yield final


_override = None


def set_provider_override(p):
    global _override
    _override = p


OWN_KEY_PRESETS = {   # OpenAI-compatible chat-completions services a company can bring (option 1)
    "aicredits": {"label": "AICredits", "base_url": "https://api.aicredits.in/v1"},
    "openai": {"label": "OpenAI", "base_url": "https://api.openai.com/v1"},
    "openrouter": {"label": "OpenRouter", "base_url": "https://openrouter.ai/api/v1"},
    "custom": {"label": "Another OpenAI-compatible service (Azure OpenAI, a company gateway…)", "base_url": ""},
}


def org_ai(org_id: str | None) -> dict:
    """A company's own AI account with the key opened. Empty when the company has none."""
    if not org_id:
        return {}
    from . import models as m
    from .db import session_scope
    from .secretbox import open_
    with session_scope() as db:
        o = db.get(m.Organization, org_id)
        cfg = dict((o.ai_settings or {}) if o else {})
    if not cfg.get("key_sealed"):
        return {}
    try:
        cfg["key"] = open_(cfg["key_sealed"], f"org:{org_id}")
    except Exception:
        return {}
    return cfg


class OwnKeyProvider(AICreditsProvider):
    """Option 1: the company's own OpenAI-compatible AI account. Same streaming adapter; the key, address and
    models come from the company's sealed settings, and the AI cost is paid by the company to its provider."""
    name = "own_key"

    def __init__(self, model: str | None = None, org_id: str | None = None, cfg: dict | None = None):
        super().__init__(model)
        cfg = cfg if cfg is not None else org_ai(org_id)
        self.org_id = org_id
        self._key = cfg.get("key", "")
        self.base = (cfg.get("base_url") or "").rstrip("/")
        self.root = self.base[:-3] if self.base.endswith("/v1") else self.base
        self.model = model or cfg.get("model") or ""
        self.eval_model = cfg.get("eval_model") or self.model
        self.is_aicredits = "aicredits.in" in self.base
        self.caching = self.is_aicredits and bool(get_settings().ai_prompt_caching) and "claude" in self.model.lower()
        self.stream_usage = True

    def validate_configuration(self, probe: bool = False) -> dict:
        if not self._key or not self.base:
            return {"ready": False, "state": "not_configured", "reason": "Your company's own AI key is not connected. An admin can add it under AI & Cost."}
        if not self.model:
            return {"ready": False, "state": "not_configured", "reason": "Choose the model your AI key should use under AI & Cost."}
        return {"ready": True, "state": "configured", "provider": self.name, "model": self.model, "probed": probe}

    def build_request(self, system: str, messages: list[dict], max_tokens: int) -> dict:
        body = super().build_request(system, messages, max_tokens)
        if "api.openai.com" in self.base:   # OpenAI's newer models take max_completion_tokens
            body["max_completion_tokens"] = body.pop("max_tokens")
        return body

    def verify_connection(self) -> dict:
        """Free checks only (no generation): the key is accepted and the chosen models exist."""
        if self.is_aicredits:
            return super().verify_connection()
        checks = []
        try:
            with self._client() as c:
                r = c.get(f"{self.base}/models", headers=self._headers())
                ok = r.status_code == 200
                checks.append({"check": "credentials", "ok": ok, "detail": "Key accepted." if ok else
                               f"GET /models -> {r.status_code}. " + ("The key was refused." if r.status_code in (401, 403) else "The service did not accept the request.")})
                if ok:
                    try:
                        ids = {str(x.get("id")) for x in (r.json().get("data") or []) if isinstance(x, dict)}
                    except ValueError:
                        ids = set()
                    for label, mid in [("model_available", self.model)] + ([("evaluator_model_available", self.eval_model)] if self.eval_model != self.model else []):
                        if ids:
                            checks.append({"check": label, "ok": mid in ids, "detail": f"{mid!r} " + ("is available" if mid in ids else f"is not among the {len(ids)} models this key can use")})
                        else:
                            checks.append({"check": label, "ok": True, "detail": f"{mid!r}: the service does not list models; it is used as entered"})
        except Exception as e:
            checks.append({"check": "connection", "ok": False, "detail": f"Could not reach {self.base} ({type(e).__name__})."})
        return {"ok": all(c["ok"] for c in checks), "checks": checks}


def get_provider(name: str, model: str | None = None, org_id: str | None = None):
    if _override is not None:
        return _override
    if name == "own_key":
        return OwnKeyProvider(model, org_id)
    if name == "anthropic":
        return AnthropicProvider(model)
    if name == "aicredits":
        return AICreditsProvider(model)
    if name == "fixture":
        return FixtureProvider(model)
    if name == "replay":
        return ReplayProvider(model)
    raise ProviderConfigError(f"Unknown provider {name!r}.")


def live_provider():
    """The configured real provider (never replay)."""
    return AnthropicProvider() if get_settings().ai_provider == "anthropic" else AICreditsProvider()


def provider_state(probe: bool = False) -> dict:
    """What the administrator sees. LIVE never degrades to REPLAY: a missing key is reported as not configured."""
    s = get_settings()
    mode = s.ai_mode.lower()
    if mode == "replay":
        return {**ReplayProvider().validate_configuration(), "mode": "REPLAY", "state": "replay"}
    if mode == "test":
        from .config import serverless
        if serverless():
            return {"ready": False, "mode": "TEST", "state": "refused", "reason": "AI_MODE=test is for automated tests and is refused on hosted deployments."}
        return {**FixtureProvider().validate_configuration(), "mode": "TEST", "state": "test"}
    p = live_provider()
    return {**p.validate_configuration(probe=probe), "mode": "LIVE", "provider": p.name, "model": p.model or None}


def uses_own_key(org) -> bool:
    """The company's plan is option 1: it brings its own AI key."""
    return bool(org is not None and not org.is_platform and (org.plan or {}).get("model") == "own_key")


def own_ai_for(org_id: str | None) -> dict | None:
    """None when the company is not on option 1; {} when it is but no key is connected; else its opened settings."""
    if not org_id:
        return None
    from . import models as m
    from .db import session_scope
    with session_scope() as db:
        if not uses_own_key(db.get(m.Organization, org_id)):
            return None
    return org_ai(org_id)


def default_provider_for_new_assessment(org=None) -> tuple[str, str, str]:
    """(provider, model, mode). LIVE needs credentials AND a passing connection check; there is no fallback."""
    if uses_own_key(org):
        cfg = org.ai_settings or {}
        if not cfg.get("key_sealed") or not cfg.get("verified_at"):
            raise ProviderConfigError("Your company uses its own AI key, and none is connected yet. An admin can add and check it under AI & Cost.")
        return "own_key", cfg["model"], "LIVE"
    st = provider_state()
    if st["mode"] == "REPLAY":
        return "replay", "replay-script-1", "REPLAY"
    if not st["ready"]:
        raise ProviderConfigError(st["reason"] + (" The AI provider is not configured. Add the credentials, or set AI_MODE=replay for a visibly labelled replay assessment." if st["mode"] == "LIVE" else ""))
    if st["mode"] == "TEST":
        return "fixture", "fixture-1", "TEST"
    p = live_provider()
    if hasattr(p, "verify_connection"):
        v = p.verify_connection()
        if not v["ok"]:
            raise ProviderConfigError("The AI provider connection check failed: " + "; ".join(c["detail"] for c in v["checks"] if not c["ok"]))
    return p.name, p.model, "LIVE"


CODE_BLOCK = re.compile(r"```[A-Za-z]*\s*\n(.*?)```", re.S)


def extract_code(text: str) -> str | None:
    blocks = CODE_BLOCK.findall(text)
    for b in reversed(blocks):
        if "def solve" in b or "function solve" in b or "solve =" in b or re.search(r"\b[Ss]olve\s*\(", b):
            return b.rstrip() + "\n"
    return None
