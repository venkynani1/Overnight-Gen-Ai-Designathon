"""Live provider + runner smoke check. Run ONLY when real credentials are configured:

    cd services/api && AI_MODE=live python ../../tools/live_smoke.py

Makes one small paid Claude request (count_tokens + a short streamed completion) and one sandbox run.
NOT executed in the build environment (no ANTHROPIC_API_KEY was available there)."""
import sys

sys.path.insert(0, "services/api") if "forgeiq" not in sys.modules else None
from forgeiq.providers import AnthropicProvider  # noqa: E402
from forgeiq.runner import get_runner, run_one  # noqa: E402

p = AnthropicProvider()
v = p.validate_configuration(probe=True)
print("provider:", v)
if not v["ready"]:
    raise SystemExit(1)
msgs = [{"role": "user", "content": "Reply with the single word: ready"}]
print("count_input:", p.count_input("You are terse.", msgs))
text, final = "", None
for ev in p.stream_completion("You are terse.", msgs, 16):
    if ev["type"] == "delta":
        text += ev["text"]
    elif ev["type"] == "final":
        final = ev
print("text:", text.strip(), "| usage:", p.normalize_usage(final["usage"]), "| request:", final["request_id"])
r = get_runner()
print("runner:", {k: r.validate().get(k) for k in ("ready", "kind", "runtime_label")})
print("run:", run_one(r, "def solve(p):\n    return {'ok': p['x'] + 1}\n", {"x": 1}, {"ok": 2})["outcome"])
