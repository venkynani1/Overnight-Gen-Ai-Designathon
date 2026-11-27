"use client";
import clsx from "clsx";
import { AlertTriangle } from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

export const pct = (n: number, budget: number) => (budget > 0 ? Math.round((1000 * n) / budget) / 10 : 0);
export const creditTip = (b: { budget: number; consumed: number; reserved: number; available: number }) =>
  `Allocated credits: 100%\nCredits consumed: ${pct(b.consumed, b.budget)}%${b.reserved ? `\nHeld for a request in progress: ${pct(b.reserved, b.budget)}%` : ""}\nRemaining credits: ${pct(b.available, b.budget)}%\nUsage: ${pct(b.consumed + b.reserved, b.budget)}%`;

export type Budget = { budget: number; consumed: number; reserved: number; available: number; provisional_in_reserved?: number;
  history: any[]; warning: { level: number; text: string | null; thresholds: number[] }; ai_blocked_reason?: string | null };

/** Consumed / reserved / available as one segmented bar. Reserved is striped AND labelled, so it never relies on colour alone. */
export function MeterBar({ b, compact }: { b: Budget; compact?: boolean }) {
  const w = (n: number) => `${Math.min(100, (100 * n) / Math.max(1, b.budget))}%`;
  return (
    <div className={clsx("relative w-full overflow-hidden rounded bg-slate-200", compact ? "h-2" : "h-3")} role="img" title={creditTip(b)}
      aria-label={`AI credits: ${pct(b.consumed, b.budget)}% consumed, ${pct(b.reserved, b.budget)}% held, ${pct(b.available, b.budget)}% remaining`}>
      <div className="absolute inset-y-0 left-0 bg-teal-600" style={{ width: w(b.consumed) }} />
      <div className="reserved-stripes absolute inset-y-0" style={{ left: w(b.consumed), width: w(b.reserved) }} />
      {b.warning.thresholds.map((t) => <div key={t} className="absolute inset-y-0 w-px bg-slate-700/70" style={{ left: `${t * 100}%` }}  />)}
    </div>
  );
}

export function TokenPanel({ b }: { b: Budget }) {
  const data = b.history.filter((h) => h.processed != null).map((h) => ({ name: `#${h.n}`, Context: pct(h.input, b.budget), Answer: pct(h.output, b.budget) }));
  return (
    <div className="space-y-2 text-xs">
      <div className="flex items-baseline justify-between"><span className="text-sm font-semibold text-slate-100" title={creditTip(b)}>{pct(b.available, b.budget)}% <span className="font-normal text-slate-400">AI credits remaining</span></span><span className="text-slate-400">of 100% allocated</span></div>
      <MeterBar b={b} />
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-slate-300">
        <span><i className="mr-1 inline-block h-2 w-2 rounded-sm bg-teal-500" />Consumed {pct(b.consumed, b.budget)}%</span>
        <span><i className="reserved-stripes mr-1 inline-block h-2 w-2 rounded-sm" />Held {pct(b.reserved, b.budget)}%{b.provisional_in_reserved ? " (request in progress)" : ""}</span>
        <span><i className="mr-1 inline-block h-2 w-2 rounded-sm bg-slate-500" />Remaining {pct(b.available, b.budget)}%</span>
      </div>
      {(b.warning.text || b.ai_blocked_reason) && (
        <div role="alert" className={clsx("flex gap-1.5 rounded border p-2", b.warning.level >= 2 || b.available <= 0 || b.ai_blocked_reason ? "border-red-400 bg-red-950 text-red-100" : "border-amber-400 bg-amber-950 text-amber-100")}>
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden /><span>{b.ai_blocked_reason || b.warning.text}</span>
        </div>
      )}
      {data.length > 0 && (
        <div>
          <div className="mb-1 text-slate-400">Credits used per request (% of allocation)</div>
          <div className="h-24">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data} margin={{ top: 4, right: 4, left: -18, bottom: 0 }} barCategoryGap={6} maxBarSize={28}>
                <CartesianGrid stroke="#334155" vertical={false} />
                <XAxis dataKey="name" tick={{ fill: "#94a3b8", fontSize: 10 }} axisLine={{ stroke: "#475569" }} tickLine={false} />
                <YAxis tick={{ fill: "#94a3b8", fontSize: 10 }} axisLine={false} tickLine={false} />
                <Tooltip formatter={(v: any) => `${v}%`} cursor={{ fill: "#1e293b" }} contentStyle={{ background: "#0f172a", border: "1px solid #475569", fontSize: 11, color: "#e2e8f0" }} />
                <Bar dataKey="Context" stackId="a" fill="#338ced" stroke="#0f172a" strokeWidth={1} />
                <Bar dataKey="Answer" stackId="a" fill="#e76624" stroke="#0f172a" strokeWidth={1} radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
          <div className="flex gap-3 text-slate-400"><span><i className="mr-1 inline-block h-2 w-2 rounded-sm" style={{ background: "#338ced" }} />Context sent</span><span><i className="mr-1 inline-block h-2 w-2 rounded-sm" style={{ background: "#e76624" }} />Answer</span>
            {b.history.some((h) => h.status === "estimate") && <span>· figures are estimates</span>}</div>
        </div>
      )}
    </div>
  );
}
