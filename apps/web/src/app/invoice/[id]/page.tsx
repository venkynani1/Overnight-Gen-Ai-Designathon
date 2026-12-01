"use client";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Printer } from "lucide-react";
import { useParams, useRouter } from "next/navigation";
import { api, inr } from "@/lib/api";
import { useMe } from "@/components/shell";
import { Logo } from "@/components/brand";
import { Badge, Button, Spinner } from "@/components/ui";
import { INVOICE_TONE } from "@/components/billing";

const d = (s?: string | null) => (s ? new Date(s).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : "—");

export default function InvoicePage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const me = useMe(["SUPER_ADMIN", "ADMIN"]);
  const q = useQuery({ queryKey: ["invoice", id], queryFn: () => api(`/invoices/${id}`), enabled: !!me.data });
  const i = q.data;
  if (!i) return <Spinner label={q.error ? "Invoice not found." : "Loading invoice…"} />;
  const u = i.usage || {};
  return (
    <div className="min-h-full bg-slate-100 py-8 print:bg-white print:py-0">
      <div className="mx-auto mb-4 flex max-w-3xl items-center justify-between px-4 print:hidden">
        <Button onClick={() => router.back()}><ArrowLeft className="h-4 w-4" aria-hidden />Back</Button>
        <Button variant="primary" onClick={() => window.print()}><Printer className="h-4 w-4" aria-hidden />Print or save as PDF</Button>
      </div>
      <article className="mx-auto max-w-3xl bg-white p-10 shadow-sm print:shadow-none" aria-label={`Invoice ${i.number}`}>
        <header className="flex items-start justify-between border-b border-slate-200 pb-6">
          <div><Logo size="sm" /><div className="mt-2 text-sm text-slate-600">{i.issuer.name}<br />{i.issuer.note}</div></div>
          <div className="text-right"><div className="text-2xl font-bold tracking-tight text-navy">{i.status === "DRAFT" ? "DRAFT INVOICE" : "TAX INVOICE"}</div>
            <div className="mt-1 font-mono text-sm">{i.number}</div><div className="mt-1"><Badge tone={INVOICE_TONE[i.status]}>{i.status}</Badge></div></div>
        </header>
        <section className="grid grid-cols-2 gap-6 py-6 text-sm">
          <div><div className="text-xs font-semibold uppercase tracking-wide text-slate-500">Bill to</div>
            <div className="mt-1 font-semibold">{i.bill_to.name}</div>{i.bill_to.contact_name && <div>{i.bill_to.contact_name}</div>}{i.bill_to.contact_email && <div>{i.bill_to.contact_email}</div>}
            {i.bill_to.address && <div className="whitespace-pre-line text-slate-600">{i.bill_to.address}</div>}{i.bill_to.gstin && <div className="mt-1">GSTIN: {i.bill_to.gstin}</div>}</div>
          <div className="text-right"><dl className="inline-grid grid-cols-[auto_auto] gap-x-4 gap-y-1 text-left">
            <dt className="text-slate-500">Billing period</dt><dd className="font-medium">{i.period}</dd>
            <dt className="text-slate-500">Issued</dt><dd>{d(i.issued_at)}</dd><dt className="text-slate-500">Due</dt><dd>{d(i.due_at)}</dd>
            {i.paid_at && <><dt className="text-slate-500">Paid</dt><dd>{d(i.paid_at)}{i.payment_ref ? ` · ${i.payment_ref}` : ""}</dd></>}</dl></div>
        </section>
        <table className="w-full text-sm"><thead><tr className="border-y border-slate-200 bg-slate-50 text-left text-xs uppercase text-slate-500"><th className="p-2">Description</th><th className="p-2 text-right">Qty</th><th className="p-2 text-right">Rate</th><th className="p-2 text-right">Amount</th></tr></thead>
          <tbody>{i.lines.map((l: any, n: number) => (
            <tr key={n} className="border-b border-slate-100"><td className="p-2">{l.description}</td><td className="p-2 text-right tabular-nums">{l.quantity}</td><td className="p-2 text-right tabular-nums">{inr(l.unit_price)}</td><td className="p-2 text-right tabular-nums">{inr(l.amount)}</td></tr>))}</tbody></table>
        <div className="ml-auto mt-4 w-72 text-sm">
          <div className="flex justify-between py-1"><span className="text-slate-600">Subtotal</span><span className="tabular-nums">{inr(i.subtotal)}</span></div>
          <div className="flex justify-between py-1"><span className="text-slate-600">GST ({i.tax_pct}%)</span><span className="tabular-nums">{inr(i.tax)}</span></div>
          <div className="flex justify-between border-t border-slate-300 py-2 text-base font-bold text-navy"><span>Total due</span><span className="tabular-nums">{inr(i.total)}</span></div>
        </div>
        <section className="mt-6 border-t border-slate-200 pt-4 text-xs text-slate-600">
          <div className="font-semibold text-slate-700">Usage summary for {u.month}</div>
          <p className="mt-1">{u.attempts} candidate attempts started by {u.candidates} people across {(u.by_assessment || []).length} assessments; {u.completed} completed. Metered AI usage: {(u.tokens || 0).toLocaleString("en-IN")} tokens ({inr(u.ai_cost)}).</p>
          {(u.by_assessment || []).length > 0 && <table className="mt-2 w-full"><tbody>{u.by_assessment.map((a: any) => (
            <tr key={a.assessment_id}><td className="py-0.5">{a.title}</td><td className="text-right tabular-nums">{a.attempts} attempts · {a.candidates} people</td></tr>))}</tbody></table>}
          <p className="mt-3">Plan: {i.plan_label} {u.definition}</p>
        </section>
      </article>
    </div>
  );
}
