import json, collections, os, statistics, httpx
rs = json.load(open("results.json")) if os.path.exists("results.json") else [json.loads(l) for l in open("results.jsonl")]
c = httpx.Client(base_url="https://hexaiq-assess.vercel.app", timeout=60)
c.post("/api/auth/login", json={"email": os.environ["HEXAIQ_ADMIN_EMAIL"], "password": os.environ["HEXAIQ_ADMIN_PASSWORD"]})
for r in rs:
    if r["kind"] == "codegen" and not r.get("all_passed") and r.get("sid") and "stop" not in r:
        msgs = c.get(f"/api/sessions/{r['sid']}/messages").json()
        a = [m for m in msgs if m["role"] == "assistant"]
        ev = (a[-1].get("evidence") or {}) if a else {}
        r["stop"] = ev.get("stop_reason"); r["has_code"] = bool(a and a[-1].get("code_artifact"))
json.dump(rs, open("results_enriched.json", "w"))
cg = [r for r in rs if r["kind"] == "codegen" and not r.get("error")]
err = [r for r in rs if r.get("error")]
print("attempts", len(rs), "| codegen", len(cg), "| harness errors (network)", len(err))
LANGS = ["python", "javascript", "java", "cpp", "c", "csharp", "go"]
print(f"{'lang':<11}{'pass@1':>8}{'cut off':>9}{'wrong':>7}{'pass if not cut off':>22}")
tot = collections.Counter()
for L in LANGS:
    xs = [r for r in cg if r["lang"] == L]
    p = sum(bool(r.get("all_passed")) for r in xs); cut = sum((not r.get("all_passed")) and r.get("stop") == "length" for r in xs)
    wrong = len(xs) - p - cut
    tot.update(n=len(xs), p=p, cut=cut, wrong=wrong)
    print(f"{L:<11}{p:>4}/{len(xs):<3}{cut:>9}{wrong:>7}{(p/(len(xs)-cut) if len(xs)-cut else 0):>21.0%}")
print(f"{'ALL':<11}{tot['p']:>4}/{tot['n']:<3}{tot['cut']:>9}{tot['wrong']:>7}{tot['p']/(tot['n']-tot['cut']):>21.0%}")
print("partial passes among wrong:", [(r["lang"], r["slug"], r.get("passed"), r.get("total")) for r in cg if not r.get("all_passed") and r.get("stop") != "length"])
print("gen seconds median by lang:", {L: statistics.median([r["gen_s"] for r in cg if r["lang"] == L and r.get("gen_s")]) for L in LANGS})
ev = [r for r in rs if r["kind"] == "evaluator" and r.get("prompt_quality")]
print("\nevaluator attempts scored:", len(ev))
by = collections.defaultdict(dict)
for r in ev: by[r["slug"]].setdefault(r["quality"], []).append(r["prompt_quality"]["points"])
for s, d in sorted(by.items()): print(f"  {s:<24}", {q: d.get(q) for q in ("vague", "partial", "expert")})
ordered = sum(1 for d in by.values() if all(q in d for q in ("vague", "partial", "expert")) and max(d["vague"]) < min(d["partial"]) and max(d["partial"]) <= min(d["expert"]))
weak = sum(1 for d in by.values() if all(q in d for q in ("vague", "partial", "expert")) and statistics.mean(d["vague"]) < statistics.mean(d["partial"]) < statistics.mean(d["expert"]))
print("problems strictly ordered vague<partial<=expert (every repeat):", ordered, "/", len(by), "| ordered by average:", weak, "/", len(by))
diffs = [abs(v[0] - v[1]) for d in by.values() for v in d.values() if len(v) == 2]
print("repeat consistency: mean |diff| between two scorings of the same prompt:", round(statistics.mean(diffs), 2), "points of 40; max", max(diffs))
for q in ("vague", "partial", "expert"):
    xs = [p for d in by.values() for p in d.get(q, [])]
    print(f"  {q}: mean {statistics.mean(xs):.1f}/40 (min {min(xs)}, max {max(xs)}, n={len(xs)})")
print("evaluator-run code pass:", sum(bool(r.get('all_passed')) for r in ev), "/", len(ev))
