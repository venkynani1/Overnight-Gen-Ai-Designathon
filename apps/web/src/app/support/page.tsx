"use client";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { api, ApiError, when } from "@/lib/api";
import { Shell, useMe } from "@/components/shell";
import { Alert, Badge, Button, Card, Field, Spinner, inputCls, toast } from "@/components/ui";

const ST: Record<string, string> = { NEW: "Received", CONTACTED: "In progress", RESOLVED: "Resolved" };

export default function Support() {
  const me = useMe();
  const q = useQuery({ queryKey: ["my-requests"], queryFn: () => api<any[]>("/support/my-requests") });
  const [kind, setKind] = useState("SUPPORT"); const [msg, setMsg] = useState(""); const [busy, setBusy] = useState(false); const [err, setErr] = useState<string | null>(null);
  const send = async () => {
    const u = me.data?.user; if (!u) return;
    setBusy(true); setErr(null);
    try { const r = await api("/contact", { body: { kind, name: u.display_name, email: u.email, company: me.data?.org?.name || "", message: msg, consent: true } }); toast(`Sent. Reference ${r.ref}.`); setMsg(""); q.refetch(); }
    catch (e) { setErr((e as ApiError).message); } finally { setBusy(false); }
  };
  return (
    <Shell roles={["ADMIN", "EVALUATOR"]} title="Help and support">
      <div className="grid gap-4 lg:grid-cols-[1.2fr_1fr]">
        <Card className="p-5">
          <h2 className="font-semibold text-slate-50">Ask the HexaIQ team</h2>
          <p className="mt-1 text-sm text-slate-400">We reply by email within one business day, within two business hours if HexaIQ is unavailable. Check the <Link className="underline" href="/status">status page</Link> first if something stopped working.</p>
          <div className="mt-4 space-y-3">
            <Field label="Topic"><select className={inputCls} value={kind} onChange={(e) => setKind(e.target.value)}><option value="SUPPORT">Something is not working or a question</option><option value="SALES">Plan, pricing or more attempts</option><option value="PRIVACY">Data and privacy</option></select></Field>
            <Field label="Message" hint="Include the assessment name or a candidate's email if it is about them."><textarea className={inputCls} rows={6} maxLength={4000} value={msg} onChange={(e) => setMsg(e.target.value)} /></Field>
            {err && <Alert tone="error">{err}</Alert>}
            <Button variant="primary" busy={busy} disabled={msg.trim().length < 10} reason="Write at least a sentence" onClick={send}>Send to HexaIQ</Button>
          </div>
        </Card>
        <Card className="overflow-x-auto">
          <div className="border-b px-4 py-3 text-sm font-semibold text-slate-50">Your company&apos;s requests</div>
          {!q.data ? <Spinner /> : q.data.length === 0 ? <p className="p-4 text-sm text-slate-400">No requests yet.</p> : (
            <ul className="divide-y divide-slate-800">{q.data.map((r) => (
              <li key={r.ref} className="px-4 py-3 text-sm"><div className="flex items-center justify-between gap-2"><span className="font-mono text-xs">{r.ref}</span><Badge tone={r.status === "RESOLVED" ? "teal" : r.status === "NEW" ? "amber" : "blue"}>{ST[r.status] || r.status}</Badge></div>
                <div className="mt-1 line-clamp-2 text-slate-300">{r.message}</div><div className="mt-1 text-xs text-slate-400">{r.kind_label} · {when(r.created_at)}</div></li>))}</ul>)}
        </Card>
      </div>
    </Shell>
  );
}
