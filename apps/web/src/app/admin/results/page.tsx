"use client";
import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { Download, FileSpreadsheet } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { api, ApiError, score, when } from "@/lib/api";
import { Shell, StatusBadge } from "@/components/shell";
import { Alert, Badge, Button, Card, Spinner, Stagger, Stat, inputCls, toast } from "@/components/ui";

async function download(path: string, name: string, onErr: (m: string) => void) {
  const res = await fetch(`/api${path}`, { credentials: "include" });
  if (!res.ok) { onErr("The download failed. Please try again."); return; }
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a"); a.href = url; a.download = name; a.click(); URL.revokeObjectURL(url);
}

function Similarity({ aid }: { aid: string }) {
  const [on, setOn] = useState(false);
  const q = useQuery({ queryKey: ["similarity", aid], queryFn: () => api(`/assessments/${aid}/similarity`), enabled: on });
  return (
    <Card className="mt-4 p-4">
      <div className="flex flex-wrap items-center justify-between gap-3"><div><h3 className="font-semibold text-slate-100">Similarity check</h3>
        <p className="text-sm text-slate-400">Finds candidates on the same problem whose own prompts or final code are unusually alike. Evidence for a reviewer; it never changes a score.</p></div>
        <Button size="sm" onClick={() => (on ? q.refetch() : setOn(true))} busy={q.isFetching}>{on ? "Check again" : "Run similarity check"}</Button></div>
      {q.data && (q.data.pairs.length === 0 ? <p className="mt-3 text-sm text-slate-300">No unusual similarity among {q.data.compared} pair(s) compared.</p> : (
        <div className="mt-3 overflow-x-auto"><table className="w-full text-sm"><thead><tr className="border-b text-left"><th className="py-2">Candidates</th><th>Problem</th><th className="text-right">Prompts alike</th><th className="text-right">Code alike</th><th className="px-2">Level</th><th>Shared wording</th></tr></thead>
          <tbody>{q.data.pairs.map((p: any, i: number) => (
            <tr key={i} className="border-b border-slate-900 align-top"><td className="py-2"><Link className="text-teal-200 underline" href={`/review/session/${p.a.session_id}`}>{p.a.candidate}</Link> and <Link className="text-teal-200 underline" href={`/review/session/${p.b.session_id}`}>{p.b.candidate}</Link></td>
              <td>{p.problem}</td><td className="text-right tabular-nums">{Math.round(p.prompt_similarity * 100)}%</td><td className="text-right tabular-nums">{Math.round(p.code_similarity * 100)}%</td>
              <td className="px-2"><Badge tone={p.level === "high" ? "red" : "amber"}>{p.level === "high" ? "high" : "review"}</Badge></td><td className="max-w-[28ch] text-xs text-slate-400">{p.shared_phrase ? `“${p.shared_phrase}…”` : "—"}</td></tr>))}</tbody></table>
          <p className="mt-2 text-xs text-slate-400">{q.data.method}</p></div>))}
    </Card>
  );
}

function Detail({ aid }: { aid: string }) {
  const q = useQuery({ queryKey: ["assessment", aid], queryFn: () => api(`/assessments/${aid}`) });
  const [err, setErr] = useState<string | null>(null);
  const d = q.data;
  if (!d) return <Spinner />;
  const slug = d.title.toLowerCase().replace(/[^a-z0-9]+/g, "-").slice(0, 40);
  const real = d.is_synthetic ? d.rows : d.rows.filter((r: any) => !r.is_synthetic);
  const scored = real.filter((r: any) => r.total !== null);
  const avg = scored.length ? scored.reduce((s: number, r: any) => s + r.total, 0) / scored.length : null;
  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div><h2 className="text-lg font-semibold">{d.title}</h2><p className="text-sm text-slate-500">{d.challenge} · pass mark {d.pass_mark}% · {Math.round(d.time_limit_s / 60)} min</p></div>
        <div className="flex flex-wrap gap-2">
          <Button variant="primary" onClick={() => download(`/assessments/${aid}/score-sheet.xlsx`, `hexaiq-scores-${slug}.xlsx`, setErr)}><Download className="h-4 w-4" aria-hidden />Download score sheet (.xlsx)</Button>
          <Button onClick={() => download(`/assessments/${aid}/export.xlsx`, `hexaiq-full-report-${slug}.xlsx`, setErr)}><FileSpreadsheet className="h-4 w-4" aria-hidden />Full report</Button>
          {d.proctoring?.seb && <Button onClick={() => download(`/assessments/${aid}/seb-config`, `hexaiq-${slug}.seb`, setErr)}>Safe Exam Browser file</Button>}
        </div>
      </div>
      {err && <Alert tone="error" className="mb-3">{err}</Alert>}
      {d.is_synthetic && <Alert tone="warn" className="mb-3" title="Synthetic demonstration data">These five candidates are authored examples (prompts, token usage and scores) that show how HexaIQ reports results. They are not real participants.</Alert>}
      {!d.is_synthetic && d.rows.some((r: any) => r.is_synthetic) && <Alert tone="info" className="mb-3" title="Includes sample attempts">Rows marked “Sample” are authored demonstration attempts on this problem, not real candidates. They are left out of the figures below, the dashboard, analytics and billing.</Alert>}
      <Stagger className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">{[["Invited", real.length], ["Scored", scored.length], ["Average score", avg === null ? "—" : score(avg)],
        ["Passed", scored.filter((r: any) => r.total >= d.pass_mark).length]].map(([k, v]) => (
        <Stat key={k as string} label={k as string} value={v as any} />))}</Stagger>
      <Card className="overflow-x-auto">
        <table className="w-full min-w-[62rem] text-sm"><thead><tr className="whitespace-nowrap border-b bg-slate-950/50 text-left text-xs text-slate-500">
          <th className="p-2.5">Candidate</th><th>Status</th><th className="text-right">Prompt quality</th><th className="text-right">Improvement</th><th className="text-right">Build tests</th><th className="text-right">Debug tests</th><th className="text-right">Total /100</th><th className="px-2">Result</th><th className="px-2" title="Monitoring signals by severity (advisory, never a penalty)">Integrity</th><th className="px-2">Decision</th><th><span className="sr-only">Actions</span></th></tr></thead>
          <tbody>{d.rows.length === 0 ? <tr><td colSpan={11} className="p-6 text-center text-slate-500">No candidates yet. Invite them from the Invitations section.</td></tr> : d.rows.map((r: any) => (
            <tr key={r.session_id} className="border-b border-slate-900">
              <td className="p-2.5"><div className="font-medium">{r.candidate}{r.is_synthetic && !d.is_synthetic && <span className="ml-1.5 rounded bg-amber-400/15 px-1.5 py-0.5 text-[11px] font-medium text-amber-200">Sample</span>}{r.attempt > 1 && <span className="ml-1.5 rounded bg-slate-900 px-1.5 py-0.5 text-[11px] font-medium text-slate-400">Attempt {r.attempt}</span>}</div>{r.email && <div className="text-xs text-slate-500">{r.email}</div>}{r.problem_count > 1 && <div className="text-xs font-medium text-teal-200">Problem {r.problem_index + 1} of {r.problem_count} · {r.problem_title}</div>}</td>
              <td><StatusBadge s={r.status} /></td>
              {["PROMPT_QUALITY", "PROMPT_IMPROVEMENT", "TEST_CASES", "DEBUG_TEST_CASES"].map((k) => <td key={k} className="text-right tabular-nums">{score(r.scores[k])}</td>)}
              <td className="text-right font-semibold tabular-nums">{score(r.total)}</td>
              <td className="px-2">{r.total === null ? <span className="text-xs text-slate-500">not finished</span> : <Badge tone={r.total >= d.pass_mark ? "teal" : "red"}>{r.total >= d.pass_mark ? "pass" : "below"}</Badge>}
                {r.review_status === "REVIEW_REQUIRED" && <div className="text-[11px] text-amber-300">prompt marks to confirm</div>}</td>
              <td className="px-2">{r.integrity && (r.integrity.high + r.integrity.medium + r.integrity.low) > 0
                ? <span title={`High ${r.integrity.high} · Medium ${r.integrity.medium} · Low ${r.integrity.low} · risk ${r.integrity.risk_score}/100`}>
                    <Badge tone={r.integrity.risk_level === "high" ? "red" : r.integrity.risk_level === "medium" ? "amber" : "slate"}>
                      {r.integrity.risk_level} · {r.integrity.high}/{r.integrity.medium}/{r.integrity.low}</Badge></span>
                : <span className="text-xs text-slate-500">none</span>}</td>
              <td className="px-2"><select aria-label={`Hiring decision for ${r.candidate}`} className={inputCls + " h-8 !w-[8.5rem] min-w-[8.5rem] py-0 text-xs"} value={r.decision || ""} disabled={d.is_synthetic || r.is_synthetic}
                onChange={async (e) => { try { await api(`/sessions/${r.session_id}/decision`, { method: "PATCH", body: { decision: e.target.value || null } }); q.refetch(); toast("Decision saved."); } catch (x) { toast((x as ApiError).message); } }}>
                <option value="">Not decided</option><option value="SHORTLISTED">Shortlisted</option><option value="HIRED">Hired</option><option value="ON_HOLD">On hold</option><option value="REJECTED">Rejected</option></select></td>
              <td className="pr-2 text-right"><span className="inline-flex items-center gap-2">{r.total !== null && <Link className="text-teal-200 underline" href={`/review/session/${r.session_id}`}>Scorecard</Link>}
                {r.total !== null && !d.is_synthetic && !r.is_synthetic && <button className="text-xs text-slate-300 underline underline-offset-2" onClick={async () => {
                  try { const l = await api(`/sessions/${r.session_id}/share`, { body: { days: 14 } }); await navigator.clipboard?.writeText(l.url).catch(() => {}); toast(`Read-only link copied (valid 14 days): ${l.url}`); } catch (x) { toast((x as ApiError).message); } }}>Share</button>}</span></td>
            </tr>))}</tbody></table>
      </Card>
      <p className="mt-2 text-xs text-slate-500">Open a scorecard to see the evidence behind each mark and to confirm or adjust the prompt marks. “Share” copies a read-only link to the scorecard for people outside HexaIQ.</p>
      {!d.is_synthetic && <Similarity aid={aid} />}
    </div>
  );
}

function Page() {
  const params = useSearchParams();
  const as = useQuery({ queryKey: ["assessments"], queryFn: () => api<any[]>("/assessments") });
  const list = (as.data || []).filter((a) => !a.is_synthetic);
  const samples = (as.data || []).filter((a) => a.is_synthetic && !a.archived);
  const [aid, setAid] = useState(params.get("a") || "");
  useEffect(() => { if (!aid && list.length) setAid(list[0].id); }, [list.length]); // eslint-disable-line
  return (
    <Shell roles={["ADMIN"]} title="Results">
      {as.isLoading ? <Spinner /> : !list.length && !samples.length ? <Card className="p-8 text-center text-sm text-slate-500">No assessments yet.</Card> : (
        <div className="grid gap-4 lg:grid-cols-4">
          <label className="block lg:hidden"><span className="sr-only">Assessment</span>
            <select className={inputCls} value={aid} onChange={(e) => setAid(e.target.value)}>{list.map((a) => <option key={a.id} value={a.id}>{a.title} · {a.sessions} candidate(s)</option>)}{samples.map((a) => <option key={a.id} value={a.id}>Sample scorecards (synthetic)</option>)}</select></label>
          <div className="hidden max-h-[calc(100vh-10rem)] space-y-2 overflow-auto pr-1 lg:block">{list.map((a) => (
            <button key={a.id} onClick={() => setAid(a.id)} className={clsx("w-full rounded-[10px] border p-3 text-left text-sm transition-colors", aid === a.id ? "border-teal-500/60 bg-teal-500/10 shadow-[inset_2px_0_0_#d7f12c]" : "border-slate-800 bg-slate-900 hover:border-slate-700")}>
              <div className="font-medium">{a.title}</div><div className="text-xs text-slate-500">{a.sessions} candidate(s){a.archived ? " · archived" : ""} · created {when(a.created_at)}</div></button>))}
            {samples.length > 0 && <div className="pt-3 text-[13px] font-medium text-slate-400">Sample scorecards</div>}
            {samples.map((a) => (
            <button key={a.id} onClick={() => setAid(a.id)} className={clsx("w-full rounded-md border p-3 text-left text-sm", aid === a.id ? "border-teal-700 bg-teal-500/10" : "border-dashed border-slate-700 bg-slate-900 hover:bg-slate-950")}>
              <div className="font-medium">Five synthetic candidates</div><div className="text-xs text-slate-500">Authored demonstration data, clearly labelled</div></button>))}</div>
          <div className="min-w-0 lg:col-span-3">{aid && <Detail key={aid} aid={aid} />}</div>
        </div>)}
    </Shell>
  );
}

export default function Results() { return <Suspense><Page /></Suspense>; }
