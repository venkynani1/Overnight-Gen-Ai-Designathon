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
  const newVersion = async (cid: string) => { try { const r = await api(`/challenges/${cid}/versions`, { method: "POST" }); qc.invalidateQueries({ queryKey: ["challenges"] }); router.push(`/admin/challenges/${r.version_id}`); } catch (x) { setErr((x as ApiError).message); } };
  return (
    <Shell roles={["ADMIN"]} title="Challenge library" actions={<Button variant="primary" onClick={() => setOpen(true)}>New challenge</Button>}>
      {err && <Alert tone="error" className="mb-3">{err}</Alert>}
      {q.isLoading ? <Spinner /> : (
        <div className="grid gap-3 md:grid-cols-2">{q.data!.map((c) => (
          <Card key={c.id} className="p-4">
            <div className="flex items-start justify-between gap-2"><div><div className="font-medium">{c.title}</div><div className="text-xs text-slate-500">{c.slug} · {c.difficulty} · Python</div></div>
              <Button size="sm" onClick={() => newVersion(c.id)} title="Published versions are immutable; edits go into a new draft version">New version</Button></div>
            <ul className="mt-3 space-y-1">{c.versions.map((v: any) => (
              <li key={v.id} className="flex items-center gap-2 text-sm"><Link className="text-teal-200 underline" href={`/admin/challenges/${v.id}`}>Version {v.version}</Link>
                <Badge tone={v.status === "PUBLISHED" ? "teal" : "amber"}>{v.status}</Badge><span className="text-xs text-slate-500">{v.tests} tests{v.validated ? " · validated on runner" : ""}</span></li>
            ))}</ul>
          </Card>
        ))}</div>
      )}
      <Dialog open={open} onClose={() => setOpen(false)} title="New challenge">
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
