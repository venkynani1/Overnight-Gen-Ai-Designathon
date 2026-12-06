"use client";
import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { ArrowUpRight, BarChart3, ClipboardList, Gauge, Mail, Wand2 } from "lucide-react";
import { motion } from "motion/react";
import Link from "next/link";
import { api } from "@/lib/api";
import { Shell } from "@/components/shell";
import { Alert, Card, Spinner, Stagger, Stat, rise } from "@/components/ui";

const Ready = ({ ok, label, detail }: { ok: boolean; label: string; detail?: string }) => (
  <li className="flex items-start gap-3 py-2 text-sm">
    <span className="relative mt-1.5 flex h-2 w-2 shrink-0" role="img" aria-label={ok ? "Ready" : "Not ready"}>
      {ok && <span className="absolute inset-0 rounded-full bg-[#3ddc97] opacity-60" style={{ animation: "signal 2s ease-in-out infinite" }} />}
      <span className={clsx("relative h-2 w-2 rounded-full", ok ? "bg-[#3ddc97]" : "bg-danger")} />
    </span>
    <div><span className="font-medium text-slate-100">{label}</span>{detail && <div className="text-xs text-slate-500">{detail}</div>}</div></li>
);
const LINKS = [["/admin/assessments", "Assessments", "Create and edit assessments", ClipboardList], ["/admin/invitations", "Invitations", "Upload candidates and send links", Mail],
  ["/admin/results", "Results", "Scores and the Excel score sheet", BarChart3], ["/admin/ai", "AI & Cost", "AI connection and cost calculator", Gauge]] as const;

/** Invited → started → scored → passed, as proportional bars on one scale. */
function Funnel({ s }: { s: any }) {
  const scored = (s.passed ?? 0) + (s.failed ?? 0);
  const steps = [["Invited", s.candidates_invited], ["Started", s.candidates_started], ["Scored", scored], ["Passed", s.passed]] as const;
  const max = Math.max(1, s.candidates_invited || 0);
  return (
    <ol className="grid gap-3 sm:grid-cols-4">
      {steps.map(([label, n], i) => {
        const prev = i ? steps[i - 1][1] : null;
        return (
          <li key={label} className="min-w-0">
            <div className="flex items-baseline justify-between gap-2">
              <span className="text-[13px] font-medium text-slate-400">{label}</span>
              {prev ? <span className="text-xs tabular-nums text-slate-500">{Math.round((100 * (n || 0)) / Math.max(1, prev))}% of {steps[i - 1][0].toLowerCase()}</span> : null}
            </div>
            <div className="mt-1 font-[family-name:var(--font-display)] text-4xl font-semibold tracking-[-0.03em] text-white tabular-nums">{n ?? 0}</div>
            <div className="mt-3 h-2 overflow-hidden rounded-full bg-slate-800">
              <motion.div className={clsx("h-full rounded-full", i === 3 ? "bg-lime" : "bg-[linear-gradient(90deg,#2f49ff,#7f8dff)]")}
                initial={{ width: 0 }} animate={{ width: `${(100 * (n || 0)) / max}%` }} transition={{ duration: 1, delay: 0.15 + i * 0.12, ease: [0.22, 1, 0.36, 1] }} />
            </div>
          </li>);
      })}
    </ol>
  );
}

export default function AdminOverview() {
  const ov = useQuery({ queryKey: ["overview"], queryFn: () => api("/admin/overview") });
  const st = useQuery({ queryKey: ["status"], queryFn: () => api("/admin/status") });
  const s = ov.data?.stats;
  return (
    <Shell roles={["ADMIN"]} title="Overview">
      {!s ? <Spinner /> : (<>
        <Card className="relative mb-4 overflow-hidden p-6">
          <div className="pointer-events-none absolute -right-24 -top-24 h-64 w-64 rounded-full bg-[#2f49ff]/20 blur-3xl" aria-hidden />
          <div className="relative mb-5 flex flex-wrap items-end justify-between gap-2">
            <div><h2 className="font-[family-name:var(--font-display)] text-lg font-semibold text-white">Candidate pipeline</h2><p className="text-sm text-slate-500">Across every assessment in your company</p></div>
            <Link href="/admin/results" className="inline-flex items-center gap-1 text-sm text-teal-300 hover:text-white">Open results<ArrowUpRight className="h-3.5 w-3.5" /></Link>
          </div>
          <div className="relative"><Funnel s={s} /></div>
        </Card>
        <Stagger className="mb-6 grid grid-cols-2 gap-3 md:grid-cols-4">
          <Stat label="Assessments" value={s.assessments_total} sub={`${s.assessments_active} active`} />
          <Stat label="Completion rate" value={s.completion_rate === null ? "—" : `${s.completion_rate}%`} sub="of those who started" />
          <Stat label="Average score" value={s.average_score ?? "—"} sub="out of 100" />
          <Stat label="Below pass mark" value={s.failed} sub="scored candidates" accent="warn" />
        </Stagger>
        <div className="grid gap-4 lg:grid-cols-3">
          <Stagger className="grid gap-3 sm:grid-cols-2 lg:col-span-2">
            <motion.div variants={rise} className="sm:col-span-2">
              <Link href="/admin/builder" className="group relative flex items-center gap-4 overflow-hidden rounded-[14px] border border-lime/25 bg-[linear-gradient(120deg,rgba(215,241,44,0.10),rgba(47,73,255,0.12)_60%,transparent)] p-5 transition-all hover:border-lime/50 hover:shadow-[0_0_40px_-12px_rgba(215,241,44,0.5)]">
                <span className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-lime text-ink"><Wand2 className="h-5 w-5" /></span>
                <div className="min-w-0"><div className="font-[family-name:var(--font-display)] text-lg font-semibold text-white">Build an assessment with AI</div>
                  <div className="text-sm text-slate-400">Describe it in a chat. The AI asks what it needs, drafts every problem and checks it before you approve.</div></div>
                <ArrowUpRight className="ml-auto h-5 w-5 shrink-0 text-lime transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5" />
              </Link>
            </motion.div>
            {LINKS.map(([href, title, sub, Icon]) => (
              <motion.div key={href} variants={rise}>
                <Link href={href} className="edge-lit group flex h-full items-start gap-3 rounded-[14px] border border-slate-800 bg-slate-900 p-4 transition-all duration-200 hover:-translate-y-0.5 hover:border-slate-700">
                  <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg border border-slate-700 bg-slate-950 text-teal-300 transition-colors group-hover:border-teal-500/50 group-hover:text-white"><Icon className="h-4 w-4" aria-hidden /></span>
                  <div><div className="font-semibold text-white">{title}</div><div className="text-sm text-slate-500">{sub}</div></div>
                </Link>
              </motion.div>))}
          </Stagger>
          <Card className="p-5">
            <h2 className="mb-1 font-[family-name:var(--font-display)] text-[15px] font-semibold text-white">Platform status</h2>
            {!st.data ? <Spinner label="Checking services…" /> : (
              <ul className="divide-y divide-slate-800/70">
                <Ready ok={st.data.database.ready} label="Database" />
                <Ready ok={!!st.data.runner.ready} label="Secure code runner" detail={st.data.runner.ready ? st.data.runner.runtime_label : st.data.runner.reason} />
                <Ready ok={st.data.ai.ready} label={st.data.ai.mode === "REPLAY" ? "AI assistant — demo (replay)" : "AI assistant — live"} detail={st.data.ai.mode === "REPLAY" ? "Scripted answers, clearly labelled. No AI cost." : st.data.ai.reason || st.data.ai.model} />
              </ul>)}
            {ov.data?.interrupted?.length > 0 && <Alert tone="warn" className="mt-3" title="Sessions waiting for technical review">{ov.data.interrupted.length} session(s) could not start the debug stage. Open them from Results.</Alert>}
          </Card>
        </div>
      </>)}
    </Shell>
  );
}
