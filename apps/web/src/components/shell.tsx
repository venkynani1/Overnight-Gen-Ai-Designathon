"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { LogOut, PlayCircle } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";
import { api, ApiError, loadMe } from "@/lib/api";
import { Logo } from "./brand";
import { startDemo } from "./demo-director";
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
  SUPER_ADMIN: [{ href: "/super", label: "Overview" }, { href: "/super/companies", label: "Companies" }, { href: "/super/invoices", label: "Invoices" }],
  ADMIN: [{ href: "/admin", label: "Overview" }, { href: "/admin/assessments", label: "Assessments" }, { href: "/admin/builder", label: "Build with AI" }, { href: "/admin/invitations", label: "Invitations" }, { href: "/admin/results", label: "Results" }, { href: "/admin/ai", label: "AI & Cost" }, { href: "/admin/billing", label: "Plan & billing" }],
  EVALUATOR: [{ href: "/admin/results", label: "Results" }],
  CANDIDATE: [{ href: "/candidate", label: "My assessments" }],
};

export function Shell({ roles, children, title, actions }: { roles: string[]; children: React.ReactNode; title: string; actions?: React.ReactNode }) {
  const me = useMe(roles);
  const path = usePathname();
  const router = useRouter();
  const qc = useQueryClient();
  const mustChange = !!me.data?.user.must_change_password && path !== "/account";
  useEffect(() => { if (mustChange) router.replace("/account?first=1"); }, [mustChange, router]);
  if (!me.data || mustChange) return <Spinner label="Checking sign-in…" />;
  const u = me.data.user;
  const org = me.data.org;
  return (
    <div className="min-h-full">
      <header className="sticky top-0 z-30 bg-navy text-white shadow-sm">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-8 gap-y-2 px-6 py-3">
          <Link href="/" aria-label="HexaIQ home"><Logo light size="sm" /></Link>
          <nav aria-label="Main" className="flex flex-wrap gap-1">
            {NAV[u.role].map((n) => {
              const active = n.href === "/admin" || n.href === "/super" ? path === n.href : path.startsWith(n.href);
              return <Link key={n.href} href={n.href} aria-current={active ? "page" : undefined}
                className={clsx("rounded-lg px-3 py-1.5 text-sm font-medium transition-colors", active ? "bg-white/15 text-white" : "text-blue-100 hover:bg-white/10 hover:text-white")}>{n.label}</Link>;
            })}
          </nav>
          <div className="ml-auto flex items-center gap-3 text-sm text-blue-100">
            {org && !org.is_platform && <span className="hidden rounded-md border border-white/20 px-2 py-1 text-xs font-medium text-white md:inline" title="Your company">{org.name}</span>}
            {u.role === "SUPER_ADMIN" && <span className="rounded-md bg-white/15 px-2 py-1 text-xs font-semibold uppercase tracking-wide text-white">Super admin</span>}
            {u.role === "ADMIN" && org?.is_platform && <button data-testid="auto-demo" className="inline-flex items-center gap-1.5 rounded-lg bg-lime px-3 py-1.5 text-sm font-semibold text-navy hover:brightness-95" onClick={startDemo}
              title="Run a narrated demo of the whole platform"><PlayCircle className="h-4 w-4" aria-hidden />Auto demo</button>}
            
            <Link href="/account" className="hidden sm:inline" title="Account and password"><span className="grid h-8 w-8 place-items-center rounded-full bg-lime text-xs font-bold text-navy" title={`${u.display_name} · ${u.role.toLowerCase()}`} aria-label={u.display_name}>{u.display_name.split(" ").map((x) => x[0]).slice(0, 2).join("")}</span></Link>
            <button className="inline-flex items-center gap-1 rounded-lg px-2 py-1 hover:bg-white/10" onClick={async () => { await api("/auth/logout", { method: "POST" }); qc.clear(); router.replace("/login"); }}>
              <LogOut className="h-4 w-4" aria-hidden />Sign out
            </button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-7xl px-6 py-8">
        <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
          <h1 className="text-2xl font-bold tracking-tight text-navy">{title}</h1>
          <div className="flex flex-wrap gap-2">{actions}</div>
        </div>
        {children}
      </main>
    </div>
  );
}

export const STATUS_TONE: Record<string, string> = { READY: "slate", ACTIVE: "teal", TRANSITIONING: "blue", SUBMITTED: "blue", EXPIRED: "amber", SCORING: "blue", REVIEW_REQUIRED: "amber", COMPLETED: "teal", INTERRUPTED: "red", PROVISIONAL: "blue", REVIEWED: "teal" };
export const StatusBadge = ({ s }: { s: string }) => <Badge tone={STATUS_TONE[s] || "slate"}>{s.replace(/_/g, " ")}</Badge>;
