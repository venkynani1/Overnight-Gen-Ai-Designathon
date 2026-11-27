"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { api, ApiError } from "@/lib/api";
import { Shell, StatusBadge } from "@/components/shell";
import { Alert, Button, Card, Field, inputCls, ModeBadge, Spinner } from "@/components/ui";

export default function Assessments() {
  const qc = useQueryClient();
  const ch = useQuery({ queryKey: ["challenges"], queryFn: () => api<any[]>("/challenges") });
  const as = useQuery({ queryKey: ["assessments"], queryFn: () => api<any[]>("/assessments") });
  const st = useQuery({ queryKey: ["status"], queryFn: () => api("/admin/status") });
  const published = (ch.data || []).flatMap((c) => c.versions.filter((v: any) => v.status === "PUBLISHED").map((v: any) => ({ id: v.id, label: `${c.title} — v${v.version} (Python)` })));
  const [f, setF] = useState({ title: "", vid: "", minutes: 45, budget: 15000, warn: "70, 90", emails: "candidate@forgeiq.demo" });
  const [res, setRes] = useState<any>(null); const [err, setErr] = useState<string | null>(null); const [busy, setBusy] = useState(false);
  const launch = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null); setBusy(true);
    try {
      const r = await api("/assessments", { body: { title: f.title, challenge_version_id: f.vid || published[0]?.id, time_limit_s: f.minutes * 60, token_budget: +f.budget,
        warn_thresholds: f.warn.split(",").map((x) => +x.trim() / 100), candidate_emails: f.emails.split(/[\s,;]+/).filter(Boolean) } });
      setRes(r); qc.invalidateQueries({ queryKey: ["assessments"] });
    } catch (x) { setErr((x as ApiError).message); } finally { setBusy(false); }
  };
  return (
    <Shell roles={["ADMIN"]} title="Assessments">
      <div className="grid gap-4 lg:grid-cols-5">
        <Card className="p-4 lg:col-span-2">
          <h2 className="mb-3 text-sm font-semibold">Configure and launch</h2>
          {st.data && <div className="mb-3 flex flex-wrap items-center gap-2 text-xs text-slate-600">New sessions will use: <ModeBadge mode={st.data.ai.mode} />{!st.data.ai.ready && <span className="text-red-700">{st.data.ai.reason}</span>}{!st.data.runner.ready && <span className="text-red-700">Runner not ready: {st.data.runner.reason}</span>}</div>}
          <form onSubmit={launch} className="space-y-3">
            <Field label="Assessment title"><input className={inputCls} required minLength={3} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} placeholder="e.g. Backend hiring — November" /></Field>
            <Field label="Challenge (published versions only)"><select className={inputCls} value={f.vid || published[0]?.id || ""} onChange={(e) => setF({ ...f, vid: e.target.value })}>{published.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}</select></Field>
            <div className="grid grid-cols-3 gap-3">
              <Field label="Time (min)"><input className={inputCls} type="number" min={5} max={240} value={f.minutes} onChange={(e) => setF({ ...f, minutes: +e.target.value })} /></Field>
              <Field label="Token budget"><input className={inputCls} type="number" min={1000} step={500} value={f.budget} onChange={(e) => setF({ ...f, budget: +e.target.value })} /></Field>
              <Field label="Warn at (%)"><input className={inputCls} value={f.warn} onChange={(e) => setF({ ...f, warn: e.target.value })} /></Field>
            </div>
            <Field label="Candidate emails" hint="One session and one single-use join link per candidate. Settings are locked onto each session at launch."><textarea className={inputCls} rows={3} required value={f.emails} onChange={(e) => setF({ ...f, emails: e.target.value })} /></Field>
            <p className="text-xs text-slate-500">Scoring is fixed: Prompt Quality 40 · Prompt Improvement 10 · Test Cases 30 · Debug Test Cases 20.</p>
            <Button variant="primary" type="submit" busy={busy} disabled={!published.length} reason="Publish a challenge version first">Launch assessment</Button>
          </form>
          {err && <Alert tone="error" className="mt-3">{err}</Alert>}
          {res && (
            <Alert tone="ok" className="mt-3" title="Launched">
              <p className="text-xs">{res.note}</p>
              <ul className="mt-2 space-y-2">{res.sessions.map((s: any) => (
                <li key={s.session_id} className="text-xs"><div className="font-medium">{s.email}</div><div className="break-all font-mono">{s.join_url}</div>
                  <button className="underline" onClick={() => navigator.clipboard?.writeText(s.join_url)}>Copy join link</button></li>
              ))}</ul>
            </Alert>
          )}
        </Card>
        <Card className="p-4 lg:col-span-3">
          <h2 className="mb-3 text-sm font-semibold">Launched assessments</h2>
          {as.isLoading ? <Spinner /> : (
            <ul className="divide-y divide-slate-100">{(as.data || []).map((a) => (
              <li key={a.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                <div><Link className="font-medium text-teal-800 underline" href={`/review/${a.id}`}>{a.title}</Link>
                  <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-600"><ModeBadge mode={a.mode} />{a.challenge} v{a.challenge_version} · {Math.round(a.time_limit_s / 60)} min · {a.token_budget.toLocaleString()} tokens · warn {a.warn_thresholds.map((t: number) => `${Math.round(t * 100)}%`).join("/")}</div></div>
                <div className="flex flex-wrap gap-1">{Object.entries(a.status_counts).map(([k, v]) => <span key={k} className="flex items-center gap-1"><StatusBadge s={k} /><span className="text-xs">{v as number}</span></span>)}</div>
              </li>
            ))}</ul>
          )}
        </Card>
      </div>
    </Shell>
  );
}
