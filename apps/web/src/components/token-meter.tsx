"use client";
import clsx from "clsx";
import { AlertTriangle } from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { fmt } from "@/lib/api";

export type Budget = { budget: number; consumed: number; reserved: number; available: number; provisional_in_reserved?: number;
  history: any[]; warning: { level: number; text: string | null; thresholds: number[] }; ai_blocked_reason?: string | null };

/** Consumed / reserved / available as one segmented bar. Reserved is striped AND labelled, so it never relies on colour alone. */
export function MeterBar({ b, compact }: { b: Budget; compact?: boolean }) {
  const pct = (n: number) => `${Math.min(100, (100 * n) / Math.max(1, b.budget))}%`;
  return (
    <div className={clsx("relative w-full overflow-hidden rounded bg-slate-200", compact ? "h-2" : "h-3")} role="img"
      aria-label={`AI budget: ${b.consumed} used, ${b.reserved} reserved, ${b.available} available of ${b.budget} tokens`}>
      <div className="absolute inset-y-0 left-0 bg-teal-600" style={{ width: pct(b.consumed) }} />
      <div className="reserved-stripes absolute inset-y-0" style={{ left: pct(b.consumed), width: pct(b.reserved) }} />
      {b.warning.thresholds.map((t) => <div key={t} className="absolute inset-y-0 w-px bg-slate-700/70" style={{ left: `${t * 100}%` }} title={`Warning at ${Math.round(t * 100)}%`} />)}
    </div>
  );
}

export function TokenPanel({ b }: { b: Budget }) {
  const data = b.history.filter((h) => h.processed != null).map((h) => ({ name: `#${h.n}`, Input: h.input, Output: h.output }));
  return (
    <div className="space-y-2 text-xs">
      <div className="flex items-baseline justify-between"><span className="text-sm font-semibold text-slate-100">{fmt(b.available)} <span className="font-normal text-slate-400">tokens available</span></span><span className="text-slate-400">of {fmt(b.budget)}</span></div>
      <MeterBar b={b} />
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-slate-300">
        <span><i className="mr-1 inline-block h-2 w-2 rounded-sm bg-teal-500" />Used {fmt(b.consumed)}</span>
        <span><i className="reserved-stripes mr-1 inline-block h-2 w-2 rounded-sm" />Reserved {fmt(b.reserved)}{b.provisional_in_reserved ? ` (≈${fmt(b.provisional_in_reserved)} streaming, estimate)` : ""}</span>
        <span><i className="mr-1 inline-block h-2 w-2 rounded-sm bg-slate-500" />Available {fmt(b.available)}</span>
      </div>
      {(b.warning.text || b.ai_blocked_reason) && (
        <div role="alert" className={clsx("flex gap-1.5 rounded border p-2", b.warning.level >= 2 || b.available <= 0 || b.ai_blocked_reason ? "border-red-400 bg-red-950 text-red-100" : "border-amber-400 bg-amber-950 text-amber-100")}>
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden /><span>{b.ai_blocked_reason || b.warning.text}</span>
        </div>
      )}
      {data.length > 0 && (
        <div>
          <div className="mb-1 text-slate-400">Tokens per request (input + output)</div>
          <div className="h-24">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data} margin={{ top: 4, right: 4, left: -18, bottom: 0 }} barCategoryGap={6} maxBarSize={28}>
                <CartesianGrid stroke="#334155" vertical={false} />
                <XAxis dataKey="name" tick={{ fill: "#94a3b8", fontSize: 10 }} axisLine={{ stroke: "#475569" }} tickLine={false} />
                <YAxis tick={{ fill: "#94a3b8", fontSize: 10 }} axisLine={false} tickLine={false} />
                <Tooltip cursor={{ fill: "#1e293b" }} contentStyle={{ background: "#0f172a", border: "1px solid #475569", fontSize: 11, color: "#e2e8f0" }} />
                <Bar dataKey="Input" stackId="a" fill="#338ced" stroke="#0f172a" strokeWidth={1} />
                <Bar dataKey="Output" stackId="a" fill="#e76624" stroke="#0f172a" strokeWidth={1} radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
          <div className="flex gap-3 text-slate-400"><span><i className="mr-1 inline-block h-2 w-2 rounded-sm" style={{ background: "#338ced" }} />Input</span><span><i className="mr-1 inline-block h-2 w-2 rounded-sm" style={{ background: "#e76624" }} />Output</span>
            {b.history.some((h) => h.status === "estimate") && <span>· figures are estimates</span>}</div>
        </div>
      )}
    </div>
  );
}
