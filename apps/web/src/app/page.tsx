"use client";
import { ArrowRight, Mail } from "lucide-react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Logo } from "@/components/brand";
import type { Phase } from "@/components/hero-scene";
import { homeFor, loadMe } from "@/lib/api";

const HeroScene = dynamic(() => import("@/components/hero-scene"), { ssr: false });

const PHASE: Record<Phase, { dot: string; text: string }> = {
  build: { dot: "bg-lime", text: "Building with the AI. It only knows what the candidate tells it." },
  debug: { dot: "bg-[#ff4d5e]", text: "A bug is planted in their own code. The AI is switched off." },
  fixed: { dot: "bg-lime", text: "Fixed by hand. Every test passes." },
};

const RUBRIC = [
  { n: 40, name: "Prompt quality", what: "How clearly the task, rules and edge cases were explained to the AI", tone: "bg-[#0d2af2]" },
  { n: 10, name: "Prompt improvement", what: "Using test failures to ask better", tone: "bg-[#7f8dff]" },
  { n: 30, name: "Build tests", what: "Public and hidden tests on the final code", tone: "bg-[#0a1a66]" },
  { n: 20, name: "Debug tests", what: "Repairing the planted bug without AI", tone: "bg-[#d7f12c]" },
];

const FACTS = [
  ["7 languages", "Python, JavaScript, Java, C, C++, C# and Go"],
  ["Isolated runs", "Every test runs in a fresh machine with no network"],
  ["Proctored, not recorded", "Selfie, phone and second-person detection on the device; only stills are kept"],
  ["Tested at 50 at once", "Fifty live candidates in parallel, no errors"],
];

export default function Home() {
  const [me, setMe] = useState<{ role: string } | null>(null);
  const [phase, setPhase] = useState<Phase>("build");
  useEffect(() => { loadMe().then((m) => setMe({ role: m.user.role })).catch(() => {}); }, []);
  const cta = me ? { href: homeFor(me.role), label: "Open your dashboard" } : { href: "/login", label: "Sign in" };
  const p = PHASE[phase];
  return (
    <div className="min-h-full bg-[#f6f7fb] text-[#0a1a66]">
      <section className="relative isolate min-h-[100svh] overflow-hidden bg-[radial-gradient(120%_90%_at_70%_40%,#1a2fa8_0%,#0a1a66_45%,#060f40_100%)] text-white">
        <div className="absolute inset-0 -z-10 opacity-[0.07] [background-image:url('data:image/svg+xml;utf8,<svg xmlns=%22http://www.w3.org/2000/svg%22 width=%2256%22 height=%2297%22 viewBox=%220 0 56 97%22><path d=%22M28 0l28 16v32L28 64 0 48V16z M28 64l28 16v17 M28 64L0 80v17%22 fill=%22none%22 stroke=%22white%22 stroke-width=%221%22/></svg>')]" aria-hidden />
        <div className="absolute inset-0 lg:left-[34%] lg:[mask-image:linear-gradient(to_right,transparent,black_22%)]" aria-hidden><HeroScene onPhase={setPhase} /></div>
        <div className="pointer-events-none absolute inset-0 bg-gradient-to-r from-[#060f40] via-[#060f40]/70 to-transparent lg:from-[#060f40]/95 lg:via-[#060f40]/20" aria-hidden />

        <header className="relative z-10 mx-auto flex max-w-7xl items-center justify-between px-6 py-5">
          <Logo light />
          <nav className="hidden items-center gap-8 text-sm text-blue-100 md:flex" aria-label="Page"><a href="#stages" className="hover:text-white">How it works</a><a href="#score" className="hover:text-white">Scoring</a><a href="#companies" className="hover:text-white">For companies</a></nav>
          <Link href={cta.href} className="inline-flex h-10 items-center gap-1.5 rounded-full bg-lime px-5 text-sm font-semibold text-[#0a1a66] hover:bg-white">{cta.label}</Link>
        </header>

        <div className="relative z-10 mx-auto flex min-h-[calc(100svh-80px)] max-w-7xl flex-col justify-end px-6 pb-14 lg:justify-center lg:pb-24">
          <h1 className="max-w-[12ch] font-[family-name:var(--font-display)] text-[clamp(2.8rem,6.2vw,5.6rem)] font-bold leading-[0.92] tracking-[-0.035em]">
            Hire people who build with AI and can fix what it breaks.
          </h1>
          <p className="mt-7 max-w-[46ch] text-lg leading-relaxed text-blue-100">
            Candidates direct an AI that cannot see the problem, so they have to explain it well. Then HexaIQ plants a bug in their own code and switches the AI off.
          </p>
          <div className="mt-9 flex flex-wrap gap-3">
            <Link href={cta.href} className="inline-flex h-12 items-center gap-2 rounded-full bg-lime px-7 font-semibold text-[#0a1a66] hover:bg-white">{cta.label}<ArrowRight className="h-4 w-4" aria-hidden /></Link>
            <Link href="/login?mode=join" className="inline-flex h-12 items-center rounded-full border border-white/30 px-7 font-semibold text-white hover:bg-white/10">Join with an invitation code</Link>
          </div>
          <div className="mt-12 flex w-fit max-w-full items-center gap-3 rounded-full border border-white/15 bg-[#060f40]/60 py-2 pl-3 pr-5 text-sm text-blue-50 backdrop-blur" aria-live="polite">
            <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${p.dot} shadow-[0_0_12px_currentColor]`} aria-hidden />{p.text}
          </div>
        </div>
      </section>

      <section id="stages" className="mx-auto max-w-7xl px-6 py-24">
        <h2 className="max-w-[22ch] font-[family-name:var(--font-display)] text-4xl font-bold leading-tight tracking-[-0.02em] sm:text-5xl">Two stages in one sitting.</h2>
        <div className="mt-14 grid gap-12 md:grid-cols-2 md:gap-0 md:divide-x md:divide-[#0a1a66]/15">
          <div className="md:pr-14">
            <div className="font-[family-name:var(--font-display)] text-6xl font-bold tracking-[-0.03em] text-[#0d2af2]">Build</div>
            <p className="mt-5 text-lg leading-relaxed text-slate-700">The editor is read-only. The candidate writes prompts, reviews each change as a diff and applies it. The assistant has not seen the problem statement or any test, so every rule has to come from the candidate.</p>
            <p className="mt-4 text-slate-600">A fixed number of prompts keeps them thinking before they ask. Public tests show detail; hidden tests only report how many pass.</p>
          </div>
          <div className="md:pl-14">
            <div className="font-[family-name:var(--font-display)] text-6xl font-bold tracking-[-0.03em] text-[#0a1a66]">Debug</div>
            <p className="mt-5 text-lg leading-relaxed text-slate-700">Once every build test passes, one small bug is planted in the code they just built: a reversed rule, an off-by-one, a wrong comparison. The AI is off. They find it and fix it by hand.</p>
            <p className="mt-4 text-slate-600">Each bug is confirmed by real test runs before it is used, and the clock pauses while it is prepared.</p>
          </div>
        </div>
      </section>

      <section id="score" className="bg-white py-24">
        <div className="mx-auto max-w-7xl px-6">
          <div className="flex flex-wrap items-end justify-between gap-6">
            <h2 className="max-w-[18ch] font-[family-name:var(--font-display)] text-4xl font-bold leading-tight tracking-[-0.02em] sm:text-5xl">A score out of 100 you can defend.</h2>
            <p className="max-w-[44ch] text-slate-600">Test marks are exact. Prompt marks come from a separate evaluator model against a published rubric, and a reviewer can adjust any mark with a recorded reason.</p>
          </div>
          <div className="mt-14 flex h-16 w-full overflow-hidden rounded-2xl" role="img" aria-label="Score split: prompt quality 40, prompt improvement 10, build tests 30, debug tests 20">
            {RUBRIC.map((r) => <div key={r.name} className={`${r.tone} h-full`} style={{ width: `${r.n}%` }} />)}
          </div>
          <div className="mt-6 grid gap-8 sm:grid-cols-2 lg:grid-cols-[40fr_10fr_30fr_20fr] lg:gap-4">
            {RUBRIC.map((r) => (
              <div key={r.name} className="min-w-0">
                <div className="font-[family-name:var(--font-display)] text-5xl font-bold tracking-[-0.03em] tabular-nums">{r.n}</div>
                <div className="mt-1 font-semibold">{r.name}</div>
                <div className="mt-1 text-sm text-slate-600">{r.what}</div>
              </div>))}
          </div>
          <dl className="mt-20 grid gap-x-10 gap-y-8 border-t border-[#0a1a66]/10 pt-10 sm:grid-cols-2 lg:grid-cols-4">
            {FACTS.map(([k, v]) => <div key={k}><dt className="font-semibold">{k}</dt><dd className="mt-1 text-sm text-slate-600">{v}</dd></div>)}
          </dl>
        </div>
      </section>

      <section id="companies" className="mx-auto grid max-w-7xl gap-12 px-6 py-24 lg:grid-cols-[1fr_1.1fr] lg:items-center">
        <div>
          <h2 className="max-w-[16ch] font-[family-name:var(--font-display)] text-4xl font-bold leading-tight tracking-[-0.02em] sm:text-5xl">One platform for every company you hire for.</h2>
          <p className="mt-6 max-w-[48ch] text-lg leading-relaxed text-slate-700">Each company gets its own HexaIQ, with its own admin, candidates and results, plus a shared library of validated problems. Billing follows the plan you set: per candidate attempt, by AI usage, or both, with monthly invoices.</p>
          <Link href={cta.href} className="mt-9 inline-flex h-12 items-center gap-2 rounded-full bg-[#0d2af2] px-7 font-semibold text-white hover:bg-[#0b22c4]">{cta.label}<ArrowRight className="h-4 w-4" aria-hidden /></Link>
        </div>
        <figure className="rounded-3xl bg-[#0a1a66] p-8 text-white">
          <figcaption className="text-sm text-blue-200">What a client sees at month end</figcaption>
          <div className="mt-6 space-y-4 text-sm">
            {[["Acme Technologies", "Per attempt, 5 included", "126 attempts", "₹36,300"], ["Globex Solutions", "Hybrid: fee + AI usage", "74 attempts", "₹7,515"], ["Initech Labs", "Usage + 30% margin", "212 attempts", "₹331"]].map(([n, plan, a, amt]) => (
              <div key={n} className="flex items-baseline justify-between gap-4 border-b border-white/10 pb-4 last:border-0">
                <div><div className="font-semibold">{n}</div><div className="text-blue-200">{plan}</div></div>
                <div className="text-right"><div className="font-[family-name:var(--font-display)] text-2xl font-bold tabular-nums">{amt}</div><div className="text-blue-200">{a}</div></div>
              </div>))}
          </div>
          <p className="mt-6 text-xs text-blue-200">Illustrative figures, before GST.</p>
        </figure>
      </section>

      <section className="bg-[#0a1a66] text-white">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-6 px-6 py-14">
          <div><h2 className="font-[family-name:var(--font-display)] text-3xl font-bold tracking-[-0.02em]">Invited to an assessment?</h2><p className="mt-2 text-blue-100">Open the link in your invitation email, or enter your code to begin.</p></div>
          <Link href="/login?mode=join" className="inline-flex h-12 items-center gap-2 rounded-full bg-lime px-7 font-semibold text-[#0a1a66] hover:bg-white"><Mail className="h-4 w-4" aria-hidden />Join with your code</Link>
        </div>
      </section>
      <footer className="bg-[#060f40] text-blue-200"><div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-6 py-6 text-sm"><Logo light size="sm" /><span>Hexaware Technologies, Mavericks Gen AI Designathon, Team GSVS</span></div></footer>
    </div>
  );
}
