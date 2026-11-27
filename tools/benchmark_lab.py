"""Run the optimisation benchmark (strategies A-E) from the command line.

    python tools/benchmark_lab.py                                  # FIXTURE: labelled replay script, real runner, no charge
    python tools/benchmark_lab.py --live --i-authorise-paid-calls  # LIVE: 15 paid generations with the configured provider

Run from services/api with its environment (.env). Live mode refuses to start without the explicit flag."""
import json
import sys

sys.path.insert(0, ".")   # run from services/api
from forgeiq import benchlab  # noqa: E402
from forgeiq.providers import live_provider  # noqa: E402

if __name__ == "__main__":
    live = "--live" in sys.argv
    if live and "--i-authorise-paid-calls" not in sys.argv:
        raise SystemExit("Live mode sends 15 paid requests. Re-run with --i-authorise-paid-calls to confirm.")
    provider = live_provider() if live else None
    if live and not provider.validate_configuration()["ready"]:
        raise SystemExit("The AI provider is not configured: " + provider.validate_configuration()["reason"])
    report = benchlab.run_all(provider=provider, check=benchlab.runner_check, mode="LIVE" if live else "FIXTURE")
    print(report["label"])
    for r in report["rows"]:
        print(f"  {r['strategy']} {r['label']:<46} calls={r['model_calls']} in={r['input_tokens']:>6} ({r['input_vs_A_percent']}% vs A) out={r['output_tokens']:>5} "
              f"patches={r['patches_applied']}/{r['patches_failed']} tests={r['tests_passed']}/{r['tests_total']} cost=INR {r['ai_cost_inr']} {r['error'] or ''}")
    json.dump(report, open("benchmark-report.json", "w"), indent=1)
