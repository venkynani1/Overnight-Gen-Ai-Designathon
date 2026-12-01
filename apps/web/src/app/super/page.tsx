"use client";
import { useQuery } from "@tanstack/react-query";
import { Building2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { api, inr } from "@/lib/api";
import { INVOICE_TONE, MODEL_LABEL, MonthPicker, thisMonth } from "@/components/billing";
import { Shell } from "@/components/shell";
import { Badge, Button, Card, Spinner } from "@/components/ui";

export default function SuperOverview() {
  const [month, setMonth] = useState(thisMonth());
  const q = useQuery({ queryKey: ["super-overview", month], queryFn: () => api(`/super/overview?month=${month}`) });
  const d = q.data;
  return (
    <Shell roles={["SUPER_ADMIN"]} title="HexaIQ business overview" actions={<><MonthPicker value={month} onChange={setMonth} />
      <Link href="/super/companies?new=1"><Button variant="primary"><Building2 className="h-4 w-4" aria-hidden />New company</Button></Link></>}>
      {!d ? <Spinner /> : (<>
        <div className="mb-5 grid grid-cols-2 gap-3 md:grid-cols-4">{[
          ["Companies", d.companies, `${d.active} active`], ["Candidate attempts", d.attempts.toLocaleString("en-IN"), `${d.candidates.toLocaleString("en-IN")} people · ${d.month}`],
          ["Billable this month", inr(d.estimated_revenue), "before GST, at each company's plan"], ["AI cost this month", inr(d.ai_cost), "metered model spend"],
          ["Gross margin", d.estimated_revenue ? `${Math.round(100 * (d.estimated_revenue - d.ai_cost) / d.estimated_revenue)}%` : "—", "billable minus AI cost"],
          ["Outstanding", inr(d.outstanding), "issued, not yet paid"], ["Collected", inr(d.collected), "invoices marked paid"]].map(([k, v, sub]) => (
          <Card key={k as string} className="p-4"><div className="text-xs font-medium uppercase tracking-wide text-slate-500">{k}</div><div className="mt-1 text-2xl font-semibold tabular-nums text-navy">{v as any}</div><div className="text-xs text-slate-500">{sub}</div></Card>))}</div>
        <div className="grid gap-4 lg:grid-cols-2">
          <Card className="overflow-x-auto">
            <div className="border-b px-4 py-3 text-sm font-semibold text-navy">Top companies · {d.month}</div>
            <table className="w-full text-sm"><thead><tr className="border-b bg-slate-50 text-left text-xs uppercase text-slate-500"><th className="p-2.5">Company</th><th>Plan</th><th className="text-right">Attempts</th><th className="p-2.5 text-right">Billable</th></tr></thead>
              <tbody>{d.top.length === 0 ? <tr><td colSpan={4} className="p-6 text-center text-slate-500">No companies yet. Create the first one.</td></tr> : d.top.map((c: any) => (
                <tr key={c.id} className="border-b border-slate-100"><td className="p-2.5"><Link className="font-medium text-teal-800 underline" href={`/super/companies/${c.id}`}>{c.name}</Link>{c.status === "SUSPENDED" && <Badge tone="red" className="ml-2">Suspended</Badge>}</td>
                  <td>{MODEL_LABEL[c.plan.model]}</td><td className="text-right tabular-nums">{c.usage.attempts}</td><td className="p-2.5 text-right tabular-nums">{inr(c.estimate.subtotal)}</td></tr>))}</tbody></table>
          </Card>
          <Card className="overflow-x-auto">
            <div className="flex items-center justify-between border-b px-4 py-3 text-sm font-semibold text-navy">Recent invoices<Link href="/super/invoices" className="text-xs font-medium text-teal-800 underline">All invoices</Link></div>
            <table className="w-full text-sm"><thead><tr className="border-b bg-slate-50 text-left text-xs uppercase text-slate-500"><th className="p-2.5">Invoice</th><th>Company</th><th>Status</th><th className="p-2.5 text-right">Total</th></tr></thead>
              <tbody>{d.recent_invoices.length === 0 ? <tr><td colSpan={4} className="p-6 text-center text-slate-500">No invoices yet. Generate one from a company's page.</td></tr> : d.recent_invoices.map((i: any) => (
                <tr key={i.id} className="border-b border-slate-100"><td className="p-2.5"><Link className="font-mono text-xs text-teal-800 underline" href={`/invoice/${i.id}`}>{i.number}</Link><div className="text-xs text-slate-500">{i.period}</div></td>
                  <td>{i.company}</td><td><Badge tone={INVOICE_TONE[i.status]}>{i.status}</Badge></td><td className="p-2.5 text-right tabular-nums">{inr(i.total)}</td></tr>))}</tbody></table>
          </Card>
        </div>
        <p className="mt-4 text-xs text-slate-500">Billable attempts are live-AI attempts a candidate started in the month (India time). Guided demos, replay and sample data are never billed.</p>
      </>)}
    </Shell>
  );
}
