"use client";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { api } from "@/lib/api";
import { Shell } from "@/components/shell";
import { Alert, Badge, Card, ModeBadge, Spinner } from "@/components/ui";

const n = (v: any) => (v === null || v === undefined ? "—" : Number(v).toLocaleString());

export default function ContextInspector() {
  const { sid } = useParams<{ sid: string }>();
  const lq = useQuery({ queryKey: ["ctx", sid], queryFn: () => api(`/admin/sessions/${sid}/context`) });
  const [rid, setRid] = useState<string | null>(null);
  const cur = rid || lq.data?.requests?.[lq.data.requests.length - 1]?.request_id || null;
  const dq = useQuery({ queryKey: ["ctx", sid, cur], queryFn: () => api(`/admin/sessions/${sid}/context/${cur}`), enabled: !!cur });
  if (!lq.data) return <Shell roles={["ADMIN", "EVALUATOR"]} title="Context Optimisation Inspector">{lq.error ? <Alert tone="error">{(lq.error as Error).message}</Alert> : <Spinner />}</Shell>;
  const d = dq.data;
  const max = d ? Math.max(1, d.estimate.before, d.estimate.after) : 1;
  return (
    <Shell roles={["ADMIN", "EVALUATOR"]} title="Context Optimisation Inspector" actions={<Link className="text-sm text-teal-800 underline" href={`/review/session/${sid}`}>Back to the scorecard</Link>}>
      <div className="mb-3 flex items-center gap-2 text-sm text-slate-600"><ModeBadge mode={lq.data.mode} /></div>
      <Alert tone="info" className="mb-4">{lq.data.label}</Alert>
      {!lq.data.requests.length ? <Alert tone="warn">No stored request contexts for this session. Authored synthetic histories carry token figures only, so there is nothing to inspect.</Alert> : (
        <div className="grid gap-4 xl:grid-cols-5">
          <Card className="overflow-x-auto xl:col-span-2">
            <table className="w-full text-sm"><thead><tr className="border-b bg-slate-50 text-left text-xs uppercase text-slate-500"><th className="p-2">Prompt</th><th className="text-right">Full history</th><th className="text-right">Optimised</th><th className="text-right">Reduction</th><th className="p-2 text-right">Removed</th></tr></thead>
              <tbody>{lq.data.requests.map((r: any) => (
                <tr key={r.request_id} onClick={() => setRid(r.request_id)} aria-selected={cur === r.request_id} className={`cursor-pointer border-b border-slate-100 ${cur === r.request_id ? "bg-teal-50" : "hover:bg-slate-50"}`}>
                  <td className="p-2"><button className="font-medium text-teal-800 underline">#{r.n}</button> <span className="text-xs text-slate-500">{r.response_mode === "PATCH" ? "patch" : "full file"}</span></td>
                  <td className="text-right tabular-nums">{n(r.full_history_estimate)}</td><td className="text-right tabular-nums">{n(r.optimized_estimate)}</td>
                  <td className={`text-right tabular-nums ${r.reduction_percent <= 0 ? "text-slate-500" : ""}`}>{r.reduction_percent}%</td><td className="p-2 text-right tabular-nums">{r.removed_messages}</td></tr>))}</tbody></table>
            <p className="p-2 text-xs text-slate-500">Estimated input tokens. A zero or negative reduction is normal on early requests and is shown as it is.</p>
          </Card>
          <div className="space-y-4 xl:col-span-3">
            {!d ? <Spinner /> : (<>
              <Card className="p-4">
                <div className="mb-2 flex flex-wrap items-center gap-2"><h2 className="text-sm font-semibold">Request construction</h2><Badge tone="blue">{d.request.response_mode === "PATCH" ? "Response mode: patch" : "Response mode: full replacement"}</Badge><Badge tone="slate">{d.request.model}</Badge></div>
                {[["Full-history baseline (not sent)", d.estimate.before, "bg-slate-400"], ["Optimised context (sent)", d.estimate.after, "bg-teal-600"]].map(([label, v, c]: any) => (
                  <div key={label} className="mb-2"><div className="flex justify-between text-sm"><span>{label}</span><span className="tabular-nums">{n(v)} est. input tokens</span></div>
                    <div className="mt-1 h-3 rounded bg-slate-100"><div className={`h-full rounded ${c}`} style={{ width: `${(100 * v) / max}%` }} /></div></div>))}
                <p className="text-sm">Estimated input avoided: <b className="tabular-nums">{n(d.estimate.avoided)}</b> tokens ({d.estimate.reduction_percent}%). <span className="text-xs text-slate-500">Method: {d.estimate.method}. {d.label}</span></p>
              </Card>
              <Card className="p-4">
                <h2 className="mb-2 text-sm font-semibold">What was sent</h2>
                <table className="w-full text-sm"><tbody>{d.optimized.parts.map((p: any, i: number) => <tr key={i} className="border-b border-slate-100"><td className="py-1">{p.part}</td><td className="text-right tabular-nums">{n(p.estimated_tokens)}</td></tr>)}</tbody></table>
                <dl className="mt-3 grid grid-cols-[12rem_1fr] gap-y-1 text-sm">
                  <dt className="text-slate-500">Included code revision</dt><dd>rev {d.included_code.revision} · {d.included_code.sha} · {d.included_code.lines} lines</dd>
                  <dt className="text-slate-500">Public test feedback</dt><dd>{d.public_test_feedback?.failures?.length ? d.public_test_feedback.failures.map((x: any) => x.test).join(", ") + " failing" : "no failing public test attached"}</dd>
                  <dt className="text-slate-500">Cache option</dt><dd>{d.cache.status} <span className="text-xs text-slate-500">(stable prefix ≈ {n(d.cache.stable_prefix_estimated_tokens)} tokens)</span></dd>
                </dl>
                <p className="mt-1 text-xs text-slate-500">{d.cache.note}</p>
              </Card>
              <div className="grid gap-4 md:grid-cols-2">
                <Card className="p-4"><h2 className="mb-2 text-sm font-semibold">Retained recent messages ({d.retained_messages.length})</h2>
                  {d.retained_messages.length ? <ul className="space-y-1.5 text-xs">{d.retained_messages.map((m: any) => <li key={m.ordinal} className="rounded border border-slate-200 p-1.5"><b>{m.role}</b> · ≈{m.estimated_tokens} tokens<div className="text-slate-600">{m.excerpt}</div></li>)}</ul> : <p className="text-sm text-slate-500">None — this was an early request.</p>}</Card>
                <Card className="p-4"><h2 className="mb-2 text-sm font-semibold">Removed obsolete context ({d.removed_messages.length})</h2>
                  {d.removed_messages.length ? <ul className="space-y-1.5 text-xs">{d.removed_messages.map((m: any) => <li key={m.ordinal} className="rounded border border-slate-200 p-1.5"><b>{m.role}</b> · ≈{m.estimated_tokens} tokens<div className="text-slate-600">{m.excerpt}</div></li>)}</ul> : <p className="text-sm text-slate-500">Nothing was removed for this request.</p>}
                  <p className="mt-2 text-xs text-slate-500">Removed messages stay in the database for evaluation; a short summary of earlier requests is sent instead.</p></Card>
              </div>
              <details className="rounded-md border border-slate-200 bg-white p-3 text-sm"><summary className="cursor-pointer font-semibold">Exact outbound request</summary>
                <pre className="mt-2 max-h-96 overflow-auto whitespace-pre-wrap rounded bg-slate-900 p-2 text-xs text-slate-100">{d.optimized.outbound.system}{"\n\n"}{d.optimized.outbound.messages.map((m: any) => `--- ${m.role} ---\n${m.content}`).join("\n\n")}</pre></details>
            </>)}
          </div>
        </div>)}
    </Shell>
  );
}
