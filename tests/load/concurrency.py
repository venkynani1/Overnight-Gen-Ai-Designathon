"""Concurrency test: N candidates join, start and run the public tests at the same moment.

Usage:  python tests/load/concurrency.py --base http://localhost:3000 --admin EMAIL --password PW [--n 20] [--assessment TITLE]
Creates N throwaway candidates (no email sent) in the chosen assessment, then reports latency, errors and whether every
run finished with real results. Use a dedicated assessment: the candidates appear in its Results.
"""
import argparse, http.cookiejar, json, statistics, threading, time, urllib.request


def client(base):
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    def call(method, path, body=None, h=None):
        req = urllib.request.Request(base + "/api" + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"content-type": "application/json", **(h or {})})
        t = time.time()
        try:
            with op.open(req, timeout=180) as r:
                return r.status, json.loads(r.read() or b"{}"), time.time() - t
        except urllib.error.HTTPError as e:
            return e.code, e.read()[:200], time.time() - t
    return call


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True); ap.add_argument("--admin", required=True); ap.add_argument("--password", required=True)
    ap.add_argument("--n", type=int, default=20); ap.add_argument("--assessment", default="")
    a = ap.parse_args()
    adm = client(a.base)
    st, me, _ = adm("POST", "/auth/login", {"email": a.admin, "password": a.password}); assert st == 200, me
    H = {"x-csrf-token": me["csrf_token"]}
    asm = [x for x in adm("GET", "/assessments")[1] if not x.get("is_synthetic") and not x.get("archived") and a.assessment in x["title"]][0]
    stamp = int(time.time())
    people = [{"email": f"load-{stamp}-{i}@hexaiq.test", "name": f"Load test {i}"} for i in range(a.n)]
    st, r, _ = adm("POST", f"/assessments/{asm['id']}/candidates", {"candidates": people, "send_email": False}, H); assert st == 200, r
    links = r["sessions"]
    out, barrier = [None] * a.n, threading.Barrier(a.n)

    def candidate(i):
        c = client(a.base); rec = {"errors": []}
        barrier.wait()   # everyone starts together
        st, j, t1 = c("POST", "/auth/join", {"token": links[i]["join_token"]}); rec["join_s"] = t1
        if st != 200: rec["errors"].append(f"join {st}"); out[i] = rec; return
        h, sid = {"x-csrf-token": j["csrf_token"]}, j["session_id"]
        st, body, t2 = c("POST", f"/sessions/{sid}/start", {"consent": True}, h); rec["start_s"] = t2
        if st != 200: rec["errors"].append(f"start {st} {body}"[:160])
        st, run, t3 = c("POST", f"/sessions/{sid}/runs", {"kind": "PUBLIC"}, h); rec["run_submit_s"] = t3
        if st != 200: rec["errors"].append(f"run {st}"); out[i] = rec; return
        t0 = time.time()
        while time.time() - t0 < 180:
            runs = c("GET", f"/sessions/{sid}/runs")[1]
            mine = next((x for x in runs if x["id"] == run["id"]), {}) if isinstance(runs, list) else {}
            if mine.get("status") not in (None, "QUEUED", "RUNNING"):
                rec["run_status"], rec["has_results"] = mine["status"], bool(mine.get("public"))
                break
            time.sleep(2)
        rec["run_total_s"] = t3 + time.time() - t0
        out[i] = rec

    ts = [threading.Thread(target=candidate, args=(i,)) for i in range(a.n)]
    t = time.time(); [x.start() for x in ts]; [x.join() for x in ts]
    done = [o for o in out if o and o.get("run_status") == "COMPLETED" and o.get("has_results")]
    errs = [e for o in out if o for e in o["errors"]]
    p = lambda k: [o[k] for o in out if o and k in o]
    print(f"{a.n} concurrent candidates in {time.time() - t:.1f}s · runs completed with results: {len(done)}/{a.n} · errors: {len(errs)} {errs[:5]}")
    for k in ("join_s", "start_s", "run_submit_s", "run_total_s"):
        v = p(k)
        if v: print(f"  {k:13} median {statistics.median(v):5.2f}s  max {max(v):5.2f}s")
    statuses = {}
    for o in out:
        if o: statuses[o.get("run_status")] = statuses.get(o.get("run_status"), 0) + 1
    print("  run statuses:", statuses)


if __name__ == "__main__":
    main()
