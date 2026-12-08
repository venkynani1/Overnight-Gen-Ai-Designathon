"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { api, ApiError, when } from "@/lib/api";
import { Shell } from "@/components/shell";
import { Alert, Badge, Button, Card, Field, Spinner, inputCls, toast } from "@/components/ui";

const ST: Record<string, string> = { NEW: "New", CONTACTED: "Contacted", DEMO: "Demo booked", PILOT: "Pilot running", WON: "Won", LOST: "Lost", RESOLVED: "Resolved" };
const TONE: Record<string, string> = { NEW: "amber", CONTACTED: "blue", DEMO: "violet", PILOT: "violet", WON: "teal", LOST: "slate", RESOLVED: "teal" };

export default function Leads() {
  const [kind, setKind] = useState(""); const [status, setStatus] = useState("");
  const qs = new URLSearchParams({ ...(kind ? { kind } : {}), ...(status ? { status } : {}) }).toString();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["leads", qs], queryFn: () => api(`/super/leads${qs ? `?${qs}` : ""}`) });
  const [sel, setSel] = useState<any>(null); const [note, setNote] = useState(""); const [err, setErr] = useState<string | null>(null);
  const patch = async (body: any) => { setErr(null); try { const r = await api(`/super/leads/${sel.id}`, { method: "PATCH", body }); setSel(r); setNote(""); q.refetch(); qc.invalidateQueries({ queryKey: ["leads", "new-count"] }); toast("Saved."); } catch (e) { setErr((e as ApiError).message); } };
  const c = q.data?.counts || {};
  const newCount = (k: string) => (c[k]?.NEW || 0);
  return (
    <Shell roles={["SUPER_ADMIN"]} title="Enquiries">
      <p className="mb-4 text-sm text-slate-400">Messages from the contact form. Sales enquiries move from New to Won; a won enquiry becomes a company account, where onboarding begins.</p>
      <div className="mb-4 flex flex-wrap gap-2">
        {[["", "All"], ["SALES", "Sales"], ["SUPPORT", "Support"], ["PARTNERSHIP", "Partnerships"], ["PRIVACY", "Privacy"]].map(([k, l]) => (
          <button key={k} onClick={() => { setKind(k); setStatus(""); }} aria-pressed={kind === k} className={`rounded-full border px-3 py-1.5 text-sm ${kind === k ? "border-teal-600 bg-teal-500/10 font-medium" : "border-slate-700"}`}>
            {l}{k && newCount(k) ? <span className="ml-1.5 rounded-full bg-amber-400/20 px-1.5 text-xs">{newCount(k)} new</span> : null}</button>))}
        <select aria-label="Filter by status" className={inputCls + " !w-auto"} value={status} onChange={(e) => setStatus(e.target.value)}><option value="">Any status</option>{Object.entries(ST).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
      </div>
      <div className="grid gap-4 lg:grid-cols-[1.1fr_1fr]">
        <Card className="overflow-x-auto">
          {!q.data ? <Spinner /> : q.data.leads.length === 0 ? <p className="p-4 text-sm text-slate-400">No enquiries yet. They arrive from the Contact page.</p> : (
            <table className="w-full text-sm"><thead><tr className="border-b text-left"><th className="p-2.5">Received</th><th>From</th><th>Topic</th><th className="pr-2.5">Status</th></tr></thead>
              <tbody>{q.data.leads.map((x: any) => (
                <tr key={x.id} onClick={() => setSel(x)} className={`cursor-pointer border-b border-slate-900 ${sel?.id === x.id ? "bg-teal-500/10" : ""}`}>
                  <td className="whitespace-nowrap p-2.5 text-xs">{when(x.created_at)}<span className="block font-mono text-slate-400">{x.ref}</span></td>
                  <td><button className="text-left font-medium underline-offset-2 hover:underline" onClick={() => setSel(x)}>{x.name}</button><span className="block text-xs text-slate-400">{x.company || x.email}{x.customer ? ` · customer: ${x.customer.name}` : ""}</span></td>
                  <td>{x.kind_label}</td><td className="pr-2.5"><Badge tone={TONE[x.status]}>{ST[x.status]}</Badge></td></tr>))}</tbody></table>)}
        </Card>
        <Card className="p-5">
          {!sel ? <p className="text-sm text-slate-400">Choose an enquiry to read it and move it forward.</p> : (<>
            <div className="flex items-start justify-between gap-3"><div><h2 className="text-lg font-semibold text-slate-50">{sel.name}</h2>
              <p className="text-sm text-slate-400"><a className="underline" href={`mailto:${sel.email}?subject=${encodeURIComponent(`HexaIQ ${sel.ref}`)}`}>{sel.email}</a>{sel.phone ? ` · ${sel.phone}` : ""}</p>
              <p className="text-sm text-slate-400">{[sel.company, sel.team_size && `${sel.team_size} hires a year`, sel.customer && `customer: ${sel.customer.name}`].filter(Boolean).join(" · ")}</p></div>
              <Badge tone={TONE[sel.status]}>{ST[sel.status]}</Badge></div>
            <p className="mt-4 whitespace-pre-wrap rounded-lg border border-slate-800 bg-slate-950 p-3 text-sm">{sel.message}</p>
            <div className="mt-4"><div className="mb-1.5 text-sm font-medium text-slate-300">Move to</div><div className="flex flex-wrap gap-1.5">{sel.statuses.map((s: string) => (
              <Button key={s} size="sm" variant={sel.status === s ? "primary" : "secondary"} onClick={() => patch({ status: s })}>{ST[s]}</Button>))}</div></div>
            {sel.kind === "SALES" && sel.status !== "WON" && <div className="mt-4 rounded-lg border border-teal-600/40 bg-teal-500/10 p-3 text-sm">Ready to onboard them?
              <Link className="ml-1 font-medium text-teal-200 underline" href={`/super/companies?lead=${sel.id}`}>Create their company account</Link> (prefilled from this enquiry; the enquiry is marked Won).</div>}
            <div className="mt-4"><Field label="Add a note"><textarea className={inputCls} rows={2} value={note} maxLength={2000} onChange={(e) => setNote(e.target.value)} placeholder="Call notes, next step, date of the demo…" /></Field>
              <Button size="sm" className="mt-2" disabled={!note.trim()} onClick={() => patch({ note })}>Save note</Button></div>
            {err && <Alert tone="error" className="mt-3">{err}</Alert>}
            {sel.notes.length > 0 && <ul className="mt-4 space-y-2 border-t border-slate-800 pt-3 text-sm">{[...sel.notes].reverse().map((n: any, i: number) => (
              <li key={i}><span className="text-xs text-slate-400">{when(n.at)} · {n.by}</span><div>{n.text}</div></li>))}</ul>}
          </>)}
        </Card>
      </div>
    </Shell>
  );
}
