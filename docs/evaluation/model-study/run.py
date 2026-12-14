"""Model effectiveness study on the live platform (paid; budget-capped). Results -> results.jsonl"""
import httpx, json, time, random, threading, sys, glob, os, re
from concurrent.futures import ThreadPoolExecutor
B = "https://hexaiq-assess.vercel.app"
RATE_IN, RATE_OUT, CAP = 185.0, 925.0, 450.0          # conservative ₹ per million tokens; stop at ₹450 estimated
OUT = "/home/claude/evalt/models/results.jsonl"
LANGS = ["python", "javascript", "java", "cpp", "c", "csharp", "go"]
LABEL = {"python": "Python", "javascript": "JavaScript (Node.js)", "java": "Java 21", "cpp": "C++17", "c": "C (C17)", "csharp": "C# (.NET 8)", "go": "Go"}
probs = {}
for f in sorted(glob.glob("/home/claude/forgeiq/fixtures/challenges/*.json")):
    d = json.load(open(f)); probs[d["slug"]] = d
adm = httpx.Client(base_url=B, timeout=300)
H = {"X-CSRF-Token": adm.post("/api/auth/login", json={"email": os.environ["HEXAIQ_ADMIN_EMAIL"], "password": os.environ["HEXAIQ_ADMIN_PASSWORD"]}).json()["csrf_token"]}
ch = {x["slug"]: x for x in adm.get("/api/challenges").json()}
stamp = int(time.time())
lock = threading.Lock()
created = []

def prompts(slug, lang):
    st = probs[slug]["statement_md"].replace("in Python", f"in {LABEL[lang]}")
    return st
def eval_prompts(slug):
    st = probs[slug]["statement_md"]
    title = probs[slug]["title"]
    first = st.split("**Rules**")[0]
    return {"vague": f"Write the code for {title}.",
            "partial": f"Implement solve(payload) for {title}. {first.strip()[:600]}",
            "expert": st + "\nBefore writing code: follow every rule exactly, handle the empty and boundary cases listed, keep integer arithmetic, "
                           "and return exactly the output shape shown. Return only the complete function."}

jobs = []
for slug in probs:
    for lang in LANGS:
        for t in range(3):
            jobs.append({"kind": "codegen", "slug": slug, "lang": lang, "try": t, "prompt": prompts(slug, lang)})
    for q, p in eval_prompts(slug).items():
        for t in range(2):
            jobs.append({"kind": "evaluator", "slug": slug, "lang": "python", "quality": q, "try": t, "prompt": p})
random.Random(1).shuffle(jobs)
if len(sys.argv) > 1: jobs = jobs[: int(sys.argv[1])]

# one assessment per problem, one candidate per job
by_slug = {}
for j in jobs: by_slug.setdefault(j["slug"], []).append(j)
for slug, js in by_slug.items():
    vid = ch[slug]["versions"][-1]["id"]
    people = [{"email": f"ms-{stamp}-{slug[:10]}-{i}@load.invalid", "name": f"Model Study {i}"} for i in range(len(js))]
    r = adm.post("/api/assessments", headers=H, json={"title": f"MODEL STUDY {slug} ({stamp})", "challenge_version_id": vid, "token_budget": 60000,
                 "time_limit_s": 3600, "warn_thresholds": [0.7, 0.9], "languages": LANGS, "candidates": people})
    r.raise_for_status(); created.append(r.json()["id"])
    for j, s in zip(js, r.json()["sessions"]): j["token"] = s["join_token"]; j["aid"] = r.json()["id"]
json.dump(created, open("/home/claude/evalt/models/assessments.json", "w"))
spent = {"in": 0, "out": 0}

def run_one(j):
    c = httpx.Client(base_url=B, timeout=300)
    rec = {k: j[k] for k in ("kind", "slug", "lang", "try") }; rec["quality"] = j.get("quality")
    try:
        jj = c.post("/api/auth/join", json={"token": j["token"]}).json(); c.headers["X-CSRF-Token"] = jj["csrf_token"]; sid = jj["session_id"]; rec["sid"] = sid
        r = c.post(f"/api/sessions/{sid}/start", json={"consent": True, "language": j["lang"]}); r.raise_for_status()
        t0 = time.time()
        r = c.post(f"/api/sessions/{sid}/ai/requests", json={"text": j["prompt"], "idempotency_key": f"ms-{sid}"})
        rec["gen_s"] = round(time.time() - t0, 1); rec["ai_state"] = r.json().get("state") if r.status_code == 200 else r.text[:120]
        r = c.post(f"/api/sessions/{sid}/runs", json={"kind": "CHECK"}); r.raise_for_status()
        rid = r.json()["id"]
        for _ in range(120):
            x = c.get(f"/api/sessions/{sid}/runs/{rid}").json()
            if x.get("status") not in ("QUEUED", "RUNNING"): break
            time.sleep(2)
        agg = x.get("hidden_aggregate") or {}
        rec.update({"run_status": x.get("status"), "passed": agg.get("passed"), "total": agg.get("total"), "all_passed": x.get("all_passed")})
        if j["kind"] == "evaluator":
            r = c.post(f"/api/sessions/{sid}/submit", json={"reflection": {"what_failed": "study", "what_changed": "study", "regression_check": "study"}})
            rec["submit"] = r.status_code
            for _ in range(60):
                res = c.get(f"/api/sessions/{sid}/result")
                if res.status_code == 200 and res.json().get("scorecard"): break
                time.sleep(3)
            comp = (res.json().get("scorecard") or {}).get("components", {}) if res.status_code == 200 else {}
            rec["prompt_quality"] = comp.get("PROMPT_QUALITY"); rec["dims"] = (res.json().get("scorecard") or {}).get("prompt_dimensions")
    except Exception as e:
        rec["error"] = f"{type(e).__name__}: {str(e)[:200]}"
    with lock:
        open(OUT, "a").write(json.dumps(rec) + "\n")
    return rec

def spend():
    d = adm.get("/api/admin/cost/analytics").json()
    ins = outs = 0
    for s in d["sessions"]:
        if f"({stamp})" in s["assessment"]:
            ins += s["input_tokens"]; outs += s["output_tokens"]
    return ins, outs, ins / 1e6 * RATE_IN + outs / 1e6 * RATE_OUT

done = 0
with ThreadPoolExecutor(8) as ex:
    futs = []
    for i in range(0, len(jobs), 24):
        batch = jobs[i:i + 24]
        list(ex.map(run_one, batch)); done += len(batch)
        ins, outs, est = spend()
        print(f"{done}/{len(jobs)} done; tokens in {ins} out {outs}; estimated ₹{est:.0f}", flush=True)
        if est > CAP:
            print("budget cap reached; stopping", flush=True); break
print("finished", flush=True)
