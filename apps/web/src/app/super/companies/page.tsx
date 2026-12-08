"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2, Copy, KeyRound } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { api, ApiError, inr } from "@/lib/api";
import { Credentials } from "@/components/credentials";
import { DEFAULT_PLAN, MODEL_LABEL, MonthPicker, Plan, PlanEditor, planSummary, thisMonth } from "@/components/billing";
import { Shell } from "@/components/shell";
import { Alert, Badge, Button, Card, Dialog, Field, inputCls, Spinner } from "@/components/ui";

function NewCompany({ open, onClose, onCreated, lead }: { open: boolean; onClose: () => void; onCreated: (r: any) => void; lead?: any }) {
  const [f, setF] = useState({ name: "", contact_name: "", contact_email: "", gstin: "", billing_address: "", admin_name: "", admin_email: "", send_email: false });
  // Opened from a sales enquiry: prefill the company and its first admin from what the person wrote, once per enquiry,
  // so a background refresh of the enquiry never overwrites what the super admin has since typed.
  const filled = useRef<string | null>(null);
  useEffect(() => {
    if (!lead || filled.current === lead.id) return;
    filled.current = lead.id;
    setF((x) => ({ ...x, name: lead.company || "", contact_name: lead.name, contact_email: lead.email, admin_name: lead.name, admin_email: lead.email }));
  }, [lead]);
  // Each email is one HexaIQ login: say so while typing, not only after pressing Create.
  const [taken, setTaken] = useState<string | null>(null);
  const [plan, setPlan] = useState<Plan>(DEFAULT_PLAN);
  const [busy, setBusy] = useState(false); const [err, setErr] = useState<string | null>(null);
  const [made, setMade] = useState<any>(null);
  const set = (k: string, v: any) => setF((x) => ({ ...x, [k]: v }));
  useEffect(() => {
    const e = f.admin_email.trim(); setTaken(null);
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(e)) return;
    const t = setTimeout(() => { api<any>(`/super/email-check?email=${encodeURIComponent(e)}`).then((r) => setTaken(r.free ? null : r.reason)).catch(() => {}); }, 400);
    return () => clearTimeout(t);
  }, [f.admin_email]);
  const close = () => { filled.current = null; setMade(null); setErr(null); setF({ name: "", contact_name: "", contact_email: "", gstin: "", billing_address: "", admin_name: "", admin_email: "", send_email: false }); setPlan(DEFAULT_PLAN); onClose(); };
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr(null);
    try { const r = await api("/super/companies", { body: { ...f, plan, ...(lead ? { lead_id: lead.id } : {}) } }); setMade(r); onCreated(r); }
    catch (x) { setErr((x as ApiError).message); } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onClose={close} title={made ? `${made.company.name} is ready` : "New company"} wide>
      {made ? <Credentials c={made.admin} onDone={close} /> : (
        <form onSubmit={submit} className="space-y-5">
          {err && <Alert tone="error">{err}</Alert>}
          <section><h3 className="mb-2 text-sm font-semibold text-slate-50">Company</h3>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Company name"><input className={inputCls} required minLength={2} value={f.name} onChange={(e) => set("name", e.target.value)} placeholder="Acme Technologies" /></Field>
              <Field label="GSTIN" hint="Optional, printed on invoices"><input className={inputCls} value={f.gstin} onChange={(e) => set("gstin", e.target.value.toUpperCase())} /></Field>
              <Field label="Billing contact"><input className={inputCls} value={f.contact_name} onChange={(e) => set("contact_name", e.target.value)} /></Field>
              <Field label="Billing email"><input className={inputCls} type="email" value={f.contact_email} onChange={(e) => set("contact_email", e.target.value)} /></Field>
              <div className="sm:col-span-2"><Field label="Billing address"><textarea className={inputCls} rows={2} value={f.billing_address} onChange={(e) => set("billing_address", e.target.value)} /></Field></div>
            </div></section>
          <section><h3 className="mb-2 text-sm font-semibold text-slate-50">Billing plan</h3><PlanEditor plan={plan} onChange={setPlan} /></section>
          <section><h3 className="mb-2 text-sm font-semibold text-slate-50">Their first admin login</h3>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Admin name"><input className={inputCls} required minLength={2} value={f.admin_name} onChange={(e) => set("admin_name", e.target.value)} /></Field>
              <Field label="Admin email"><input className={inputCls} required type="email" aria-invalid={!!taken} value={f.admin_email} onChange={(e) => set("admin_email", e.target.value)} /></Field>
            </div>
            {taken && <Alert tone="warn" className="mt-2">{taken}. Each email can be one HexaIQ login, so enter a different email for this admin, such as their work address.</Alert>}
            <label className="mt-2 flex items-center gap-2 text-sm"><input type="checkbox" className="h-4 w-4 accent-teal-700" checked={f.send_email} onChange={(e) => set("send_email", e.target.checked)} />Email the login details to the admin</label>
            <p className="mt-1 text-xs text-slate-500">A temporary password is generated and shown once. The admin must replace it at first sign-in.</p></section>
          <div className="flex justify-end gap-2"><Button type="button" onClick={close}>Cancel</Button><Button variant="primary" type="submit" busy={busy}><KeyRound className="h-4 w-4" aria-hidden />Create company and login</Button></div>
        </form>)}
    </Dialog>
  );
}

function Companies() {
  const params = useSearchParams();
  const [month, setMonth] = useState(thisMonth());
  const [open, setOpen] = useState(false);
  const qc = useQueryClient();
  const leadId = params.get("lead");
  const lq = useQuery({ queryKey: ["lead", leadId], queryFn: () => api("/super/leads?kind=SALES").then((r: any) => r.leads.find((x: any) => x.id === leadId) || null), enabled: !!leadId });
  useEffect(() => { if (params.get("new") || (leadId && lq.data)) setOpen(true); }, [params, leadId, lq.data]);
  const q = useQuery({ queryKey: ["super-companies", month], queryFn: () => api(`/super/companies?month=${month}`) });
  return (
    <Shell roles={["SUPER_ADMIN"]} title="Companies" actions={<><MonthPicker value={month} onChange={setMonth} />
      <Button variant="primary" onClick={() => setOpen(true)}><Building2 className="h-4 w-4" aria-hidden />New company</Button></>}>
      <NewCompany open={open} lead={lq.data || undefined} onClose={() => setOpen(false)} onCreated={() => { qc.invalidateQueries({ queryKey: ["super-companies"] }); qc.invalidateQueries({ queryKey: ["leads"] }); }} />
      {!q.data ? <Spinner /> : (
        <Card className="overflow-x-auto">
          <table className="w-full text-sm"><thead><tr className="border-b bg-slate-950/50 text-left text-xs text-slate-500">
            <th className="p-2.5">Company</th><th>Status</th><th>Plan</th><th className="text-right">Assessments</th><th className="text-right">Attempts · {q.data.month}</th><th className="text-right">People</th><th className="p-2.5 text-right">Billable (before GST)</th></tr></thead>
            <tbody>{q.data.companies.length === 0 ? <tr><td colSpan={7} className="p-8 text-center text-slate-500">No companies yet. Press New company to onboard the first one.</td></tr> : q.data.companies.map((c: any) => (
              <tr key={c.id} className="border-b border-slate-900 hover:bg-slate-950/60">
                <td className="p-2.5"><Link href={`/super/companies/${c.id}`} className="font-medium text-teal-200 underline">{c.name}</Link><div className="text-xs text-slate-500">{c.contact_email || "no billing email"} · {c.admins} staff</div></td>
                <td><Badge tone={c.status === "ACTIVE" ? "teal" : "red"}>{c.status === "ACTIVE" ? "Active" : "Suspended"}</Badge></td>
                <td><div className="font-medium">{MODEL_LABEL[c.plan.model]}</div><div className="max-w-xs text-xs text-slate-500">{planSummary(c.plan)}</div></td>
                <td className="text-right tabular-nums">{c.assessments}</td><td className="text-right tabular-nums">{c.usage.attempts}</td><td className="text-right tabular-nums">{c.usage.candidates}</td>
                <td className="p-2.5 text-right font-medium tabular-nums">{inr(c.estimate.subtotal)}</td></tr>))}</tbody></table>
        </Card>)}
    </Shell>
  );
}

export default function Page() { return <Suspense fallback={<Spinner />}><Companies /></Suspense>; }
