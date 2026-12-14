"""Creates one proctored assessment with N throwaway candidates (no email) and writes their join tokens for locustfile.py.

    python tests/load/prepare.py --base http://127.0.0.1:8100 --admin EMAIL --password PW --n 600 --out /tmp/lt_tokens.json
Use a local or staging stack: the candidates appear in that assessment's Results."""
import argparse
import json
import time

import httpx

PROCTOR = {"enabled": True, "tab_switch": True, "fullscreen": True, "paste": True, "webcam": True, "microphone": False,
           "identity": False, "max_warnings": 50, "policy": "flag"}

ap = argparse.ArgumentParser()
ap.add_argument("--base", required=True); ap.add_argument("--admin", required=True); ap.add_argument("--password", required=True)
ap.add_argument("--n", type=int, default=600); ap.add_argument("--slug", default="payment-settlement"); ap.add_argument("--out", default="/tmp/lt_tokens.json")
a = ap.parse_args()
c = httpx.Client(base_url=a.base, timeout=120)
r = c.post("/api/auth/login", json={"email": a.admin, "password": a.password}); r.raise_for_status()
h = {"x-csrf-token": r.json()["csrf_token"]}
vid = next(x for x in c.get("/api/challenges").json() if x["slug"] == a.slug)["versions"][-1]["id"]
stamp = int(time.time())
people = [{"email": f"lt-{stamp}-{i}@load.invalid", "name": f"Load {i}"} for i in range(a.n)]
r = c.post("/api/assessments", headers=h, json={"title": f"LOAD TEST {a.n} ({stamp})", "challenge_version_id": vid, "token_budget": 60000,
                                                "time_limit_s": 3600, "warn_thresholds": [0.7, 0.9], "proctoring": PROCTOR, "candidates": people[:200]})
r.raise_for_status()
aid, tokens = r.json()["id"], [x["join_token"] for x in r.json()["sessions"]]
for i in range(200, a.n, 200):
    r = c.post(f"/api/assessments/{aid}/candidates", headers=h, json={"candidates": people[i:i + 200], "send_email": False}); r.raise_for_status()
    tokens += [x["join_token"] for x in r.json()["sessions"]]
json.dump(tokens, open(a.out, "w"))
print(f"assessment {aid}: {len(tokens)} candidates -> {a.out}")
