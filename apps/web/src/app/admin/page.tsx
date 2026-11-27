"use client";
import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, XCircle } from "lucide-react";
import Link from "next/link";
import { api, fmt } from "@/lib/api";
import { Shell, StatusBadge } from "@/components/shell";
import { Alert, Badge, Button, Card, ModeBadge, Spinner } from "@/components/ui";

const Ready = ({ ok, label, detail }: { ok: boolean; label: string; detail?: string }) => (
  <li className="flex items-start gap-2 py-1.5 text-sm">{ok ? <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-teal-700" aria-label="Ready" /> : <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-700" aria-label="Not ready" />}
    <div><span className="font-medium">{label}</span> — {ok ? "ready" : "not ready"}{detail && <div className="text-xs text-slate-600">{detail}</div>}</div></li>
);

export default function AdminOverview() {
  const ov = useQuery({ queryKey: ["overview"], queryFn: () => api("/admin/overview") });
  const st = useQuery({ queryKey: ["status"], queryFn: () => api("/admin/status") });
  const as = useQuery({ queryKey: ["assessments"], queryFn: () => api<any[]>("/assessments") });
  return (
    <Shell roles={["ADMIN"]} title="Overview" actions={<Link href="/admin/assessments"><Button variant="primary">Launch an assessment</Button></Link>}>
      {ov.data?.stats && (
        <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-6">{[
          ["Assessments", ov.data.stats.assessments_total, `${ov.data.stats.assessments_active} active`], ["Candidates invited", ov.data.stats.candidates_invited, `${ov.data.stats.candidates_started} started`],
          ["Completion rate", ov.data.stats.completion_rate === null ? "—" : `${ov.data.stats.completion_rate}%`, "of those who started"], ["Average score", ov.data.stats.average_score ?? "—", "out of 100"],
          ["Passed", ov.data.stats.passed, "at or above pass mark"], ["Below pass mark", ov.data.stats.failed, "scored candidates"]].map(([k, v, sub]) => (
          <Card key={k as string} className="p-4"><div className="text-xs font-medium uppercase tracking-wide text-slate-500">{k}</div><div className="mt-1 text-2xl font-semibold tabular-nums">{v as any}</div><div className="text-xs text-slate-500">{sub}</div></Card>))}</div>)}
      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="p-4 lg:col-span-2">
          <h2 className="mb-2 text-sm font-semibold">Assessments</h2>
          {as.isLoading ? <Spinner /> : !as.data?.length ? <p className="text-sm text-slate-600">No assessments yet.</p> : (
            <div className="overflow-x-auto"><table className="w-full text-sm"><thead><tr className="border-b border-slate-200 text-left text-xs uppercase text-slate-500"><th className="py-1.5 pr-3">Assessment</th><th className="pr-3">Source</th><th className="pr-3">Sessions</th><th>Completion</th></tr></thead>
              <tbody>{as.data.map((a) => (
                <tr key={a.id} className="border-b border-slate-100"><td className="py-2 pr-3"><Link className="font-medium text-teal-800 underline" href={`/review/${a.id}`}>{a.title}</Link><div className="text-xs text-slate-500">{a.challenge} v{a.challenge_version} · {a.model}</div></td>
                  <td className="pr-3"><ModeBadge mode={a.mode} /></td><td className="pr-3 tabular-nums">{a.sessions}</td>
                  <td><div className="flex flex-wrap gap-1">{Object.entries(a.status_counts).map(([k, v]) => <span key={k} className="flex items-center gap-1"><StatusBadge s={k} /><span className="text-xs tabular-nums">{v as number}</span></span>)}</div></td></tr>
              ))}</tbody></table></div>
          )}
        </Card>
        <Card className="p-4">
          <h2 className="mb-1 text-sm font-semibold">Service status</h2>
          {!st.data ? <Spinner label="Checking services (runs the sandbox self-check)…" /> : (
            <ul>
              <Ready ok={st.data.database.ready} label="PostgreSQL" />
              <Ready ok={st.data.redis.ready} label="Redis (job queue)" detail={st.data.redis.reason} />
              <Ready ok={st.data.ai.ready} label={`AI provider — ${st.data.ai.mode}`} detail={st.data.ai.reason || st.data.ai.note || `${st.data.ai.provider} · ${st.data.ai.model}`} />
              <Ready ok={!!st.data.runner.ready} label={`Isolated runner (${st.data.runner.configured_kind})`} detail={st.data.runner.reason || `${st.data.runner.runtime_label} · ${st.data.runner.isolation}`} />
              {st.data.runner.checks && <li className="mt-1 flex flex-wrap gap-1">{Object.entries(st.data.runner.checks).map(([k, v]) => <Badge key={k} tone={v ? "teal" : "red"}>{v ? "✓" : "✗"} {k.replace(/_/g, " ")}</Badge>)}</li>}
              <li className="mt-2 text-xs text-slate-600">Languages: {st.data.languages.map((l: any) => `${l.id} (${l.status})`).join(", ")}</li>
            </ul>
          )}
        </Card>
        <Card className="p-4 lg:col-span-3">
          <h2 className="mb-2 text-sm font-semibold">Usage and cost by purpose</h2>
          {!ov.data ? <Spinner /> : (<>
            <div className="mb-3 flex flex-wrap gap-6 text-sm"><span><b className="tabular-nums">{ov.data.live_sessions}</b> live/replay sessions</span><span><b className="tabular-nums">{ov.data.synthetic_sessions}</b> synthetic sessions</span><span><b className="tabular-nums">{ov.data.pending_reconciliation}</b> requests pending reconciliation</span></div>
            <table className="w-full max-w-2xl text-sm"><thead><tr className="border-b border-slate-200 text-left text-xs uppercase text-slate-500"><th className="py-1.5">Purpose</th><th>Requests</th><th>Usage units (internal)</th><th>Estimated cost</th></tr></thead>
              <tbody>{ov.data.usage_by_purpose.map((u: any) => <tr key={u.purpose} className="border-b border-slate-100"><td className="py-1.5">{u.purpose === "WORKSPACE" ? "Candidate workspace (charged to budgets)" : `${u.purpose} (platform, not charged to candidates)`}</td><td className="tabular-nums">{u.requests}</td><td className="tabular-nums">{fmt(u.processed_tokens)}</td><td>{u.estimated_cost === null ? "Cost unavailable" : `≈ ${u.estimated_cost.toFixed(4)} (mixed pricing versions; estimate)`}</td></tr>)}</tbody></table>
            {ov.data.interrupted.length > 0 && <Alert tone="warn" className="mt-3" title="Interrupted sessions need a reviewed resume">{ov.data.interrupted.map((i: any) => <div key={i.session_id}><Link className="underline" href={`/review/session/${i.session_id}`}>{i.session_id.slice(0, 8)}</Link>: {i.note}</div>)}</Alert>}
          </>)}
        </Card>
      </div>
    </Shell>
  );
}
