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
  const q = useQuery({ queryKey: ["result", id], queryFn: () => api(`/sessions/${id}/result`), refetchInterval: (x) => (["SUBMITTED", "EXPIRED", "SCORING"].includes(x.state.data?.status) ? 1500 : false) });
  const r = q.data;
  if (!r) return q.error ? <Alert tone="error" className="m-6">{(q.error as Error).message}</Alert> : <Spinner />;
  const pending = ["SUBMITTED", "EXPIRED", "SCORING"].includes(r.status);
  return (
    <div className="mx-auto max-w-2xl px-4 py-10">
      <div className="mb-4 flex flex-wrap items-center gap-2"><h1 className="text-xl font-semibold">Submission received</h1><StatusBadge s={r.status} /><ModeBadge mode={r.mode} /></div>
      {pending && <Card className="p-5"><Spinner label="Evaluating your final code on the official tests and preparing the scorecard…" /></Card>}
      {r.interruption_note && <Alert tone="warn">{r.interruption_note}</Alert>}
      {r.scorecard && (
        <Card className="p-5">
          <div className="flex items-baseline justify-between"><span className="text-sm text-slate-600">Total</span><span className="text-3xl font-semibold tabular-nums">{r.scorecard.total}<span className="text-base font-normal text-slate-500"> / 100</span></span></div>
          <ul className="mt-4 space-y-3">
            {Object.entries(LABEL).map(([k, label]) => {
              const c = r.scorecard.components[k]; if (!c) return null;
              return (
                <li key={k}><div className="mb-1 flex justify-between text-sm"><span>{label}{k === "DEBUG_TEST_CASES" && r.debug_state !== "ATTEMPTED" && <span className="text-slate-500"> — debug {r.debug_state === "UNAVAILABLE" ? "unavailable (platform)" : "not reached"}</span>}</span><span className="tabular-nums">{c.points} / {c.max}</span></div>
                  <div className="h-2 overflow-hidden rounded bg-slate-200" role="img" aria-label={`${label}: ${c.points} of ${c.max}`}><div className="h-full bg-teal-600" style={{ width: `${(100 * c.points) / c.max}%` }} /></div></li>
              );
            })}
          </ul>
          <p className="mt-4 text-xs text-slate-500">{r.scorecard.note} Hidden test details and evaluator notes are not shown here.</p>
        </Card>
      )}
      {r.budget && <p className="mt-4 text-sm text-slate-600">AI credits used: {r.budget.budget ? Math.round((1000 * r.budget.consumed) / r.budget.budget) / 10 : 0}% of your allocation (reported separately; not part of the score).</p>}
      <Link href="/candidate" className="mt-6 inline-block text-sm text-teal-800 underline">Back to my assessments</Link>
    </div>
  );
}
