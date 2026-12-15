"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Archive, BarChart3, Copy, Download, Mail, Pencil, Plus, Trash2, Upload } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api, ApiError, when } from "@/lib/api";
import { clearDraft, loadDraft, saveDraft } from "@/lib/draft";
import { Shell, StatusBadge } from "@/components/shell";
import { Alert, Badge, Button, Card, Dialog, Field, inputCls, ModeBadge, Spinner, NumInput } from "@/components/ui";

const PROMPT_PRESETS = [40, 45, 50];
const PROCTOR0 = { enabled: false, tab_switch: true, fullscreen: true, paste: true, webcam: false, microphone: false, identity: false, seb: false, id_check: false, screen_share: false, room_scan: false, evidence_clips: false, max_warnings: 3, policy: "flag" };
const W0 = { PROMPT_QUALITY: 40, PROMPT_IMPROVEMENT: 10, TEST_CASES: 30, DEBUG_TEST_CASES: 20 };
const PARTS: [keyof typeof W0, string, string][] = [["PROMPT_QUALITY", "Prompt quality", "How clearly the task, rules and edge cases reach the AI (four equal dimensions)"],
  ["PROMPT_IMPROVEMENT", "Prompt improvement", "Using test failures to ask better (3 · 3 · 2 · 2 split)"], ["TEST_CASES", "Build tests", "Share of official BUILD tests passed, public and hidden"],
  ["DEBUG_TEST_CASES", "Debug tests", "Share of official DEBUG tests passed after the manual repair"]];
const DIMS: [string, string][] = [["task_output_clarity", "Task and output clarity"], ["constraints_edge_cases", "Constraints and edge cases"], ["appropriate_guidance", "Appropriate guidance"], ["verification_awareness", "Verification awareness"]];
const BLANK = { id: "", title: "", vid: "", more: [] as string[], difficulty: "medium", skills: "", minutes: 45, pass: 60, prompts: 50, target: "60000", langs: ["python"] as string[], model: "", live: true, proctor: PROCTOR0,
  weights: { ...W0 }, anchors: {} as Record<string, string>, problemAnchors: {} as Record<string, string>, deadline: "", inviteHours: 72, started: 0 };
const toLocal = (iso: string | null) => { if (!iso) return ""; const d = new Date(iso); const p = (n: number) => String(n).padStart(2, "0"); return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`; };
const LANG_LABEL: Record<string, string> = { python: "Python", javascript: "JavaScript", java: "Java", cpp: "C++", c: "C", csharp: "C#", go: "Go" };
type Form = typeof BLANK;
// Unsaved form contents are kept per assessment ("new" for one not created yet); OPEN remembers which form was on screen.
const keyOf = (id: string) => `assessment:${id || "new"}`;
const OPEN = "assessment:open";

const Toggle = ({ label, hint, checked, onChange, disabled }: { label: string; hint?: string; checked: boolean; onChange: (v: boolean) => void; disabled?: boolean }) => (
  <label className={clsx("flex items-start gap-2.5 text-sm", disabled && "opacity-50")}><input type="checkbox" className="mt-0.5 h-4 w-4 accent-teal-700" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
    <span><span className="font-medium text-slate-200">{label}</span>{hint && <span className="block text-xs text-slate-500">{hint}</span>}</span></label>
);
const H = ({ children }: { children: React.ReactNode }) => <h3 className="mb-2 mt-1 text-[13px] font-medium text-slate-400">{children}</h3>;

async function download(path: string, name: string) {
  const res = await fetch(`/api${path}`, { credentials: "include" });
  if (!res.ok) throw new Error("Download failed");
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a"); a.href = url; a.download = name; a.click(); URL.revokeObjectURL(url);
}

export default function Assessments() {
  const qc = useQueryClient();
  const ch = useQuery({ queryKey: ["challenges"], queryFn: () => api<any[]>("/challenges") });
  const as = useQuery({ queryKey: ["assessments"], queryFn: () => api<any[]>("/assessments") });
  const mq = useQuery({ queryKey: ["ai-models"], queryFn: () => api<any>("/admin/models") });
  const latest = (ch.data || []).map((c) => ({ c, v: [...c.versions].filter((v: any) => v.status === "PUBLISHED").sort((a: any, b: any) => b.version - a.version)[0] })).filter((x) => x.v);
  const [f, setF0] = useState<Form | null>(null);
  // Editing: a problem the assessment still uses at an older version stays choosable next to its newest version.
  const older = (f ? [f.vid, ...f.more] : []).filter((id) => id && !latest.some((p) => p.v.id === id)).map((id) => {
    for (const c of ch.data || []) { const v = c.versions.find((x: any) => x.id === id); if (v) return { c, v, old: true }; } return null; }).filter(Boolean) as { c: any; v: any; old?: boolean }[];
  const problems: { c: any; v: any; old?: boolean }[] = [...latest, ...older];
  const label = (p: { c: any; v: any; old?: boolean }) => `${p.c.title} — ${p.c.difficulty}${p.c.role ? ` · ${p.c.role}` : ""}${p.c.level ? ` · ${p.c.level}` : ""}${p.old ? ` (version ${p.v.version}, a newer version exists)` : ""}`;
  const setF = setF0;
  const [err, setErr] = useState<string | null>(null); const [busy, setBusy] = useState(false); const [toast, setToast] = useState<string | null>(null);
  const [upload, setUpload] = useState<any>(null); const [uploading, setUploading] = useState(false);
  const [showArchived, setShowArchived] = useState(false); const [confirmDel, setConfirmDel] = useState<any>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const set = (patch: Partial<Form>) => setF((p) => (p ? { ...p, ...patch } : p));
  const note = (t: string) => { setToast(t); setTimeout(() => setToast(null), 4000); };
  const refresh = () => { qc.invalidateQueries({ queryKey: ["assessments"] }); qc.invalidateQueries({ queryKey: ["challenges"] }); };

  const langs1 = (vid: string) => (problems.find((p) => p.v.id === vid)?.c.languages as string[]) || ["python"];
  // Several problems: only languages every chosen problem supports.
  const langsFor = (vid: string, more: string[] = f?.more || []) => [vid, ...more].map(langs1).reduce((a, b) => a.filter((x) => b.includes(x)));
  const [kept, setKept] = useState(false);
  const [waiting, setWaiting] = useState(false);
  const [justMade, setJustMade] = useState<string | null>(null);   // just created with the AI builder
  useEffect(() => {
    const id = new URLSearchParams(window.location.search).get("created");
    if (!id) return;
    setJustMade(id); window.history.replaceState(null, "", "/admin/assessments");
    setTimeout(() => document.getElementById(`a-${id}`)?.scrollIntoView({ behavior: "smooth", block: "center" }), 600);
  }, []);   // an unsaved new assessment is kept but its form is closed   // the form on screen was restored from unsaved work
  const loaded = useRef(false);
  const base = useRef("");   // the form as it was opened: unchanged forms are not kept
  const fresh = (nf: Form) => { base.current = JSON.stringify(nf); setF(nf); };
  useEffect(() => {
    loaded.current = true;
    const open = loadDraft<string>(OPEN); const d = open ? loadDraft<Form>(`assessment:${open}`) : null;
    if (d) { base.current = ""; setF(d); setKept(true); } else setWaiting(!!loadDraft<Form>(keyOf("")));
  }, []);
  useEffect(() => {
    if (!loaded.current || !f) return;
    if (JSON.stringify(f) === base.current) { clearDraft(keyOf(f.id)); clearDraft(OPEN); return; }
    saveDraft(keyOf(f.id), f); saveDraft(OPEN, f.id || "new");
  }, [f]);
  // Closing with Esc or a click outside keeps the unsaved work for next time; Cancel discards it.
  const close = (discard: boolean) => { if (f && discard) clearDraft(keyOf(f.id)); clearDraft(OPEN); setF(null); setKept(false); setWaiting(!!loadDraft<Form>(keyOf(""))); };
  const resume = (id: string, extra: Partial<Form> = {}) => { const d = loadDraft<Form>(keyOf(id)); if (!d) return false; setWaiting(false); setErr(null); setUpload(null); base.current = ""; setF({ ...d, ...extra }); setKept(true); return true; };
  const openNew = () => { if (!resume("")) openNewFresh(); };
  const openEdit = (a: any) => { if (!resume(a.id, { started: a.started || 0 })) openEditFresh(a); };
  const discardKept = () => {
    if (!f) return; clearDraft(keyOf(f.id)); setKept(false);
    const a = f.id ? (as.data || []).find((x) => x.id === f.id) : null;
    if (f.id) { if (a) openEditFresh(a); else close(true); } else openNewFresh();
  };
  const openNewFresh = () => { setErr(null); setUpload(null); setKept(false); const vid = latest[0]?.v.id || ""; fresh({ ...BLANK, weights: { ...W0 }, anchors: {}, vid, langs: langsFor(vid, []) }); };
  const openEditFresh = (a: any) => {
    setErr(null); setUpload(null); setKept(false);
    fresh({ id: a.id, title: a.title, vid: a.challenge_version_id, more: (a.problem_version_ids || []).slice(1), difficulty: a.difficulty || "medium", skills: (a.skill_tags || []).join(", "), minutes: Math.round(a.time_limit_s / 60),
      pass: a.pass_mark, prompts: a.prompt_limit, target: a.token_target ? String(a.token_target) : "", langs: a.languages || ["python"], model: a.provider === "aicredits" ? a.model : "", live: a.provider === "aicredits", proctor: { ...PROCTOR0, ...(a.proctoring || {}) },
      weights: { ...W0, ...(a.scoring?.weights || {}) }, anchors: Object.fromEntries((a.scoring?.anchors || []).map((x: any) => [x.key, x.override || ""])),
      problemAnchors: Object.fromEntries((a.scoring?.anchors || []).map((x: any) => [x.key, x.problem || ""])), deadline: toLocal(a.deadline_at), inviteHours: a.invite_valid_hours || 72, started: a.started || 0 });
  };
  const save = async () => {
    if (!f) return;
    setBusy(true); setErr(null);
    const common = { title: f.title, difficulty: f.difficulty, skill_tags: f.skills.split(",").map((x) => x.trim()).filter(Boolean), time_limit_s: f.minutes * 60,
      pass_mark: f.pass, prompt_limit: f.prompts, proctoring: f.proctor, languages: f.langs, ...(f.live && f.model ? { model_id: f.model } : {}),
      scoring: { weights: f.weights, anchors: f.anchors }, invite_valid_hours: f.inviteHours };
    const deadline = f.deadline ? new Date(f.deadline).toISOString() : "";
    try {
      if (f.id) { const r = await api(`/assessments/${f.id}`, { method: "PATCH", body: { ...common, token_target: f.target ? +f.target : 0, deadline_at: deadline, problem_version_ids: [f.vid, ...f.more] } });
        note(`Saved. ${r.updated_waiting_candidates} invited candidate(s) who have not started get the new settings${r.moved_attempts ? " and problems" : ""}. Candidates already in progress keep what they started with.`); }
      else { await api("/assessments", { body: { ...common, challenge_version_id: f.vid, ...(f.more.length ? { problem_version_ids: [f.vid, ...f.more] } : {}), token_budget: 15000, warn_thresholds: [0.7, 0.9], token_target: f.target ? +f.target : null, ...(deadline ? { deadline_at: deadline } : {}) } }); note("Assessment created. Invite candidates from the Invitations section."); }
      clearDraft(keyOf(f.id)); clearDraft(OPEN); setF(null); setKept(false); refresh();
    } catch (e) { setErr((e as ApiError).message); } finally { setBusy(false); }
  };
  const onUpload = async (file: File) => {
    setUploading(true); setUpload(null);
    try {
      const b = new Uint8Array(await file.arrayBuffer()); let bin = ""; for (let i = 0; i < b.length; i++) bin += String.fromCharCode(b[i]);
      const r = await api("/problems/upload", { body: { filename: file.name, content_b64: btoa(bin) } });
      setUpload(r); await qc.invalidateQueries({ queryKey: ["challenges"] });
      if (r.ok) set({ vid: r.challenge_version_id, title: f?.title || r.title });
    } catch (e) { setUpload({ ok: false, errors: [(e as ApiError).message] }); } finally { setUploading(false); }
  };
  const act = async (fn: () => Promise<any>, msg: string) => { try { await fn(); note(msg); refresh(); } catch (e) { note((e as ApiError).message); } };
  const rows = (as.data || []).filter((a) => !a.is_synthetic && (showArchived || !a.archived));
  const chosen = problems.find((p) => p.v.id === f?.vid);

  return (
    <Shell roles={["ADMIN"]} title="Assessments" actions={<div className="flex gap-2"><Link href="/admin/builder" className="inline-flex h-9 items-center gap-1.5 rounded-md border border-teal-600 px-3 text-sm font-medium text-teal-200 hover:bg-teal-500/10">Build with AI</Link><Button variant="primary" onClick={openNew}><Plus className="h-4 w-4" aria-hidden />New assessment</Button></div>}>
      {toast && <Alert tone="info" className="mb-4">{toast}</Alert>}
      {waiting && !f && <Alert tone="info" className="mb-4"><span className="flex flex-wrap items-center gap-3">You have a new assessment you haven't created yet.
        <Button size="sm" variant="primary" onClick={openNew}>Continue it</Button>
        <button className="text-xs underline" onClick={() => { clearDraft(keyOf("")); setWaiting(false); }}>Discard it</button></span></Alert>}
      <div className="mb-3 flex items-center justify-between gap-3 text-sm text-slate-400"><span>An assessment has one or more problems and a debug round, with its own time, scoring, prompt allowance and proctoring. Everything can be edited later.</span>
        <label className="flex items-center gap-1.5"><input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} />Show archived</label></div>
      {as.isLoading ? <Spinner /> : rows.length === 0 ? <Card className="p-10 text-center text-sm text-slate-500">No assessments yet. Press “New assessment”.</Card> : (
        <div className="grid gap-3 lg:grid-cols-2">{rows.map((a) => (
          <Card key={a.id} id={`a-${a.id}`} className={clsx("flex flex-col p-4", a.archived && "opacity-60", justMade === a.id && "ring-2 ring-teal-400")}>
            {justMade === a.id && <p className="mb-2 text-xs font-medium text-teal-300">Just created with AI. Invite candidates from here, or press Edit to adjust it.</p>}
            <div className="flex flex-col-reverse items-start justify-between gap-2 sm:flex-row">
              <div className="min-w-0"><div className="font-semibold text-slate-100">{a.title}</div><div className="text-xs text-slate-500">{(a.problems || []).length > 1 ? `${a.problems.length} problems + debug round: ${a.problems.join(", ")}` : `Problem: ${a.challenge}`}</div></div>
              <div className="flex shrink-0 flex-wrap justify-end gap-1"><ModeBadge mode={a.mode} />{a.difficulty && <Badge>{a.difficulty}</Badge>}{a.proctoring?.enabled && <Badge tone="blue">proctored</Badge>}{a.archived && <Badge>archived</Badge>}</div>
            </div>
            <div className="mt-1 text-xs text-slate-500">{(a.languages || ["python"]).map((l: string) => LANG_LABEL[l] || l).join(" · ")}</div>
            <div className="mt-3 grid grid-cols-4 gap-2 text-center text-xs">{[["Duration", `${Math.round(a.time_limit_s / 60)} min`], ["Prompts", a.prompt_limit], ["Pass mark", `${a.pass_mark}%`], ["Candidates", `${a.sessions}`]].map(([k, v]) => (
              <div key={k as string} className="rounded-md bg-slate-950 py-2"><div className="text-sm font-semibold text-slate-200">{v as any}</div><div className="text-slate-500">{k}</div></div>))}</div>
            {(a.skill_tags?.length > 0 || a.deadline_at) && <div className="mt-2 text-xs text-slate-500">{a.skill_tags?.join(" · ")}{a.deadline_at ? `${a.skill_tags?.length ? " · " : ""}complete by ${when(a.deadline_at)}` : ""}</div>}
            {a.sessions > 0 && <div className="mt-2 flex flex-wrap gap-1.5">{Object.entries(a.status_counts).map(([k, v]) => <span key={k} className="flex items-center gap-1"><StatusBadge s={k} /><span className="text-xs tabular-nums">{v as number}</span></span>)}</div>}
            <div className="mt-auto flex flex-wrap gap-1.5 border-t border-slate-900 pt-3">
              <Button size="sm" onClick={() => openEdit(a)}><Pencil className="h-3.5 w-3.5" aria-hidden />Edit</Button>
              <Link href={`/admin/invitations?a=${a.id}`} className="inline-flex h-8 items-center gap-1 rounded-md border border-slate-700 px-2.5 text-sm hover:bg-slate-950"><Mail className="h-3.5 w-3.5" aria-hidden />Invite</Link>
              <Link href={`/admin/results?a=${a.id}`} className="inline-flex h-8 items-center gap-1 rounded-md border border-slate-700 px-2.5 text-sm hover:bg-slate-950"><BarChart3 className="h-3.5 w-3.5" aria-hidden />Results</Link>
              <span className="ml-auto flex gap-1">
                <Button size="sm" variant="ghost" title="Duplicate" onClick={() => act(() => api(`/assessments/${a.id}/duplicate`, { method: "POST" }), "Duplicated.")}><Copy className="h-3.5 w-3.5" aria-label="Duplicate" /></Button>
                <Button size="sm" variant="ghost" title={a.archived ? "Restore" : "Archive"} onClick={() => act(() => api(`/assessments/${a.id}/archive`, { method: "POST" }), a.archived ? "Restored." : "Archived.")}><Archive className="h-3.5 w-3.5" aria-label="Archive" /></Button>
                <Button size="sm" variant="ghost" title="Delete" disabled={a.started > 0} reason="Candidates have started; archive instead" onClick={() => setConfirmDel(a)}><Trash2 className="h-3.5 w-3.5" aria-label="Delete" /></Button>
              </span>
            </div>
          </Card>))}</div>
      )}

      <Dialog open={!!f} onClose={() => close(false)} title={f?.id ? "Edit assessment" : "New assessment"} wide>
        {f && (
          <div className="space-y-5">
            {!f.id && <div className="flex flex-wrap items-center gap-3 rounded-lg border border-teal-700/50 bg-teal-500/10 px-3 py-2.5 text-sm">
              <span className="text-slate-200">Rather describe what you need? The AI drafts the problems and tests, checks them, and builds the assessment.</span>
              <Link href="/admin/builder" className="ml-auto inline-flex h-8 items-center gap-1.5 rounded-md bg-teal-700 px-3 text-xs font-semibold text-white hover:bg-teal-600">Generate with AI</Link></div>}
            {kept && <div className="flex flex-wrap items-center gap-2 rounded-md bg-teal-500/10 px-3 py-2 text-xs text-teal-200"><span>Your unsaved changes were kept while you were away.</span>
              <button className="ml-auto underline" onClick={discardKept}>{f.id ? "Discard my changes" : "Discard and start again"}</button></div>}
            <section>
              <H>Problem</H>
              {f.id && f.started > 0 && <p className="mb-2 rounded bg-amber-500/10 p-2 text-xs text-amber-200">{f.started} candidate(s) have already started; they keep the problems they started with. Changes apply to everyone else.</p>}
              {(<>
                <Field label={f.more.length ? "Problem 1" : "Choose a problem"}><select className={inputCls} value={f.vid} onChange={(e) => set({ vid: e.target.value, langs: langsFor(e.target.value) })}>
                  {problems.filter((p) => p.v.id === f.vid || !p.old).map((p) => <option key={p.v.id} value={p.v.id}>{label(p)}</option>)}</select></Field>
                {f.more.map((vid, i) => (
                  <div key={i} className="mt-2 flex items-end gap-2">
                    <div className="flex-1"><Field label={`Problem ${i + 2}`}><select className={inputCls} value={vid} onChange={(e) => { const more = f.more.map((x, j) => (j === i ? e.target.value : x)); set({ more, langs: langsFor(f.vid, more) }); }}>
                      {problems.filter((p) => p.v.id === vid || (!p.old && p.v.id !== f.vid && !f.more.includes(p.v.id))).map((p) => <option key={p.v.id} value={p.v.id}>{label(p)}</option>)}</select></Field></div>
                    <Button size="sm" variant="ghost" title="Remove problem" onClick={() => { const more = f.more.filter((_, j) => j !== i); set({ more, langs: langsFor(f.vid, more) }); }}><Trash2 className="h-3.5 w-3.5" aria-label="Remove problem" /></Button>
                  </div>))}
                {f.more.length < 4 && latest.length > f.more.length + 1 && <Button size="sm" className="mt-2" onClick={() => { const next = latest.find(({ v }) => v.id !== f.vid && !f.more.includes(v.id)); if (next) { const more = [...f.more, next.v.id]; set({ more, langs: langsFor(f.vid, more) }); } }}><Plus className="h-3.5 w-3.5" aria-hidden />Add another problem</Button>}
                {f.more.length > 0 && <p className="mt-2 rounded bg-teal-500/10 p-2 text-xs text-teal-200">Candidates build all {f.more.length + 1} problems with the AI in one sitting, then one debug round plants a bug in each solution that passed. The prompt allowance applies per problem; the duration covers everything.</p>}
                <div className="mt-2 flex flex-wrap items-center gap-2 text-sm">
                  <span className="text-slate-400">Or add your own:</span>
                  <Button size="sm" onClick={() => download("/problem-template.xlsx", "hexaiq-problem-template.xlsx").catch(() => note("Download failed."))}><Download className="h-3.5 w-3.5" aria-hidden />Download problem template</Button>
                  <input ref={fileRef} type="file" accept=".xlsx" className="hidden" onChange={(e) => { const x = e.target.files?.[0]; if (x) onUpload(x); e.target.value = ""; }} />
                  <Button size="sm" busy={uploading} onClick={() => fileRef.current?.click()}><Upload className="h-3.5 w-3.5" aria-hidden />Upload filled template</Button>
                </div>
                {uploading && <p className="mt-2 text-xs text-slate-500">Checking your reference solution and the debug bug against every test in the isolated runner…</p>}
                {upload && (upload.ok ? <Alert tone="ok" className="mt-2" title={`“${upload.title}” is ready`}>Validated with {upload.tests} tests and selected above.</Alert>
                  : <Alert tone="error" className="mt-2" title="The problem could not be published">{upload.note && <p>{upload.note}</p>}<ul className="ml-4 list-disc">{(upload.errors || []).map((x: string) => <li key={x}>{x}</li>)}</ul></Alert>)}
              </>)}
            </section>
            <section className="grid gap-3 sm:grid-cols-2">
              <div className="sm:col-span-2"><H>Details</H></div>
              <Field label="Assessment name"><input className={inputCls} value={f.title} onChange={(e) => set({ title: e.target.value })} placeholder="e.g. Python developer — round 1" /></Field>
              <Field label="Difficulty"><select className={inputCls} value={f.difficulty} onChange={(e) => set({ difficulty: e.target.value })}><option value="easy">Easy</option><option value="medium">Medium</option><option value="hard">Hard</option></select></Field>
              <Field label="Skill tags" hint="Comma separated"><input className={inputCls} value={f.skills} onChange={(e) => set({ skills: e.target.value })} placeholder="Python, data processing" /></Field>
              <Field label="Languages candidates may choose" hint={langsFor(f.vid).length > 1 ? "Each candidate picks one before starting" : "This problem is available in Python only"}>
                <div className="flex gap-4 pt-1.5">{langsFor(f.vid).map((l) => (
                  <label key={l} className="flex items-center gap-2 text-sm"><input type="checkbox" className="h-4 w-4 accent-teal-700" checked={f.langs.includes(l)}
                    onChange={(e) => set({ langs: e.target.checked ? [...f.langs, l] : f.langs.length > 1 ? f.langs.filter((x) => x !== l) : f.langs })} />{LANG_LABEL[l] || l}</label>))}</div></Field>
            </section>
            <section className="grid gap-3 sm:grid-cols-2">
              <div className="sm:col-span-2"><H>Time and scoring</H></div>
              <Field label="Duration (minutes)"><NumInput className={inputCls} type="number" min={5} max={240} value={f.minutes} onChange={(e) => set({ minutes: +e.target.value })} /></Field>
              <Field label="AI assistant model" hint={f.live ? "Prices are AICredits list prices per million tokens" : "This assessment uses the scripted demo assistant"}>
                <select className={inputCls} disabled={!f.live} value={f.model || mq.data?.default || ""} onChange={(e) => set({ model: e.target.value })}>
                  {(mq.data?.models || []).map((x: any) => <option key={x.model} value={x.model}>{x.label} — ₹{Number(x.input_per_mtok).toFixed(2)} in / ₹{Number(x.output_per_mtok).toFixed(2)} out</option>)}
                </select></Field>
              <Field label="Pass mark (out of 100)"><NumInput className={inputCls} type="number" min={0} max={100} value={f.pass} onChange={(e) => set({ pass: +e.target.value })} /></Field>
              <Field label="Prompt allowance" hint="Requests a candidate may send to the AI assistant">
                <div className="flex gap-1.5">{PROMPT_PRESETS.map((n) => <button key={n} type="button" onClick={() => set({ prompts: n })} aria-pressed={f.prompts === n}
                  className={clsx("rounded-md border px-3 py-1.5 text-sm", f.prompts === n ? "border-teal-700 bg-teal-500/10 font-medium" : "border-slate-700")}>{n}</button>)}
                  <NumInput aria-label="Custom prompt allowance" className={inputCls + " !w-20"} type="number" min={1} max={200} value={f.prompts} onChange={(e) => set({ prompts: Math.max(1, Math.min(200, +e.target.value || 1)) })} /></div></Field>
              <Field label="Advisory token target (optional)" hint="Guidance only — never blocks or changes marks"><NumInput className={inputCls} type="number" min={0} step={1000} value={f.target} onChange={(e) => set({ target: e.target.value })} placeholder="e.g. 60000" /></Field>
              <Field label="Complete by (optional)" hint="After this time invitations stop working. Leave empty for no deadline."><input className={inputCls} type="datetime-local" value={f.deadline} onChange={(e) => set({ deadline: e.target.value })} /></Field>
              <Field label="Invitation links valid for (hours)"><NumInput className={inputCls} type="number" min={1} max={1440} value={f.inviteHours} onChange={(e) => set({ inviteHours: Math.max(1, Math.min(1440, +e.target.value || 1)) })} /></Field>
            </section>
            <section>
              <H>Scoring rubric</H>
              {(() => { const sum = Object.values(f.weights).reduce((a, b) => a + (+b || 0), 0); return (<>
                <p className="mb-2 text-xs text-slate-500">Points for each part of the 100-point score. Applies to candidates who have not started yet.</p>
                <div className="grid gap-2 sm:grid-cols-2">{PARTS.map(([k, name, what]) => (
                  <label key={k} className="flex items-center gap-3 rounded-lg border border-slate-800 bg-slate-950 p-2.5">
                    <NumInput aria-label={`${name} points`} className={inputCls + " !w-20 text-center"} type="number" min={0} max={100} value={f.weights[k]} onChange={(e) => set({ weights: { ...f.weights, [k]: Math.max(0, Math.min(100, +e.target.value || 0)) } })} />
                    <span className="min-w-0"><span className="block text-sm font-medium text-slate-200">{name}</span><span className="block text-xs text-slate-500">{what}</span></span></label>))}</div>
                <div className="mt-2 flex items-center justify-between text-xs"><span className={sum === 100 ? "text-slate-400" : "font-medium text-red-300"}>Total: {sum} of 100{sum !== 100 ? " — the four parts must add up to 100" : ""}</span>
                  <button type="button" className="text-teal-200 underline" onClick={() => set({ weights: { ...W0 } })}>Reset to 40 / 10 / 30 / 20</button></div>
                <details className="mt-3 rounded-lg border border-slate-800 p-3">
                  <summary className="cursor-pointer text-sm font-medium text-slate-300">Prompt-quality rubric wording</summary>
                  <p className="mt-1 text-xs text-slate-500">What the evaluator looks for in each dimension. Leave a box empty to keep the problem&apos;s own wording.</p>
                  <div className="mt-2 space-y-2">{DIMS.map(([k, lbl]) => (
                    <Field key={k} label={lbl}><textarea className={inputCls} rows={2} maxLength={600} value={f.anchors[k] || ""} placeholder={f.problemAnchors[k] || "The problem's own wording"} onChange={(e) => set({ anchors: { ...f.anchors, [k]: e.target.value } })} /></Field>))}</div>
                </details>
              </>); })()}
            </section>
            <section>
              <H>Proctoring</H>
              <Toggle label="Enable proctoring" hint="Candidates are told exactly what is monitored and must consent before starting." checked={f.proctor.enabled} onChange={(v) => set({ proctor: { ...f.proctor, enabled: v } })} />
              <fieldset disabled={!f.proctor.enabled} className="mt-3 disabled:opacity-50">
                <legend className="mb-2 text-sm font-medium text-slate-200">Where candidates take the exam</legend>
                <div role="radiogroup" className="grid gap-2 sm:grid-cols-2">
                  {([
                    [true, "Safe Exam Browser", "Candidates install Safe Exam Browser and open their own exam file. Every check and the whole exam run locked inside it; other apps, sites and copy-paste are blocked, and only the exam pages open."],
                    [false, "Browser (no Safe Exam Browser)", "Candidates use Chrome or Edge. Full screen is required, leaving the tab is recorded and, with the camera on, the whole screen can be shared for live checks."],
                  ] as const).map(([seb, title, desc]) => {
                    const on = !!f.proctor.seb === seb;
                    return (
                      <button type="button" role="radio" aria-checked={on} key={title}
                        onClick={() => set({ proctor: { ...f.proctor, seb, ...(seb ? { fullscreen: false } : { fullscreen: true, tab_switch: true }) } })}
                        className={`rounded-lg border p-3 text-left transition-colors ${on ? "border-teal-400 bg-teal-400/10" : "border-slate-800 bg-slate-900 hover:border-slate-600"}`}>
                        <span className="flex items-center gap-2 text-sm font-semibold text-white"><span className={`grid h-4 w-4 place-items-center rounded-full border ${on ? "border-teal-300" : "border-slate-500"}`}>{on && <span className="h-2 w-2 rounded-full bg-teal-300" />}</span>{title}</span>
                        <span className="mt-1 block text-xs text-slate-400">{desc}</span>
                      </button>
                    );
                  })}
                </div>
              </fieldset>
              <div className="mt-3 grid gap-2 border-l-2 border-slate-800 pl-4 sm:grid-cols-2">
                <Toggle disabled={!f.proctor.enabled} label="Detect leaving the tab" checked={f.proctor.tab_switch} onChange={(v) => set({ proctor: { ...f.proctor, tab_switch: v } })} />
                <Toggle disabled={!f.proctor.enabled || !!f.proctor.seb} label={f.proctor.seb ? "Full screen (Safe Exam Browser is always full screen)" : "Require full screen"} checked={f.proctor.seb ? true : f.proctor.fullscreen} onChange={(v) => set({ proctor: { ...f.proctor, fullscreen: v } })} />
                <Toggle disabled={!f.proctor.enabled} label="Camera on (not recorded)" checked={f.proctor.webcam} onChange={(v) => set({ proctor: { ...f.proctor, webcam: v } })} />
                <Toggle disabled={!f.proctor.enabled} label="Microphone on (not recorded)" checked={f.proctor.microphone} onChange={(v) => set({ proctor: { ...f.proctor, microphone: v } })} />
                <Toggle disabled={!f.proctor.enabled || !f.proctor.webcam} label="Share entire screen (for live checks)" checked={!!f.proctor.screen_share} onChange={(v) => set({ proctor: { ...f.proctor, screen_share: v } })} />
                <Toggle disabled={!f.proctor.enabled} label="Room scan with phone (strict)" checked={!!f.proctor.room_scan} onChange={(v) => set({ proctor: { ...f.proctor, room_scan: v } })} />
                <Toggle disabled={!f.proctor.enabled || !f.proctor.webcam} label="Save video clips of flagged moments" checked={!!f.proctor.evidence_clips} onChange={(v) => set({ proctor: { ...f.proctor, evidence_clips: v } })} />
                <Toggle disabled={!f.proctor.enabled} label="Identity photo and face matching" checked={f.proctor.identity} onChange={(v) => set({ proctor: { ...f.proctor, identity: v, id_check: v ? f.proctor.id_check : false } })} />
                <Toggle disabled={!f.proctor.enabled} label="Government ID check (Aadhaar, PAN, passport, licence or voter ID)" checked={!!f.proctor.id_check} onChange={(v) => set({ proctor: { ...f.proctor, id_check: v, identity: v ? true : f.proctor.identity, webcam: v ? true : f.proctor.webcam } })} />
                <div className="flex items-center gap-2 text-sm"><span>Warnings allowed</span><NumInput aria-label="Warnings allowed" className={inputCls + " !w-16"} type="number" min={1} max={50} disabled={!f.proctor.enabled} value={f.proctor.max_warnings} onChange={(e) => set({ proctor: { ...f.proctor, max_warnings: +e.target.value } })} />
                  <select aria-label="What happens after the last warning" className={inputCls + " w-auto"} disabled={!f.proctor.enabled} value={f.proctor.policy} onChange={(e) => set({ proctor: { ...f.proctor, policy: e.target.value } })}><option value="flag">then flag</option><option value="auto_submit">then submit</option></select></div>
              </div>
            </section>
            {err && <Alert tone="error">{err}</Alert>}
            <div className="flex items-center justify-between gap-3 border-t border-slate-800 pt-4">
              <span className="text-xs text-slate-500">{f.id ? "Changes apply to candidates who have not started yet; those in progress keep their conditions." : "Next: invite candidates from the Invitations section."}</span>
              <div className="flex gap-2"><Button onClick={() => close(true)}>Cancel</Button><Button variant="primary" busy={busy} disabled={!f.title.trim() || f.title.trim().length < 3 || !f.vid || Object.values(f.weights).reduce((a, b) => a + (+b || 0), 0) !== 100} reason="Enter a name, choose a problem and make the score parts add up to 100" onClick={save}>{f.id ? "Save changes" : "Create assessment"}</Button></div>
            </div>
          </div>
        )}
      </Dialog>
      <Dialog open={!!confirmDel} onClose={() => setConfirmDel(null)} title="Delete this assessment?">
        <p className="text-sm text-slate-300">“{confirmDel?.title}” and its unused invitations will be permanently removed.</p>
        <div className="mt-4 flex justify-end gap-2"><Button onClick={() => setConfirmDel(null)}>Cancel</Button><Button variant="danger" onClick={() => { const a = confirmDel; setConfirmDel(null); act(() => api(`/assessments/${a.id}`, { method: "DELETE" }), "Deleted."); }}>Delete</Button></div>
      </Dialog>
    </Shell>
  );
}
