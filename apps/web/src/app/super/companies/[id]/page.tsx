"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FileText, KeyRound, PauseCircle, PlayCircle, Trash2, UserPlus } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, ApiError, inr, when } from "@/lib/api";
import { BillBreakdown, INVOICE_TONE, MODEL_LABEL, MonthPicker, Plan, PlanEditor, planSummary, thisMonth } from "@/components/billing";
import { Credentials } from "@/components/credentials";
import { Shell } from "@/components/shell";
import { Alert, Badge, Button, Card, Dialog, Field, inputCls, Spinner, Tabs, Stagger, Stat } from "@/components/ui";

type Tab = "usage" | "plan" | "people" | "invoices" | "details";

export default function Company() {
  const { id } = useParams<{ id: string }>();
  const [month, setMonth] = useState(thisMonth());
  const [tab, setTab] = useState<Tab>("usage");
  const [msg, setMsg] = useState<string | null>(null); const [err, setErr] = useState<string | null>(null);
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["super-company", id, month], queryFn: () => api(`/super/companies/${id}?month=${month}`) });
  const refresh = () => { qc.invalidateQueries({ queryKey: ["super-company", id] }); qc.invalidateQueries({ queryKey: ["super-companies"] }); };
  const act = async (fn: () => Promise<any>, ok: string) => { setErr(null); setMsg(null); try { await fn(); setMsg(ok); refresh(); } catch (x) { setErr((x as ApiError).message); } };
  const c = q.data;
  if (!c) return <Shell roles={["SUPER_ADMIN"]} title="Company"><Spinner /></Shell>;
  const suspended = c.status === "SUSPENDED";
  return (
    <Shell roles={["SUPER_ADMIN"]} title={c.name} actions={<>
      <Badge tone={suspended ? "red" : "teal"}>{suspended ? "Suspended" : "Active"}</Badge>
      {!c.is_platform && (suspended
        ? <Button onClick={() => act(() => api(`/super/companies/${id}`, { method: "PATCH", body: { status: "ACTIVE" } }), "Access restored. The company's staff can sign in again.")}><PlayCircle className="h-4 w-4" aria-hidden />Restore access</Button>
        : <Button variant="danger" onClick={() => { if (confirm(`Suspend ${c.name}? Their staff are signed out at once and cannot sign in; candidates cannot start new attempts.`)) act(() => api(`/super/companies/${id}`, { method: "PATCH", body: { status: "SUSPENDED" } }), "Suspended. Their staff have been signed out."); }}><PauseCircle className="h-4 w-4" aria-hidden />Suspend</Button>)}
      {!c.is_platform && <RemoveCompany id={id} name={c.name} />}</>}>
      <p className="-mt-4 mb-4 text-sm text-slate-400"><Link href="/super/companies" className="text-teal-200 underline">Companies</Link> · {MODEL_LABEL[c.plan.model]}: {planSummary(c.plan)}
        {c.plan.model === "own_key" && <> · {c.own_ai?.connected ? <span className="text-teal-200">own AI key connected ({c.own_ai.key_hint}, {c.own_ai.model})</span> : <span className="text-amber-300">own AI key not connected yet: their admin adds it under AI &amp; Cost</span>}</>}</p>
      {msg && <Alert tone="ok" className="mb-3">{msg}</Alert>}
      {err && <Alert tone="error" className="mb-3">{err}</Alert>}
      <Tabs label="Company sections" value={tab} onChange={setTab} tabs={[{ id: "usage", label: "Usage & bill" }, { id: "plan", label: "Plan" }, { id: "people", label: `People (${c.staff.length})` },
        { id: "invoices", label: `Invoices (${c.invoices.length})` }, { id: "details", label: "Details" }]} />
      <div className="mt-4">
        {tab === "usage" && <Usage c={c} month={month} setMonth={setMonth} onInvoice={(inv: any) => { setTab("invoices"); setMsg(`Draft invoice ${inv.number} prepared for ${inv.period}. Check it, then issue it.`); refresh(); }} onErr={setErr} />}
        {tab === "plan" && <PlanTab c={c} onSaved={() => { setMsg("Plan saved. It applies to every month not yet invoiced."); refresh(); }} onErr={setErr} />}
        {tab === "people" && <People c={c} onChange={refresh} onErr={setErr} />}
        {tab === "invoices" && <Invoices c={c} act={act} />}
        {tab === "details" && <Details c={c} onSaved={() => { setMsg("Details saved."); refresh(); }} onErr={setErr} />}
      </div>
    </Shell>
  );
}

function Usage({ c, month, setMonth, onInvoice, onErr }: any) {
  const u = c.usage;
  const [busy, setBusy] = useState(false);
  const invoiced = c.invoices.find((i: any) => i.period === u.month && ["ISSUED", "PAID"].includes(i.status));
  const gen = async () => { setBusy(true); try { onInvoice(await api(`/super/companies/${c.id}/invoices`, { body: { month: u.month } })); } catch (x) { onErr((x as ApiError).message); } finally { setBusy(false); } };
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3"><MonthPicker value={month} onChange={setMonth} />
        {invoiced ? <span className="text-sm text-slate-400">Invoiced as <Link className="font-mono text-teal-200 underline" href={`/invoice/${invoiced.id}`}>{invoiced.number}</Link></span>
          : <Button variant="primary" busy={busy} onClick={gen}><FileText className="h-4 w-4" aria-hidden />Prepare invoice for {u.month}</Button>}</div>
      <Stagger className="grid grid-cols-2 gap-3 md:grid-cols-5">{[["Attempts started", u.attempts], ["People", u.candidates], ["Completed", u.completed], ["Invited, not started", u.waiting_to_start],
        ["AI cost (metered)", inr(u.ai_cost)]].map(([k, v]) => (
        <Stat key={k as string} label={k as string} value={v as any} />))}</Stagger>
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_380px]">
        <Card className="overflow-x-auto">
          <div className="border-b px-4 py-3 text-sm font-semibold text-slate-50">By assessment · {u.month}</div>
          <table className="w-full text-sm"><thead><tr className="border-b bg-slate-950/50 text-left text-xs text-slate-500"><th className="p-2.5">Assessment</th><th className="text-right">Attempts</th><th className="text-right">People</th><th className="text-right">Completed</th><th className="text-right">Tokens</th><th className="p-2.5 text-right">AI cost</th></tr></thead>
            <tbody>{u.by_assessment.length === 0 ? <tr><td colSpan={6} className="p-6 text-center text-slate-500">No attempts started in {u.month}.</td></tr> : u.by_assessment.map((a: any) => (
              <tr key={a.assessment_id} className="border-b border-slate-900"><td className="p-2.5">{a.title}</td><td className="text-right tabular-nums">{a.attempts}</td><td className="text-right tabular-nums">{a.candidates}</td>
                <td className="text-right tabular-nums">{a.completed}</td><td className="text-right tabular-nums">{a.tokens.toLocaleString("en-IN")}</td><td className="p-2.5 text-right tabular-nums">{inr(a.ai_cost)}</td></tr>))}</tbody></table>
          <p className="px-4 py-2 text-xs text-slate-500">{u.definition}</p>
        </Card>
        <BillBreakdown estimate={c.estimate} title={`Bill for ${u.month} at the current plan`} />
      </div>
    </div>
  );
}

function PlanTab({ c, onSaved, onErr }: any) {
  const [plan, setPlan] = useState<Plan>(c.plan);
  const [busy, setBusy] = useState(false);
  useEffect(() => setPlan(c.plan), [c.plan]);
  const save = async () => { setBusy(true); try { await api(`/super/companies/${c.id}`, { method: "PATCH", body: { plan } }); onSaved(); } catch (x) { onErr((x as ApiError).message); } finally { setBusy(false); } };
  return <Card className="p-5"><PlanEditor plan={plan} onChange={setPlan} /><div className="mt-4 flex justify-end"><Button variant="primary" busy={busy} onClick={save}>Save plan</Button></div></Card>;
}

function People({ c, onChange, onErr }: any) {
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ name: "", email: "", role: "ADMIN", send_email: false });
  const [made, setMade] = useState<any>(null); const [busy, setBusy] = useState(false);
  const add = async (e: React.FormEvent) => { e.preventDefault(); setBusy(true); try { setMade(await api(`/super/companies/${c.id}/staff`, { body: f })); onChange(); } catch (x) { onErr((x as ApiError).message); setOpen(false); } finally { setBusy(false); } };
  const reset = async (u: any) => { if (!confirm(`Issue a new temporary password for ${u.email}? They are signed out everywhere.`)) return; try { setMade(await api(`/super/users/${u.id}/reset-password`, { body: {} })); setOpen(true); onChange(); } catch (x) { onErr((x as ApiError).message); } };
  const close = () => { setOpen(false); setMade(null); setF({ name: "", email: "", role: "ADMIN", send_email: false }); };
  return (
    <Card className="overflow-x-auto">
      <div className="flex items-center justify-between border-b px-4 py-3"><span className="text-sm font-semibold text-slate-50">Company staff</span>
        <Button size="sm" variant="primary" onClick={() => setOpen(true)}><UserPlus className="h-3.5 w-3.5" aria-hidden />Add admin or evaluator</Button></div>
      <table className="w-full text-sm"><thead><tr className="border-b bg-slate-950/50 text-left text-xs text-slate-500"><th className="p-2.5">Name</th><th>Email</th><th>Role</th><th>Password</th><th /></tr></thead>
        <tbody>{c.staff.map((u: any) => (
          <tr key={u.id} className="border-b border-slate-900"><td className="p-2.5 font-medium">{u.name}</td><td>{u.email}</td><td>{u.role === "ADMIN" ? "Admin" : "Evaluator"}</td>
            <td>{u.must_change_password ? <Badge tone="amber">Temporary, not yet changed</Badge> : <Badge tone="teal">Set by user</Badge>}</td>
            <td className="p-2.5 text-right"><Button size="sm" onClick={() => reset(u)}><KeyRound className="h-3.5 w-3.5" aria-hidden />New temporary password</Button></td></tr>))}</tbody></table>
      <Dialog open={open} onClose={close} title={made ? "Login details" : "Add a company user"}>
        {made ? <Credentials c={made} onDone={close} /> : (
          <form onSubmit={add} className="space-y-3">
            <Field label="Name"><input className={inputCls} required minLength={2} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
            <Field label="Email"><input className={inputCls} required type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
            <Field label="Role"><select className={inputCls} value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}><option value="ADMIN">Admin: full access to the company's HexaIQ</option><option value="EVALUATOR">Evaluator: results only</option></select></Field>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="h-4 w-4 accent-teal-700" checked={f.send_email} onChange={(e) => setF({ ...f, send_email: e.target.checked })} />Email the login details</label>
            <div className="flex justify-end gap-2"><Button type="button" onClick={close}>Cancel</Button><Button variant="primary" type="submit" busy={busy}>Create login</Button></div>
          </form>)}
      </Dialog>
    </Card>
  );
}

function Invoices({ c, act }: any) {
  return (
    <Card className="overflow-x-auto">
      <table className="w-full text-sm"><thead><tr className="border-b bg-slate-950/50 text-left text-xs text-slate-500"><th className="p-2.5">Invoice</th><th>Month</th><th>Status</th><th>Issued</th><th>Due</th><th className="text-right">Total</th><th className="p-2.5" /></tr></thead>
        <tbody>{c.invoices.length === 0 ? <tr><td colSpan={7} className="p-6 text-center text-slate-500">No invoices yet. Prepare one from Usage & bill.</td></tr> : c.invoices.map((i: any) => (
          <tr key={i.id} className="border-b border-slate-900"><td className="p-2.5"><Link className="font-mono text-xs text-teal-200 underline" href={`/invoice/${i.id}`}>{i.number}</Link></td><td>{i.period}</td>
            <td><Badge tone={INVOICE_TONE[i.status]}>{i.status}</Badge>{i.payment_ref && <div className="text-xs text-slate-500">Ref {i.payment_ref}</div>}</td>
            <td className="text-xs">{i.issued_at ? when(i.issued_at) : "—"}</td><td className="text-xs">{i.due_at ? when(i.due_at) : "—"}</td><td className="text-right font-medium tabular-nums">{inr(i.total)}</td>
            <td className="space-x-1 p-2.5 text-right whitespace-nowrap">
              {i.status === "DRAFT" && <Button size="sm" variant="primary" onClick={() => act(() => api(`/super/invoices/${i.id}/issue`, { body: {} }), `${i.number} issued. The company can now see it.`)}>Issue</Button>}
              {i.status === "ISSUED" && <Button size="sm" variant="primary" onClick={() => { const ref = prompt("Payment reference (UTR / cheque no.), optional") ?? undefined; act(() => api(`/super/invoices/${i.id}/paid`, { body: { payment_ref: ref || null } }), `${i.number} marked paid.`); }}>Mark paid</Button>}
              {["DRAFT", "ISSUED"].includes(i.status) && <Button size="sm" onClick={() => { if (confirm(`Void ${i.number}?`)) act(() => api(`/super/invoices/${i.id}/void`, { body: {} }), `${i.number} voided.`); }}>Void</Button>}</td></tr>))}</tbody></table>
    </Card>
  );
}

function Details({ c, onSaved, onErr }: any) {
  const [f, setF] = useState({ name: c.name, contact_name: c.contact_name || "", contact_email: c.contact_email || "", gstin: c.gstin || "", billing_address: c.billing_address || "", notes: c.notes || "" });
  const [busy, setBusy] = useState(false);
  const save = async (e: React.FormEvent) => { e.preventDefault(); setBusy(true); try { await api(`/super/companies/${c.id}`, { method: "PATCH", body: f }); onSaved(); } catch (x) { onErr((x as ApiError).message); } finally { setBusy(false); } };
  const inp = (k: keyof typeof f, label: string, type = "text") => <Field label={label}><input className={inputCls} type={type} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} /></Field>;
  return (
    <Card className="max-w-3xl p-5"><form onSubmit={save} className="grid gap-3 sm:grid-cols-2">
      {inp("name", "Company name")}{inp("gstin", "GSTIN")}{inp("contact_name", "Billing contact")}{inp("contact_email", "Billing email", "email")}
      <div className="sm:col-span-2"><Field label="Billing address"><textarea className={inputCls} rows={2} value={f.billing_address} onChange={(e) => setF({ ...f, billing_address: e.target.value })} /></Field></div>
      <div className="sm:col-span-2"><Field label="Internal notes" hint="Only visible to HexaIQ"><textarea className={inputCls} rows={3} value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} /></Field></div>
      <div className="sm:col-span-2 flex justify-end"><Button variant="primary" type="submit" busy={busy}>Save details</Button></div>
    </form></Card>
  );
}

function RemoveCompany({ id, name }: { id: string; name: string }) {
  const router = useRouter(); const qc = useQueryClient();
  const [open, setOpen] = useState(false); const [typed, setTyped] = useState(""); const [busy, setBusy] = useState(false); const [err, setErr] = useState<string | null>(null);
  const remove = async () => {
    setBusy(true); setErr(null);
    try { await api(`/super/companies/${id}`, { method: "DELETE", body: { confirm_name: typed } }); qc.invalidateQueries({ queryKey: ["super-companies"] }); router.replace("/super/companies"); }
    catch (x) { setErr((x as ApiError).message); setBusy(false); }
  };
  return (<>
    <Button variant="danger" onClick={() => { setTyped(""); setErr(null); setOpen(true); }}><Trash2 className="h-4 w-4" aria-hidden />Remove</Button>
    <Dialog open={open} onClose={() => setOpen(false)} title={`Remove ${name}?`}>
      <div className="space-y-3 text-sm">
        <p>This deletes the company with its staff accounts, assessments, candidates&apos; attempts and scores, the problems it wrote, and its unpaid invoices. It cannot be undone.</p>
        <p className="text-slate-400">To stop access but keep the records, use Suspend instead. Companies with paid invoices can only be suspended.</p>
        <Field label={`Type ${name} to confirm`}><input className={inputCls} value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" /></Field>
        {err && <Alert tone="error">{err}</Alert>}
        <div className="flex justify-end gap-2"><Button onClick={() => setOpen(false)}>Cancel</Button>
          <Button variant="danger" busy={busy} disabled={typed.trim().toLowerCase() !== name.toLowerCase()} reason="Type the company name first" onClick={remove}>Remove company</Button></div>
      </div>
    </Dialog>
  </>);
}
