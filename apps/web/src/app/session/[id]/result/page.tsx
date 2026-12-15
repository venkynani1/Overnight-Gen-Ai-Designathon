"use client";
import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, Clock, Loader2, LogOut } from "lucide-react";
import { useEffect, useState } from "react";
import { inSeb } from "@/lib/seb";
import Link from "next/link";
import { useParams } from "next/navigation";
import { api } from "@/lib/api";
import { useMe } from "@/components/shell";
import { Alert, Card, Spinner } from "@/components/ui";

/* What a candidate sees after finishing: a confirmation, never their scores. Scores, flags and evidence go to the
   hiring team, who review them before any decision. */
export default function Result() {
  const { id } = useParams<{ id: string }>();
  useMe(["CANDIDATE"]);
  const [seb, setSeb] = useState(false);
  useEffect(() => setSeb(inSeb()), []);
  const q = useQuery({ queryKey: ["result", id], queryFn: () => api(`/sessions/${id}/result`),
    refetchInterval: (x) => (["SUBMITTED", "EXPIRED", "SCORING"].includes(x.state.data?.status) || x.state.data?.group?.pending ? 3000 : false) });
  const r = q.data;
  if (!r) return q.error ? <Alert tone="error" className="m-6">{(q.error as Error).message}</Alert> : <div className="grid min-h-full place-items-center"><Spinner /></div>;
  const probs: any[] = r.group ? r.group.problems : [{ ...r, title: null, index: 0 }];
  const pending = r.group ? r.group.pending : ["SUBMITTED", "EXPIRED", "SCORING"].includes(r.status);
  const interrupted = probs.some((p) => p.status === "INTERRUPTED");
  return (
    <div className="app-canvas min-h-full">
      <div className="mx-auto flex max-w-xl flex-col items-center px-4 py-16 text-center">
        <div className="done-mark grid h-20 w-20 place-items-center rounded-full bg-teal-400/10 ring-1 ring-teal-300/30">
          <CheckCircle2 className="h-10 w-10 text-teal-300" aria-hidden />
        </div>
        <h1 className="done-rise mt-6 font-[family-name:var(--font-display)] text-3xl font-semibold tracking-[-0.02em] text-white">Assessment completed</h1>
        <p className="done-rise mt-3 max-w-md text-slate-300 [animation-delay:120ms]">
          Thank you. Your answers have been submitted. The hiring team reviews every assessment and will contact you about the next steps.
        </p>
        {interrupted && <Alert tone="warn" className="mt-6 text-left">Part of your submission is still being processed. Nothing is lost; you don't need to do anything.</Alert>}
        <Card className="done-rise mt-8 w-full p-4 text-left [animation-delay:220ms]">
          <ul className="divide-y divide-slate-800">
            {probs.map((p) => (
              <li key={p.id || p.index} className="flex items-center justify-between gap-3 py-2.5 text-sm">
                <span className="text-slate-200">{probs.length > 1 ? `Problem ${p.index + 1}${p.title ? `: ${p.title}` : ""}` : "Your submission"}</span>
                {p.completed ? <span className="flex items-center gap-1.5 text-teal-300"><CheckCircle2 className="h-4 w-4" aria-hidden />Submitted</span>
                  : p.status === "INTERRUPTED" ? <span className="flex items-center gap-1.5 text-amber-300"><Clock className="h-4 w-4" aria-hidden />Processing</span>
                  : <span className="flex items-center gap-1.5 text-slate-400"><Loader2 className="h-4 w-4 motion-safe:animate-spin" aria-hidden />Saving</span>}
              </li>
            ))}
          </ul>
        </Card>
        {pending && <p className="mt-3 text-xs text-slate-500">Finishing up. You can close this page; your submission is safe.</p>}
        {seb ? (
          // the exam's settings name /seb/quit as SEB's quit URL: opening it closes Safe Exam Browser (after a confirmation)
          <a href="/seb/quit" className="done-rise mt-8 inline-flex items-center gap-2 rounded-lg bg-teal-400 px-5 py-2.5 text-sm font-semibold text-slate-950 hover:bg-teal-300 [animation-delay:320ms]">
            <LogOut className="h-4 w-4" aria-hidden />Exit Safe Exam Browser
          </a>
        ) : (
          <Link href="/candidate" className="done-rise mt-8 text-sm text-slate-400 underline decoration-slate-700 underline-offset-4 hover:text-white [animation-delay:320ms]">Back to my assessments</Link>
        )}
      </div>
    </div>
  );
}
