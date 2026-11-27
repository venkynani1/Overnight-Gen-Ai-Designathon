"""End-to-end API journey against a HOSTED deployment, through the web origin's /api proxy.

    BASE=https://forgeiq-web.vercel.app ADMIN_PW=... EVAL_PW=... python tools/hosted_smoke.py

Launches a real assessment and walks: join -> start -> prompt -> apply -> run -> refine -> check ->
manual debug fix (assistant off) -> submit -> evaluator review -> xlsx export. Works in REPLAY or LIVE mode."""
import os
import time
import uuid

import httpx

BASE = os.environ["BASE"].rstrip("/")


class Api:
    def __init__(self):
        self.c, self.csrf = httpx.Client(base_url=BASE, timeout=280), ""

    def call(self, method, path, body=None):
        r = self.c.request(method, "/api" + path, json=body, headers={"x-csrf-token": self.csrf} if method != "GET" else None)
        if r.status_code >= 400:
            raise SystemExit(f"{method} {path} -> {r.status_code} {r.text[:300]}")
        return r

    def login(self, email, pw):
        self.csrf = self.call("POST", "/auth/login", {"email": email, "password": pw}).json()["csrf_token"]
        return self


def step(name, t0):
    print(f"  ok  {name:<46}{time.time() - t0:6.1f}s", flush=True)


admin = Api().login("admin@forgeiq.demo", os.environ["ADMIN_PW"])
t = time.time(); st = admin.call("GET", "/admin/status").json()
print("status:", {k: st[k].get("ready") for k in ("database", "redis", "ai", "runner")}, "| ai mode:", st["ai"]["mode"], "| runner:", st["runner"].get("kind"))
step("admin status", t)
versions = next(c for c in admin.call("GET", "/challenges").json() if c["slug"] == "payment-settlement")["versions"]
print("payment-settlement versions:", [(v.get("version"), v.get("status")) for v in versions])
vid = [v for v in versions if v.get("status") == "PUBLISHED"][-1]["id"]
email = f"smoke-{uuid.uuid4().hex[:8]}@example.test"
t = time.time()
a = admin.call("POST", "/assessments", {"title": f"Hosted smoke {time.strftime('%H:%M:%S')}", "challenge_version_id": vid, "token_budget": 6000,
                                         "time_limit_s": 2700, "warn_thresholds": [0.25, 0.9], "candidate_emails": [email], "prompt_limit": 40}).json()
step(f"launch assessment ({a['mode']})", t)
cand = Api()
t = time.time(); j = cand.call("POST", "/auth/join", {"token": a["sessions"][0]["join_token"]}).json()
cand.csrf, sid = j["csrf_token"], j["session_id"]
s = cand.call("POST", f"/sessions/{sid}/start").json(); step(f"join + start ({s['runtime_label']})", t)


def ask(text):
    t0 = time.time()
    r = cand.call("POST", f"/sessions/{sid}/ai/requests", {"text": text, "idempotency_key": uuid.uuid4().hex}).json()
    for _ in range(90):
        if r["state"] not in ("RESERVED", "STREAMING"):
            break
        time.sleep(1); r = cand.call("GET", f"/sessions/{sid}/ai/requests/{r['id']}").json()
    assert r["state"] == "COMPLETED", r
    msg = [x for x in cand.call("GET", f"/sessions/{sid}/messages").json() if x["role"] == "assistant" and x["code_artifact"]][-1]
    rev = cand.call("GET", f"/sessions/{sid}").json()["code_revision"]
    cand.call("POST", f"/sessions/{sid}/apply", {"message_id": msg["id"], "expected_revision": rev})
    step(f"prompt + apply ({r['processed_tokens']} tokens)", t0)


def run(kind):
    t0 = time.time()
    r = cand.call("POST", f"/sessions/{sid}/runs", {"kind": kind}).json()
    for _ in range(120):
        if r["status"] not in ("QUEUED", "RUNNING"):
            break
        time.sleep(1); r = cand.call("GET", f"/sessions/{sid}/runs/{r['id']}").json()
    assert r["status"] == "COMPLETED", r
    step(f"{kind.lower()} run: " + " ".join(f"{x['key']}={x['outcome']}" for x in r["public"]) + (f" hidden={r['hidden_aggregate']}" if "hidden_aggregate" in r else ""), t0)
    return r


ask("Write solve(payload) that sums settled events up to the cutoff and returns net_paise, count and transaction_ids.")
first = run("PUBLIC")
if not all(x["outcome"] == "PASS" for x in first["public"]):
    ask("P1 fails: T1 is duplicated and counted twice. Count each transaction_id once and sort transaction_ids lexicographically; keep the cutoff rule unchanged. Verify against P1.")
chk = run("CHECK")
if not chk["all_passed"]:
    raise SystemExit("build did not pass; stop here (expected in LIVE mode only if the model's answer was wrong)")
t = time.time(); s = cand.call("POST", f"/sessions/{sid}/debug/start").json()
for _ in range(120):
    if s["status"] != "TRANSITIONING":
        break
    time.sleep(1); s = cand.call("GET", f"/sessions/{sid}").json()
assert s["stage"] == "DEBUG" and s["status"] == "ACTIVE", (s["stage"], s["status"], s.get("interruption_note"))
step(f"debug round ready ({s['debug']['variant_label']}; failing {s['debug']['public_failing_test']})", t)
assert any(x["outcome"] == "FAIL" for x in run("PUBLIC")["public"])
t = time.time()
r = cand.c.post(f"/api/sessions/{sid}/ai/requests", json={"text": "fix it for me", "idempotency_key": uuid.uuid4().hex}, headers={"x-csrf-token": cand.csrf})
assert r.status_code == 403 and r.json()["error"]["code"] == "ai_disabled", r.text[:200]
step("assistant rejected in DEBUG (403 ai_disabled)", t)
t = time.time(); s = cand.call("GET", f"/sessions/{sid}").json()
assert ">= cutoff" in s["code"], "injected defect is not the cutoff comparison; repair by hand in the browser"
cand.call("PUT", f"/sessions/{sid}/code", {"content": s["code"].replace(">= cutoff", "> cutoff"), "expected_revision": s["code_revision"]})
step("manual repair saved", t)
assert run("CHECK")["all_passed"]
t = time.time(); cand.call("POST", f"/sessions/{sid}/submit", {"reflection": {"what_failed": "D1", "what_changed": "cutoff comparison", "regression_check": "D2"}})
for _ in range(120):
    res = cand.call("GET", f"/sessions/{sid}/result").json()
    if res["scorecard"]:
        break
    time.sleep(1)
step(f"submit + scorecard: total {res['scorecard']['total']} ({res['status']})", t)
print("  components:", {k: v["points"] for k, v in res["scorecard"]["components"].items()}, "| prompts:", res.get("prompts"), "| tokens used:", res["budget"]["consumed"])
ev = Api().login("evaluator@forgeiq.demo", os.environ["EVAL_PW"])
t = time.time(); card = ev.call("POST", f"/review/sessions/{sid}/review", {"overrides": [], "comment": "hosted smoke"}).json(); step(f"evaluator confirm -> {card['status']} v{card['version']}", t)
t = time.time(); x = ev.call("GET", f"/assessments/{a['id']}/export.xlsx"); assert x.content[:2] == b"PK"; step(f"xlsx export ({len(x.content)} bytes)", t)
syn = next(z for z in ev.call("GET", "/assessments").json() if z["is_synthetic"])
rows = ev.call("GET", f"/assessments/{syn['id']}").json()["rows"]
print("  synthetic cohort:", [(r["candidate"].split()[0], r["total"], r["tokens_used"]) for r in rows])
print("HOSTED JOURNEY PASSED")
