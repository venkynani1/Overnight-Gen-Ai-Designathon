"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { api, ApiError } from "@/lib/api";
import { Shell } from "@/components/shell";
import { Alert, Badge, Button, Card, Dialog, Field, inputCls, Spinner } from "@/components/ui";

export default function Challenges() {
  const q = useQuery({ queryKey: ["challenges"], queryFn: () => api<any[]>("/challenges") });
  const qc = useQueryClient(); const router = useRouter();
  const [open, setOpen] = useState(false); const [form, setForm] = useState({ slug: "", title: "", difficulty: "medium" }); const [err, setErr] = useState<string | null>(null);
  const create = async (e: React.FormEvent) => { e.preventDefault(); try { const r = await api("/challenges", { body: form }); router.push(`/admin/challenges/${r.version_id}`); } catch (x) { setErr((x as ApiError).message); } };
  const [edit, setEdit] = useState<any>(null);
  const [fRole, setFRole] = useState(""); const [fLevel, setFLevel] = useState(""); const [fText, setFText] = useState("");
  const saveEdit = async (e: React.FormEvent) => { e.preventDefault(); try {
    await api(`/challenges/${edit.id}`, { method: "PATCH", body: { title: edit.title, difficulty: edit.difficulty } });
    await api(`/challenges/${edit.id}/bank`, { method: "PATCH", body: { role: edit.role || "", level: edit.level || "" } });
    setEdit(null); qc.invalidateQueries({ queryKey: ["challenges"] }); } catch (x) { setErr((x as ApiError).message); } };
  const roles = Array.from(new Set((q.data || []).map((c: any) => c.role).filter(Boolean))) as string[];
  const shown = (q.data || []).filter((c: any) => (!fRole || (c.role || "") === fRole) && (!fLevel || (c.level || "") === fLevel) && (!fText || c.title.toLowerCase().includes(fText.toLowerCase())));
  const newVersion = async (cid: string) => { try { const r = await api(`/challenges/${cid}/versions`, { method: "POST" }); qc.invalidateQueries({ queryKey: ["challenges"] }); router.push(`/admin/challenges/${r.version_id}`); } catch (x) { setErr((x as ApiError).message); } };
  return (
    <Shell roles={["ADMIN"]} title="Problems" actions={<Button variant="primary" onClick={() => setOpen(true)}>New problem</Button>}>
      {err && <Alert tone="error" className="mb-3">{err}</Alert>}
      <p className="mb-3 text-sm text-slate-400">Your question bank. Tag problems with a role and level to find them quickly and to compare results by role in Analytics.</p>
      <div className="mb-4 flex flex-wrap gap-2">
        <input aria-label="Search problems" className={inputCls + " !w-56"} placeholder="Search by name" value={fText} onChange={(e) => setFText(e.target.value)} />
        <select aria-label="Filter by role" className={inputCls + " !w-auto"} value={fRole} onChange={(e) => setFRole(e.target.value)}><option value="">All roles</option>{roles.map((r) => <option key={r}>{r}</option>)}</select>
        <select aria-label="Filter by level" className={inputCls + " !w-auto"} value={fLevel} onChange={(e) => setFLevel(e.target.value)}><option value="">All levels</option><option value="junior">Junior</option><option value="mid">Mid</option><option value="senior">Senior</option></select>
      </div>
      {q.isLoading ? <Spinner /> : (
        <div className="grid gap-3 md:grid-cols-2">{shown.map((c: any) => (
          <Card key={c.id} className="p-4">
            <div className="flex items-start justify-between gap-2"><div><div className="font-medium">{c.title}</div><div className="text-xs text-slate-500">{c.difficulty}{c.role ? ` · ${c.role}` : ""}{c.level ? ` · ${c.level}` : ""}{c.library ? " · HexaIQ library" : ""}</div></div>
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
          <Field label="Role" hint="For example Backend, Data, Full-stack"><input className={inputCls} list="roles" maxLength={60} value={edit.role} onChange={(e) => setEdit({ ...edit, role: e.target.value })} /><datalist id="roles">{roles.map((r) => <option key={r} value={r} />)}</datalist></Field>
          <Field label="Level"><select className={inputCls} value={edit.level} onChange={(e) => setEdit({ ...edit, level: e.target.value })}><option value="">Any level</option><option value="junior">Junior</option><option value="mid">Mid</option><option value="senior">Senior</option></select></Field>
          <p className="text-xs text-slate-500">To change the statement, tests or solution, use “Edit content”: it makes a new version, which you can then pick in each assessment.</p>
          <div className="flex justify-end gap-2"><Button type="button" onClick={() => setEdit(null)}>Cancel</Button><Button variant="primary" type="submit">Save</Button></div>
        </form>}
      </Dialog>
      <Dialog open={open} onClose={() => setOpen(false)} title="New problem">
        <form onSubmit={create} className="space-y-3">
          <Field label="Title"><input className={inputCls} required minLength={3} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></Field>
          <Field label="Slug" hint="Lowercase letters, digits and hyphens."><input className={inputCls} required pattern="[a-z0-9-]{3,60}" value={form.slug} onChange={(e) => setForm({ ...form, slug: e.target.value })} /></Field>
          <Field label="Difficulty"><select className={inputCls} value={form.difficulty} onChange={(e) => setForm({ ...form, difficulty: e.target.value })}><option>easy</option><option>medium</option><option>hard</option></select></Field>
          <div className="flex justify-end gap-2"><Button type="button" onClick={() => setOpen(false)}>Cancel</Button><Button variant="primary" type="submit">Create draft</Button></div>
        </form>
      </Dialog>
    </Shell>
  );
}
