"use client";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Clock3, Hexagon, Layers } from "lucide-react";
import { motion } from "motion/react";
import Link from "next/link";
import { api } from "@/lib/api";
import { Shell, StatusBadge } from "@/components/shell";
import { Card, ModeBadge, Spinner, Stagger, rise } from "@/components/ui";

const LIVE = ["ACTIVE", "TRANSITIONING", "INTERRUPTED"];

export default function Candidate() {
  const q = useQuery({ queryKey: ["my-sessions"], queryFn: () => api<any[]>("/my/sessions") });
  const rows = q.data || [];
  const open = rows.filter((s) => s.status === "READY" || LIVE.includes(s.status));
  const done = rows.filter((s) => !(s.status === "READY" || LIVE.includes(s.status)));
  const Row = ({ s }: { s: any }) => {
    const href = s.status === "READY" ? `/session/${s.id}/preflight` : LIVE.includes(s.status) ? `/session/${s.id}` : `/session/${s.id}/result`;
    const live = LIVE.includes(s.status);
    return (
      <motion.div variants={rise}>
        <Link href={href} className="edge-lit group relative flex flex-wrap items-center gap-4 overflow-hidden rounded-[14px] border border-slate-800 bg-slate-900 p-5 transition-all duration-200 hover:-translate-y-0.5 hover:border-slate-700">
          {live && <span className="absolute inset-y-0 left-0 w-[3px] bg-lime shadow-[0_0_16px_rgba(215,241,44,0.7)]" aria-hidden />}
          <span className="grid h-11 w-11 shrink-0 place-items-center rounded-xl border border-slate-700 bg-slate-950 text-teal-300"><Hexagon className="h-5 w-5" /></span>
          <div className="min-w-[12rem] flex-1">
            <div className="font-[family-name:var(--font-display)] text-lg font-semibold text-white">{s.title}</div>
            <div className="mt-1.5 flex flex-wrap items-center gap-2 text-xs text-slate-400">
              <StatusBadge s={s.status} /><ModeBadge mode={s.mode} />
              <span className="inline-flex items-center gap-1"><Clock3 className="h-3.5 w-3.5" />{Math.round(s.time_limit_s / 60)} min</span>
              {s.problem_count > 1 && <span className="inline-flex items-center gap-1 text-teal-200"><Layers className="h-3.5 w-3.5" />{s.problem_count} problems + debug round</span>}
            </div>
          </div>
          <span className={live || s.status === "READY" ? "inline-flex h-10 w-full justify-center sm:w-auto items-center gap-2 rounded-[9px] bg-[linear-gradient(180deg,#3d57ff,#2440f2)] px-4 text-sm font-medium text-white shadow-[inset_0_1px_0_rgba(255,255,255,0.22)] transition group-hover:brightness-110"
            : "inline-flex h-10 w-full justify-center sm:w-auto items-center gap-2 rounded-[9px] border border-slate-700 px-4 text-sm text-slate-200 group-hover:bg-slate-800"}>
            {s.status === "READY" ? "Open instructions" : s.status === "ACTIVE" ? "Resume" : "View result"}<ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" /></span>
        </Link>
      </motion.div>);
  };
  return (
    <Shell roles={["CANDIDATE"]} title="My assessments">
      {q.isLoading ? <Spinner /> : !rows.length ? (
        <Card className="relative overflow-hidden p-10 text-center">
          <div className="hex-lattice pointer-events-none absolute inset-0 opacity-[0.06] [mask-image:radial-gradient(closest-side,black,transparent)]" aria-hidden />
          <Hexagon className="relative mx-auto h-10 w-10 text-teal-300" />
          <h2 className="relative mt-4 font-[family-name:var(--font-display)] text-xl font-semibold text-white">Nothing assigned yet</h2>
          <p className="relative mx-auto mt-2 max-w-sm text-sm text-slate-400">Open the link in your invitation email, or use its join code on the sign-in page.</p>
        </Card>
      ) : (
        <div className="space-y-8">
          {open.length > 0 && <section><h2 className="mb-3 text-[13px] font-medium text-slate-400">To do</h2><Stagger className="space-y-3">{open.map((s) => <Row key={s.id} s={s} />)}</Stagger></section>}
          {done.length > 0 && <section><h2 className="mb-3 text-[13px] font-medium text-slate-400">Finished</h2><Stagger className="space-y-3">{done.map((s) => <Row key={s.id} s={s} />)}</Stagger></section>}
        </div>
      )}
    </Shell>
  );
}
