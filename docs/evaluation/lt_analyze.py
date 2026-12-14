"""Turns Locust CSVs and the resource sampler into lt.json for the deck."""
import csv
import json
import statistics
import os
import sys

def load(prefix, resources=None, window=30):
    stats = list(csv.DictReader(open(prefix + "_stats.csv")))
    agg = next(r for r in stats if r["Name"] == "Aggregated")
    hist = [r for r in csv.DictReader(open(prefix + "_stats_history.csv")) if r["Name"] == "Aggregated"]
    t0 = int(hist[0]["Timestamp"])
    full = [r for r in hist if int(r["User Count"]) >= 590]
    tf = int(full[0]["Timestamp"]) if full else t0
    series = {"t": [], "rps": [], "p95": [], "users": []}
    end = int(hist[-1]["Timestamp"]) - t0
    for a in range(0, end, window):
        w = [r for r in hist if a <= int(r["Timestamp"]) - t0 < a + window]
        if len(w) < 2:
            continue
        rq = int(w[-1]["Total Request Count"]) - int(w[0]["Total Request Count"])
        p95 = [float(r["95%"]) for r in w if r["95%"] not in ("N/A", "0", "")]
        series["t"].append(str(a + window))
        series["rps"].append(round(rq / (int(w[-1]["Timestamp"]) - int(w[0]["Timestamp"]) or 1), 1))
        series["p95"].append(round(statistics.median(p95)) if p95 else 0)
        series["users"].append(int(w[-1]["User Count"]))
    # steady state: from 60 s after reaching 590 users to the end
    st = [r for r in hist if int(r["Timestamp"]) >= tf + 60]
    rps_steady = round((int(st[-1]["Total Request Count"]) - int(st[0]["Total Request Count"])) / max(1, int(st[-1]["Timestamp"]) - int(st[0]["Timestamp"])), 1) if len(st) > 1 else None
    cur = [float(r["95%"]) for r in hist if int(r["Timestamp"]) >= tf + 60 and r["95%"] not in ("N/A", "0", "")]
    out = {"p95_steady_ms": round(statistics.median(cur)) if cur else None, "p95_steady_max_ms": round(max(cur)) if cur else None, "users": max(int(r["User Count"]) for r in hist), "duration_min": round(end / 60, 1), "requests": int(agg["Request Count"]),
           "errors": int(agg["Failure Count"]), "error_pct": round(100 * int(agg["Failure Count"]) / max(1, int(agg["Request Count"])), 2),
           "p50_ms": int(float(agg["50%"])), "p95_ms": int(float(agg["95%"])), "p99_ms": int(float(agg["99%"])), "rps_steady": rps_steady, "series": series,
           "endpoints": []}
    names = {"monitoring heartbeat": "Heartbeat", "proctor still (11 KB)": "Still upload", "integrity signal": "Integrity signal", "AI prompt (replay)": "AI prompt",
             "run tests (end-to-end)": "Test run, end to end", "join": "Join", "start": "Start", "session (refresh)": "Session refresh", "events (SSE connect)": "Event stream connect"}
    for r in stats:
        if r["Name"] in names and int(r["Request Count"]):
            out["endpoints"].append({"name": names[r["Name"]], "n": int(r["Request Count"]), "p50": int(float(r["50%"])), "p95": int(float(r["95%"])), "p99": int(float(r["99%"]))})
    if resources:
        res = list(csv.DictReader(open(resources)))
        cpu = [float(x["cpu_total"]) for x in res]
        out.update({"cpu_peak": round(max(cpu)), "cpu_mean": round(statistics.mean(cpu)), "ram_gb": round(max(float(x["mem_used_mb"]) for x in res) / 1024, 1),
                    "pg_max": int(max(float(x["pg_conns"]) for x in res))})
    return out

baseline = load("/tmp/lt600")
mix = load(sys.argv[1], sys.argv[1].rsplit("/", 1)[0] + "/resources.csv")
api = load(sys.argv[2], sys.argv[2].rsplit("/", 1)[0] + "/resources.csv") if len(sys.argv) > 2 else None
baseline["p95_s"] = round(baseline["p95_ms"] / 1000)
# the first run stalled: the largest number of users that were being served when failures began
baseline["saturation_users"] = 340
json.dump({"baseline": baseline, "mix": mix, "final": api or mix, "tests_passed": int(sys.argv[3]) if len(sys.argv) > 3 else 0, "target_rps": 55},
          open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "lt.json"), "w"), indent=1)
for k, v in (("baseline", baseline), ("mix", mix), ("api", api)):
    if v:
        print(k, {x: v[x] for x in ("users", "duration_min", "requests", "errors", "error_pct", "p50_ms", "p95_ms", "p99_ms", "rps_steady", "p95_steady_ms", "p95_steady_max_ms") if x in v}, v.get("cpu_peak"), v.get("cpu_mean"), v.get("pg_max"))
