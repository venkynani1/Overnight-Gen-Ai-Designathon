"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Download, Send, Upload } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { api, ApiError, when } from "@/lib/api";
import { EmailTemplates } from "@/components/email-templates";
import { Shell, StatusBadge } from "@/components/shell";
import { Alert, Badge, Button, Card, Field, inputCls, Spinner, Tabs, NumInput } from "@/components/ui";

const EMAIL_TONE: Record<string, string> = { SENT: "teal", FAILED: "red", NOT_CONFIGURED: "amber", NOT_SENT: "slate" };
const EMAIL_LABEL: Record<string, string> = { SENT: "email sent", FAILED: "email failed", NOT_CONFIGURED: "email not configured", NOT_SENT: "not emailed" };
const EMAIL_RE = /^[^\s@,;]+@[^\s@,;]+\.[^\s@,;]+$/;

function parseCsv(text: string) {
  const rows = text.replace(/\r/g, "").split("\n").map((l) => l.trim()).filter(Boolean)
    .map((l) => (l.match(/("([^"]|"")*"|[^,;\t]+)/g) || []).map((c) => c.replace(/^"|"$/g, "").replace(/""/g, '"').trim()));
  if (rows.length && rows[0].some((c) => /^e-?mail$/i.test(c))) {
    const h = rows.shift()!.map((c) => c.toLowerCase());
    const ei = h.findIndex((c) => /mail/.test(c)), ni = h.findIndex((c) => /name/.test(c));
    return rows.map((r) => ({ name: ni >= 0 ? r[ni] || "" : "", email: (r[ei] || "").toLowerCase() }));
  }
  return rows.map((r) => { const email = (r.find((c) => c.includes("@")) || "").toLowerCase(); return { email, name: r.filter((c) => c.toLowerCase() !== email).join(" ") }; });
}
const toLocal = (iso?: string | null) => { if (!iso) return ""; const d = new Date(iso); return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16); };

function Invite({ aid }: { aid: string }) {
  const qc = useQueryClient();
  const as = useQuery({ queryKey: ["assessments"], queryFn: () => api<any[]>("/assessments") });
  const inv = useQuery({ queryKey: ["invitations", aid], queryFn: () => api(`/assessments/${aid}/invitations`), enabled: !!aid });
  const tp = useQuery({ queryKey: ["email-templates"], queryFn: () => api("/email-templates") });
  const a = (as.data || []).find((x) => x.id === aid);
  const [deadline, setDeadline] = useState(""); const [valid, setValid] = useState(72);
  const [text, setText] = useState(""); const [send, setSend] = useState(true); const [template, setTemplate] = useState("");
  const [busy, setBusy] = useState(false); const [err, setErr] = useState<string | null>(null); const [sent, setSent] = useState<any[] | null>(null); const [msg, setMsg] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  useEffect(() => { if (a) { setDeadline(toLocal(a.deadline_at)); setValid(a.invite_valid_hours || 72); } }, [a?.id]); // eslint-disable-line
  const people = parseCsv(text);
  const good = people.filter((p) => EMAIL_RE.test(p.email));
  const bad = people.filter((p) => !EMAIL_RE.test(p.email));
  const provider = inv.data?.provider;
  const refresh = () => { qc.invalidateQueries({ queryKey: ["invitations", aid] }); qc.invalidateQueries({ queryKey: ["assessments"] }); };
  const csvTemplate = () => {
    const url = URL.createObjectURL(new Blob(["name,email\nPriya Sharma,priya.sharma@example.com\nArun Kumar,arun.kumar@example.com\n"], { type: "text/csv" }));
    const l = document.createElement("a"); l.href = url; l.download = "hexaiq-candidates-template.csv"; l.click(); URL.revokeObjectURL(url);
  };
  const go = async () => {
    setBusy(true); setErr(null); setSent(null);
    try {
      await api(`/assessments/${aid}`, { method: "PATCH", body: { deadline_at: deadline ? new Date(deadline).toISOString() : "", invite_valid_hours: valid } });
      const r = await api(`/assessments/${aid}/candidates`, { body: { candidates: good, send_email: send && !!provider?.ready, template_id: template || null } });
      setSent(r.sessions); setText(""); refresh();
    } catch (e) { setErr((e as ApiError).message); } finally { setBusy(false); }
  };
  const resend = async (id: string) => {
    try { const r = await api(`/invitations/${id}/resend`, { body: {} }); navigator.clipboard?.writeText(r.join_url); setMsg(r.email_status === "SENT" ? "A new link was emailed (and copied to your clipboard). The old link no longer works." : "A new link was copied to your clipboard. The old link no longer works."); refresh(); }
    catch (e) { setMsg((e as ApiError).message); }
  };
  if (!a) return <Spinner />;
  return (
    <div className="space-y-4">
      {provider && (provider.ready ? <Alert tone="ok">Invitation emails are sent from {provider.from}.</Alert> : <Alert tone="warn" title="Email is not configured">{provider.reason} You can still invite candidates and copy their links.</Alert>)}
      <div className="grid gap-4 lg:grid-cols-5">
        <Card className="space-y-4 p-5 lg:col-span-3">
          <h2 className="text-base font-semibold">Invite candidates</h2>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" onClick={csvTemplate}><Download className="h-3.5 w-3.5" aria-hidden />Download CSV template</Button>
            <input ref={fileRef} type="file" accept=".csv,.txt" className="hidden" onChange={async (e) => { const x = e.target.files?.[0]; e.target.value = ""; if (!x) return; const body = await x.text(); setText((t) => (t ? t + "\n" : "") + body); }} />
            <Button size="sm" variant="primary" onClick={() => fileRef.current?.click()}><Upload className="h-3.5 w-3.5" aria-hidden />Upload CSV (name, email)</Button>
          </div>
          <Field label="Or paste candidates" hint="One per line: name, email"><textarea className={inputCls} rows={4} value={text} onChange={(e) => setText(e.target.value)} placeholder={"Priya Sharma, priya@example.com"} /></Field>
          {people.length > 0 && (
            <div className="max-h-56 overflow-auto rounded-md border border-slate-800"><table className="w-full text-sm"><thead><tr className="border-b bg-slate-950/50 text-left text-xs text-slate-500"><th className="px-2 py-1.5">Name</th><th>Email</th><th /></tr></thead>
              <tbody>{people.map((p, i) => <tr key={i} className="border-b border-slate-900"><td className="px-2 py-1">{p.name || <span className="text-slate-500">(from email)</span>}</td><td>{p.email || "—"}</td><td className="pr-2 text-right">{EMAIL_RE.test(p.email) ? <Badge tone="teal">ok</Badge> : <Badge tone="red">invalid email</Badge>}</td></tr>)}</tbody></table></div>)}
          {bad.length > 0 && <p className="text-xs text-red-300">{bad.length} row(s) will be skipped because the email is not valid.</p>}
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Complete by (deadline)" hint="Optional. Shown in the email."><input className={inputCls} type="datetime-local" value={deadline} onChange={(e) => setDeadline(e.target.value)} /></Field>
            <Field label="Link valid for (hours)" hint="Each link works once."><NumInput className={inputCls} type="number" min={1} max={1440} value={valid} onChange={(e) => setValid(+e.target.value)} /></Field>
          </div>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="h-4 w-4 accent-teal-700" checked={send && !!provider?.ready} disabled={!provider?.ready} onChange={(e) => setSend(e.target.checked)} />Email each candidate their invitation</label>
          {send && provider?.ready && <Field label="Email template"><select className={inputCls} value={template} onChange={(e) => setTemplate(e.target.value)}><option value="">Default invitation</option>{(tp.data?.templates || []).filter((t: any) => !t.is_default).map((t: any) => <option key={t.id} value={t.id}>{t.name}</option>)}</select></Field>}
          {err && <Alert tone="error">{err}</Alert>}
          <Button variant="primary" busy={busy} disabled={!good.length || a.archived} reason={a.archived ? "This assessment is archived" : "Add at least one valid email"} onClick={go}><Send className="h-4 w-4" aria-hidden />{send && provider?.ready ? `Send ${good.length} invitation(s)` : `Create ${good.length} invitation link(s)`}</Button>
          {sent && (
            <Alert tone="ok" title={`${sent.length} invitation(s) created`}>
              <ul className="mt-1 space-y-1.5">{sent.map((s: any) => (
                <li key={s.session_id} className="text-xs"><span className="font-medium">{s.email}</span>{s.attempt > 1 && !s.reused_unfinished_attempt && <span className="ml-1 font-medium text-teal-200">· Attempt {s.attempt}</span>}{s.reused_unfinished_attempt && <span className="ml-1 text-slate-400">· new link for their unfinished attempt</span>} <Badge tone={EMAIL_TONE[s.email_status]}>{EMAIL_LABEL[s.email_status]}</Badge>{s.email_error && <span className="text-red-300"> {s.email_error}</span>}
                  <button className="ml-2 inline-flex items-center gap-1 underline" onClick={() => { navigator.clipboard?.writeText(s.join_url); setMsg("Link copied."); }}><Copy className="h-3 w-3" aria-hidden />copy link</button>
                  <div className="break-all font-mono text-[11px] text-slate-400" data-testid="join-url">{s.join_url}</div></li>))}</ul>
              <p className="mt-1 text-xs">Inviting someone again gives them a new attempt once their earlier attempt has finished (earlier results are kept). If they have not finished, they get a fresh link to the same attempt.</p>
            </Alert>)}
        </Card>
        <Card className="p-5 lg:col-span-2 text-sm">
          <h2 className="mb-2 text-base font-semibold">{a.title}</h2>
          <dl className="grid grid-cols-2 gap-y-1"><dt className="text-slate-500">Problem</dt><dd>{a.challenge}</dd><dt className="text-slate-500">Duration</dt><dd>{Math.round(a.time_limit_s / 60)} min</dd>
            <dt className="text-slate-500">Prompts</dt><dd>{a.prompt_limit}</dd><dt className="text-slate-500">Deadline</dt><dd>{a.deadline_at ? when(a.deadline_at) : "none"}</dd><dt className="text-slate-500">Link validity</dt><dd>{a.invite_valid_hours} h</dd></dl>
        </Card>
      </div>
      {msg && <Alert tone="info">{msg}</Alert>}
      <Card className="p-5">
        <h2 className="mb-3 text-base font-semibold">Invited candidates ({inv.data?.invitations?.length ?? 0})</h2>
        {!inv.data ? <Spinner /> : inv.data.invitations.length === 0 ? <p className="text-sm text-slate-500">Nobody invited yet.</p> : (
          <div className="overflow-x-auto"><table className="w-full text-sm"><thead><tr className="border-b text-left text-xs text-slate-500"><th className="py-2">Candidate</th><th>Email</th><th>Status</th><th><span className="sr-only">Actions</span></th></tr></thead>
            <tbody>{inv.data.invitations.map((i: any) => (
              <tr key={i.id} className="border-b border-slate-900"><td className="py-2"><div className="font-medium">{i.name}</div><div className="text-xs text-slate-500">{i.email}</div></td>
                <td><Badge tone={EMAIL_TONE[i.email_status]}>{EMAIL_LABEL[i.email_status]}</Badge>{i.sent_at && <div className="text-xs text-slate-500">{when(i.sent_at)}</div>}{i.error && <div className="max-w-xs text-xs text-red-300">{i.error}</div>}</td>
                <td><StatusBadge s={i.participation} /></td>
                <td className="text-right">{i.participation === "READY" && <Button size="sm" onClick={() => resend(i.id)}>{provider?.ready ? "Resend (new link)" : "New link"}</Button>}</td></tr>))}</tbody></table></div>)}
      </Card>
    </div>
  );
}

function Page() {
  const params = useSearchParams();
  const as = useQuery({ queryKey: ["assessments"], queryFn: () => api<any[]>("/assessments") });
  const list = (as.data || []).filter((a) => !a.is_synthetic && !a.archived);
  const [aid, setAid] = useState(params.get("a") || "");
  const [tab, setTab] = useState<"invite" | "template">(params.get("tab") === "template" ? "template" : "invite");
  useEffect(() => { if (!aid && list.length) setAid(list[0].id); }, [list.length]); // eslint-disable-line
  return (
    <Shell roles={["ADMIN"]} title="Invitations">
      <div className="mb-4"><Tabs label="Invitations" value={tab} onChange={setTab} tabs={[{ id: "invite", label: "Invite candidates" }, { id: "template", label: "Email template" }]} /></div>
      {tab === "template" ? <EmailTemplates /> : as.isLoading ? <Spinner /> : !list.length ? <Card className="p-8 text-center text-sm text-slate-500">Create an assessment first.</Card> : (<>
        <div className="mb-4 max-w-md"><Field label="Assessment"><select className={inputCls} value={aid} onChange={(e) => setAid(e.target.value)}>{list.map((a) => <option key={a.id} value={a.id}>{a.title}</option>)}</select></Field></div>
        {aid && <Invite key={aid} aid={aid} />}
      </>)}
    </Shell>
  );
}

export default function Invitations() { return <Suspense><Page /></Suspense>; }
