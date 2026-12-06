"use client";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { api } from "@/lib/api";
import { Shell, StatusBadge } from "@/components/shell";
import { Card, ModeBadge, Spinner } from "@/components/ui";

export default function Candidate() {
  const q = useQuery({ queryKey: ["my-sessions"], queryFn: () => api<any[]>("/my/sessions") });
  return (
    <Shell roles={["CANDIDATE"]} title="My assessments">
      {q.isLoading ? <Spinner /> : !q.data?.length ? <Card className="p-6 text-sm text-slate-600">No assessments are assigned to you yet. Use the join code from your invitation.</Card> : (
        <div className="space-y-3">
          {q.data.map((s) => {
            const href = s.status === "READY" ? `/session/${s.id}/preflight` : ["ACTIVE", "TRANSITIONING", "INTERRUPTED"].includes(s.status) ? `/session/${s.id}` : `/session/${s.id}/result`;
            return (
              <Card key={s.id} className="flex flex-wrap items-center justify-between gap-3 p-4">
                <div><div className="font-medium">{s.title}</div>
                  <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-600"><StatusBadge s={s.status} /><ModeBadge mode={s.mode} />{Math.round(s.time_limit_s / 60)} min{s.problem_count > 1 && <span className="rounded bg-teal-50 px-1.5 py-0.5 font-medium text-teal-800">{s.problem_count} problems + debug round</span>}</div></div>
                <Link href={href} className="rounded-md bg-teal-700 px-3.5 py-2 text-sm font-medium text-white hover:bg-teal-800">{s.status === "READY" ? "Open instructions" : s.status === "ACTIVE" ? "Resume" : "View status"}</Link>
              </Card>
            );
          })}
        </div>
      )}
    </Shell>
  );
}
