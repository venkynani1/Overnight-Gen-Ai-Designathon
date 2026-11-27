"use client";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { api } from "@/lib/api";
import { Shell, StatusBadge } from "@/components/shell";
import { Card, ModeBadge, Spinner } from "@/components/ui";

export default function Review() {
  const q = useQuery({ queryKey: ["assessments"], queryFn: () => api<any[]>("/assessments") });
  return (
    <Shell roles={["ADMIN", "EVALUATOR"]} title="Review & analytics">
      {q.isLoading ? <Spinner /> : !q.data?.length ? <Card className="p-6 text-sm text-slate-600">No cohorts yet.</Card> : (
        <div className="space-y-3">{q.data.map((a) => (
          <Card key={a.id} className="flex flex-wrap items-center justify-between gap-3 p-4">
            <div><div className="font-medium">{a.title}</div><div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-600"><ModeBadge mode={a.mode} />{a.challenge} v{a.challenge_version} · {a.sessions} candidate(s) · model {a.model}</div></div>
            <div className="flex flex-wrap items-center gap-2">{Object.entries(a.status_counts).map(([k, v]) => <span key={k} className="flex items-center gap-1"><StatusBadge s={k} /><span className="text-xs">{v as number}</span></span>)}
              <Link href={`/review/${a.id}`} className="rounded-md bg-teal-700 px-3.5 py-2 text-sm font-medium text-white hover:bg-teal-800">Open cohort</Link></div>
          </Card>
        ))}</div>
      )}
    </Shell>
  );
}
