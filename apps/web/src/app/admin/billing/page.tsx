"use client";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { api, inr, when } from "@/lib/api";
import { BillBreakdown, INVOICE_TONE, MODEL_LABEL, MonthPicker, planSummary, thisMonth } from "@/components/billing";
import { Shell } from "@/components/shell";
import { Alert, Badge, Card, Spinner, Stagger, Stat } from "@/components/ui";

export default function Billing() {
  const [month, setMonth] = useState(thisMonth());
  const q = useQuery({ queryKey: ["billing", month], queryFn: () => api(`/billing?month=${month}`) });
  const b = q.data;
  return (
    <Shell roles={["ADMIN"]} title="Plan & billing" actions={<MonthPicker value={month} onChange={setMonth} />}>
      {!b ? <Spinner /> : (<>
        {b.is_platform && <Alert tone="info" className="mb-4">This is the HexaIQ platform's own organisation. It is not billed; the figures show what its usage would cost on its plan.</Alert>}
        <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_380px]">
          <div className="space-y-4">
            <Card className="p-5"><div className="text-[13px] font-medium text-slate-400">Your plan</div>
              <div className="mt-1 text-lg font-semibold text-slate-50">{MODEL_LABEL[b.plan.model]}</div><div className="text-sm text-slate-400">{planSummary(b.plan)} · GST {b.plan.tax_pct}% · payment within {b.plan.payment_terms_days} days</div>
              <p className="mt-2 text-xs text-slate-500">{b.plan_label}</p></Card>
            <Stagger className="grid grid-cols-2 gap-3 md:grid-cols-4">{[["Attempts started", b.usage.attempts], ["People", b.usage.candidates], ["Completed", b.usage.completed], ["Invited, not started", b.usage.waiting_to_start]].map(([k, v]) => (
              <Stat key={k as string} label={k as string} value={v as any} />))}</Stagger>
            {b.plan.attempt_cap && <Alert tone={b.usage.attempts + b.usage.waiting_to_start >= b.plan.attempt_cap ? "warn" : "info"}>Monthly limit: {b.usage.attempts + b.usage.waiting_to_start} of {b.plan.attempt_cap} attempts used or reserved by invitations.</Alert>}
            <Card className="overflow-x-auto"><div className="border-b px-4 py-3 text-sm font-semibold text-slate-50">Usage by assessment · {b.usage.month}</div>
              <table className="w-full text-sm"><thead><tr className="border-b bg-slate-950/50 text-left text-xs text-slate-500"><th className="p-2.5">Assessment</th><th className="text-right">Attempts</th><th className="text-right">People</th><th className="p-2.5 text-right">Completed</th></tr></thead>
                <tbody>{b.usage.by_assessment.length === 0 ? <tr><td colSpan={4} className="p-6 text-center text-slate-500">No attempts started in {b.usage.month}.</td></tr> : b.usage.by_assessment.map((a: any) => (
                  <tr key={a.assessment_id} className="border-b border-slate-900"><td className="p-2.5">{a.title}</td><td className="text-right tabular-nums">{a.attempts}</td><td className="text-right tabular-nums">{a.candidates}</td><td className="p-2.5 text-right tabular-nums">{a.completed}</td></tr>))}</tbody></table>
              <p className="px-4 py-2 text-xs text-slate-500">{b.usage.definition}</p></Card>
          </div>
          <div className="space-y-4">
            <BillBreakdown estimate={b.estimate} title={`Estimated bill for ${b.usage.month}`} />
            <Card className="overflow-x-auto"><div className="border-b px-4 py-3 text-sm font-semibold text-slate-50">Invoices</div>
              <table className="w-full text-sm"><tbody>{b.invoices.length === 0 ? <tr><td className="p-4 text-slate-500">No invoices yet.</td></tr> : b.invoices.map((i: any) => (
                <tr key={i.id} className="border-b border-slate-900"><td className="p-2.5"><Link href={`/invoice/${i.id}`} className="font-mono text-xs text-teal-200 underline">{i.number}</Link><div className="text-xs text-slate-500">{i.period}{i.due_at ? ` · due ${when(i.due_at)}` : ""}</div></td>
                  <td><Badge tone={INVOICE_TONE[i.status]}>{i.status}</Badge></td><td className="p-2.5 text-right tabular-nums">{inr(i.total)}</td></tr>))}</tbody></table></Card>
          </div>
        </div>
      </>)}
    </Shell>
  );
}
