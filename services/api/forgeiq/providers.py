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
    """Provider returned a definite client error (no generation happened)."""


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
    return round((norm["uncached_input_tokens"] * pricing.input_per_mtok
                  + norm["cache_write_input_tokens"] * pricing.cache_write_per_mtok
                  + norm["cache_read_input_tokens"] * pricing.cache_read_per_mtok
                  + norm["output_tokens"] * pricing.output_per_mtok) / 1_000_000, 6)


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


REPLAY_SCRIPTS = {"payment-settlement": _payment_script}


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


_override = None


def set_provider_override(p):
    global _override
    _override = p


def get_provider(name: str, model: str | None = None):
    if _override is not None:
        return _override
    if name == "anthropic":
        return AnthropicProvider(model)
    if name == "replay":
        return ReplayProvider(model)
    raise ProviderConfigError(f"Unknown provider {name!r}.")


def default_provider_for_new_assessment() -> tuple[str, str, str]:
    """(provider, model, mode). LIVE requires real credentials; otherwise an explicit setup error is raised
    unless the operator has deliberately selected AI_MODE=replay."""
    s = get_settings()
    if s.ai_mode == "replay":
        return "replay", "replay-script-1", "REPLAY"
    v = AnthropicProvider().validate_configuration()
    if not v["ready"]:
        raise ProviderConfigError(v["reason"] + " Set the credentials, or set AI_MODE=replay for a visibly labelled replay assessment.")
    return "anthropic", s.anthropic_model, "LIVE"


CODE_BLOCK = re.compile(r"```[A-Za-z]*\s*\n(.*?)```", re.S)


def extract_code(text: str) -> str | None:
    blocks = CODE_BLOCK.findall(text)
    for b in reversed(blocks):
        if "def solve" in b or "function solve" in b or "solve =" in b:
            return b.rstrip() + "\n"
    return None
