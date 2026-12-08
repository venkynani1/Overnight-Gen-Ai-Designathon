"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { BookOpen, BarChart3, Building2, ClipboardList, Command, CreditCard, FileText, Gauge, LayoutDashboard, KeyRound, LogOut, Mail, Menu, Search, UserRound, Wand2, X, LineChart, Plug, ShieldCheck, ScrollText, Inbox, LifeBuoy } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { api, ApiError, loadMe } from "@/lib/api";
import { clearAllDrafts } from "@/lib/draft";
import { LegalLinks } from "@/components/legal/legal-page";
import { Logo } from "./brand";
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

type NavItem = { href: string; label: string; icon: React.ComponentType<{ className?: string }>; hint?: string };
const NAV: Record<string, NavItem[]> = {
  SUPER_ADMIN: [{ href: "/super", label: "Overview", icon: LayoutDashboard }, { href: "/super/companies", label: "Companies", icon: Building2 }, { href: "/super/invoices", label: "Invoices", icon: FileText }, { href: "/super/leads", label: "Enquiries", icon: Inbox }, { href: "/admin/audit", label: "Audit log", icon: ScrollText }],
  ADMIN: [{ href: "/admin", label: "Overview", icon: LayoutDashboard }, { href: "/admin/assessments", label: "Assessments", icon: ClipboardList },
    { href: "/admin/challenges", label: "Problems", icon: BookOpen }, { href: "/admin/builder", label: "Build with AI", icon: Wand2, hint: "new" }, { href: "/admin/invitations", label: "Invitations", icon: Mail },
    { href: "/admin/results", label: "Results", icon: BarChart3 }, { href: "/admin/analytics", label: "Analytics", icon: LineChart },
    { href: "/admin/integrations", label: "Integrations", icon: Plug }, { href: "/admin/billing", label: "Plan & billing", icon: CreditCard },
    { href: "/admin/privacy", label: "Data requests", icon: ShieldCheck }, { href: "/admin/audit", label: "Audit log", icon: ScrollText }, { href: "/admin/ai", label: "AI & Cost", icon: Gauge },
    { href: "/support", label: "Help and support", icon: LifeBuoy }],
  EVALUATOR: [{ href: "/admin/results", label: "Results", icon: BarChart3 }, { href: "/support", label: "Help and support", icon: LifeBuoy }],
  CANDIDATE: [{ href: "/candidate", label: "My assessments", icon: ClipboardList }],
};
const ROLE_LABEL: Record<string, string> = { SUPER_ADMIN: "Super admin", ADMIN: "Administrator", EVALUATOR: "Evaluator", CANDIDATE: "Candidate" };
const isActive = (href: string, path: string) => (href === "/admin" || href === "/super" ? path === href : path.startsWith(href));

function SideNav({ items, path, onNavigate, counts = {} }: { items: NavItem[]; path: string; onNavigate?: () => void; counts?: Record<string, number> }) {
  return (
    <nav aria-label="Main" className="flex flex-col gap-0.5">
      {items.map((n) => {
        const active = isActive(n.href, path);
        const Icon = n.icon;
        return (
          <Link key={n.href} href={n.href} onClick={onNavigate} aria-current={active ? "page" : undefined}
            className={clsx("group relative flex h-9 items-center gap-2.5 rounded-lg px-2.5 text-sm font-medium transition-colors duration-200", active ? "text-white" : "text-slate-400 hover:text-slate-100")}>
            {active && <motion.span layoutId="nav-active" className="absolute inset-0 rounded-lg border border-slate-700/80 bg-slate-800/80 shadow-[inset_0_1px_0_rgba(255,255,255,0.05)]" transition={{ type: "spring", stiffness: 520, damping: 42 }} />}
            {active && <motion.span layoutId="nav-signal" className="absolute -left-3 top-2 h-5 w-[3px] rounded-r-full bg-lime shadow-[0_0_12px_rgba(215,241,44,0.8)]" transition={{ type: "spring", stiffness: 520, damping: 42 }} />}
            <Icon className={clsx("relative h-4 w-4 transition-colors", active ? "text-teal-300" : "text-slate-500 group-hover:text-slate-300")} />
            <span className="relative">{n.label}</span>
            {n.hint && <span className="relative ml-auto rounded bg-lime/15 px-1.5 text-[10px] font-semibold tracking-wide text-lime">{n.hint}</span>}
            {!!counts[n.href] && <span className="relative ml-auto grid h-5 min-w-5 place-items-center rounded-full bg-red-600 px-1.5 text-[11px] font-bold tabular-nums text-white" aria-label={`${counts[n.href]} new`} title={`${counts[n.href]} new, not yet picked up`}>{counts[n.href] > 99 ? "99+" : counts[n.href]}</span>}
          </Link>);
      })}
    </nav>
  );
}

/** ⌘K: jump anywhere this role can go. */
function Palette({ open, onClose, items, onSignOut }: { open: boolean; onClose: () => void; items: NavItem[]; onSignOut: () => void }) {
  const router = useRouter();
  const [q, setQ] = useState(""); const [i, setI] = useState(0);
  const all = useMemo(() => [...items.map((n) => ({ ...n, run: () => router.push(n.href) })), { href: "/account", label: "Account and password", icon: UserRound, run: () => router.push("/account") },
    { href: "#signout", label: "Sign out", icon: LogOut, run: onSignOut }], [items, router, onSignOut]);
  const list = all.filter((x) => x.label.toLowerCase().includes(q.toLowerCase()));
  useEffect(() => { if (open) { setQ(""); setI(0); } }, [open]);
  const go = (k: number) => { const x = list[k]; if (x) { onClose(); x.run(); } };
  return (
    <AnimatePresence>
      {open && (
        <motion.div className="fixed inset-0 z-[60] flex items-start justify-center bg-[#03050f]/60 px-4 pt-[14vh] backdrop-blur-[2px]" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
          onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
          <motion.div role="dialog" aria-label="Go to" initial={{ opacity: 0, y: -10, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: -6, scale: 0.98 }}
            transition={{ type: "spring", stiffness: 500, damping: 38 }} className="edge-lit w-full max-w-lg overflow-hidden rounded-2xl border border-slate-700 bg-slate-900">
            <div className="flex items-center gap-2 border-b border-slate-800 px-4">
              <Search className="h-4 w-4 text-slate-500" aria-hidden />
              <input autoFocus value={q} onChange={(e) => { setQ(e.target.value); setI(0); }} placeholder="Go to…" aria-label="Go to"
                onKeyDown={(e) => { if (e.key === "ArrowDown") { e.preventDefault(); setI((x) => Math.min(list.length - 1, x + 1)); } if (e.key === "ArrowUp") { e.preventDefault(); setI((x) => Math.max(0, x - 1)); } if (e.key === "Enter") go(i); if (e.key === "Escape") onClose(); }}
                className="h-12 flex-1 bg-transparent text-sm text-white placeholder:text-slate-500 focus:outline-none" />
              <kbd className="rounded border border-slate-700 px-1.5 text-[10px] text-slate-400">esc</kbd>
            </div>
            <ul className="max-h-80 overflow-auto p-1.5">
              {list.map((x, k) => { const Icon = x.icon; return (
                <li key={x.href}><button onMouseEnter={() => setI(k)} onClick={() => go(k)} className={clsx("flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left text-sm", k === i ? "bg-slate-800 text-white" : "text-slate-300")}>
                  <Icon className={clsx("h-4 w-4", k === i ? "text-teal-300" : "text-slate-500")} />{x.label}</button></li>); })}
              {list.length === 0 && <li className="px-3 py-6 text-center text-sm text-slate-500">Nothing matches “{q}”.</li>}
            </ul>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

export function Shell({ roles, children, title, actions }: { roles: string[]; children: React.ReactNode; title: string; actions?: React.ReactNode }) {
  const me = useMe(roles);
  const path = usePathname();
  const router = useRouter();
  const qc = useQueryClient();
  const [drawer, setDrawer] = useState(false);
  const [palette, setPalette] = useState(false);
  const mustChange = !!me.data?.user.must_change_password && path !== "/account";
  // Super admin: how many enquiries are waiting, refreshed every minute, so nobody has to open the page to find out.
  const newLeads = useQuery({ queryKey: ["leads", "new-count"], queryFn: () => api<{ new: number }>("/super/leads/new-count"),
    enabled: me.data?.user.role === "SUPER_ADMIN", refetchInterval: 60_000 });
  useEffect(() => { if (mustChange) router.replace("/account?first=1"); }, [mustChange, router]);
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setPalette((v) => !v); } };
    window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k);
  }, []);
  if (!me.data || mustChange) return <div className="app-canvas min-h-full"><div className="mx-auto max-w-md pt-24"><Spinner label="Checking sign-in…" /></div></div>;
  const u = me.data.user;
  const org = me.data.org;
  const items = NAV[u.role] || [];
  const counts: Record<string, number> = { "/super/leads": newLeads.data?.new || 0 };
  const signOut = async () => { await api("/auth/logout", { method: "POST" }); clearAllDrafts(); qc.clear(); router.replace("/login"); };
  const initials = u.display_name.split(" ").map((x) => x[0]).slice(0, 2).join("");
  const footer = (
    <div className="space-y-2">
      <Link href="/account" aria-current={path === "/account" ? "page" : undefined}
        className={clsx("flex h-9 items-center gap-2.5 rounded-lg px-2.5 text-sm font-medium transition-colors", path === "/account" ? "bg-slate-800/80 text-white" : "text-slate-400 hover:text-slate-100")}>
        <KeyRound className="h-4 w-4 text-slate-500" aria-hidden />Account and password</Link>
      <div className="flex items-center gap-2.5 rounded-xl border border-slate-800 bg-slate-950/60 p-2">
        <Link href="/account" title="Account and password" className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-[linear-gradient(135deg,#2f49ff,#7f8dff)] text-xs font-bold text-white" ><span aria-hidden>{initials}</span><span className="sr-only">{u.display_name}: account and password</span></Link>
        <div className="min-w-0 flex-1 leading-tight">
          <div className="truncate text-[13px] font-medium text-slate-100">{u.display_name}</div>
          <div className="truncate text-[11px] text-slate-500">{org && !org.is_platform ? org.name : ROLE_LABEL[u.role]}</div>
        </div>
        <button onClick={signOut} aria-label="Sign out" title="Sign out" className="rounded-md p-1.5 text-slate-500 transition-colors hover:bg-slate-800 hover:text-white"><LogOut className="h-4 w-4" /></button>
      </div>
    </div>
  );
  return (
    <div className="app-canvas relative min-h-full">
      <div className="hex-lattice lattice-fade pointer-events-none fixed inset-0 opacity-[0.07]" aria-hidden />
      {/* desktop sidebar */}
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-[248px] flex-col border-r border-slate-800/80 bg-slate-900/85 px-4 py-5 backdrop-blur-xl lg:flex">
        <Link href="/" className="mb-6 px-1"><Logo light size="sm" /></Link>
        <button onClick={() => setPalette(true)} className="mb-5 flex h-9 items-center gap-2 rounded-lg border border-slate-800 bg-slate-950/60 px-2.5 text-sm text-slate-500 transition-colors hover:border-slate-700 hover:text-slate-300">
          <Search className="h-3.5 w-3.5" aria-hidden />Go to…<kbd className="ml-auto flex items-center gap-0.5 rounded border border-slate-700 px-1 text-[10px]"><Command className="h-2.5 w-2.5" />K</kbd></button>
        <div className="mb-2 px-2.5 text-[11px] font-medium text-slate-500">{u.role === "SUPER_ADMIN" ? "Platform" : u.role === "CANDIDATE" ? "Your work" : "Workspace"}</div>
        <SideNav items={items} path={path} counts={counts} />
        <div className="mt-auto">{footer}<LegalLinks className="mt-3 px-1 text-[11px] text-slate-400" /></div>
      </aside>

      {/* mobile top bar + drawer */}
      <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-slate-800/80 bg-slate-900/85 px-4 backdrop-blur-xl lg:hidden">
        <button onClick={() => setDrawer(true)} aria-label="Open menu" className="-ml-1 rounded-md p-1.5 text-slate-300 hover:bg-slate-800"><Menu className="h-5 w-5" /></button>
        <Link href="/"><Logo light size="sm" /></Link>
        {u.role === "SUPER_ADMIN" && <Badge tone="signal" className="ml-auto">Super admin</Badge>}
      </header>
      <AnimatePresence>
        {drawer && (
          <motion.div className="fixed inset-0 z-50 bg-[#03050f]/70 lg:hidden" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={() => setDrawer(false)}>
            <motion.aside initial={{ x: -280 }} animate={{ x: 0 }} exit={{ x: -280 }} transition={{ type: "spring", stiffness: 420, damping: 40 }} onClick={(e) => e.stopPropagation()}
              className="flex h-full w-[272px] flex-col border-r border-slate-800 bg-slate-900 px-4 py-4">
              <div className="mb-6 flex items-center justify-between"><Logo light size="sm" /><button onClick={() => setDrawer(false)} aria-label="Close menu" className="rounded-md p-1.5 text-slate-400 hover:bg-slate-800"><X className="h-5 w-5" /></button></div>
              <SideNav items={items} path={path} counts={counts} onNavigate={() => setDrawer(false)} />
              <div className="mt-auto">{footer}</div>
            </motion.aside>
          </motion.div>
        )}
      </AnimatePresence>

      <div className="relative lg:pl-[248px]">
        <main id="main" className="mx-auto max-w-[1280px] px-4 py-6 sm:px-8 sm:py-9">
          <motion.div key={path} initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.45, ease: [0.22, 1, 0.36, 1] }}>
            <div className="mb-7 flex flex-wrap items-end justify-between gap-3">
              <div>
                {u.role === "SUPER_ADMIN" && <div className="mb-1 hidden text-xs font-medium text-lime lg:block">Super admin</div>}
                <h1 className="font-[family-name:var(--font-display)] text-[26px] font-semibold leading-tight tracking-[-0.02em] text-white sm:text-[30px]">{title}</h1>
              </div>
              <div className="flex flex-wrap gap-2">{actions}</div>
            </div>
            {children}
          </motion.div>
        </main>
      </div>
      <Palette open={palette} onClose={() => setPalette(false)} items={items} onSignOut={signOut} />
    </div>
  );
}

export const STATUS_TONE: Record<string, string> = { READY: "slate", ACTIVE: "signal", TRANSITIONING: "blue", SUBMITTED: "blue", EXPIRED: "amber", SCORING: "blue", REVIEW_REQUIRED: "amber", COMPLETED: "teal", INTERRUPTED: "red", PROVISIONAL: "blue", REVIEWED: "teal" };
export const StatusBadge = ({ s }: { s: string }) => <Badge tone={STATUS_TONE[s] || "slate"}>{s.charAt(0) + s.slice(1).toLowerCase().replace(/_/g, " ")}</Badge>;
