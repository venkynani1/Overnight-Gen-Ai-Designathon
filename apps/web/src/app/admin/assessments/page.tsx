"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Archive, ChevronDown, Copy, Mail, Trash2, Upload } from "lucide-react";
import Link from "next/link";
import { useRef, useState } from "react";
import { api, ApiError, when } from "@/lib/api";
import { Shell, StatusBadge } from "@/components/shell";
import { Alert, Badge, Button, Card, Dialog, Field, inputCls, ModeBadge, Spinner } from "@/components/ui";

const PROMPT_PRESETS = [40, 45, 50];
const EMAIL_TONE: Record<string, string> = { SENT: "teal", FAILED: "red", NOT_CONFIGURED: "amber", NOT_SENT: "slate" };

// Module-level (stable identity) so typing inside a section never remounts its inputs.
function Section({ title, summary, open, onToggle, children }: { title: string; summary: string; open: boolean; onToggle: () => void; children: React.ReactNode }) {
  return (
    <div className="border-b border-slate-200 last:border-0">
      <button type="button" onClick={onToggle} aria-expanded={open} className="flex w-full items-center justify-between gap-3 px-5 py-3.5 text-left hover:bg-slate-50">
        <span><span className="block text-sm font-semibold text-slate-900">{title}</span><span className="block text-xs text-slate-500">{summary}</span></span>
        <ChevronDown className={clsx("h-4 w-4 shrink-0 text-slate-500 transition-transform", open && "rotate-180")} aria-hidden />
      </button>
      {open && <div className="space-y-4 px-5 pb-5 pt-1">{children}</div>}
    </div>
  );
}
const Toggle = ({ label, hint, checked, onChange, disabled }: { label: string; hint?: string; checked: boolean; onChange: (v: boolean) => void; disabled?: boolean }) => (
  <label className={clsx("flex items-start gap-2.5 text-sm", disabled && "opacity-50")}><input type="checkbox" className="mt-0.5 h-4 w-4 accent-teal-700" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
    <span><span className="font-medium text-slate-800">{label}</span>{hint && <span className="block text-xs text-slate-500">{hint}</span>}</span></label>
);

function parsePeople(text: string) {
  return text.split(/\n/).map((l) => l.trim()).filter(Boolean).map((l) => {
    const parts = l.split(/[,;\t]/).map((x) => x.trim()).filter(Boolean);
    const email = parts.find((p) => p.includes("@")) || "";
    return { email, name: parts.filter((p) => p !== email).join(" ") };
  }).filter((p) => p.email && p.email.toLowerCase() !== "email");
}

export default function Assessments() {
  const qc = useQueryClient();
  const ch = useQuery({ queryKey: ["challenges"], queryFn: () => api<any[]>("/challenges") });
  const as = useQuery({ queryKey: ["assessments"], queryFn: () => api<any[]>("/assessments") });
  const st = useQuery({ queryKey: ["status"], queryFn: () => api("/admin/status") });
  const tp = useQuery({ queryKey: ["email-templates"], queryFn: () => api("/email-templates") });
  const published = (ch.data || []).flatMap((c) => c.versions.filter((v: any) => v.status === "PUBLISHED").map((v: any) => ({ id: v.id, label: `${c.title} — v${v.version}`, languages: c.languages as string[] })));
  const [open, setOpen] = useState("general");
  const [f, setF] = useState({ title: "", vid: "", minutes: 45, units: 15000, prompts: 50, target: "", warn: "70, 90", pass: 60, difficulty: "", skills: "", people: "", deadline: "", valid: 72, sendEmail: false, template: "", langs: ["python"] as string[],
    proctor: { enabled: false, tab_switch: true, fullscreen: false, paste: true, webcam: false, microphone: false, identity: false, max_warnings: 3, policy: "flag" } });
  const [res, setRes] = useState<any>(null); const [err, setErr] = useState<string | null>(null); const [busy, setBusy] = useState(false);
  const [filter, setFilter] = useState(""); const [showArchived, setShowArchived] = useState(false);
  const [detail, setDetail] = useState<any>(null); const [confirmDel, setConfirmDel] = useState<any>(null); const [toast, setToast] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const people = parsePeople(f.people);
  const set = (patch: Partial<typeof f>) => setF((p) => ({ ...p, ...patch }));
  const tog = (id: string) => setOpen((o) => (o === id ? "" : id));
  const refresh = () => qc.invalidateQueries({ queryKey: ["assessments"] });
  const note = (t: string) => { setToast(t); setTimeout(() => setToast(null), 4000); };

  const launch = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null); setRes(null);
    if (!people.length) { setErr("Add at least one candidate email."); setOpen("candidates"); return; }
    setBusy(true);
    try {
      const r = await api("/assessments", { body: { title: f.title, challenge_version_id: f.vid || published[0]?.id, time_limit_s: f.minutes * 60, token_budget: f.units, prompt_limit: f.prompts, token_target: f.target ? +f.target : null,
        warn_thresholds: f.warn.split(",").map((x) => +x.trim() / 100).filter((x) => x > 0), pass_mark: f.pass, difficulty: f.difficulty || null,
        skill_tags: f.skills.split(",").map((x) => x.trim()).filter(Boolean), candidates: people, deadline_at: f.deadline ? new Date(f.deadline).toISOString() : null,
        invite_valid_hours: f.valid, send_email: f.sendEmail, template_id: f.template || null, proctoring: f.proctor, languages: f.langs } });
      setRes(r); refresh();
    } catch (x) { setErr((x as ApiError).message); } finally { setBusy(false); }
  };
  const act = async (fn: () => Promise<any>, ok: string) => { try { await fn(); note(ok); refresh(); } catch (x) { setErr((x as ApiError).message); } };
  const openDetail = async (a: any) => setDetail({ a, ...(await api(`/assessments/${a.id}/invitations`)) });
  const resend = async (id: string) => { const r = await api(`/invitations/${id}/resend`, { body: {} }); note(r.email_status === "SENT" ? "Invitation sent." : `Not sent: ${r.email_error}`); openDetail(detail.a); };
  const rows = (as.data || []).filter((a) => (showArchived || !a.archived) && a.title.toLowerCase().includes(filter.toLowerCase()));
  const provider = tp.data?.provider;

  return (
    <Shell roles={["ADMIN"]} title="Assessments">
      {toast && <div role="status" className="fixed bottom-5 right-5 z-50 rounded-md bg-slate-900 px-4 py-2.5 text-sm text-white shadow-lg">{toast}</div>}
      {err && <Alert tone="error" className="mb-4"><div className="flex justify-between gap-3"><span>{err}</span><button className="text-xs underline" onClick={() => setErr(null)}>Dismiss</button></div></Alert>}
      <div className="grid gap-6 xl:grid-cols-5">
        <form onSubmit={launch} className="xl:col-span-2">
          <Card className="overflow-hidden">
            <div className="border-b border-slate-200 px-5 py-4"><h2 className="text-base font-semibold">New assessment</h2>
              {st.data && <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-600">AI assistant: <ModeBadge mode={st.data.ai.mode} />{!st.data.runner.ready && <span className="text-red-700">Code runner not ready</span>}</div>}</div>
            <Section title="General" summary={f.title || "Name, challenge and difficulty"} open={open === "general"} onToggle={() => tog("general")}>
              <Field label="Assessment name"><input className={inputCls} required minLength={3} value={f.title} onChange={(e) => set({ title: e.target.value })} placeholder="e.g. Backend Engineer — November" /></Field>
              <Field label="Challenge" hint="Only published, validated versions can be used."><select className={inputCls} value={f.vid || published[0]?.id || ""} onChange={(e) => set({ vid: e.target.value })}>{published.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}</select></Field>
              <fieldset><legend className="mb-1.5 text-sm font-medium text-slate-700">Languages candidates may choose</legend>
                <div className="flex flex-wrap gap-4">{((published.find((p) => p.id === (f.vid || published[0]?.id))?.languages) || ["python"]).map((l: string) => (
                  <label key={l} className="flex items-center gap-1.5 text-sm"><input type="checkbox" className="h-4 w-4 accent-teal-700" checked={f.langs.includes(l)}
                    onChange={(e) => set({ langs: e.target.checked ? [...f.langs, l] : f.langs.length > 1 ? f.langs.filter((x) => x !== l) : f.langs })} />{l === "javascript" ? "JavaScript (Node.js)" : "Python"}</label>))}</div>
                <p className="mt-1 text-xs text-slate-500">The candidate picks one before starting. JavaScript uses a prepared debug variant in the debug round.</p></fieldset>
              <div className="grid grid-cols-2 gap-3">
                <Field label="Difficulty"><select className={inputCls} value={f.difficulty} onChange={(e) => set({ difficulty: e.target.value })}><option value="">Same as challenge</option><option>easy</option><option>medium</option><option>hard</option></select></Field>
                <Field label="Skill tags" hint="Comma separated"><input className={inputCls} value={f.skills} onChange={(e) => set({ skills: e.target.value })} placeholder="python, debugging" /></Field>
              </div>
            </Section>
            <Section title="Time, scoring and prompt allowance" summary={`${f.minutes} min · pass mark ${f.pass}% · ${f.prompts} prompts`} open={open === "limits"} onToggle={() => tog("limits")}>
              <div className="grid grid-cols-2 gap-3">
                <Field label="Duration (minutes)"><input className={inputCls} type="number" min={5} max={240} value={f.minutes} onChange={(e) => set({ minutes: +e.target.value })} /></Field>
                <Field label="Pass mark (%)" hint="Used for pass/fail statistics."><input className={inputCls} type="number" min={0} max={100} value={f.pass} onChange={(e) => set({ pass: +e.target.value })} /></Field>
              </div>
              <fieldset><legend className="mb-1.5 text-sm font-medium text-slate-700">Prompt allowance per candidate</legend>
                <div className="grid grid-cols-4 gap-2">{PROMPT_PRESETS.map((n) => (
                  <button type="button" key={n} onClick={() => set({ prompts: n })} aria-pressed={f.prompts === n}
                    className={clsx("rounded-md border p-2.5 text-left text-sm", f.prompts === n ? "border-teal-700 bg-teal-50" : "border-slate-200 hover:bg-slate-50")}><span className="block font-medium">{n} prompts</span><span className="block text-xs text-slate-500">{n === 50 ? "default" : "preset"}</span></button>))}
                  <label className="rounded-md border border-slate-200 p-2 text-xs text-slate-500">Custom<input aria-label="Custom prompt allowance" className={inputCls + " mt-1"} type="number" min={1} max={200} value={f.prompts} onChange={(e) => set({ prompts: Math.max(1, Math.min(200, +e.target.value || 1)) })} /></label></div>
                <p className="mt-1.5 text-xs text-slate-500">One accepted request to the assistant = one prompt, whatever its size. Tests, applying a suggestion and the verification note are free. Token use and cost are tracked for you separately and never limit a candidate.</p></fieldset>
              <Field label="Advisory token target (optional)" hint="Shown to candidates as guidance only. It never blocks prompting, never uses extra prompts and never changes marks."><input className={inputCls} type="number" min={1000} step={1000} placeholder="e.g. 60000" value={f.target} onChange={(e) => set({ target: e.target.value })} /></Field>
              <p className="rounded-md bg-slate-50 p-2.5 text-xs text-slate-600">Scoring is fixed at Prompt Quality 40 · Prompt Improvement 10 · Test Cases 30 · Debug Test Cases 20, with partial credit per passed test.</p>
            </Section>
            <Section title="Candidates and invitations" summary={`${people.length} candidate(s)${f.sendEmail ? " · email invitations on" : ""}`} open={open === "candidates"} onToggle={() => tog("candidates")}>
              <Field label="Candidates" hint="One per line: name, email — or just the email."><textarea className={inputCls} rows={4} value={f.people} onChange={(e) => set({ people: e.target.value })} placeholder={"Priya Sharma, priya@example.com\narun@example.com"} /></Field>
              <div><input ref={fileRef} type="file" accept=".csv,.txt" className="hidden" onChange={async (e) => { const file = e.target.files?.[0]; if (file) set({ people: (f.people ? f.people + "\n" : "") + (await file.text()) }); e.target.value = ""; }} />
                <Button type="button" size="sm" onClick={() => fileRef.current?.click()}><Upload className="h-3.5 w-3.5" aria-hidden />Upload CSV list</Button></div>
              <div className="grid grid-cols-2 gap-3">
                <Field label="Complete by (optional)"><input className={inputCls} type="datetime-local" value={f.deadline} onChange={(e) => set({ deadline: e.target.value })} /></Field>
                <Field label="Link valid for (hours)"><input className={inputCls} type="number" min={1} max={1440} value={f.valid} onChange={(e) => set({ valid: +e.target.value })} /></Field>
              </div>
              <Toggle label="Email each candidate their invitation" hint={provider?.ready ? `Sent from ${provider.from}` : "No email provider is configured yet — invitations will be logged as not sent and you can copy the links."} checked={f.sendEmail} onChange={(v) => set({ sendEmail: v })} />
              {f.sendEmail && <Field label="Template"><select className={inputCls} value={f.template} onChange={(e) => set({ template: e.target.value })}><option value="">Default invitation</option>{(tp.data?.templates || []).filter((t: any) => !t.is_default).map((t: any) => <option key={t.id} value={t.id}>{t.name}</option>)}</select></Field>}
            </Section>
            <Section title="Proctoring" summary={f.proctor.enabled ? `On · ${f.proctor.max_warnings} warnings · ${f.proctor.policy === "auto_submit" ? "auto-submit" : "flag for review"}` : "Off (non-proctored)"} open={open === "proctor"} onToggle={() => tog("proctor")}>
              <Toggle label="Enable proctoring for this assessment" hint="Candidates are told exactly what is monitored and must consent before starting." checked={f.proctor.enabled} onChange={(v) => set({ proctor: { ...f.proctor, enabled: v } })} />
              <div className="space-y-3 border-l-2 border-slate-200 pl-4">
                <Toggle disabled={!f.proctor.enabled} label="Detect leaving the assessment tab" checked={f.proctor.tab_switch} onChange={(v) => set({ proctor: { ...f.proctor, tab_switch: v } })} />
                <Toggle disabled={!f.proctor.enabled} label="Require full-screen mode" hint="Leaving full screen counts as a warning." checked={f.proctor.fullscreen} onChange={(v) => set({ proctor: { ...f.proctor, fullscreen: v } })} />
                <Toggle disabled={!f.proctor.enabled} label="Monitor large pastes" hint="Only the size is recorded, never the content." checked={f.proctor.paste} onChange={(v) => set({ proctor: { ...f.proctor, paste: v } })} />
                <Toggle disabled={!f.proctor.enabled} label="Require camera to stay on" hint="The candidate sees their own preview. Nothing is recorded or uploaded; turning the camera off counts as a warning." checked={f.proctor.webcam} onChange={(v) => set({ proctor: { ...f.proctor, webcam: v } })} />
                <Toggle disabled={!f.proctor.enabled} label="Require microphone to stay on" hint="No audio is recorded or uploaded; turning it off counts as a warning." checked={f.proctor.microphone} onChange={(v) => set({ proctor: { ...f.proctor, microphone: v } })} />
                <Toggle disabled={!f.proctor.enabled} label="Identity confirmation" hint="One photo and the candidate's typed name are captured at the start, with consent, for the evaluator." checked={f.proctor.identity} onChange={(v) => set({ proctor: { ...f.proctor, identity: v } })} />
                <div className="grid grid-cols-2 gap-3">
                  <Field label="Warnings allowed"><input className={inputCls} type="number" min={1} max={50} disabled={!f.proctor.enabled} value={f.proctor.max_warnings} onChange={(e) => set({ proctor: { ...f.proctor, max_warnings: +e.target.value } })} /></Field>
                  <Field label="When exceeded"><select className={inputCls} disabled={!f.proctor.enabled} value={f.proctor.policy} onChange={(e) => set({ proctor: { ...f.proctor, policy: e.target.value } })}><option value="flag">Flag for evaluator review</option><option value="auto_submit">Submit automatically</option></select></Field>
                </div>
              </div>
              <p className="text-xs text-slate-500">Camera and microphone are never recorded. The identity photo is stored for evaluators only. Signals are review evidence and never change the score.</p>
            </Section>
            <div className="flex items-center justify-between gap-3 bg-slate-50 px-5 py-4"><span className="text-xs text-slate-500">Settings are locked onto each session at launch.</span>
              <Button variant="primary" type="submit" busy={busy} disabled={!published.length} reason="Publish a challenge version first">Launch assessment</Button></div>
          </Card>
          {res && (
            <Alert tone="ok" className="mt-4" title="Assessment launched">
              <p className="text-xs">{res.note}</p>
              <ul className="mt-2 space-y-2">{res.sessions.map((s: any) => (
                <li key={s.session_id} className="text-xs"><span className="font-medium">{s.email}</span> <Badge tone={EMAIL_TONE[s.email_status]}>{s.email_status === "SENT" ? "email sent" : s.email_status === "NOT_SENT" ? "no email requested" : s.email_status === "NOT_CONFIGURED" ? "email not configured" : "email failed"}</Badge>
                  <div className="break-all font-mono">{s.join_url}</div><button type="button" className="underline" onClick={() => { navigator.clipboard?.writeText(s.join_url); note("Link copied."); }}>Copy join link</button></li>))}</ul>
            </Alert>
          )}
        </form>

        <div className="xl:col-span-3">
          <div className="mb-3 flex flex-wrap items-center gap-3"><input aria-label="Search assessments" className={clsx(inputCls, "max-w-xs")} placeholder="Search assessments…" value={filter} onChange={(e) => setFilter(e.target.value)} />
            <label className="flex items-center gap-1.5 text-sm text-slate-600"><input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} />Show archived</label></div>
          {as.isLoading ? <Spinner /> : rows.length === 0 ? <Card className="p-8 text-center text-sm text-slate-500">No assessments match. Launch one with the form.</Card> : (
            <div className="space-y-2.5">{rows.map((a) => (
              <Card key={a.id} className={clsx("p-4", a.archived && "opacity-70")}>
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0"><Link className="font-medium text-slate-900 hover:underline" href={`/review/${a.id}`}>{a.title}</Link>
                    <div className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-slate-500"><ModeBadge mode={a.mode} />{a.archived && <Badge>archived</Badge>}{a.proctoring?.enabled && <Badge tone="blue">proctored</Badge>}{a.difficulty && <Badge>{a.difficulty}</Badge>}
                      <span>{a.challenge} · {Math.round(a.time_limit_s / 60)} min · pass {a.pass_mark}%{a.deadline_at ? ` · due ${when(a.deadline_at)}` : ""}</span></div></div>
                  {!a.is_synthetic && <div className="flex gap-1">
                    <Button size="sm" variant="ghost" onClick={() => openDetail(a)} title="Candidates and invitations"><Mail className="h-3.5 w-3.5" aria-hidden />{a.sessions}</Button>
                    <Button size="sm" variant="ghost" onClick={() => act(() => api(`/assessments/${a.id}/duplicate`, { method: "POST" }), "Duplicated. Add candidates to the copy.")} title="Duplicate configuration"><Copy className="h-3.5 w-3.5" aria-label="Duplicate" /></Button>
                    <Button size="sm" variant="ghost" onClick={() => act(() => api(`/assessments/${a.id}/archive`, { method: "POST" }), a.archived ? "Restored." : "Archived. No new starts are accepted.")} title={a.archived ? "Restore" : "Archive"}><Archive className="h-3.5 w-3.5" aria-label="Archive" /></Button>
                    <Button size="sm" variant="ghost" disabled={a.started > 0} reason="Candidates have started; archive instead" onClick={() => setConfirmDel(a)} title="Delete"><Trash2 className="h-3.5 w-3.5" aria-label="Delete" /></Button>
                  </div>}
                </div>
                <div className="mt-2 flex flex-wrap gap-1.5">{Object.entries(a.status_counts).map(([k, v]) => <span key={k} className="flex items-center gap-1"><StatusBadge s={k} /><span className="text-xs tabular-nums">{v as number}</span></span>)}{a.sessions === 0 && <span className="text-xs text-slate-500">No candidates yet</span>}</div>
              </Card>))}</div>
          )}
        </div>
      </div>

      <Dialog open={!!detail} onClose={() => setDetail(null)} title={detail ? `Candidates — ${detail.a.title}` : ""} wide>
        {detail && (<>
          {!detail.provider.ready && <Alert tone="warn" className="mb-3">{detail.provider.reason}</Alert>}
          {detail.invitations.length === 0 ? <p className="text-sm text-slate-500">No candidates yet.</p> : (
            <table className="w-full text-sm"><thead><tr className="border-b border-slate-200 text-left text-xs uppercase text-slate-500"><th className="py-2">Candidate</th><th>Email delivery</th><th>Participation</th><th /></tr></thead>
              <tbody>{detail.invitations.map((i: any) => (
                <tr key={i.id} className="border-b border-slate-100"><td className="py-2"><div className="font-medium">{i.name}</div><div className="text-xs text-slate-500">{i.email}</div></td>
                  <td><Badge tone={EMAIL_TONE[i.email_status]}>{i.email_status.replace(/_/g, " ").toLowerCase()}</Badge>{i.sent_at && <div className="text-xs text-slate-500">{when(i.sent_at)}</div>}{i.error && <div className="max-w-xs text-xs text-red-700">{i.error}</div>}</td>
                  <td><StatusBadge s={i.participation} /></td>
                  <td className="text-right">{i.participation === "READY" ? <Button size="sm" onClick={() => resend(i.id)}>Resend with new link</Button> : <Link className="text-sm text-teal-800 underline" href={`/review/session/${i.session_id}`}>Open report</Link>}</td></tr>))}</tbody></table>)}
          <AddPeople aid={detail.a.id} onDone={() => { openDetail(detail.a); refresh(); }} canEmail={detail.provider.ready} />
        </>)}
      </Dialog>
      <Dialog open={!!confirmDel} onClose={() => setConfirmDel(null)} title="Delete this assessment?">
        <p className="text-sm text-slate-700">“{confirmDel?.title}” and its unused invitations will be permanently removed. This cannot be undone.</p>
        <div className="mt-4 flex justify-end gap-2"><Button onClick={() => setConfirmDel(null)}>Cancel</Button><Button variant="danger" onClick={() => { const a = confirmDel; setConfirmDel(null); act(() => api(`/assessments/${a.id}`, { method: "DELETE" }), "Assessment deleted."); }}>Delete</Button></div>
      </Dialog>
    </Shell>
  );
}

function AddPeople({ aid, onDone, canEmail }: { aid: string; onDone: () => void; canEmail: boolean }) {
  const [text, setText] = useState(""); const [send, setSend] = useState(false); const [msg, setMsg] = useState<string | null>(null);
  const add = async () => {
    try { const r = await api(`/assessments/${aid}/candidates`, { body: { candidates: parsePeople(text), send_email: send } }); setText(""); setMsg(`${r.sessions.length} candidate(s) added.`); onDone(); }
    catch (e) { setMsg((e as ApiError).message); }
  };
  return (
    <div className="mt-5 border-t border-slate-200 pt-4"><Field label="Add candidates" hint="One per line: name, email"><textarea className={inputCls} rows={2} value={text} onChange={(e) => setText(e.target.value)} /></Field>
      <div className="mt-2 flex flex-wrap items-center gap-3"><Button size="sm" variant="primary" disabled={!parsePeople(text).length} reason="Enter at least one email" onClick={add}>Add</Button>
        <label className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={send} disabled={!canEmail} onChange={(e) => setSend(e.target.checked)} />Email the invitation</label>{msg && <span className="text-sm text-slate-600">{msg}</span>}</div></div>
  );
}
