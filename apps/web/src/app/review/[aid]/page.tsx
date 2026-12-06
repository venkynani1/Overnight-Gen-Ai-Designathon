"use client";
import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Bar, BarChart, CartesianGrid, LabelList, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis } from "recharts";
import { api, fmt, score } from "@/lib/api";
import { Shell, StatusBadge } from "@/components/shell";
import { Alert, Card, ModeBadge, Spinner } from "@/components/ui";

// Fixed categorical order (validated palette); colour follows the component, never its rank.
const COMP = [{ k: "PROMPT_QUALITY", label: "Prompt Quality (40)", c: "#338ced" }, { k: "PROMPT_IMPROVEMENT", label: "Prompt Improvement (10)", c: "#e76624" },
  { k: "TEST_CASES", label: "Test Cases (30)", c: "#00a888" }, { k: "DEBUG_TEST_CASES", label: "Debug Test Cases (20)", c: "#d28e05" }];
const axis = { fill: "#8f99cb", fontSize: 12 };
const tip = { fontSize: 12, background: "#0a1029", border: "1px solid #283265", borderRadius: 10, color: "#e2e6fa" };
const cp = (r: any) => r.prompts?.used ?? 0;

export default function Cohort() {
  const { aid } = useParams<{ aid: string }>();
  const q = useQuery({ queryKey: ["assessment", aid], queryFn: () => api(`/assessments/${aid}`) });
  const d = q.data;
  if (!d) return <Shell roles={["ADMIN", "EVALUATOR"]} title="Cohort"><Spinner /></Shell>;
  const scored = d.rows.filter((r: any) => r.total !== null);
  const bars = scored.map((r: any) => ({ name: r.candidate.replace(" (synthetic)", ""), ...Object.fromEntries(COMP.map((c) => [c.label, r.scores[c.k] ?? 0])) }));
  const pts = scored.map((r: any) => ({ name: r.candidate.replace(" (synthetic)", ""), tokens: cp(r), correctness: r.correctness }));
  return (
    <Shell roles={["ADMIN", "EVALUATOR"]} title={d.title} actions={
      <a href={`/api/assessments/${aid}/export.xlsx`} className="inline-flex h-9 items-center gap-1.5 rounded-md bg-teal-700 px-3.5 text-sm font-medium text-white hover:bg-teal-800"><Download className="h-4 w-4" aria-hidden />Export scorecards (.xlsx)</a>}>
      <div className="mb-4 flex flex-wrap items-center gap-2 text-sm text-slate-400"><ModeBadge mode={d.mode} />{d.challenge} v{d.challenge_version} · model {d.model} · pass mark {d.pass_mark}% · {Math.round(d.time_limit_s / 60)} min</div>
      {d.is_synthetic && <Alert tone="warn" className="mb-4">SYNTHETIC demonstration fixtures. Prompts, token usage and scores are authored examples, not measured hiring data or measured provider calls.</Alert>}
      <Card className="mb-4 overflow-x-auto">
        <table className="w-full text-sm">
          <thead><tr className="border-b border-slate-800 bg-slate-950/50 text-left text-xs text-slate-500">
            <th className="p-2.5">Candidate</th><th>Status</th><th className="text-right">Prompt Q. /40</th><th className="text-right">Improve /10</th><th className="text-right">Tests /30</th><th className="text-right">Debug /20</th><th className="text-right">Total /100</th><th className="px-2">Review</th><th className="text-right">Prompts used</th><th className="text-right">Tokens</th><th className="px-2.5 text-right">Est. cost</th></tr></thead>
          <tbody>{d.rows.map((r: any) => (
            <tr key={r.session_id} className="border-b border-slate-900 hover:bg-slate-950">
              <td className="p-2.5"><Link className="font-medium text-teal-200 underline" href={`/review/session/${r.session_id}`}>{r.candidate}</Link></td>
              <td><StatusBadge s={r.status} />{r.debug_state !== "ATTEMPTED" && r.total !== null && <span className="ml-1 text-xs text-slate-500">debug {r.debug_state === "UNAVAILABLE" ? "unavailable" : "not reached"}</span>}</td>
              {COMP.map((c) => <td key={c.k} className="text-right tabular-nums">{score(r.scores[c.k])}</td>)}
              <td className="text-right font-semibold tabular-nums">{score(r.total)}{r.total !== null && <span className={`ml-1.5 text-[11px] font-medium ${r.total >= d.pass_mark ? "text-teal-300" : "text-red-300"}`}>{r.total >= d.pass_mark ? "pass" : "below"}</span>}</td>
              <td className="px-2">{r.review_status ? <StatusBadge s={r.review_status} /> : "—"}</td>
              <td className="text-right tabular-nums">{cp(r)} / {r.prompts?.limit ?? "—"}</td>
              <td className="text-right tabular-nums">{(r.tokens_used ?? 0).toLocaleString()}</td>
              <td className="px-2.5 text-right tabular-nums">{r.estimated_cost === null ? <span className="text-xs text-slate-500">Cost unavailable</span> : `${d.pricing?.currency || ""} ${r.estimated_cost.toFixed(4)}`}</td>
            </tr>
          ))}</tbody>
        </table>
      </Card>
      {scored.length > 0 && (
        <div className="grid gap-4 lg:grid-cols-2">
          <Card className="p-4">
            <h2 className="text-sm font-semibold">Score breakdown by component</h2>
            <p className="mb-2 text-xs text-slate-500">The required four components sum to the 100-point total. Values are in the table above.</p>
            <ul className="mb-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-200" aria-label="Legend">{COMP.map((c) => <li key={c.k} className="flex items-center gap-1.5"><i className="inline-block h-2.5 w-2.5 rounded-sm" style={{ background: c.c }} />{c.label}</li>)}</ul>
            <div style={{ height: 40 + bars.length * 44 }}>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={bars} layout="vertical" margin={{ top: 0, right: 16, left: 8, bottom: 0 }} barSize={18}>
                  <CartesianGrid stroke="#19214d" horizontal={false} />
                  <XAxis type="number" domain={[0, 100]} tick={axis} axisLine={{ stroke: "#283265" }} tickLine={false} />
                  <YAxis type="category" dataKey="name" tick={axis} width={70} axisLine={false} tickLine={false} />
                  <Tooltip cursor={{ fill: "rgba(127,141,255,0.06)" }} contentStyle={tip} itemStyle={{ color: "#e2e6fa" }} labelStyle={{ color: "#f4f6ff" }} />
                  {COMP.map((c, i) => <Bar key={c.k} dataKey={c.label} stackId="s" fill={c.c} stroke="#0f1638" strokeWidth={2} radius={i === COMP.length - 1 ? [0, 4, 4, 0] : 0} />)}
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Card>
          <Card className="p-4">
            <h2 className="text-sm font-semibold">Correctness versus AI usage</h2>
            <p className="mb-2 text-xs text-slate-500">Correctness = Test Cases + Debug Test Cases (out of 50) against prompts used. Not a ranking: low usage alone does not show strong performance.</p>
            <div className="h-72">
              <ResponsiveContainer width="100%" height="100%">
                <ScatterChart margin={{ top: 28, right: 32, left: 0, bottom: 24 }}>
                  <CartesianGrid stroke="#19214d" />
                  <XAxis type="number" dataKey="tokens" name="Prompts used" allowDecimals={false} tick={axis} tickLine={false} axisLine={{ stroke: "#283265" }} label={{ value: "Prompts used", position: "insideBottom", offset: -12, fill: "#8f99cb", fontSize: 12 }} />
                  <YAxis type="number" dataKey="correctness" name="Correctness" domain={[0, 50]} tick={axis} tickLine={false} axisLine={false} label={{ value: "Correctness /50", angle: -90, position: "insideLeft", offset: 16, fill: "#8f99cb", fontSize: 12 }} />
                  <Tooltip cursor={{ strokeDasharray: "3 3", stroke: "#4a5585" }} contentStyle={tip} itemStyle={{ color: "#e2e6fa" }} formatter={(v: any, n: any) => [fmt(v as number), n]} labelFormatter={() => ""} />
                  <Scatter data={pts} shape={(p: any) => <circle cx={p.cx} cy={p.cy} r={6} fill="#338ced" stroke="#0f1638" strokeWidth={2} />}><LabelList dataKey="name" position="top" offset={10} style={{ fill: "#e2e6fa", fontSize: 12 }} /></Scatter>
                </ScatterChart>
              </ResponsiveContainer>
            </div>
          </Card>
        </div>
      )}
      <p className="mt-4 text-xs text-slate-500">{d.comparability} {d.note} {d.pricing ? `Cost uses pricing version ${d.pricing.id} (${d.pricing.currency}, dated ${d.pricing.effective_date})${d.pricing.is_synthetic ? " — synthetic illustration rates, not a vendor quote" : ""}; estimates are not invoices.` : "No pricing table is configured for this model, so cost is shown as unavailable rather than zero."}</p>
    </Shell>
  );
}
