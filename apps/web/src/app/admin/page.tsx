"use client";
import { useQuery } from "@tanstack/react-query";
import { BarChart3, CheckCircle2, ClipboardList, Mail, Sparkles, XCircle } from "lucide-react";
import Link from "next/link";
import { api } from "@/lib/api";
import { Shell } from "@/components/shell";
import { Alert, Card, Spinner } from "@/components/ui";

const Ready = ({ ok, label, detail }: { ok: boolean; label: string; detail?: string }) => (
  <li className="flex items-start gap-2 py-1.5 text-sm">{ok ? <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-teal-700" aria-label="Ready" /> : <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-700" aria-label="Not ready" />}
    <div><span className="font-medium">{label}</span>{detail && <div className="text-xs text-slate-600">{detail}</div>}</div></li>
);
const LINKS = [["/admin/assessments", "Assessments", "Create and edit assessments", ClipboardList], ["/admin/invitations", "Invitations", "Upload candidates and send links", Mail],
  ["/admin/results", "Results", "Scores and the Excel score sheet", BarChart3], ["/admin/ai", "AI & Cost", "AI connection and cost calculator", Sparkles]] as const;

export default function AdminOverview() {
  const ov = useQuery({ queryKey: ["overview"], queryFn: () => api("/admin/overview") });
  const st = useQuery({ queryKey: ["status"], queryFn: () => api("/admin/status") });
  const s = ov.data?.stats;
  return (
    <Shell roles={["ADMIN"]} title="Overview">
      {s && (
        <div className="mb-5 grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">{[
          ["Assessments", s.assessments_total, `${s.assessments_active} active`], ["Candidates invited", s.candidates_invited, `${s.candidates_started} started`],
          ["Completion rate", s.completion_rate === null ? "—" : `${s.completion_rate}%`, "of those who started"], ["Average score", s.average_score ?? "—", "out of 100"],
          ["Passed", s.passed, "at or above pass mark"], ["Below pass mark", s.failed, "scored candidates"]].map(([k, v, sub]) => (
          <Card key={k as string} className="p-4"><div className="text-xs font-medium uppercase tracking-wide text-slate-500">{k}</div><div className="mt-1 text-2xl font-semibold tabular-nums">{v as any}</div><div className="text-xs text-slate-500">{sub}</div></Card>))}</div>)}
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="grid gap-3 sm:grid-cols-2 lg:col-span-2">{LINKS.map(([href, title, sub, Icon]) => (
          <Link key={href} href={href} className="flex items-start gap-3 rounded-lg border border-slate-200 bg-white p-4 hover:border-teal-700">
            <Icon className="mt-0.5 h-5 w-5 text-teal-700" aria-hidden /><div><div className="font-semibold">{title}</div><div className="text-sm text-slate-500">{sub}</div></div></Link>))}</div>
        <Card className="p-4">
          <h2 className="mb-1 text-sm font-semibold">Platform status</h2>
          {!st.data ? <Spinner label="Checking services…" /> : (
            <ul>
              <Ready ok={st.data.database.ready} label="Database" />
              <Ready ok={!!st.data.runner.ready} label="Secure code runner" detail={st.data.runner.ready ? st.data.runner.runtime_label : st.data.runner.reason} />
              <Ready ok={st.data.ai.ready} label={st.data.ai.mode === "REPLAY" ? "AI assistant — demo (replay)" : "AI assistant — live"} detail={st.data.ai.mode === "REPLAY" ? "Scripted answers, clearly labelled. No AI cost." : st.data.ai.reason || st.data.ai.model} />
            </ul>)}
          {ov.data?.interrupted?.length > 0 && <Alert tone="warn" className="mt-3" title="Sessions waiting for technical review">{ov.data.interrupted.length} session(s) could not start the debug stage. Open them from Results.</Alert>}
        </Card>
      </div>
    </Shell>
  );
}
