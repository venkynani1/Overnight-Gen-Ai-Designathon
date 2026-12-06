"use client";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { api, fmt } from "@/lib/api";
import { StatusBadge, useMe } from "@/components/shell";
import { Alert, Card, ModeBadge, Spinner } from "@/components/ui";

const LABEL: Record<string, string> = { PROMPT_QUALITY: "Prompt Quality", PROMPT_IMPROVEMENT: "Prompt Improvement", TEST_CASES: "Test Cases", DEBUG_TEST_CASES: "Debug Test Cases" };

export default function Result() {
  const { id } = useParams<{ id: string }>();
  useMe(["CANDIDATE"]);
  const q = useQuery({ queryKey: ["result", id], queryFn: () => api(`/sessions/${id}/result`), refetchInterval: (x) => (["SUBMITTED", "EXPIRED", "SCORING"].includes(x.state.data?.status) || x.state.data?.group?.pending ? 1500 : false) });
  const r = q.data;
  if (!r) return q.error ? <Alert tone="error" className="m-6">{(q.error as Error).message}</Alert> : <Spinner />;
  const pending = ["SUBMITTED", "EXPIRED", "SCORING"].includes(r.status);
  if (r.group) return <GroupResult r={r} />;
  return (
    <div className="app-canvas min-h-full"><div className="mx-auto max-w-2xl px-4 py-12">
      <div className="mb-4 flex flex-wrap items-center gap-2"><h1 className="font-[family-name:var(--font-display)] text-3xl font-semibold tracking-[-0.02em] text-white">Submission received</h1><StatusBadge s={r.status} /><ModeBadge mode={r.mode} /></div>
      {pending && <Card className="p-5"><Spinner label="Evaluating your final code on the official tests and preparing the scorecard…" /></Card>}
      {r.interruption_note && <Alert tone="warn">{r.interruption_note}</Alert>}
      {r.scorecard && (
        <Card className="p-5">
          <div className="flex items-baseline justify-between"><span className="text-sm text-slate-400">Total</span><span className="font-[family-name:var(--font-display)] text-5xl font-semibold tracking-[-0.03em] text-white tabular-nums">{r.scorecard.total}<span className="text-base font-normal text-slate-500"> / 100</span></span></div>
          <ul className="mt-4 space-y-3">
            {Object.entries(LABEL).map(([k, label]) => {
              const c = r.scorecard.components[k]; if (!c) return null;
              return (
                <li key={k}><div className="mb-1 flex justify-between text-sm"><span>{label}{k === "DEBUG_TEST_CASES" && r.debug_state !== "ATTEMPTED" && <span className="text-slate-500"> — debug {r.debug_state === "UNAVAILABLE" ? "unavailable (platform)" : "not reached"}</span>}</span><span className="tabular-nums">{c.points} / {c.max}</span></div>
                  <div className="h-2 overflow-hidden rounded bg-slate-800" role="img" aria-label={`${label}: ${c.points} of ${c.max}`}><div className="h-full bg-[linear-gradient(90deg,#2f49ff,#7f8dff)]" style={{ width: `${(100 * c.points) / c.max}%` }} /></div></li>
              );
            })}
          </ul>
          <p className="mt-4 text-xs text-slate-500">{r.scorecard.note} Hidden test details and evaluator notes are not shown here.</p>
        </Card>
      )}
      {r.prompts && <p className="mt-4 text-sm text-slate-400">Prompts used: {r.prompts.used} of {r.prompts.limit} (reported separately; not part of the score).</p>}
      <Link href="/candidate" className="mt-6 inline-block text-sm text-slate-400 underline decoration-slate-700 underline-offset-4 hover:text-white">Back to my assessments</Link>
    </div></div>
  );
}

function Bars({ r }: { r: any }) {
  return (
    <ul className="mt-3 space-y-2">
      {Object.entries(LABEL).map(([k, label]) => {
        const c = r.scorecard.components[k]; if (!c) return null;
        return (
          <li key={k}><div className="mb-1 flex justify-between text-xs"><span>{label}{k === "DEBUG_TEST_CASES" && r.debug_state !== "ATTEMPTED" && <span className="text-slate-500"> — debug {r.debug_state === "UNAVAILABLE" ? "unavailable (platform)" : "not reached"}</span>}</span><span className="tabular-nums">{c.points} / {c.max}</span></div>
            <div className="h-1.5 overflow-hidden rounded bg-slate-800" role="img" aria-label={`${label}: ${c.points} of ${c.max}`}><div className="h-full bg-[linear-gradient(90deg,#2f49ff,#7f8dff)]" style={{ width: `${(100 * c.points) / c.max}%` }} /></div></li>
        );
      })}
    </ul>
  );
}

function GroupResult({ r }: { r: any }) {
  const g = r.group;
  return (
    <div className="app-canvas min-h-full"><div className="mx-auto max-w-3xl px-4 py-12">
      <div className="mb-4 flex flex-wrap items-center gap-2"><h1 className="font-[family-name:var(--font-display)] text-3xl font-semibold tracking-[-0.02em] text-white">Submission received</h1><ModeBadge mode={r.mode} /></div>
      <Card className="flex items-baseline justify-between p-5">
        <span className="text-sm text-slate-400">Average of {g.problem_count} problems</span>
        {g.average !== null ? <span className="font-[family-name:var(--font-display)] text-5xl font-semibold tracking-[-0.03em] text-white tabular-nums">{g.average}<span className="text-base font-normal text-slate-500"> / 100</span></span>
          : <Spinner label="Scoring your problems…" />}
      </Card>
      <div className="mt-4 grid gap-4 sm:grid-cols-2">
        {g.problems.map((p: any) => (
          <Card key={p.id} className="p-4">
            <div className="flex items-baseline justify-between gap-2"><span className="font-medium">{p.index + 1}. {p.title}</span>
              {p.scorecard ? <span className="shrink-0 whitespace-nowrap text-xl font-semibold tabular-nums">{p.scorecard.total}<span className="text-sm font-normal text-slate-500"> / 100</span></span> : <StatusBadge s={p.status} />}</div>
            {p.interruption_note && <Alert tone="warn" className="mt-2">{p.interruption_note}</Alert>}
            {p.scorecard ? <Bars r={p} /> : <p className="mt-2 text-xs text-slate-500">Evaluating on the official tests…</p>}
            <p className="mt-3 text-xs text-slate-500">Prompts used: {p.prompts.used} of {p.prompts.limit}</p>
          </Card>
        ))}
      </div>
      <p className="mt-4 text-xs text-slate-500">Scores are provisional until an evaluator reviews them. Hidden test details and evaluator notes are not shown here.</p>
      <Link href="/candidate" className="mt-6 inline-block text-sm text-slate-400 underline decoration-slate-700 underline-offset-4 hover:text-white">Back to my assessments</Link>
    </div></div>
  );
}
