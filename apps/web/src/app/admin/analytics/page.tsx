"use client";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, inr } from "@/lib/api";
import { Shell } from "@/components/shell";
import { Card, Spinner, Stagger, Stat, inputCls } from "@/components/ui";

const pct = (x: number | null) => (x === null || x === undefined ? "—" : `${Math.round(x * 100)}%`);
const num = (x: number | null) => (x === null || x === undefined ? "—" : String(x));

function Table({ rows, first }: { rows: any[]; first: string }) {
  if (!rows.length) return <p className="p-4 text-sm text-slate-400">No attempts in this period.</p>;
  return (
    <div className="overflow-x-auto"><table className="w-full text-sm">
      <thead><tr className="border-b text-left"><th className="p-2.5">{first}</th><th className="text-right">Invited</th><th className="text-right">Started</th><th className="text-right">Finished</th>
        <th className="text-right">Completion</th><th className="text-right">Pass rate</th><th className="text-right">Avg score</th><th className="text-right">Median time</th>
        <th className="text-right">Shortlisted</th><th className="text-right">Hired</th><th className="text-right">AI cost</th><th className="pr-2.5 text-right">AI cost / hire</th></tr></thead>
      <tbody>{rows.map((r) => (
        <tr key={r.key} className="border-b border-slate-900"><td className="p-2.5 font-medium">{r.title}</td><td className="text-right tabular-nums">{r.invited}</td><td className="text-right tabular-nums">{r.started}</td>
          <td className="text-right tabular-nums">{r.finished}</td><td className="text-right tabular-nums">{pct(r.completion_rate)}</td><td className="text-right tabular-nums">{pct(r.pass_rate)}</td>
          <td className="text-right tabular-nums">{num(r.average_score)}</td><td className="text-right tabular-nums">{r.median_minutes === null ? "—" : `${r.median_minutes} min`}</td>
          <td className="text-right tabular-nums">{r.decisions.SHORTLISTED}</td><td className="text-right tabular-nums">{r.hires}</td><td className="text-right tabular-nums">{inr(r.ai_cost)}</td>
          <td className="pr-2.5 text-right tabular-nums">{r.ai_cost_per_hire === null ? "—" : inr(r.ai_cost_per_hire)}</td></tr>))}</tbody></table></div>
  );
}

export default function Analytics() {
  const [days, setDays] = useState(90);
  const q = useQuery({ queryKey: ["analytics", days], queryFn: () => api(`/admin/analytics?days=${days}`) });
  const d = q.data;
  const all = d ? d.by_assessment.reduce((a: any, r: any) => ({ invited: a.invited + r.invited, finished: a.finished + r.finished, hires: a.hires + r.hires }), { invited: 0, finished: 0, hires: 0 }) : null;
  return (
    <Shell roles={["ADMIN"]} title="Analytics" actions={<label className="flex items-center gap-2 text-sm text-slate-300">Period<select className={inputCls + " !w-auto"} value={days} onChange={(e) => setDays(+e.target.value)}>
      {[30, 90, 180, 365].map((n) => <option key={n} value={n}>Last {n} days</option>)}</select></label>}>
      {!d ? <Spinner /> : (<>
        <Stagger className="mb-5 grid grid-cols-2 gap-3 md:grid-cols-4">
          <Stat label="Attempts invited" value={all.invited} /><Stat label="Finished" value={all.finished} /><Stat label="Hired (marked in Results)" value={all.hires} />
          <Stat label="Cost per hire this month" value={d.this_month.cost_per_hire === null ? "—" : inr(d.this_month.cost_per_hire)} />
        </Stagger>
        <Card className="mb-4"><div className="border-b px-4 py-3 text-sm font-semibold text-slate-50">By assessment</div><Table rows={d.by_assessment} first="Assessment" /></Card>
        <Card className="mb-4"><div className="border-b px-4 py-3 text-sm font-semibold text-slate-50">By role and level (from the problem bank)</div><Table rows={d.by_role} first="Role · level" /></Card>
        <dl className="grid gap-2 text-xs text-slate-400 sm:grid-cols-2">{Object.entries(d.definitions).map(([k, v]) => <div key={k}><dt className="inline font-medium text-slate-300">{k.replace(/_/g, " ")}: </dt><dd className="inline">{v as string}</dd></div>)}</dl>
        <p className="mt-2 text-xs text-slate-400">Record hiring decisions in Results so hires and cost per hire appear here. This month&apos;s bill: {inr(d.this_month.bill_total)} including GST.</p>
      </>)}
    </Shell>
  );
}
