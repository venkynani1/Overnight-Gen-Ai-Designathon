"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { Shell } from "@/components/shell";
import { Alert, Badge, Button, Card, Field, inputCls, Spinner } from "@/components/ui";

const EMPTY = { id: "", name: "", subject: "", body: "", support_contact: "", footer: "", is_default: false };

export default function Emails() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["email-templates"], queryFn: () => api("/email-templates") });
  const [t, setT] = useState<any>(null); const [pv, setPv] = useState<any>(null); const [msg, setMsg] = useState<{ tone: "ok" | "error"; text: string } | null>(null);
  useEffect(() => { if (q.data && !t) setT(q.data.templates[0]); }, [q.data, t]);
  useEffect(() => {
    if (!t || t.body.length < 10 || t.subject.length < 3 || t.name.length < 2) return;
    const h = setTimeout(() => api("/email-templates/preview", { body: t }).then(setPv).catch(() => {}), 400);
    return () => clearTimeout(h);
  }, [t]);
  if (!q.data || !t) return <Shell roles={["ADMIN"]} title="Email templates"><Spinner /></Shell>;
  const save = async () => {
    try { const r = t.id ? await api(`/email-templates/${t.id}`, { method: "PUT", body: t }) : await api("/email-templates", { body: t }); setT(r); qc.invalidateQueries({ queryKey: ["email-templates"] }); setMsg({ tone: "ok", text: "Template saved." }); }
    catch (e) { setMsg({ tone: "error", text: (e as ApiError).message }); }
  };
  const remove = async () => { try { await api(`/email-templates/${t.id}`, { method: "DELETE" }); setT(null); qc.invalidateQueries({ queryKey: ["email-templates"] }); } catch (e) { setMsg({ tone: "error", text: (e as ApiError).message }); } };
  const insert = (p: string) => setT({ ...t, body: `${t.body}{{${p}}}` });
  return (
    <Shell roles={["ADMIN"]} title="Email templates" actions={<><Button onClick={() => { setT({ ...EMPTY, body: q.data.templates[0].body, subject: q.data.templates[0].subject, footer: q.data.templates[0].footer, name: "New template" }); setMsg(null); }}>New template</Button><Button variant="primary" onClick={save}>Save template</Button></>}>
      {!q.data.provider.ready ? <Alert tone="warn" className="mb-4" title="Email sending is not configured">{q.data.provider.reason} Templates can still be edited and previewed.</Alert>
        : <Alert tone="ok" className="mb-4">Invitations are sent from {q.data.provider.from} ({q.data.provider.provider}).</Alert>}
      {msg && <Alert tone={msg.tone} className="mb-4">{msg.text}</Alert>}
      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="space-y-4 p-5">
          <Field label="Template"><select className={inputCls} value={t.id} onChange={(e) => { setT(q.data.templates.find((x: any) => x.id === e.target.value) || t); setMsg(null); }}>{!t.id && <option value="">(unsaved) {t.name}</option>}{q.data.templates.map((x: any) => <option key={x.id} value={x.id}>{x.name}{x.is_default ? " — default" : ""}</option>)}</select></Field>
          <Field label="Template name"><input className={inputCls} value={t.name} onChange={(e) => setT({ ...t, name: e.target.value })} /></Field>
          <Field label="Subject"><input className={inputCls} value={t.subject} onChange={(e) => setT({ ...t, subject: e.target.value })} /></Field>
          <Field label="Body" hint="Greeting, instructions, duration, deadline and the link. Blank lines start a new paragraph."><textarea className={inputCls + " font-mono text-xs"} rows={16} value={t.body} onChange={(e) => setT({ ...t, body: e.target.value })} /></Field>
          <div><div className="mb-1 text-xs font-medium text-slate-600">Insert a placeholder</div><div className="flex flex-wrap gap-1.5">{q.data.placeholders.map((p: string) => <button key={p} type="button" onClick={() => insert(p)} className="rounded border border-slate-300 bg-slate-50 px-1.5 py-0.5 font-mono text-[11px] hover:bg-slate-100">{`{{${p}}}`}</button>)}</div></div>
          <Field label="Support contact"><input className={inputCls} value={t.support_contact} onChange={(e) => setT({ ...t, support_contact: e.target.value })} placeholder="talent-support@yourcompany.com" /></Field>
          <Field label="Footer (confidentiality notice)"><textarea className={inputCls} rows={3} value={t.footer} onChange={(e) => setT({ ...t, footer: e.target.value })} /></Field>
          {t.id && !t.is_default && <Button variant="ghost" className="!text-red-700" onClick={remove}>Delete this template</Button>}
        </Card>
        <div>
          <div className="mb-2 flex items-center gap-2 text-sm font-medium text-slate-700">Preview <Badge>sample candidate</Badge></div>
          {pv ? (<Card className="overflow-hidden">
            <div className="border-b border-slate-200 px-4 py-3 text-sm"><span className="text-slate-500">Subject: </span><span className="font-medium">{pv.subject}</span></div>
            {pv.unresolved_placeholders.length > 0 && <Alert tone="warn" className="m-3">Unknown placeholder(s) will be sent as written: {pv.unresolved_placeholders.map((p: string) => `{{${p}}}`).join(", ")}</Alert>}
            <iframe title="Email preview" sandbox="" srcDoc={pv.html} className="h-[640px] w-full bg-slate-100" />
          </Card>) : <Card className="p-6 text-sm text-slate-500">Fill in a name, subject and body to see the preview.</Card>}
        </div>
      </div>
    </Shell>
  );
}
