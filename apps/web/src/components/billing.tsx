"use client";
import { inr } from "@/lib/api";
import { Card, Field, inputCls, NumInput } from "./ui";

export type Plan = {
  model: "per_attempt" | "usage" | "hybrid" | "own_key"; licence_fee?: number; price_per_attempt: number; platform_fee_per_attempt: number; ai_markup_pct: number;
  included_attempts: number; monthly_minimum: number; tax_pct: number; attempt_cap: number | null; payment_terms_days: number;
};
export const DEFAULT_PLAN: Plan = { model: "per_attempt", licence_fee: 0, price_per_attempt: 250, platform_fee_per_attempt: 100, ai_markup_pct: 30, included_attempts: 0,
  monthly_minimum: 0, tax_pct: 18, attempt_cap: null, payment_terms_days: 15 };
export const MODEL_LABEL: Record<string, string> = { per_attempt: "Per attempt", usage: "Usage-based", hybrid: "Hybrid", own_key: "Own AI key" };
const MODEL_HELP: Record<string, string> = {
  per_attempt: "A fixed price for every candidate attempt started: per person, per assessment.",
  usage: "The metered AI cost of the attempts, plus your margin.",
  hybrid: "A platform fee per attempt, plus the metered AI cost with your margin.",
  own_key: "The company connects its own AI account and pays its AI provider. You charge a monthly licence plus a fee per attempt.",
};

export function planSummary(p: Plan): string {
  const parts = [p.model === "own_key" ? `${p.licence_fee ? `${inr(p.licence_fee)}/month licence + ` : ""}${inr(p.platform_fee_per_attempt)} per attempt · own AI key`
    : p.model === "per_attempt" ? `${inr(p.price_per_attempt)} per attempt` : p.model === "usage" ? `AI cost + ${p.ai_markup_pct}%` : `${inr(p.platform_fee_per_attempt)} per attempt + AI cost + ${p.ai_markup_pct}%`];
  if (p.included_attempts) parts.push(`${p.included_attempts} attempts included`);
  if (p.monthly_minimum) parts.push(`minimum ${inr(p.monthly_minimum)}/month`);
  if (p.attempt_cap) parts.push(`cap ${p.attempt_cap}/month`);
  return parts.join(" · ");
}

/** Same arithmetic as the server's bill(); used only to preview a plan while it is being edited. */
export function previewBill(p: Plan, attempts: number, aiCost: number) {
  const r = (x: number) => Math.round(x * 100) / 100;
  const billable = Math.max(0, attempts - (p.included_attempts || 0));
  let sub = p.model === "own_key" ? (p.licence_fee || 0) + billable * p.platform_fee_per_attempt
    : p.model === "per_attempt" ? billable * p.price_per_attempt
    : (p.model === "hybrid" ? billable * p.platform_fee_per_attempt : 0) + aiCost * (1 + (p.ai_markup_pct || 0) / 100);
  sub = Math.max(r(sub), p.monthly_minimum || 0);
  const tax = r(sub * (p.tax_pct || 0) / 100);
  return { subtotal: sub, tax, total: r(sub + tax) };
}

const num = (v: string) => (v === "" ? 0 : Number(v));

export function PlanEditor({ plan, onChange }: { plan: Plan; onChange: (p: Plan) => void }) {
  const set = (k: keyof Plan, v: any) => onChange({ ...plan, [k]: v });
  return (
    <div className="space-y-4">
      <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-4" role="radiogroup" aria-label="Billing model">
        {(["per_attempt", "usage", "hybrid", "own_key"] as const).map((k) => (
          <button key={k} type="button" role="radio" aria-checked={plan.model === k} onClick={() => set("model", k)}
            className={`rounded-lg border p-3 text-left text-sm ${plan.model === k ? "border-teal-700 bg-teal-500/10 ring-2 ring-teal-500/25" : "border-slate-800 bg-slate-900 hover:border-slate-700"}`}>
            <div className="font-semibold text-slate-50">{MODEL_LABEL[k]}</div><div className="mt-0.5 text-xs text-slate-400">{MODEL_HELP[k]}</div></button>))}
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        {plan.model === "per_attempt" && <Field label="Price per attempt (₹)"><NumInput className={inputCls} type="number" min={0} value={plan.price_per_attempt} onChange={(e) => set("price_per_attempt", num(e.target.value))} /></Field>}
        {plan.model === "own_key" && <Field label="Monthly licence (₹)" hint="0 for none"><NumInput className={inputCls} type="number" min={0} value={plan.licence_fee || 0} onChange={(e) => set("licence_fee", num(e.target.value))} /></Field>}
        {(plan.model === "hybrid" || plan.model === "own_key") && <Field label="Platform fee per attempt (₹)"><NumInput className={inputCls} type="number" min={0} value={plan.platform_fee_per_attempt} onChange={(e) => set("platform_fee_per_attempt", num(e.target.value))} /></Field>}
        {(plan.model === "usage" || plan.model === "hybrid") && <Field label="Margin on AI cost (%)"><NumInput className={inputCls} type="number" min={0} value={plan.ai_markup_pct} onChange={(e) => set("ai_markup_pct", num(e.target.value))} /></Field>}
        <Field label="Free attempts per month"><NumInput className={inputCls} type="number" min={0} value={plan.included_attempts} onChange={(e) => set("included_attempts", num(e.target.value))} /></Field>
        <Field label="Monthly minimum (₹)" hint="0 for none"><NumInput className={inputCls} type="number" min={0} value={plan.monthly_minimum} onChange={(e) => set("monthly_minimum", num(e.target.value))} /></Field>
        <Field label="GST (%)"><NumInput className={inputCls} type="number" min={0} max={50} value={plan.tax_pct} onChange={(e) => set("tax_pct", num(e.target.value))} /></Field>
        <Field label="Monthly attempt cap" hint="Blank for no cap"><NumInput allowEmpty className={inputCls} type="number" min={1} value={plan.attempt_cap ?? ""} onChange={(e) => set("attempt_cap", e.target.value === "" ? null : num(e.target.value))} /></Field>
        <Field label="Payment terms (days)"><NumInput className={inputCls} type="number" min={0} value={plan.payment_terms_days} onChange={(e) => set("payment_terms_days", num(e.target.value))} /></Field>
      </div>
      <PlanPreview plan={plan} />
    </div>
  );
}

function PlanPreview({ plan }: { plan: Plan }) {
  const rows = [[50, 50 * 1.2], [200, 200 * 1.2], [1000, 1000 * 1.2]];
  return (
    <div className="rounded-lg border border-dashed border-slate-700 bg-slate-950 p-3 text-xs text-slate-400">
      <div className="mb-1 font-semibold text-slate-300">What a month would cost on this plan</div>
      <table className="w-full tabular-nums"><thead><tr className="text-left text-slate-500"><th className="font-medium">Attempts</th><th className="font-medium">Before GST</th><th className="font-medium">With GST</th></tr></thead>
        <tbody>{rows.map(([a, ai]) => { const b = previewBill(plan, a, ai); return <tr key={a}><td>{a}</td><td>{inr(b.subtotal)}</td><td>{inr(b.total)}</td></tr>; })}</tbody></table>
      {(plan.model === "usage" || plan.model === "hybrid") && <p className="mt-1">AI cost assumed at about ₹1.20 per attempt for this preview; invoices use the metered cost.</p>}
    </div>
  );
}

export function BillBreakdown({ estimate, title = "Estimated bill" }: { estimate: any; title?: string }) {
  return (
    <Card className="p-4">
      <h2 className="mb-2 text-sm font-semibold text-slate-50">{title}</h2>
      <table className="w-full text-sm"><tbody>
        {estimate.lines.map((l: any, i: number) => (
          <tr key={i} className="border-b border-slate-900"><td className="py-1.5 pr-2">{l.description}</td>
            <td className="py-1.5 text-right tabular-nums text-slate-500">{l.quantity !== 1 ? `${l.quantity} × ${inr(l.unit_price)}` : ""}</td>
            <td className="py-1.5 pl-3 text-right tabular-nums">{inr(l.amount)}</td></tr>))}
        <tr><td className="pt-2 text-slate-400">Subtotal</td><td /><td className="pt-2 text-right tabular-nums">{inr(estimate.subtotal)}</td></tr>
        <tr><td className="text-slate-400">GST ({estimate.tax_pct}%)</td><td /><td className="text-right tabular-nums">{inr(estimate.tax)}</td></tr>
        <tr className="font-semibold text-slate-50"><td className="pt-1">Total</td><td /><td className="pt-1 text-right tabular-nums">{inr(estimate.total)}</td></tr>
      </tbody></table>
    </Card>
  );
}

export function MonthPicker({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return <input aria-label="Month" type="month" className={inputCls.replace("w-full", "w-44")} value={value} onChange={(e) => e.target.value && onChange(e.target.value)} />;
}

export const thisMonth = () => new Date(Date.now() + 5.5 * 3600_000).toISOString().slice(0, 7);
export const INVOICE_TONE: Record<string, string> = { DRAFT: "slate", ISSUED: "amber", PAID: "teal", VOID: "red" };
