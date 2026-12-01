"use client";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { api, inr, when } from "@/lib/api";
import { INVOICE_TONE } from "@/components/billing";
import { Shell } from "@/components/shell";
import { Badge, Card, Spinner } from "@/components/ui";

export default function AllInvoices() {
  const q = useQuery({ queryKey: ["super-invoices"], queryFn: () => api("/super/invoices") });
  const [f, setF] = useState("ALL");
  const rows = (q.data || []).filter((i: any) => f === "ALL" || i.status === f);
  const sum = (s: string) => (q.data || []).filter((i: any) => i.status === s).reduce((a: number, i: any) => a + i.total, 0);
  return (
    <Shell roles={["SUPER_ADMIN"]} title="Invoices">
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-3">{[["Outstanding (issued)", inr(sum("ISSUED"))], ["Collected (paid)", inr(sum("PAID"))], ["Drafts", inr(sum("DRAFT"))]].map(([k, v]) => (
        <Card key={k} className="p-4"><div className="text-xs font-medium uppercase tracking-wide text-slate-500">{k}</div><div className="mt-1 text-2xl font-semibold tabular-nums text-navy">{v}</div></Card>))}</div>
      <div className="mb-3 flex gap-1" role="tablist" aria-label="Filter by status">{["ALL", "DRAFT", "ISSUED", "PAID", "VOID"].map((s) => (
        <button key={s} role="tab" aria-selected={f === s} onClick={() => setF(s)} className={`rounded-lg px-3 py-1.5 text-sm ${f === s ? "bg-navy text-white" : "bg-white text-slate-700 border border-slate-200"}`}>{s === "ALL" ? "All" : s.charAt(0) + s.slice(1).toLowerCase()}</button>))}</div>
      {!q.data ? <Spinner /> : (
        <Card className="overflow-x-auto"><table className="w-full text-sm"><thead><tr className="border-b bg-slate-50 text-left text-xs uppercase text-slate-500"><th className="p-2.5">Invoice</th><th>Company</th><th>Month</th><th>Status</th><th>Issued</th><th>Due</th><th className="p-2.5 text-right">Total</th></tr></thead>
          <tbody>{rows.length === 0 ? <tr><td colSpan={7} className="p-6 text-center text-slate-500">No invoices.</td></tr> : rows.map((i: any) => (
            <tr key={i.id} className="border-b border-slate-100"><td className="p-2.5"><Link href={`/invoice/${i.id}`} className="font-mono text-xs text-teal-800 underline">{i.number}</Link></td><td>{i.company}</td><td>{i.period}</td>
              <td><Badge tone={INVOICE_TONE[i.status]}>{i.status}</Badge></td><td className="text-xs">{i.issued_at ? when(i.issued_at) : "—"}</td><td className="text-xs">{i.due_at ? when(i.due_at) : "—"}</td>
              <td className="p-2.5 text-right font-medium tabular-nums">{inr(i.total)}</td></tr>))}</tbody></table></Card>)}
    </Shell>
  );
}
