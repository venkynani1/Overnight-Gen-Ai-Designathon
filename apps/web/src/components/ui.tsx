"use client";
// HexaIQ primitives: Tailwind + accessible markup, motion from `motion/react` (respects reduced-motion via MotionConfig).
import clsx from "clsx";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { AlertTriangle, CheckCircle2, Info, Loader2, X, XCircle } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import React, { useEffect, useId, useRef, useSyncExternalStore } from "react";

type BtnProps = React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "ghost" | "danger" | "signal"; size?: "sm" | "md" | "lg"; busy?: boolean; reason?: string };
export function Button({ variant = "secondary", size = "md", busy, reason, className, children, disabled, ...p }: BtnProps) {
  return (
    <button {...p} disabled={disabled || busy} title={disabled && reason ? reason : p.title}
      className={clsx("group/btn relative inline-flex select-none items-center justify-center gap-1.5 whitespace-nowrap rounded-[9px] font-medium",
        "transition-[background-color,border-color,color,box-shadow,transform] duration-200 ease-[var(--ease-out-quint)] active:scale-[0.97]",
        "disabled:pointer-events-auto disabled:cursor-not-allowed disabled:opacity-45 disabled:active:scale-100",
        size === "sm" ? "h-8 px-3 text-xs" : size === "lg" ? "h-12 px-6 text-[15px]" : "h-10 px-4 text-sm",
        variant === "primary" && "bg-[linear-gradient(180deg,#3d57ff,#2440f2)] text-white shadow-[inset_0_1px_0_rgba(255,255,255,0.22),0_1px_2px_rgba(0,0,0,0.5)] hover:shadow-[inset_0_1px_0_rgba(255,255,255,0.28),0_0_0_1px_rgba(127,141,255,0.45),0_8px_28px_-8px_rgba(47,73,255,0.8)] enabled:hover:brightness-110",
        variant === "secondary" && "border border-slate-700 bg-slate-900/80 text-slate-100 shadow-[inset_0_1px_0_rgba(255,255,255,0.04)] enabled:hover:border-slate-600 enabled:hover:bg-slate-800",
        variant === "ghost" && "text-slate-300 enabled:hover:bg-slate-800/80 enabled:hover:text-slate-50",
        variant === "danger" && "bg-[#e5334b] text-white shadow-[inset_0_1px_0_rgba(255,255,255,0.18)] enabled:hover:bg-[#f0475e]",
        variant === "signal" && "bg-lime font-semibold text-ink shadow-[inset_0_1px_0_rgba(255,255,255,0.5)] enabled:hover:shadow-[0_0_0_1px_rgba(215,241,44,0.5),0_8px_28px_-8px_rgba(215,241,44,0.7)]", className)}>
      {busy && <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden />}{children}
    </button>
  );
}

export function Card({ className, children, ...p }: React.HTMLAttributes<HTMLDivElement>) {
  return <div {...p} className={clsx("edge-lit rounded-[14px] border border-slate-800 bg-slate-900", className)}>{children}</div>;
}

const TONES: Record<string, string> = {
  slate: "bg-slate-800/70 text-slate-300 border-slate-700", teal: "bg-emerald-400/10 text-emerald-300 border-emerald-400/25", amber: "bg-amber-400/10 text-amber-200 border-amber-400/30",
  red: "bg-red-400/10 text-red-300 border-red-400/30", blue: "bg-sky-400/10 text-sky-300 border-sky-400/25", violet: "bg-violet-400/10 text-violet-300 border-violet-400/30",
  signal: "bg-lime/10 text-lime border-lime/30", brand: "bg-teal-500/15 text-teal-200 border-teal-400/30",
};
export function Badge({ tone = "slate", children, className, title }: { tone?: keyof typeof TONES | string; children: React.ReactNode; className?: string; title?: string }) {
  return <span title={title} className={clsx("inline-flex items-center gap-1 whitespace-nowrap rounded-md border px-1.5 py-0.5 text-[11px] font-semibold tracking-wide", TONES[tone] || TONES.slate, className)}>{children}</span>;
}

export function ModeBadge({ mode }: { mode: string }) {
  if (mode === "LIVE") return <Badge tone="signal" title="Live AI provider"><span className="h-1.5 w-1.5 rounded-full bg-lime" style={{ animation: "signal 1.4s ease-in-out infinite" }} aria-hidden />Live AI</Badge>;
  if (mode === "TEST") return <Badge tone="red" title="Automated-test fixtures. Not a live model.">Test fixtures</Badge>;
  if (mode === "REPLAY") return <Badge tone="amber" title="Scripted replay assistant. Not a live model; token figures are estimates.">Replay · scripted assistant</Badge>;
  return <Badge tone="violet" title="Authored demonstration data, not measured sessions.">Synthetic demo data</Badge>;
}

export function Alert({ tone = "info", title, children, className }: { tone?: "info" | "warn" | "error" | "ok"; title?: string; children?: React.ReactNode; className?: string }) {
  const Icon = tone === "warn" ? AlertTriangle : tone === "error" ? XCircle : tone === "ok" ? CheckCircle2 : Info;
  return (
    <motion.div initial={{ opacity: 0, y: -4 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25, ease: [0.22, 1, 0.36, 1] }}
      role={tone === "error" || tone === "warn" ? "alert" : "status"}
      className={clsx("flex gap-2.5 rounded-[10px] border px-3 py-2.5 text-sm",
        tone === "info" && "border-sky-400/25 bg-sky-400/[0.07] text-sky-100", tone === "warn" && "border-amber-400/30 bg-amber-400/[0.08] text-amber-100",
        tone === "error" && "border-red-400/35 bg-red-400/[0.08] text-red-100", tone === "ok" && "border-teal-400/30 bg-teal-500/10 text-teal-50", className)}>
      <Icon className={clsx("mt-0.5 h-4 w-4 shrink-0", tone === "info" && "text-sky-300", tone === "warn" && "text-amber-300", tone === "error" && "text-red-300", tone === "ok" && "text-lime")} aria-hidden />
      <div className="min-w-0">{title && <div className="font-semibold text-white">{title}</div>}{children}</div>
    </motion.div>
  );
}

export function Dialog({ open, onClose, title, children, wide }: { open: boolean; onClose: () => void; title: string; children: React.ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  const id = useId();
  // Keep the latest onClose in a ref so the effect below depends ONLY on `open` (focus must not jump while typing).
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  useEffect(() => {
    if (!open) return;
    const k = (e: KeyboardEvent) => e.key === "Escape" && closeRef.current();
    window.addEventListener("keydown", k);
    const t = setTimeout(() => {
      const first = ref.current?.querySelector<HTMLElement>("input, textarea, select, button:not([aria-label='Close dialog'])");
      (first ?? ref.current)?.focus();
    }, 30);
    return () => { window.removeEventListener("keydown", k); clearTimeout(t); };
  }, [open]);
  return (
    <AnimatePresence>
      {open && (
        <motion.div key="overlay" className="fixed inset-0 z-50 flex items-end justify-center bg-[#03050f]/70 p-0 backdrop-blur-[3px] sm:items-center sm:p-4"
          initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.18 }}
          onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
          <motion.div ref={ref} tabIndex={-1} role="dialog" aria-modal="true" aria-labelledby={id}
            initial={{ opacity: 0, y: 18, scale: 0.97 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: 10, scale: 0.98 }}
            transition={{ type: "spring", stiffness: 420, damping: 34 }}
            className={clsx("edge-lit flex max-h-[92vh] w-full flex-col rounded-t-2xl border border-slate-700 bg-slate-900 text-slate-100 sm:rounded-2xl", wide ? "sm:max-w-4xl" : "sm:max-w-lg")}>
            <div className="flex items-center justify-between border-b border-slate-800 px-5 py-3.5">
              <h2 id={id} className="font-[family-name:var(--font-display)] text-[17px] font-semibold tracking-[-0.01em] text-white">{title}</h2>
              <button onClick={onClose} aria-label="Close dialog" className="rounded-md p-1 text-slate-400 transition-colors hover:bg-slate-800 hover:text-white"><X className="h-4 w-4" /></button>
            </div>
            <div className="overflow-auto p-5">{children}</div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

export function Tabs<T extends string>({ tabs, value, onChange, dark, label }: { tabs: { id: T; label: React.ReactNode }[]; value: T; onChange: (v: T) => void; dark?: boolean; label: string }) {
  const group = useId();
  return (
    <div role="tablist" aria-label={label} className={clsx("flex gap-1 overflow-x-auto border-b px-2", dark ? "border-slate-700/70" : "border-slate-800")}
      onKeyDown={(e) => {
        const i = tabs.findIndex((t) => t.id === value);
        if (e.key === "ArrowRight") onChange(tabs[(i + 1) % tabs.length].id);
        if (e.key === "ArrowLeft") onChange(tabs[(i - 1 + tabs.length) % tabs.length].id);
      }}>
      {tabs.map((t) => (
        <button key={t.id} role="tab" aria-selected={value === t.id} tabIndex={value === t.id ? 0 : -1} onClick={() => onChange(t.id)}
          className={clsx("relative whitespace-nowrap px-3 py-2.5 text-sm font-medium transition-colors", value === t.id ? "text-white" : "text-slate-400 hover:text-slate-200")}>
          {t.label}
          {value === t.id && <motion.span layoutId={`tab-${group}`} className="absolute inset-x-2 -bottom-px h-[2px] rounded-full bg-[linear-gradient(90deg,#7f8dff,#d7f12c)]" transition={{ type: "spring", stiffness: 500, damping: 40 }} />}
        </button>
      ))}
    </div>
  );
}

export const Field = ({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) => (
  <label className="block text-sm"><span className="mb-1.5 block text-[13px] font-medium text-slate-200">{label}</span>{children}{hint && <span className="mt-1.5 block text-xs text-slate-500">{hint}</span>}</label>
);
export const inputCls = "w-full rounded-[9px] border border-slate-700 bg-slate-950/70 px-3 py-2 text-sm text-slate-50 shadow-[inset_0_1px_2px_rgba(0,0,0,0.35)] placeholder:text-slate-500 transition-[border-color,box-shadow] duration-200 hover:border-slate-600 focus:border-teal-400 focus:outline-none focus:ring-[3px] focus:ring-teal-500/25 disabled:opacity-60";

/** Loading state: a skeleton block layout, with the label for screen readers. */
export const Spinner = ({ label = "Loading…" }: { label?: string }) => (
  <div role="status" className="space-y-3 p-6" aria-label={label}>
    <div className="flex items-center gap-2 text-sm text-slate-400"><span className="flex gap-1" aria-hidden>{[0, 1, 2].map((i) => <span key={i} className="h-1.5 w-1.5 rounded-full bg-teal-400" style={{ animation: `signal 1s ${i * 0.15}s ease-in-out infinite` }} />)}</span>{label}</div>
    <div className="skeleton h-3 w-2/3" /><div className="skeleton h-3 w-1/2" /><div className="skeleton h-3 w-3/5" />
  </div>
);
export const Skeleton = ({ className }: { className?: string }) => <div className={clsx("skeleton", className)} aria-hidden />;

/** Section reveal: fades up when scrolled into view (once). */
export function Reveal({ children, delay = 0, className, as = "div" }: { children: React.ReactNode; delay?: number; className?: string; as?: "div" | "section" | "li" }) {
  const M = motion[as];
  return <M className={className} initial={{ opacity: 0, y: 22 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true, margin: "-60px" }}
    transition={{ duration: 0.7, delay, ease: [0.22, 1, 0.36, 1] }}>{children}</M>;
}

/** Staggered list entrance for dashboard grids. */
export const stagger = { hidden: {}, show: { transition: { staggerChildren: 0.05 } } };
export const rise = { hidden: { opacity: 0, y: 10 }, show: { opacity: 1, y: 0, transition: { duration: 0.45, ease: [0.22, 1, 0.36, 1] as const } } };

// ---------------------------------------------------------------------------------------- toasts
type Toast = { id: number; tone: "ok" | "info" | "warn" | "error"; text: string };
let toasts: Toast[] = []; let seq = 0; const subs = new Set<() => void>();
const emit = () => subs.forEach((f) => f());
export function toast(text: string, tone: Toast["tone"] = "ok", ms = 4500) {
  const t = { id: ++seq, tone, text }; toasts = [...toasts.slice(-3), t]; emit();
  setTimeout(() => { toasts = toasts.filter((x) => x.id !== t.id); emit(); }, ms);
}
export function Toaster() {
  const list = useSyncExternalStore((f) => { subs.add(f); return () => subs.delete(f); }, () => toasts, () => toasts);
  return (
    <div aria-live="polite" className="pointer-events-none fixed inset-x-0 bottom-4 z-[80] flex flex-col items-center gap-2 px-4">
      <AnimatePresence initial={false}>
        {list.map((t) => {
          const Icon = t.tone === "warn" ? AlertTriangle : t.tone === "error" ? XCircle : t.tone === "info" ? Info : CheckCircle2;
          return (
            <motion.div key={t.id} layout initial={{ opacity: 0, y: 16, scale: 0.96 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: 8, scale: 0.97 }}
              transition={{ type: "spring", stiffness: 480, damping: 36 }} role="status"
              className="pointer-events-auto flex max-w-md items-start gap-2.5 rounded-xl border border-slate-700 bg-slate-900/95 px-4 py-3 text-sm text-slate-100 shadow-[0_18px_50px_-12px_rgba(0,0,0,0.8)] backdrop-blur">
              <Icon className={clsx("mt-0.5 h-4 w-4 shrink-0", t.tone === "warn" && "text-amber-300", t.tone === "error" && "text-red-300", t.tone === "info" && "text-sky-300", t.tone === "ok" && "text-lime")} aria-hidden />
              <span>{t.text}</span>
              <button aria-label="Dismiss" className="ml-1 shrink-0 text-slate-500 hover:text-white" onClick={() => { toasts = toasts.filter((x) => x.id !== t.id); emit(); }}><X className="h-4 w-4" /></button>
            </motion.div>);
        })}
      </AnimatePresence>
    </div>
  );
}

/** Minimal, safe renderer for the challenge statement (headings, bold, inline code, lists). No raw HTML. */
/** Problem statements and other trusted-format text. Full Markdown (headings, tables, code blocks, links) via
 *  react-markdown: raw HTML is never rendered, links open in a new tab. */
export function Markdown({ text }: { text: string }) {
  return (
    <div className="md text-sm text-slate-300">
      <ReactMarkdown remarkPlugins={[remarkGfm]} skipHtml
        components={{ a: ({ href, children }) => <a href={href} target="_blank" rel="noopener noreferrer">{children}</a> }}>{text || ""}</ReactMarkdown>
    </div>
  );
}

/** A headline number: display numerals, a plain label, one line of context. */
export function Stat({ label, value, sub, accent, className }: { label: string; value: React.ReactNode; sub?: React.ReactNode; accent?: "signal" | "brand" | "warn"; className?: string }) {
  return (
    <motion.div variants={rise} className={clsx("edge-lit group relative overflow-hidden rounded-[14px] border border-slate-800 bg-slate-900 p-4 transition-colors hover:border-slate-700", className)}>
      <span className={clsx("absolute inset-x-0 top-0 h-px opacity-0 transition-opacity group-hover:opacity-100",
        accent === "signal" ? "bg-[linear-gradient(90deg,transparent,#d7f12c,transparent)]" : accent === "warn" ? "bg-[linear-gradient(90deg,transparent,#ffb84d,transparent)]" : "bg-[linear-gradient(90deg,transparent,#7f8dff,transparent)]")} aria-hidden />
      <div className="text-[13px] font-medium text-slate-400">{label}</div>
      <div className="mt-1.5 font-[family-name:var(--font-display)] text-[28px] font-semibold leading-none tracking-[-0.02em] text-white tabular-nums">{value}</div>
      {sub && <div className="mt-1.5 text-xs text-slate-500">{sub}</div>}
    </motion.div>
  );
}
/** Wrap a grid of Stats (or any `rise` children) to stagger them in. */
export function Stagger({ children, className }: { children: React.ReactNode; className?: string }) {
  return <motion.div variants={stagger} initial="hidden" animate="show" className={className}>{children}</motion.div>;
}

/** A number box that can be cleared while typing and never shows "010": the text is kept as typed, the parent only
    receives clean numbers, and leaving the box puts back the parent's value (or the minimum when left empty).
    Drop-in for <input type="number">: the same props, and onChange still reads e.target.value. */
export function NumInput({ value, onChange, onBlur, allowEmpty, min, ...rest }: React.InputHTMLAttributes<HTMLInputElement> & { allowEmpty?: boolean }) {
  const shown = value === undefined || value === null ? "" : String(value);
  const [text, setText] = React.useState(shown);
  const focused = useRef(false);
  useEffect(() => { if (!focused.current) setText(shown); }, [shown]);
  const send = (raw: string, e: React.ChangeEvent<HTMLInputElement> | React.FocusEvent<HTMLInputElement>) =>
    onChange?.({ ...e, target: { ...e.target, value: raw }, currentTarget: { ...e.currentTarget, value: raw } } as React.ChangeEvent<HTMLInputElement>);
  return (
    <input {...rest} min={min} type="number" inputMode="decimal" value={text}
      onFocus={(e) => { focused.current = true; rest.onFocus?.(e); }}
      onChange={(e) => {
        const raw = e.target.value;
        setText(raw);
        if (raw === "") { if (allowEmpty) send("", e); return; }
        const n = Number(raw);
        if (Number.isFinite(n)) send(String(n), e);     // "010" reaches the parent as "10"
      }}
      onBlur={(e) => {
        focused.current = false;
        if (text === "" && !allowEmpty) {               // left empty: fall back to the smallest allowed value
          const fallback = min !== undefined ? String(min) : "0";
          send(fallback, e); setText(fallback);
        } else setText(text === "" ? "" : String(Number(text)) === "NaN" ? shown : String(Number(text)));
        onBlur?.(e);
      }} />
  );
}
