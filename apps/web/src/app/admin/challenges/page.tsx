"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Download, Loader2, PenLine, Sparkles, Upload } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { Shell } from "@/components/shell";
import { Alert, Badge, Button, Card, Dialog, Field, inputCls, Spinner } from "@/components/ui";

async function download(path: string, name: string) {
  const res = await fetch(`/api${path}`, { credentials: "include" });
  if (!res.ok) throw new Error("Download failed");
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a"); a.href = url; a.download = name; a.click(); URL.revokeObjectURL(url);
}

type Way = "ai" | "upload" | "write";
const WAYS: { id: Way; label: string; icon: any; text: string }[] = [
  { id: "ai", label: "Generate with AI", icon: Sparkles, text: "Describe the topic. The AI writes the statement, tests and a reference solution, and HexaIQ checks them in the runner." },
  { id: "upload", label: "Upload a template", icon: Upload, text: "Fill the Excel template (an example problem is already in it) and upload it." },
  { id: "write", label: "Write it myself", icon: PenLine, text: "Start an empty draft and write the statement, tests and solution in the editor." },
];

export default function Challenges() {
  const q = useQuery({ queryKey: ["challenges"], queryFn: () => api<any[]>("/challenges") });
  const qc = useQueryClient(); const router = useRouter();
  const [open, setOpen] = useState(false); const [way, setWay] = useState<Way>("ai");
  const [form, setForm] = useState({ slug: "", title: "", difficulty: "medium" }); const [err, setErr] = useState<string | null>(null);
  const [gen, setGen] = useState({ topic: "", difficulty: "medium", public_tests: 3, hidden_tests: 5 });
  const [busy, setBusy] = useState(false); const [result, setResult] = useState<any>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const [edit, setEdit] = useState<any>(null);
  const [fLevel, setFLevel] = useState(""); const [fText, setFText] = useState("");

  const openNew = () => { setErr(null); setResult(null); setOpen(true); };
  const done = async (r: any) => { setResult(r); await qc.invalidateQueries({ queryKey: ["challenges"] }); };
  const create = async (e: React.FormEvent) => { e.preventDefault(); try { const r = await api("/challenges", { body: form }); router.push(`/admin/challenges/${r.version_id}`); } catch (x) { setErr((x as ApiError).message); } };
  const generate = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr(null); setResult(null);
    try { await done(await api("/builder/problem", { body: gen })); } catch (x) { setErr((x as ApiError).message); } finally { setBusy(false); }
  };
  const onUpload = async (file: File) => {
    setBusy(true); setErr(null); setResult(null);
    try {
      const b = new Uint8Array(await file.arrayBuffer()); let bin = ""; for (let i = 0; i < b.length; i++) bin += String.fromCharCode(b[i]);
      await done(await api("/problems/upload", { body: { filename: file.name, content_b64: btoa(bin) } }));
    } catch (x) { setErr((x as ApiError).message); } finally { setBusy(false); }
  };
  const saveEdit = async (e: React.FormEvent) => { e.preventDefault(); try {
    await api(`/challenges/${edit.id}`, { method: "PATCH", body: { title: edit.title, difficulty: edit.difficulty } });
    await api(`/challenges/${edit.id}/bank`, { method: "PATCH", body: { role: edit.role || "", level: edit.level || "" } });
    setEdit(null); qc.invalidateQueries({ queryKey: ["challenges"] }); } catch (x) { setErr((x as ApiError).message); } };
  const roles = Array.from(new Set((q.data || []).map((c: any) => c.role).filter(Boolean))) as string[];
  const shown = (q.data || []).filter((c: any) => (!fLevel || (c.level || "") === fLevel) && (!fText || c.title.toLowerCase().includes(fText.toLowerCase())));
  const newVersion = async (cid: string) => { try { const r = await api(`/challenges/${cid}/versions`, { method: "POST" }); qc.invalidateQueries({ queryKey: ["challenges"] }); router.push(`/admin/challenges/${r.version_id}`); } catch (x) { setErr((x as ApiError).message); } };

  return (
    <Shell roles={["ADMIN"]} title="Problems" actions={<Button variant="primary" onClick={openNew}>New problem</Button>}>
      {err && !open && <Alert tone="error" className="mb-3">{err}</Alert>}
      <p className="mb-3 text-sm text-slate-400">Your question bank, plus the HexaIQ library. Open any version to read it and see what changed from the version before.</p>
      <div className="mb-4 flex flex-wrap gap-2">
        <input aria-label="Search problems" className={inputCls + " !w-56"} placeholder="Search by name" value={fText} onChange={(e) => setFText(e.target.value)} />
        <select aria-label="Filter by level" className={inputCls + " !w-auto"} value={fLevel} onChange={(e) => setFLevel(e.target.value)}><option value="">All levels</option><option value="junior">Junior</option><option value="mid">Mid</option><option value="senior">Senior</option></select>
        <Button className="ml-auto" onClick={() => download("/problem-template.xlsx", "hexaiq-problem-template.xlsx").catch(() => setErr("Download failed."))}><Download className="h-4 w-4" aria-hidden />Sample template</Button>
      </div>
      {q.isLoading ? <Spinner /> : (
        <div className="grid gap-3 md:grid-cols-2">{shown.map((c: any) => (
          <Card key={c.id} className="p-4">
            <div className="flex items-start justify-between gap-2"><div><div className="font-medium">{c.title}</div><div className="text-xs text-slate-500">{c.difficulty}{c.role ? ` · ${c.role}` : ""}{c.level ? ` · ${c.level}` : ""}{c.library ? " · HexaIQ library (read-only)" : ""}</div></div>
              {!c.library && <div className="flex gap-1.5"><Button size="sm" variant="ghost" onClick={() => setEdit({ id: c.id, title: c.title, difficulty: c.difficulty, role: c.role || "", level: c.level || "" })}>Details</Button>
                <Button size="sm" onClick={() => newVersion(c.id)} title="Published versions are fixed so attempts in progress never change; edits go into a new draft version">Edit content</Button></div>}</div>
            <ul className="mt-3 space-y-1">{c.versions.map((v: any) => (
              <li key={v.id} className="flex items-center gap-2 text-sm"><Link className="text-teal-200 underline" href={`/admin/challenges/${v.id}`}>Version {v.version}</Link>
                <Badge tone={v.status === "PUBLISHED" ? "teal" : "amber"}>{v.status}</Badge><span className="text-xs text-slate-500">{v.tests} tests{v.validated ? " · validated on runner" : ""}</span></li>
            ))}</ul>
          </Card>
        ))}</div>
      )}
      <Dialog open={!!edit} onClose={() => setEdit(null)} title="Problem details">
        {edit && <form onSubmit={saveEdit} className="space-y-3">
          <Field label="Title"><input className={inputCls} required minLength={3} value={edit.title} onChange={(e) => setEdit({ ...edit, title: e.target.value })} /></Field>
          <Field label="Difficulty"><select className={inputCls} value={edit.difficulty} onChange={(e) => setEdit({ ...edit, difficulty: e.target.value })}><option>easy</option><option>medium</option><option>hard</option></select></Field>
          <Field label="Role" hint="Used to compare results by role in Analytics. For example Backend, Data, Full-stack"><input className={inputCls} list="roles" maxLength={60} value={edit.role} onChange={(e) => setEdit({ ...edit, role: e.target.value })} /><datalist id="roles">{roles.map((r) => <option key={r} value={r} />)}</datalist></Field>
          <Field label="Level"><select className={inputCls} value={edit.level} onChange={(e) => setEdit({ ...edit, level: e.target.value })}><option value="">Any level</option><option value="junior">Junior</option><option value="mid">Mid</option><option value="senior">Senior</option></select></Field>
          <p className="text-xs text-slate-500">To change the statement, tests or solution, use “Edit content”: it makes a new version, which you can then pick in each assessment.</p>
          <div className="flex justify-end gap-2"><Button type="button" onClick={() => setEdit(null)}>Cancel</Button><Button variant="primary" type="submit">Save</Button></div>
        </form>}
      </Dialog>
      <Dialog open={open} onClose={() => !busy && setOpen(false)} title="New problem" wide>
        <div className="space-y-4">
          <div className="grid gap-2 sm:grid-cols-3" role="radiogroup" aria-label="How to create the problem">{WAYS.map((w) => (
            <button key={w.id} type="button" role="radio" aria-checked={way === w.id} disabled={busy} onClick={() => { setWay(w.id); setErr(null); setResult(null); }}
              className={clsx("rounded-lg border p-3 text-left text-sm transition-colors", way === w.id ? "border-teal-600 bg-teal-500/10" : "border-slate-800 hover:border-slate-700")}>
              <span className="flex items-center gap-1.5 font-semibold text-slate-100"><w.icon className="h-4 w-4 text-teal-300" aria-hidden />{w.label}</span>
              <span className="mt-1 block text-xs text-slate-400">{w.text}</span></button>))}</div>

          {way === "ai" && <form onSubmit={generate} className="space-y-3">
            <Field label="Topic or scenario" hint="For example: group payments by customer and flag those over a limit; or: find the longest streak of daily logins"><textarea className={inputCls} rows={3} required minLength={3} maxLength={300} value={gen.topic} onChange={(e) => setGen({ ...gen, topic: e.target.value })} /></Field>
            <div className="grid gap-3 sm:grid-cols-3">
              <Field label="Difficulty"><select className={inputCls} value={gen.difficulty} onChange={(e) => setGen({ ...gen, difficulty: e.target.value })}><option>easy</option><option>medium</option><option>hard</option></select></Field>
              <Field label="Public tests"><input className={inputCls} type="number" min={1} max={6} value={gen.public_tests} onChange={(e) => setGen({ ...gen, public_tests: +e.target.value })} /></Field>
              <Field label="Hidden tests"><input className={inputCls} type="number" min={2} max={12} value={gen.hidden_tests} onChange={(e) => setGen({ ...gen, hidden_tests: +e.target.value })} /></Field>
            </div>
            <div className="flex items-center justify-end gap-2">{busy && <span className="mr-auto flex items-center gap-2 text-xs text-slate-400"><Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden />Writing the problem and running its reference solution against every test. This takes up to a minute.</span>}
              <Button type="button" disabled={busy} onClick={() => setOpen(false)}>Cancel</Button><Button variant="primary" type="submit" busy={busy}><Sparkles className="h-4 w-4" aria-hidden />Generate and check</Button></div>
          </form>}

          {way === "upload" && <div className="space-y-3 text-sm">
            <ol className="list-decimal space-y-1 pl-5 text-slate-300">
              <li>Download the sample template. It already holds a complete example problem you can copy.</li>
              <li>Fill the Problem and Test cases sheets. Leave expected outputs blank to have them computed from your solution.</li>
              <li>For the debug round, leave the debug fields empty (the AI plants a bug of any kind), flip one comparison, or paste your solution with any bug you choose in debug_buggy_code.</li>
            </ol>
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => download("/problem-template.xlsx", "hexaiq-problem-template.xlsx").catch(() => setErr("Download failed."))}><Download className="h-4 w-4" aria-hidden />Download sample template</Button>
              <input ref={fileRef} type="file" accept=".xlsx" className="hidden" onChange={(e) => { const x = e.target.files?.[0]; if (x) onUpload(x); e.target.value = ""; }} />
              <Button variant="primary" busy={busy} onClick={() => fileRef.current?.click()}><Upload className="h-4 w-4" aria-hidden />Upload filled template</Button>
            </div>
            {busy && <p className="text-xs text-slate-500">Checking your reference solution and the debug bug against every test in the isolated runner…</p>}
          </div>}

          {way === "write" && <form onSubmit={create} className="space-y-3">
            <Field label="Title"><input className={inputCls} required minLength={3} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></Field>
            <Field label="Slug" hint="Lowercase letters, digits and hyphens."><input className={inputCls} required pattern="[a-z0-9-]{3,60}" value={form.slug} onChange={(e) => setForm({ ...form, slug: e.target.value })} /></Field>
            <Field label="Difficulty"><select className={inputCls} value={form.difficulty} onChange={(e) => setForm({ ...form, difficulty: e.target.value })}><option>easy</option><option>medium</option><option>hard</option></select></Field>
            <div className="flex justify-end gap-2"><Button type="button" onClick={() => setOpen(false)}>Cancel</Button><Button variant="primary" type="submit">Create draft</Button></div>
          </form>}

          {err && <Alert tone="error">{err}</Alert>}
          {result && (result.ok
            ? <Alert tone="ok" title={`“${result.title}” is published`}>Checked with {result.tests} tests. Pick it in any assessment, or <Link className="underline" href={`/admin/challenges/${result.challenge_version_id}`}>open it to review</Link>.</Alert>
            : <Alert tone="error" title="Not published">{result.note && <p>{result.note}</p>}<ul className="ml-4 list-disc">{(result.errors || []).map((x: string) => <li key={x}>{x}</li>)}</ul>
              {result.challenge_version_id && <p className="mt-1">The draft was kept: <Link className="underline" href={`/admin/challenges/${result.challenge_version_id}`}>open it to fix</Link>.</p>}</Alert>)}
        </div>
      </Dialog>
    </Shell>
  );
}
