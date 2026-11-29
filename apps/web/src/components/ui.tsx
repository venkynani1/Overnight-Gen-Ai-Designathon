"use client";
// Small shadcn/ui-style primitives (hand-authored: Tailwind classes + accessible markup).
import clsx from "clsx";
import { AlertTriangle, CheckCircle2, Info, Loader2, X, XCircle } from "lucide-react";
import React, { useEffect, useId, useRef } from "react";

type BtnProps = React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "ghost" | "danger"; size?: "sm" | "md"; busy?: boolean; reason?: string };
export function Button({ variant = "secondary", size = "md", busy, reason, className, children, disabled, ...p }: BtnProps) {
  return (
    <button {...p} disabled={disabled || busy} title={disabled && reason ? reason : p.title}
      className={clsx("inline-flex items-center justify-center gap-1.5 rounded-lg font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50",
        size === "sm" ? "h-8 px-3 text-xs" : "h-10 px-4 text-sm",
        variant === "primary" && "bg-teal-700 text-white shadow-sm hover:bg-teal-800",
        variant === "secondary" && "border border-slate-300 bg-white text-slate-800 hover:bg-slate-50",
        variant === "ghost" && "text-slate-700 hover:bg-slate-100",
        variant === "danger" && "bg-red-700 text-white hover:bg-red-800", className)}>
      {busy && <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden />}{children}
    </button>
  );
}

export function Card({ className, children, ...p }: React.HTMLAttributes<HTMLDivElement>) {
  return <div {...p} className={clsx("rounded-xl border border-slate-200/80 bg-white shadow-[0_1px_2px_rgba(10,26,102,0.06)]", className)}>{children}</div>;
}

const TONES: Record<string, string> = {
  slate: "bg-slate-100 text-slate-700 border-slate-200", teal: "bg-emerald-50 text-emerald-800 border-emerald-200", amber: "bg-amber-50 text-amber-900 border-amber-300",
  red: "bg-red-50 text-red-800 border-red-200", blue: "bg-sky-50 text-sky-800 border-sky-200", violet: "bg-violet-50 text-violet-800 border-violet-200",
};
export function Badge({ tone = "slate", children, className, title }: { tone?: keyof typeof TONES | string; children: React.ReactNode; className?: string; title?: string }) {
  return <span title={title} className={clsx("inline-flex items-center gap-1 whitespace-nowrap rounded border px-1.5 py-0.5 text-[11px] font-semibold uppercase tracking-wide", TONES[tone] || TONES.slate, className)}>{children}</span>;
}

export function ModeBadge({ mode }: { mode: string }) {
  if (mode === "LIVE") return <Badge tone="teal" title="Live AI provider">Live AI</Badge>;
  if (mode === "TEST") return <Badge tone="red" title="Automated-test fixtures. Not a live model.">Test fixtures</Badge>;
  if (mode === "REPLAY") return <Badge tone="amber" title="Scripted replay assistant. Not a live model; token figures are estimates.">Replay — scripted assistant</Badge>;
  return <Badge tone="violet" title="Authored demonstration data, not measured sessions.">Synthetic demo data</Badge>;
}

export function Alert({ tone = "info", title, children, className }: { tone?: "info" | "warn" | "error" | "ok"; title?: string; children?: React.ReactNode; className?: string }) {
  const Icon = tone === "warn" ? AlertTriangle : tone === "error" ? XCircle : tone === "ok" ? CheckCircle2 : Info;
  return (
    <div role={tone === "error" || tone === "warn" ? "alert" : "status"}
      className={clsx("flex gap-2 rounded-md border p-2.5 text-sm", tone === "info" && "border-sky-200 bg-sky-50 text-sky-900", tone === "warn" && "border-amber-300 bg-amber-50 text-amber-900",
        tone === "error" && "border-red-300 bg-red-50 text-red-900", tone === "ok" && "border-teal-200 bg-teal-50 text-teal-900", className)}>
      <Icon className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
      <div className="min-w-0">{title && <div className="font-semibold">{title}</div>}{children}</div>
    </div>
  );
}

export function Dialog({ open, onClose, title, children, wide }: { open: boolean; onClose: () => void; title: string; children: React.ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  const id = useId();
  // Keep the latest onClose in a ref so the effect below depends ONLY on `open`. Previously the effect also depended on
  // `onClose` (a new function on every parent render), so each keystroke re-ran it and moved focus to the dialog container.
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  useEffect(() => {
    if (!open) return;
    const k = (e: KeyboardEvent) => e.key === "Escape" && closeRef.current();
    window.addEventListener("keydown", k);
    const first = ref.current?.querySelector<HTMLElement>("input, textarea, select, button:not([aria-label='Close dialog'])");
    (first ?? ref.current)?.focus();
    return () => window.removeEventListener("keydown", k);
  }, [open]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={ref} tabIndex={-1} role="dialog" aria-modal="true" aria-labelledby={id}
        className={clsx("flex max-h-[90vh] w-full flex-col rounded-lg bg-white shadow-xl", wide ? "max-w-4xl" : "max-w-lg")}>
        <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
          <h2 id={id} className="text-base font-semibold">{title}</h2>
          <button onClick={onClose} aria-label="Close dialog" className="rounded p-1 text-slate-500 hover:bg-slate-100"><X className="h-4 w-4" /></button>
        </div>
        <div className="overflow-auto p-4">{children}</div>
      </div>
    </div>
  );
}

export function Tabs<T extends string>({ tabs, value, onChange, dark, label }: { tabs: { id: T; label: React.ReactNode }[]; value: T; onChange: (v: T) => void; dark?: boolean; label: string }) {
  return (
    <div role="tablist" aria-label={label} className={clsx("flex gap-1 overflow-x-auto border-b px-2", dark ? "border-slate-700" : "border-slate-200")}
      onKeyDown={(e) => {
        const i = tabs.findIndex((t) => t.id === value);
        if (e.key === "ArrowRight") onChange(tabs[(i + 1) % tabs.length].id);
        if (e.key === "ArrowLeft") onChange(tabs[(i - 1 + tabs.length) % tabs.length].id);
      }}>
      {tabs.map((t) => (
        <button key={t.id} role="tab" aria-selected={value === t.id} tabIndex={value === t.id ? 0 : -1} onClick={() => onChange(t.id)}
          className={clsx("-mb-px whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium", value === t.id
            ? dark ? "border-teal-400 text-white" : "border-teal-700 text-teal-800"
            : dark ? "border-transparent text-slate-400 hover:text-slate-200" : "border-transparent text-slate-600 hover:text-slate-900")}>
          {t.label}
        </button>
      ))}
    </div>
  );
}

export const Field = ({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) => (
  <label className="block text-sm"><span className="mb-1 block font-medium text-slate-700">{label}</span>{children}{hint && <span className="mt-1 block text-xs text-slate-500">{hint}</span>}</label>
);
export const inputCls = "w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-teal-600 focus:outline-none focus:ring-2 focus:ring-teal-100";
export const Spinner = ({ label = "Loading…" }: { label?: string }) => <div role="status" className="flex items-center gap-2 p-6 text-sm text-slate-600"><Loader2 className="h-4 w-4 animate-spin" aria-hidden />{label}</div>;

/** Minimal, safe renderer for the challenge statement (headings, bold, inline code, lists). No raw HTML. */
export function Markdown({ text }: { text: string }) {
  const inline = (s: string, k: number) => s.split(/(`[^`]+`|\*\*[^*]+\*\*)/g).map((p, i) =>
    p.startsWith("`") ? <code key={`${k}-${i}`}>{p.slice(1, -1)}</code> : p.startsWith("**") ? <strong key={`${k}-${i}`}>{p.slice(2, -2)}</strong> : <React.Fragment key={`${k}-${i}`}>{p}</React.Fragment>);
  const blocks: React.ReactNode[] = [];
  let list: { ordered: boolean; items: string[] } | null = null;
  const flush = () => { if (list) { const L = list.ordered ? "ol" : "ul"; blocks.push(<L key={blocks.length}>{list.items.map((it, i) => <li key={i}>{inline(it, i)}</li>)}</L>); list = null; } };
  text.split("\n").forEach((line, i) => {
    const ol = line.match(/^\d+\.\s+(.*)/), ul = line.match(/^- (.*)/);
    if (ol || ul) { const ordered = !!ol; if (!list || list.ordered !== ordered) { flush(); list = { ordered, items: [] }; } list.items.push((ol || ul)![1]); return; }
    flush();
    if (line.startsWith("# ")) blocks.push(<h1 key={i}>{line.slice(2)}</h1>);
    else if (line.trim()) blocks.push(<p key={i}>{inline(line, i)}</p>);
  });
  flush();
  return <div className="md text-sm text-slate-800">{blocks}</div>;
}
