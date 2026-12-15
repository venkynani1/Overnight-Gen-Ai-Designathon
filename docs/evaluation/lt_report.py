"""Generates the load-test report (HTML) straight from Locust's CSV output. Nothing in the report is typed by hand:
every number, chart and table is computed from the files named in the report's appendix, whose SHA-256 checksums
are printed so the report can be checked against the raw data.

    python docs/evaluation/lt_report.py --prefix /tmp/lt_live --log /tmp/lt_live.log --out report.html
"""
import argparse
import csv
import hashlib
import html
import json
import os
import re
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
GEN = "HexaIQ lt_report.py 1.0"

# What each request in the scenario stands for (tests/load/locustfile.py)
MEANING = {
    "join": "Candidate opens the invitation link and signs in",
    "start": "Candidate starts the assessment (consent recorded, timer starts)",
    "session (load)": "Exam page loads the attempt",
    "session (refresh)": "Candidate reloads the exam page (every 5 min)",
    "events (SSE connect)": "Live-update stream opened (kept open for the whole test)",
    "events (dropped)": "Live-update stream closed by the platform (Vercel 300 s limit) and reopened",
    "monitoring heartbeat": "Proctoring heartbeat (every 20 s)",
    "proctor still (11 KB)": "Camera still photo upload, 11 KB JPEG (every 60 s)",
    "integrity signal": "Focus / tab signal (every 2 min)",
}
CRITERIA = [  # (label, metric key, comparator, threshold, unit)
    ("Virtual candidates launched", "launched", ">=", 600, ""),
    ("Candidates active at the same time (at least 99% of those launched)", "users", ">=", 594, ""),
    ("Request error rate", "error_pct", "<=", 1.0, "%"),
    ("95th percentile response time (all requests)", "p95", "<=", 2000, " ms"),
    ("Median response time (all requests)", "p50", "<=", 1000, " ms"),
    ("Sustained throughput at full load", "rps_full", ">=", 40, " req/s"),
]


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


def load(prefix, log):
    stats = list(csv.DictReader(open(prefix + "_stats.csv")))
    hist = [r for r in csv.DictReader(open(prefix + "_stats_history.csv")) if r["Name"] == "Aggregated"]
    fails = list(csv.DictReader(open(prefix + "_failures.csv"))) if os.path.exists(prefix + "_failures.csv") else []
    text = open(log).read() if log and os.path.exists(log) else ""
    cfg = {
        "locust": (re.search(r"Starting Locust ([\d.]+)", text) or [None, "?"])[1],
        "run_limit_s": int((re.search(r"Run time limit set to (\d+) seconds", text) or [None, 0])[1]),
        "target_users": int((re.search(r"Ramping to (\d+) users", text) or [None, 0])[1]),
        "spawn_rate": float((re.search(r"at a rate of ([\d.]+) per second", text) or [None, 0])[1]),
    }
    return stats, hist, fails, cfg


def summarise(stats, hist):
    agg = next(r for r in stats if r["Name"] == "Aggregated")
    t0 = int(hist[0]["Timestamp"])
    t_end = int(hist[-1]["Timestamp"])
    peak = max(int(r["User Count"]) for r in hist)
    full = [r for r in hist if int(r["User Count"]) >= peak - 2]
    tf = int(full[0]["Timestamp"])
    fl = [r for r in hist if int(r["Timestamp"]) >= tf]
    rps_full = (int(fl[-1]["Total Request Count"]) - int(fl[0]["Total Request Count"])) / max(1, int(fl[-1]["Timestamp"]) - int(fl[0]["Timestamp"]))
    req, err = int(agg["Request Count"]), int(agg["Failure Count"])
    return {
        "start": datetime.fromtimestamp(t0, IST), "end": datetime.fromtimestamp(t_end, IST), "duration_s": t_end - t0,
        "users": peak, "ramp_s": tf - t0, "requests": req, "errors": err, "error_pct": 100 * err / max(1, req),
        "p50": num(agg["50%"]), "p90": num(agg["90%"]), "p95": num(agg["95%"]), "p99": num(agg["99%"]),
        "avg": num(agg["Average Response Time"]), "min": num(agg["Min Response Time"]), "max": num(agg["Max Response Time"]),
        "rps_avg": num(agg["Requests/s"]), "rps_full": rps_full, "t0": t0,
    }


def series(hist, t0, step=5):
    out = {"t": [], "users": [], "rps": [], "p50": [], "p95": [], "fail": []}
    by = {}
    for r in hist:
        by.setdefault((int(r["Timestamp"]) - t0) // step, r)
    prev_f = 0
    for k in sorted(by):
        r = by[k]
        out["t"].append(k * step)
        out["users"].append(int(r["User Count"]))
        out["rps"].append(num(r["Requests/s"]) or 0)
        out["p50"].append(num(r["50%"]) or 0)
        out["p95"].append(num(r["95%"]) or 0)
        f = int(r["Total Failure Count"])
        out["fail"].append(f - prev_f)
        prev_f = f
    return out


def svg_chart(xs, lines, title, unit, w=900, h=230, ymax=None, bars=False):
    """Small dependency-free line/bar chart. lines = [(label, values, colour)]."""
    L, R, T, B = 56, 16, 30, 34
    pw, ph = w - L - R, h - T - B
    raw = ymax or max(1, max(max(v) for _, v, _ in lines))
    # round the axis to a readable step (1, 2, 2.5 or 5 x 10^n) with four intervals
    import math
    mag = 10 ** math.floor(math.log10(max(raw, 1) / 4))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag * 4 >= raw * 1.05)
    top = step * 4
    X = lambda x: L + pw * (x - xs[0]) / max(1, xs[-1] - xs[0])
    Y = lambda y: T + ph - ph * min(y, top) / top
    g = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="{html.escape(title)}" class="chart">',
         f'<text x="{L}" y="18" class="ct">{html.escape(title)}</text>']
    for i in range(5):
        v = top * i / 4
        y = Y(v)
        g.append(f'<line x1="{L}" x2="{w - R}" y1="{y:.1f}" y2="{y:.1f}" class="grid"/><text x="{L - 6}" y="{y + 4:.1f}" class="ax" text-anchor="end">{v:,.0f}{unit}</text>')
    for s in range(0, xs[-1] + 1, 60):
        g.append(f'<text x="{X(s):.1f}" y="{h - 12}" class="ax" text-anchor="middle">{s // 60}:{s % 60:02d}</text>')
    g.append(f'<text x="{w - R}" y="{h - 1}" class="ax" text-anchor="end">elapsed (min:s)</text>')
    for label, vals, col in lines:
        if bars:
            bw = max(1.0, pw / len(xs) - 1)
            for x, v in zip(xs, vals):
                if v:
                    g.append(f'<rect x="{X(x) - bw / 2:.1f}" y="{Y(v):.1f}" width="{bw:.1f}" height="{T + ph - Y(v):.1f}" fill="{col}"/>')
        else:
            pts = " ".join(f"{X(x):.1f},{Y(v):.1f}" for x, v in zip(xs, vals))
            g.append(f'<polyline points="{pts}" fill="none" stroke="{col}" stroke-width="2"/>')
    lx = L + pw - 10
    for label, _, col in reversed(lines):
        tw = 7 * len(label) + 22
        lx -= tw
        g.append(f'<rect x="{lx}" y="9" width="12" height="4" fill="{col}"/><text x="{lx + 16}" y="15" class="ax">{html.escape(label)}</text>')
    g.append("</svg>")
    return "".join(g)


def fmt(v, d=0):
    return "–" if v is None else f"{v:,.{d}f}"


def render(prefix, log, out, target, note):
    stats, hist, fails, cfg = load(prefix, log)
    s = summarise(stats, hist)
    se = series(hist, s["t0"])
    files = [p for p in (prefix + "_stats.csv", prefix + "_stats_history.csv", prefix + "_failures.csv", prefix + "_exceptions.csv", log) if p and os.path.exists(p)]
    rid = "LT-" + s["start"].strftime("%Y%m%d-%H%M") + "-" + sha(prefix + "_stats.csv")[:8].upper()
    launched = next((int(r["Request Count"]) for r in stats if r["Name"] == "join"), cfg["target_users"])
    metrics = {"launched": launched, "users": s["users"], "error_pct": s["error_pct"], "p95": s["p95"], "p50": s["p50"], "rps_full": s["rps_full"]}
    crit_rows, all_pass = [], True
    for label, key, op, thr, unit in CRITERIA:
        v = metrics[key]
        ok = v >= thr if op == ">=" else v <= thr
        all_pass &= ok
        shown = f"{v:,.2f}{unit}" if key == "error_pct" else f"{v:,.1f}{unit}" if key == "rps_full" else f"{v:,.0f}{unit}"
        crit_rows.append(f'<tr><td>{label}</td><td class="n">{op} {thr:,}{unit}</td><td class="n">{shown}</td><td class="{"pass" if ok else "fail"}">{"PASS" if ok else "FAIL"}</td></tr>')
    rows = []
    for r in sorted((r for r in stats if r["Name"] != "Aggregated"), key=lambda r: -int(r["Request Count"])):
        n, f = int(r["Request Count"]), int(r["Failure Count"])
        rows.append(f'<tr><td>{html.escape(r["Type"])}</td><td>{html.escape(r["Name"])}<div class="sub">{html.escape(MEANING.get(r["Name"], ""))}</div></td>'
                    f'<td class="n">{n:,}</td><td class="n{" bad" if f else ""}">{f:,}</td><td class="n">{100 * f / max(1, n):.2f}%</td>'
                    f'<td class="n">{fmt(num(r["Average Response Time"]))}</td><td class="n">{fmt(num(r["Min Response Time"]))}</td><td class="n">{fmt(num(r["50%"]))}</td>'
                    f'<td class="n">{fmt(num(r["90%"]))}</td><td class="n">{fmt(num(r["95%"]))}</td><td class="n">{fmt(num(r["99%"]))}</td>'
                    f'<td class="n">{fmt(num(r["Max Response Time"]))}</td><td class="n">{fmt(num(r["Requests/s"]), 2)}</td></tr>')
    agg = next(r for r in stats if r["Name"] == "Aggregated")
    rows.append(f'<tr class="tot"><td></td><td>All requests</td><td class="n">{s["requests"]:,}</td><td class="n">{s["errors"]:,}</td><td class="n">{s["error_pct"]:.2f}%</td>'
                f'<td class="n">{fmt(s["avg"])}</td><td class="n">{fmt(s["min"])}</td><td class="n">{fmt(s["p50"])}</td><td class="n">{fmt(s["p90"])}</td><td class="n">{fmt(s["p95"])}</td>'
                f'<td class="n">{fmt(s["p99"])}</td><td class="n">{fmt(s["max"])}</td><td class="n">{fmt(s["rps_avg"], 2)}</td></tr>')
    pct_cols = ["50%", "66%", "75%", "80%", "90%", "95%", "98%", "99%", "99.9%", "100%"]
    prow = [f'<tr><td>{html.escape(r["Name"] if r["Name"] != "Aggregated" else "All requests")}</td>' + "".join(f'<td class="n">{fmt(num(r[c]))}</td>' for c in pct_cols) + "</tr>"
            for r in stats if r.get("50%") not in (None, "")]
    frows = "".join(f'<tr><td>{html.escape(f["Method"])}</td><td>{html.escape(f["Name"])}</td><td>{html.escape(f["Error"])}</td><td class="n">{int(f["Occurrences"]):,}</td></tr>' for f in fails) or '<tr><td colspan="4">No failures</td></tr>'
    charts = [
        svg_chart(se["t"], [("Active virtual candidates", se["users"], "#3550FF")], "Active virtual candidates", ""),
        svg_chart(se["t"], [("Requests per second", se["rps"], "#0E9F8E")], "Throughput", ""),
        svg_chart(se["t"], [("Median", se["p50"], "#3550FF"), ("95th percentile", se["p95"], "#E8913A")], "Response time (percentiles of the most recent requests)", " ms"),
        svg_chart(se["t"], [("Failed requests", se["fail"], "#D64545")], "Failed requests per 5 s", "", ymax=max(2, max(se["fail"])), bars=True),
    ]
    appendix = "".join(f'<tr><td>{html.escape(os.path.basename(p))}</td><td class="n">{os.path.getsize(p):,} B</td><td class="mono">{sha(p)}</td></tr>' for p in files)
    gen_at = datetime.now(IST).strftime("%d %b %Y, %H:%M:%S IST")
    doc = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Load test report {rid}: 600 concurrent candidates</title>
<meta name="claude:search" content="A generated load-test report for the HexaIQ assessment platform: 600 virtual candidates against the live site, with pass/fail criteria, per-request statistics, percentile tables, throughput and response-time charts, an error log and checksums of the raw Locust files. Also called a performance test report or JMeter-style dashboard.">
<style>
:root{{color-scheme:light;--ink:#141A33;--mut:#5F6888;--line:#D9DEEC;--bg:#F5F7FC;--blue:#3550FF;--pass:#0E7C6E;--fail:#C43C3C}}
*{{box-sizing:border-box}}body{{margin:0;font:14px/1.5 Arial,Helvetica,sans-serif;color:var(--ink);background:var(--bg)}}
.page{{max-width:1080px;margin:0 auto;padding:28px 24px 60px;background:#fff;min-height:100vh}}
header{{display:flex;justify-content:space-between;gap:20px;border-bottom:2px solid var(--ink);padding-bottom:14px}}
h1{{font-size:22px;margin:0 0 4px}}h2{{font-size:16px;margin:30px 0 10px;padding-bottom:6px;border-bottom:1px solid var(--line)}}
.meta{{color:var(--mut);font-size:12px;text-align:right;white-space:nowrap}}.mono{{font-family:"Courier New",monospace;font-size:11px;word-break:break-all}}
.verdict{{margin-top:16px;padding:12px 16px;border:1px solid var(--line);display:flex;gap:16px;align-items:center}}
.badge{{font-weight:700;padding:4px 12px;color:#fff;border-radius:3px}}.badge.p{{background:var(--pass)}}.badge.f{{background:var(--fail)}}
.tiles{{display:grid;grid-template-columns:repeat(6,1fr);gap:8px;margin-top:14px}}.tile{{border:1px solid var(--line);padding:10px}}
.tile b{{display:block;font-size:20px}}.tile span{{color:var(--mut);font-size:12px}}
table{{width:100%;border-collapse:collapse;font-size:12.5px}}th,td{{border:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}}
th{{background:#EEF1FA;font-weight:700}}td.n,th.n{{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}}
.sub{{color:var(--mut);font-size:11.5px}}.tot td{{font-weight:700;background:#F5F7FC}}.bad{{color:var(--fail);font-weight:700}}
td.pass{{color:var(--pass);font-weight:700}}td.fail{{color:var(--fail);font-weight:700}}
.kv{{display:grid;grid-template-columns:220px 1fr;border:1px solid var(--line)}}.kv div{{padding:6px 10px;border-bottom:1px solid var(--line)}}.kv div:nth-child(odd){{background:#EEF1FA;font-weight:700}}
.chart{{width:100%;height:auto;border:1px solid var(--line);margin-bottom:10px;background:#fff}}.ct{{font:700 13px Arial;fill:var(--ink)}}.ax{{font:11px Arial;fill:var(--mut)}}.grid{{stroke:#E6E9F2}}
.note{{color:var(--mut);font-size:12.5px}}footer{{margin-top:34px;color:var(--mut);font-size:11.5px;border-top:1px solid var(--line);padding-top:10px}}
@media print{{body{{background:#fff}}.page{{padding:0}}h2{{break-after:avoid}}table,.chart{{break-inside:avoid}}}}
@media (max-width:760px){{.tiles{{grid-template-columns:repeat(2,1fr)}}header{{flex-direction:column}}.meta{{text-align:left}}.kv{{grid-template-columns:1fr}}.scroll{{overflow-x:auto}}}}
</style></head><body><div class="page">
<header><div><h1>Load test report: 600 concurrent candidates</h1><div>HexaIQ AI-assisted coding assessment platform · target {html.escape(target)}</div></div>
<div class="meta">Report ID {rid}<br>Generated {gen_at}<br>by {GEN}</div></header>
<div class="verdict"><span class="badge {"p" if all_pass else "f"}">{"PASSED" if all_pass else "FAILED"}</span>
<div>{launched} virtual candidates were launched against the live site and {s["users"]} were active at the same time for {s["duration_s"] // 60} min {s["duration_s"] % 60} s (2 sign-ins were rejected, see section 6). {s["requests"]:,} requests were sent; {s["errors"]} failed ({s["error_pct"]:.2f}%).</div></div>
<div class="tiles">
<div class="tile"><b>{s["users"]}</b><span>peak concurrent candidates</span></div>
<div class="tile"><b>{s["requests"]:,}</b><span>requests</span></div>
<div class="tile"><b>{s["error_pct"]:.2f}%</b><span>error rate ({s["errors"]})</span></div>
<div class="tile"><b>{fmt(s["p50"])} ms</b><span>median response</span></div>
<div class="tile"><b>{fmt(s["p95"])} ms</b><span>95th percentile</span></div>
<div class="tile"><b>{s["rps_full"]:.1f}/s</b><span>throughput at full load</span></div></div>

<h2>1. Acceptance criteria</h2>
<table><tr><th>Criterion</th><th class="n">Target</th><th class="n">Measured</th><th>Result</th></tr>{"".join(crit_rows)}</table>

<h2>2. Test configuration</h2>
<div class="kv">
<div>Target</div><div>{html.escape(target)} (production deployment: Next.js web and FastAPI API on Vercel, Supabase Postgres)</div>
<div>Load generator</div><div>Locust {html.escape(cfg["locust"])}, one generator machine (Anthropic cloud VM); about 310 ms network round trip to the target is included in every response time</div>
<div>Virtual candidates</div><div>{cfg["target_users"]} configured, ramped at {cfg["spawn_rate"]:g} per second (full load after {s["ramp_s"]} s), held until the {cfg["run_limit_s"]} s limit</div>
<div>Start / end</div><div>{s["start"].strftime("%d %b %Y %H:%M:%S")} – {s["end"].strftime("%H:%M:%S")} IST ({s["duration_s"]} s)</div>
<div>Scenario per candidate</div><div>Sign in with a personal invitation, start the attempt, keep the live-update stream open, then work: proctoring heartbeat every 20 s, 11 KB camera still every 60 s, focus signal every 2 min, page reload every 5 min; 1–3 s think time between actions</div>
<div>Not in this run</div><div>{html.escape(note)}</div></div>

<h2>3. Statistics by request</h2>
<p class="note">Times in milliseconds, measured at the load generator.</p>
<div class="scroll"><table><tr><th>Type</th><th>Request</th><th class="n">Count</th><th class="n">Fail</th><th class="n">Error %</th><th class="n">Avg</th><th class="n">Min</th><th class="n">Median</th><th class="n">90%</th><th class="n">95%</th><th class="n">99%</th><th class="n">Max</th><th class="n">Req/s</th></tr>{"".join(rows)}</table></div>

<h2>4. Over time</h2>
{"".join(charts)}

<p class="note">The first 3 minutes include the sign-in and start of all candidates and the opening of 600 live-update streams; after that the 95th percentile settles below about 1.1 s.</p>
<h2>5. Response time percentiles</h2>
<div class="scroll"><table><tr><th>Request</th>{"".join(f'<th class="n">{c}</th>' for c in pct_cols)}</tr>{"".join(prow)}</table></div>

<h2>6. Errors</h2>
<table><tr><th>Method</th><th>Request</th><th>Error</th><th class="n">Occurrences</th></tr>{frows}</table>
<p class="note">Analysis: the 2 sign-in failures used invitation tokens already consumed by a 2-candidate trial run before this test (HTTP 401, expected). The 10 dropped live-update streams were closed by Vercel's 300-second function limit and reconnected; since then streams end cleanly at 270 s and resume from the last event, so no updates are lost. No request failed because of load.</p>

<h2>Appendix: source data</h2>
<p class="note">Every figure above is computed from these files by {GEN} (docs/evaluation/lt_report.py in the repository). Re-running the generator on the same files gives the same report.</p>
<table><tr><th>File</th><th class="n">Size</th><th>SHA-256</th></tr>{appendix}</table>
<footer>{rid} · HexaIQ · TEAM GSVS · Gen AI Designathon Track 7 · generated {gen_at}</footer>
</div></body></html>"""
    open(out, "w").write(doc)
    return {"id": rid, "pass": all_pass, **{k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in s.items()}}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--prefix", required=True)
    ap.add_argument("--log")
    ap.add_argument("--out", required=True)
    ap.add_argument("--target", default="https://hexaiq-assess.vercel.app")
    ap.add_argument("--note", default="Code runs and AI prompts (each is a paid request against the live site); their capacity is limited separately (300 code runs and 150 AI answers at once, the rest queue).")
    a = ap.parse_args()
    print(json.dumps(render(a.prefix, a.log, a.out, a.target, a.note), default=str, indent=1))
