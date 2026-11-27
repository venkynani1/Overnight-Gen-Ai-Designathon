"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { LogOut } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";
import { api, ApiError, loadMe } from "@/lib/api";
import { Badge, Spinner } from "./ui";

export function useMe(roles?: string[]) {
  const router = useRouter();
  const q = useQuery({ queryKey: ["me"], queryFn: loadMe, retry: false, staleTime: 60_000 });
  useEffect(() => {
    if (q.error instanceof ApiError && q.error.status === 401) router.replace("/login");
    if (q.data && roles && !roles.includes(q.data.user.role)) router.replace("/login");
  }, [q.error, q.data, roles, router]);
  return q;
}

const NAV: Record<string, { href: string; label: string }[]> = {
  ADMIN: [{ href: "/admin", label: "Overview" }, { href: "/admin/challenges", label: "Challenges" }, { href: "/admin/assessments", label: "Assessments" }, { href: "/admin/emails", label: "Email templates" }, { href: "/admin/provider", label: "AI provider" }, { href: "/admin/cost", label: "Cost intelligence" }, { href: "/review", label: "Review & analytics" }],
  EVALUATOR: [{ href: "/review", label: "Review & analytics" }],
  CANDIDATE: [{ href: "/candidate", label: "My assessments" }],
};

export function Shell({ roles, children, title, actions }: { roles: string[]; children: React.ReactNode; title: string; actions?: React.ReactNode }) {
  const me = useMe(roles);
  const path = usePathname();
  const router = useRouter();
  const qc = useQueryClient();
  if (!me.data) return <Spinner label="Checking sign-in…" />;
  const u = me.data.user;
  return (
    <div className="min-h-full">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-2.5">
          <Link href="/" className="text-base font-bold tracking-tight text-slate-900">Forge<span className="text-teal-700">IQ</span></Link>
          <nav aria-label="Main" className="flex flex-wrap gap-1">
            {NAV[u.role].map((n) => {
              const active = n.href === "/admin" ? path === "/admin" : path.startsWith(n.href);
              return <Link key={n.href} href={n.href} aria-current={active ? "page" : undefined}
                className={clsx("rounded-md px-2.5 py-1.5 text-sm font-medium", active ? "bg-slate-900 text-white" : "text-slate-700 hover:bg-slate-100")}>{n.label}</Link>;
            })}
          </nav>
          <div className="ml-auto flex items-center gap-3 text-sm text-slate-600">
            {me.data.demo_mode && <Badge tone="amber" title="Explicitly marked demo environment">Demo environment</Badge>}
            <span>{u.display_name} · <span className="lowercase">{u.role}</span></span>
            <button className="inline-flex items-center gap-1 rounded-md px-2 py-1 hover:bg-slate-100" onClick={async () => { await api("/auth/logout", { method: "POST" }); qc.clear(); router.replace("/login"); }}>
              <LogOut className="h-4 w-4" aria-hidden />Sign out
            </button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-7xl px-4 py-6">
        <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
          <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
          <div className="flex flex-wrap gap-2">{actions}</div>
        </div>
        {children}
      </main>
    </div>
  );
}

export const STATUS_TONE: Record<string, string> = { READY: "slate", ACTIVE: "teal", TRANSITIONING: "blue", SUBMITTED: "blue", EXPIRED: "amber", SCORING: "blue", REVIEW_REQUIRED: "amber", COMPLETED: "teal", INTERRUPTED: "red", PROVISIONAL: "blue", REVIEWED: "teal" };
export const StatusBadge = ({ s }: { s: string }) => <Badge tone={STATUS_TONE[s] || "slate"}>{s.replace(/_/g, " ")}</Badge>;
