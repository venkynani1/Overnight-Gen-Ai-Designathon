"use client";
import { ArrowRight, Bot, Bug, CheckCircle2, ClipboardCheck, Code2, FileSpreadsheet, Gauge, Lock, Mail, ShieldCheck, Sparkles, Timer } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Logo } from "@/components/brand";
import { homeFor, loadMe } from "@/lib/api";

const FEATURES = [
  [Bot, "Prompt-driven building", "Candidates solve a real business problem by directing an AI assistant, reviewing each change as a diff and applying it."],
  [Bug, "Validated bug injection", "After the build passes, HexaIQ injects a verified defect into the candidate's own code. The AI switches off; they fix it by hand."],
  [ClipboardCheck, "Explainable 100-point score", "Prompt quality, prompt improvement, build tests and debug tests, every mark linked to the evidence behind it."],
  [Gauge, "Token and cost intelligence", "Live token meter, efficiency hints and a context engine that trims what is sent to the model."],
  [ShieldCheck, "Secure by design", "Code runs in a fresh isolated sandbox. Hidden tests, limits and timers are enforced on the server."],
  [FileSpreadsheet, "Results in one click", "Excel score sheet per assessment with every rubric item for every participant."],
] as const;
const STEPS = [["Create", "Pick a problem or upload your own from the Excel template. Set time, languages, prompts and proctoring."], ["Invite", "Upload a CSV of candidates. Each gets a personal, single-use link by email."],
  ["Build", "The candidate prompts the AI, applies code and runs tests in Python or JavaScript."], ["Debug", "A validated bug is injected into their passing code. They repair it without AI."],
  ["Score", "Deterministic test marks plus rubric-based prompt marks, ready for review and export."]];
const RUBRIC = [["Prompt Quality", 40, "Clarity, constraints, guidance, verification"], ["Prompt Improvement", 10, "Learning from failing tests"], ["Build Test Cases", 30, "Public and hidden tests"], ["Debug Test Cases", 20, "Manual repair of the injected bug"]] as const;

export default function Home() {
  const [me, setMe] = useState<{ role: string; name: string } | null>(null);
  useEffect(() => { loadMe().then((m) => setMe({ role: m.user.role, name: m.user.display_name })).catch(() => {}); }, []);
  const cta = me ? { href: homeFor(me.role), label: "Open your dashboard" } : { href: "/login", label: "Sign in" };
  return (
    <div className="min-h-full bg-white">
      <header className="sticky top-0 z-20 border-b border-white/10 bg-navy/95 backdrop-blur">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-6 py-3.5">
          <Logo light />
          <nav className="hidden items-center gap-7 text-sm text-blue-100 md:flex"><a href="#features" className="hover:text-white">Platform</a><a href="#how" className="hover:text-white">How it works</a><a href="#scoring" className="hover:text-white">Scoring</a></nav>
          <Link href={cta.href} className="inline-flex h-10 items-center gap-1.5 rounded-lg bg-lime px-4 text-sm font-semibold text-navy hover:bg-white">{cta.label}<ArrowRight className="h-4 w-4" aria-hidden /></Link>
        </div>
      </header>

      <section className="relative overflow-hidden bg-navy text-white">
        <div className="pointer-events-none absolute -right-40 -top-40 h-[34rem] w-[34rem] rounded-full bg-teal-700/50 blur-3xl" aria-hidden />
        <div className="pointer-events-none absolute -bottom-48 left-10 h-96 w-96 rounded-full bg-teal-500/30 blur-3xl" aria-hidden />
        <div className="relative mx-auto grid max-w-7xl items-center gap-12 px-6 py-20 lg:grid-cols-2 lg:py-28">
          <div>
            <span className="inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/5 px-3 py-1 text-xs font-medium text-blue-100"><Sparkles className="h-3.5 w-3.5 text-lime" aria-hidden />AI-powered talent intelligence</span>
            <h1 className="mt-5 text-4xl font-extrabold leading-tight tracking-tight sm:text-5xl lg:text-[3.4rem]">Hire engineers who know how to <span className="text-lime">build with AI</span></h1>
            <p className="mt-5 max-w-xl text-lg leading-relaxed text-blue-100">HexaIQ assesses how candidates direct an AI assistant, verify its code and debug on their own, then scores every step with evidence you can trust.</p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link href={cta.href} className="inline-flex h-12 items-center gap-2 rounded-lg bg-lime px-6 font-semibold text-navy hover:bg-white">{cta.label}<ArrowRight className="h-4 w-4" aria-hidden /></Link>
              <Link href="/login?mode=join" className="inline-flex h-12 items-center rounded-lg border border-white/25 px-6 font-semibold text-white hover:bg-white/10">I have an invitation code</Link>
            </div>
            <div className="mt-10 flex flex-wrap gap-x-8 gap-y-3 text-sm text-blue-100">{[[Code2, "Python and JavaScript"], [Lock, "Isolated code execution"], [Timer, "Timed, auto-saved sessions"]].map(([I, t]: any) => <span key={t} className="flex items-center gap-2"><I className="h-4 w-4 text-lime" aria-hidden />{t}</span>)}</div>
          </div>
          <div className="relative">
            <div className="rounded-2xl border border-white/10 bg-white p-6 text-slate-900 shadow-2xl">
              <div className="flex items-start justify-between">
                <div><div className="text-xs font-semibold uppercase tracking-wider text-slate-500">Candidate scorecard</div><div className="mt-1 text-lg font-bold">Payment Settlement Reconciliation</div></div>
                <span className="rounded-full bg-emerald-50 px-2.5 py-1 text-xs font-semibold text-emerald-700">Passed</span>
              </div>
              <div className="mt-5 flex items-end gap-2"><span className="text-6xl font-extrabold tracking-tight text-navy">86</span><span className="mb-2 text-lg text-slate-400">/ 100</span></div>
              <div className="mt-5 space-y-3">{([["Prompt Quality", 32, 40], ["Prompt Improvement", 8, 10], ["Build Test Cases", 30, 30], ["Debug Test Cases", 16, 20]] as const).map(([k, v, m]) => (
                <div key={k}><div className="mb-1 flex justify-between text-sm"><span className="text-slate-600">{k}</span><span className="font-semibold tabular-nums">{v} / {m}</span></div>
                  <div className="h-2 rounded-full bg-slate-100"><div className="h-2 rounded-full bg-teal-700" style={{ width: `${(100 * v) / m}%` }} /></div></div>))}</div>
              <div className="mt-5 flex items-center gap-2 rounded-lg bg-slate-50 p-3 text-xs text-slate-600"><CheckCircle2 className="h-4 w-4 shrink-0 text-teal-700" aria-hidden />Every mark links to the exact prompt, code version and test run.</div>
            </div>
            <div className="absolute -bottom-12 -left-8 hidden rounded-xl border border-slate-200 bg-white px-4 py-3 text-slate-900 shadow-xl sm:block">
              <div className="text-xs text-slate-500">Prompts used</div><div className="text-xl font-bold tabular-nums">12 <span className="text-sm font-medium text-slate-400">/ 50</span></div>
            </div>
          </div>
        </div>
        <div className="relative text-center text-xs text-blue-200/70">Illustrative example</div>
        <div className="h-6" />
      </section>

      <section id="features" className="mx-auto max-w-7xl px-6 py-20">
        <div className="max-w-2xl"><div className="text-sm font-semibold uppercase tracking-wider text-teal-700">Platform</div><h2 className="mt-2 text-3xl font-bold tracking-tight text-navy">Everything you need to assess AI-assisted engineering</h2>
          <p className="mt-3 text-slate-600">Built for hiring teams and learning programmes that need fair, explainable and cost-aware coding assessments.</p></div>
        <div className="mt-12 grid gap-5 md:grid-cols-2 lg:grid-cols-3">{FEATURES.map(([I, t, d]) => (
          <div key={t} className="rounded-2xl border border-slate-200 p-6 transition-shadow hover:shadow-lg"><span className="grid h-11 w-11 place-items-center rounded-xl bg-teal-50 text-teal-700"><I className="h-5 w-5" aria-hidden /></span>
            <h3 className="mt-4 text-lg font-semibold text-navy">{t}</h3><p className="mt-2 text-sm leading-relaxed text-slate-600">{d}</p></div>))}</div>
      </section>

      <section id="how" className="bg-slate-50 py-20">
        <div className="mx-auto max-w-7xl px-6">
          <div className="max-w-2xl"><div className="text-sm font-semibold uppercase tracking-wider text-teal-700">How it works</div><h2 className="mt-2 text-3xl font-bold tracking-tight text-navy">From invitation to score sheet in five steps</h2></div>
          <ol className="mt-12 grid gap-5 md:grid-cols-5">{STEPS.map(([t, d], i) => (
            <li key={t} className="rounded-2xl border border-slate-200 bg-white p-5"><span className="grid h-9 w-9 place-items-center rounded-full bg-navy text-sm font-bold text-lime">{i + 1}</span>
              <h3 className="mt-4 font-semibold text-navy">{t}</h3><p className="mt-1.5 text-sm leading-relaxed text-slate-600">{d}</p></li>))}</ol>
        </div>
      </section>

      <section id="scoring" className="mx-auto grid max-w-7xl items-center gap-12 px-6 py-20 lg:grid-cols-2">
        <div><div className="text-sm font-semibold uppercase tracking-wider text-teal-700">Scoring</div><h2 className="mt-2 text-3xl font-bold tracking-tight text-navy">A transparent rubric out of 100</h2>
          <p className="mt-3 text-slate-600">Test marks are deterministic. Prompt marks follow a published rubric, carry the evidence behind them and can be confirmed or adjusted by an administrator with a recorded reason.</p>
          <Link href={cta.href} className="mt-7 inline-flex h-11 items-center gap-2 rounded-lg bg-teal-700 px-5 font-semibold text-white hover:bg-teal-800">{cta.label}<ArrowRight className="h-4 w-4" aria-hidden /></Link></div>
        <div className="grid gap-4 sm:grid-cols-2">{RUBRIC.map(([t, n, d]) => (
          <div key={t} className="rounded-2xl border border-slate-200 p-5"><div className="text-4xl font-extrabold tracking-tight text-teal-700">{n}</div><div className="mt-1 font-semibold text-navy">{t}</div><div className="mt-1 text-sm text-slate-600">{d}</div></div>))}</div>
      </section>

      <section className="bg-navy py-14 text-white">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-6 px-6">
          <div><h2 className="text-2xl font-bold">Invited to an assessment?</h2><p className="mt-1 text-blue-100">Open the link in your invitation email, or enter your code to begin.</p></div>
          <Link href="/login?mode=join" className="inline-flex h-12 items-center gap-2 rounded-lg bg-lime px-6 font-semibold text-navy hover:bg-white"><Mail className="h-4 w-4" aria-hidden />Join with your code</Link>
        </div>
      </section>
      <footer className="border-t border-slate-200 bg-white"><div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-6 py-6 text-sm text-slate-500"><Logo size="sm" /><span>© Hexaware Technologies · Mavericks Gen AI Designathon · Team GSVS</span></div></footer>
    </div>
  );
}
