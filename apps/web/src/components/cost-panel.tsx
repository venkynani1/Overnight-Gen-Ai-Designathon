"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { Alert, Badge, Button, Card, inputCls, Spinner } from "@/components/ui";

const FIELDS: [string, string, string][] = [
  ["candidates", "Number of candidates", "Volume"], ["attempts_per_candidate", "Attempts per candidate", "Volume"],
  ["avg_prompts", "Average prompts per attempt", "AI usage"], ["avg_input_tokens_per_prompt", "Average input tokens per prompt", "AI usage"], ["avg_output_tokens_per_prompt", "Average output tokens per prompt", "AI usage"],
  ["input_price_per_mtok", "Input price (INR per million tokens)", "AI prices"], ["output_price_per_mtok", "Output price (INR per million tokens)", "AI prices"],
  ["cached_input_share", "Share of input eligible for caching (0–1)", "AI prices"], ["cache_write_price_per_mtok", "Cache-write price (INR per million)", "AI prices"], ["cache_read_price_per_mtok", "Cache-read price (INR per million)", "AI prices"],
  ["grading_cost_per_attempt", "AI grading per attempt (INR)", "Per-attempt costs"], ["internal_calls_cost_per_attempt", "Other internal AI calls per attempt (INR)", "Per-attempt costs"],
  ["runner_cost_per_attempt", "Code runner per attempt (INR)", "Per-attempt costs"], ["hosting_db_cost_per_attempt", "Hosting and database per attempt (INR)", "Per-attempt costs"],
  ["ops_support_cost_per_attempt", "Operations and support per attempt (INR)", "Per-attempt costs"], ["monitoring_cost_per_attempt", "Monitoring per attempt (INR)", "Per-attempt costs"],
  ["contingency_percent", "Contingency (%)", "Pricing"], ["proposed_price_per_attempt", "Proposed price per attempt (INR)", "Pricing"], ["benchmark_price_per_attempt", "Benchmark price per attempt (INR)", "Pricing"],
];
const LINES: [string, string][] = [["ai_input", "AI input"], ["ai_cache_write", "AI cache write"], ["ai_cache_read", "AI cache read"], ["ai_output", "AI output"], ["grading", "AI grading"], ["internal_calls", "Other internal AI calls"],
  ["runner", "Code runner"], ["hosting_db", "Hosting and database"], ["ops_support", "Operations and support"], ["monitoring", "Monitoring"], ["contingency", "Contingency"]];
const inr = (v: any) => (v === null || v === undefined ? "—" : `₹${Number(v).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`);
const PROV: Record<string, string> = { LIVE: "teal", REPLAY: "amber", SYNTHETIC: "violet", TEST: "red" };

export function CostPanel() {
  const qc = useQueryClient();
  const aq = useQuery({ queryKey: ["cost-assumptions"], queryFn: () => api("/admin/cost/assumptions") });
  const nq = useQuery({ queryKey: ["cost-analytics"], queryFn: () => api("/admin/cost/analytics") });
  const [f, setF] = useState<Record<string, string>>({});
  const [sim, setSim] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [bench, setBench] = useState<any>(null);
  const [benchBusy, setBenchBusy] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const refresh = async () => { setRefreshing(true); setErr(null); try { await api("/admin/cost/refresh-prices", { method: "POST" }); await qc.invalidateQueries({ queryKey: ["cost-assumptions"] }); setSim(await api("/admin/cost/simulate", { body: { assumptions: f } })); } catch (e) { setErr((e as ApiError).message); } finally { setRefreshing(false); } };
  const runBench = async () => { setBenchBusy(true); try { setBench(await api("/admin/benchmark/fixture-run", { method: "POST" })); } catch (e) { setErr((e as ApiError).message); } finally { setBenchBusy(false); } };
  useEffect(() => { if (aq.data && !Object.keys(f).length) setF(aq.data.assumptions); }, [aq.data]); // eslint-disable-line
  useEffect(() => {
    if (!Object.keys(f).length) return;
    const t = setTimeout(async () => { try { setSim(await api("/admin/cost/simulate", { body: { assumptions: f } })); setErr(null); } catch (e) { setErr((e as ApiError).message); } }, 300);
    return () => clearTimeout(t);
  }, [f]);
  if (!aq.data || !nq.data) return <Spinner />;
  const a = nq.data;
  const pc = aq.data.price_check;
  const save = async () => { try { await api("/admin/cost/assumptions", { method: "PUT", body: { assumptions: f } }); setSaved(true); qc.invalidateQueries({ queryKey: ["cost-analytics"] }); setTimeout(() => setSaved(false), 2500); } catch (e) { setErr((e as ApiError).message); } };
  const groups = [...new Set(FIELDS.map((x) => x[2]))];
  return (
    <>
      <div className="grid gap-4 xl:grid-cols-5">
        <Card className="p-4 xl:col-span-2">
          <div className="mb-3 flex items-center justify-between"><h2 className="text-sm font-semibold">Cost simulator — assumptions</h2><Button size="sm" onClick={save}>{saved ? "Saved" : "Save as defaults"}</Button></div>
          <p className="mb-3 text-xs text-slate-500">{aq.data.label}</p>
          {groups.map((g) => (
            <fieldset key={g} className="mb-3"><legend className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">{g}</legend>
              <div className="space-y-1.5">{FIELDS.filter((x) => x[2] === g).map(([k, label]) => (
                <label key={k} className="grid grid-cols-[1fr_7.5rem] items-center gap-2 text-sm"><span>{label}</span>
                  <input aria-label={label} className={inputCls + " text-right tabular-nums"} inputMode="decimal" value={f[k] ?? ""} onChange={(e) => setF({ ...f, [k]: e.target.value })} /></label>))}</div>
              {g === "Pricing" && <div className="mt-2 flex items-center gap-2 text-xs text-slate-600">Benchmark presets:{aq.data.benchmarks.map((b: number) => <button key={b} className="rounded border border-slate-300 px-2 py-0.5 hover:bg-slate-50" onClick={() => setF({ ...f, benchmark_price_per_attempt: String(b) })}>₹{b}</button>)}</div>}
            </fieldset>))}
        </Card>
        <div className="space-y-4 xl:col-span-3">
          {err && <Alert tone="error">{err}</Alert>}
          {sim && (<>
            <Card className="p-4">
              <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2"><h2 className="text-sm font-semibold">Estimated cost per assessment attempt</h2><span className="text-2xl font-semibold tabular-nums" data-testid="sim-total">{inr(sim.per_attempt.total)}</span></div>
              <table className="w-full text-sm"><tbody>{LINES.map(([k, label]) => <tr key={k} className="border-b border-slate-100"><td className="py-1">{label}</td><td className="text-right tabular-nums">{inr(sim.per_attempt[k])}</td></tr>)}
                <tr className="font-semibold"><td className="py-1">Total per attempt</td><td className="text-right tabular-nums">{inr(sim.per_attempt.total)}</td></tr></tbody></table>
              <p className="mt-2 text-xs text-slate-500">AI subtotal {inr(sim.per_attempt.ai_total)} from {sim.tokens_per_attempt.input.toLocaleString()} input and {sim.tokens_per_attempt.output.toLocaleString()} output tokens. Caching effect per attempt: {inr(sim.caching_effect_per_attempt)} (can be zero or negative). Cohort of {sim.cohort.attempts.toLocaleString()} attempts: {inr(sim.cohort.total_cost)}.</p>
              {sim.warnings.map((w: string) => <Alert key={w} tone="warn" className="mt-2">{w}</Alert>)}
              <p className="mt-2 text-xs text-slate-500">{sim.label}</p>
            </Card>
            <Card className="p-4">
              <h2 className="mb-2 text-sm font-semibold">Commercial benchmark comparison</h2>
              <p className="mb-2 text-sm">Proposed price {inr(sim.pricing.proposed_price)} → margin {inr(sim.pricing.margin_per_attempt)} per attempt{sim.pricing.margin_percent !== null && ` (${sim.pricing.margin_percent}%)`}.</p>
              <div className="overflow-x-auto"><table className="w-full text-sm"><thead><tr className="border-b text-left text-xs uppercase text-slate-500"><th className="py-1.5">Benchmark</th><th className="text-right">Difference / attempt</th>{sim.benchmarks[0].savings.map((s: any) => <th key={s.assessments} className="whitespace-nowrap pl-4 text-right">{s.assessments.toLocaleString()} assessments</th>)}</tr></thead>
                <tbody>{sim.benchmarks.map((b: any) => <tr key={b.benchmark} className="border-b border-slate-100"><td className="whitespace-nowrap py-1.5">₹{b.benchmark} per attempt</td><td className="whitespace-nowrap pl-4 text-right tabular-nums">{inr(b.difference_per_attempt)}</td>{b.savings.map((s: any) => <td key={s.assessments} className="whitespace-nowrap pl-4 text-right tabular-nums">{inr(s.amount)}</td>)}</tr>)}</tbody></table></div>
              <p className="mt-2 text-xs text-slate-500">Potential difference against a benchmark price at each volume, from the assumptions on the left. A planning estimate, not a measured saving.</p>
            </Card>
            <Card className="p-4">
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-sm font-semibold">Model pricing comparison (same token assumptions)</h2>
                <Button size="sm" busy={refreshing} onClick={refresh}>Refresh prices from AICredits</Button></div>
              {pc && <p className="mb-2 text-xs text-slate-600">Prices checked against the AICredits published catalogue on <b>{pc.checked_on}</b>{pc.live ? " (live check)" : ""}. {pc.changes?.length ? `Changed since the last check: ${pc.changes.join("; ")}.` : ""}</p>}
              <table className="w-full text-sm"><thead><tr className="border-b text-left text-xs uppercase text-slate-500"><th className="py-1.5">Model</th><th className="text-right">Input / 1M</th><th className="text-right">Output / 1M</th><th className="text-right">AI cost / attempt</th></tr></thead>
                <tbody>{[...sim.model_comparison].sort((x: any, y: any) => Number(x.cost_per_attempt) - Number(y.cost_per_attempt)).map((p: any) => <tr key={p.id} className="border-b border-slate-100">
                  <td className="py-1.5">{p.label} {p.verified ? <Badge tone="teal">verified {p.verified_on}</Badge> : p.id.startsWith("planning") ? <Badge tone="slate">planning assumption</Badge> : <Badge tone="amber">custom rate</Badge>}</td>
                  <td className="text-right tabular-nums">{inr(p.input_per_mtok)}</td><td className="text-right tabular-nums">{inr(p.output_per_mtok)}</td>
                  <td className="text-right font-medium tabular-nums">{inr(p.cost_per_attempt)}</td></tr>)}</tbody></table>
              <p className="mt-2 text-xs text-slate-500">{sim.model_comparison[0]?.note} Any listed model can be chosen as the candidate's assistant when you create or edit a live assessment. Verified means it matches AICredits' published list price on that date; it is not an invoice.</p>
            </Card>
            <Card className="p-4">
              <h2 className="mb-2 text-sm font-semibold">Arithmetic check (planning profile ₹10 / ₹50 per million)</h2>
              <table className="w-full text-sm"><tbody>{aq.data.verification.map((v: any) => <tr key={v.input_tokens} className="border-b border-slate-100"><td className="py-1">{v.input_tokens.toLocaleString()} input + {v.output_tokens.toLocaleString()} output</td><td className="text-right tabular-nums">₹{v.calculated_inr}</td><td className="w-20 text-right"><Badge tone={v.ok ? "teal" : "red"}>{v.ok ? "matches" : "mismatch"}</Badge></td></tr>)}</tbody></table>
            </Card>
          </>)}
        </div>
      </div>

      <details className="mt-6 rounded-md border border-slate-200 bg-white p-4">
        <summary className="cursor-pointer text-sm font-semibold">Actual AI spend so far</summary>
        <div className="mt-3">
      <Alert tone={a.has_live_usage ? "info" : "warn"} className="mb-4" title={a.has_live_usage ? "Calculated costs" : "No live provider usage yet"}>{a.label}</Alert>

      <h2 className="mb-2 text-sm font-semibold">Recorded usage by data source <span className="font-normal text-slate-500">— priced with {a.pricing_profile.label} (₹{a.pricing_profile.input_per_mtok} input / ₹{a.pricing_profile.output_per_mtok} output per million tokens)</span></h2>
      <div className="mb-4 grid gap-3 md:grid-cols-3">
        {Object.entries(a.by_mode).map(([mode, b]: any) => (
          <Card key={mode} className="p-4 text-sm">
            <div className="mb-2 flex items-center gap-2"><Badge tone={PROV[mode] || "slate"}>{mode}</Badge><span className="text-xs text-slate-500">{b.attempted} attempted · {b.completed} completed · {b.requests} requests</span></div>
            <p className="mb-2 text-xs text-slate-500">{b.provenance}</p>
            <dl className="grid grid-cols-2 gap-y-0.5 tabular-nums">
              <dt className="text-slate-500">Total AI cost</dt><dd className="text-right font-semibold">{inr(b.ai_cost_per_attempt.total)}</dd>
              <dt className="text-slate-500">Average per attempt</dt><dd className="text-right">{inr(b.ai_cost_per_attempt.average)}</dd>
              <dt className="text-slate-500">Median / p90</dt><dd className="text-right">{inr(b.ai_cost_per_attempt.median)} / {inr(b.ai_cost_per_attempt.p90)}</dd>
              <dt className="text-slate-500">Maximum</dt><dd className="text-right">{inr(b.ai_cost_per_attempt.max)}</dd>
              <dt className="text-slate-500">Per completed attempt</dt><dd className="text-right">{inr(b.ai_cost_per_completed.average)}</dd>
              <dt className="text-slate-500">Average per request</dt><dd className="text-right">{inr(b.ai_cost_per_request.average)}</dd>
              <dt className="text-slate-500">Input / output</dt><dd className="text-right">{inr(b.input_cost)} / {inr(b.output_cost)}</dd>
              <dt className="text-slate-500">Cache read / write</dt><dd className="text-right">{inr(b.cache_read_cost)} / {inr(b.cache_write_cost)}</dd>
              <dt className="text-slate-500">Internal grading</dt><dd className="text-right">{inr(b.grading_cost)}</dd>
              <dt className="text-slate-500">Retries and repair</dt><dd className="text-right" title={b.retry_and_repair_note}>{inr(b.retry_and_repair_cost)}</dd>
              <dt className="text-slate-500">Est. total per attempt</dt><dd className="text-right font-semibold">{inr(b.estimated_total_per_attempt)}</dd>
            </dl>
            {b.unknown_usage_requests > 0 && <p className="mt-2 text-xs text-amber-700">{b.unknown_usage_requests} request(s) had no provider usage; their figures are estimates.</p>}
          </Card>))}
      </div>
      <p className="mb-6 text-xs text-slate-500">“Est. total per attempt” adds {inr(a.overhead_per_attempt.amount)} of overhead per attempt. {a.overhead_per_attempt.source} Data sources are never mixed in one figure.</p>

        </div>
      </details>
      <details className="mt-3 rounded-md border border-slate-200 bg-white p-4">
        <summary className="cursor-pointer text-sm font-semibold">Advanced: benchmark lab and per-attempt costs</summary>
        <div className="mt-3">
      <h2 className="mb-2 mt-6 text-sm font-semibold">Optimisation benchmark laboratory</h2>
      <Card className="p-4">
        <div className="flex flex-wrap items-center justify-between gap-2"><p className="max-w-3xl text-sm text-slate-600">Runs the same three-prompt sequence on Payment Settlement Reconciliation under five request-construction strategies and checks the final code on the real runner. Without an API key it uses the labelled replay script.</p>
          <Button size="sm" busy={benchBusy} onClick={runBench}>Run fixture benchmark</Button></div>
        {bench && (<>
          <Alert tone="warn" className="mt-3">{bench.label}</Alert>
          <div className="mt-3 overflow-x-auto"><table className="w-full text-sm" data-testid="bench-table"><thead><tr className="border-b text-left text-xs uppercase text-slate-500"><th className="py-1.5">Strategy</th><th className="pl-3 text-right">Calls</th><th className="pl-3 text-right">Input tokens</th><th className="pl-3 text-right">vs A</th><th className="pl-3 text-right">Output tokens</th><th className="pl-3 text-right">Cache read / write</th><th className="pl-3 text-right">Patches ok / failed</th><th className="pl-3 text-right">Final tests</th><th className="pl-3 text-right">AI cost</th></tr></thead>
            <tbody>{bench.rows.map((r: any) => <tr key={r.strategy} className="border-b border-slate-100"><td className="py-1.5"><b>{r.strategy}</b> {r.label}{r.error && <span className="ml-1 text-xs text-red-700">{r.error}</span>}</td><td className="pl-3 text-right tabular-nums">{r.model_calls}</td><td className="pl-3 text-right tabular-nums">{r.input_tokens.toLocaleString()}</td><td className="pl-3 text-right tabular-nums">{r.input_vs_A_percent}%</td><td className="pl-3 text-right tabular-nums">{r.output_tokens.toLocaleString()}</td><td className="pl-3 text-right tabular-nums">{r.cache_read_tokens} / {r.cache_write_tokens}</td><td className="pl-3 text-right tabular-nums">{r.patches_applied} / {r.patches_failed}</td><td className="pl-3 text-right tabular-nums">{r.tests_passed} of {r.tests_total}</td><td className="pl-3 text-right tabular-nums">₹{r.ai_cost_inr}</td></tr>)}</tbody></table></div>
          <ul className="mt-2 ml-5 list-disc text-xs text-slate-500">{bench.notes.map((x: string) => <li key={x}>{x}</li>)}</ul>
        </>)}
      </Card>

      <h2 className="mb-2 mt-6 text-sm font-semibold">AI cost per candidate attempt</h2>
      <Card className="overflow-x-auto"><table className="w-full text-sm"><thead><tr className="border-b bg-slate-50 text-left text-xs uppercase text-slate-500"><th className="p-2">Assessment</th><th>Source</th><th>Status</th><th className="text-right">Requests</th><th className="text-right">Input</th><th className="text-right">Output</th><th className="text-right">Candidate AI</th><th className="text-right">Grading</th><th className="p-2 text-right">Est. total</th></tr></thead>
        <tbody>{a.sessions.map((r: any) => <tr key={r.session_id} className="border-b border-slate-100"><td className="p-2">{r.assessment}</td><td><Badge tone={PROV[r.mode] || "slate"}>{r.mode}</Badge></td><td className="text-xs">{r.status.replace(/_/g, " ")}</td><td className="text-right tabular-nums">{r.requests}</td><td className="text-right tabular-nums">{r.input_tokens.toLocaleString()}</td><td className="text-right tabular-nums">{r.output_tokens.toLocaleString()}</td><td className="text-right tabular-nums">{inr(r.candidate_ai_cost)}</td><td className="text-right tabular-nums">{inr(r.grading_cost)}</td><td className="p-2 text-right tabular-nums">{inr(r.estimated_total_cost)}</td></tr>)}</tbody></table></Card>
        </div>
      </details>
    </>
  );
}
