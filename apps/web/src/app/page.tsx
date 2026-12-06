"use client";
import clsx from "clsx";
import { ArrowRight, Boxes, Building2, Cpu, FileSpreadsheet, ScanFace, Wand2 } from "lucide-react";
import { motion, useScroll, useTransform } from "motion/react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Logo } from "@/components/brand";
import { type Chapter, StoryStage } from "@/components/story-stage";
import { Scramble } from "@/components/scramble";
import { Reveal } from "@/components/ui";
import { homeFor, loadMe } from "@/lib/api";

const RUBRIC = [
  { n: 40, name: "Prompt quality", what: "How clearly the task, rules and edge cases were explained to the AI", tone: "bg-[#338ced]" },
  { n: 10, name: "Prompt improvement", what: "Using test failures to ask better", tone: "bg-[#e76624]" },
  { n: 30, name: "Build tests", what: "Public and hidden tests on the final code", tone: "bg-[#00a888]" },
  { n: 20, name: "Debug tests", what: "Repairing the planted bug without AI", tone: "bg-[#d28e05]" },
];
const CAPS = [
  [Wand2, "Build assessments by chatting", "Ask for “three problems and a debug round”. The AI asks what it needs and drafts every problem; outputs are computed by running the reference."],
  [Boxes, "Several problems, one debug round", "Candidates build each problem with prompts, then fix a bug planted in every passing solution."],
  [Cpu, "An isolated machine per run", "Every test runs in a fresh sandbox with no network access."],
  [ScanFace, "Proctored, not recorded", "Face, phone and second-person checks run on the device. Only stills and signals are kept."],
  [FileSpreadsheet, "Evidence, not vibes", "Scorecards quote the prompts behind each mark. Reviewers adjust with a recorded reason."],
  [Building2, "Every company, its own HexaIQ", "Separate admins, candidates and results, a shared problem library and monthly invoices."],
] as const;

const M = "max-md:left-5 max-md:right-5 max-md:top-auto max-md:bottom-[9%]";
const CHAPTERS: Chapter[] = [
  { from: 1.7, to: 2.85, place: `${M} md:left-[29%] md:top-[24%]`, eyebrow: "About the platform", title: "One sitting. Build with AI, then debug without it.",
    body: "The editor is read-only while they build: every rule has to reach the AI through their own prompts, and the code lands straight in the editor. Then the AI goes dark and they repair a bug by hand." },
  { from: 3.35, to: 4.45, place: `${M} md:left-[16%] md:top-[57%]`, eyebrow: "The problem", title: "AI writes the code now. A résumé can't show who can direct it.",
    body: "Take-home tests reward whoever pastes best. Live coding ignores the tool everyone uses at work. Neither shows who can turn a vague requirement into working software with an AI, or who notices when it gets something wrong." },
  { from: 4.85, to: 5.65, place: `${M} md:left-[52%] md:top-[60%]`, eyebrow: "The solution", title: "Watch them build with AI. Then take it away." },
  { from: 6.0, to: 7.15, place: "inset-x-4 bottom-[6%]", align: "center", eyebrow: "One sitting, three stages", title: "Build. Debug. Score.",
    extra: <div className="mx-auto mt-7 grid max-w-3xl gap-px overflow-hidden rounded-2xl border border-white/10 bg-white/10 text-left sm:grid-cols-3">
      {[["Build", "An AI that has not seen the problem. Each prompt must carry the full requirement."], ["Debug", "A realistic bug planted in their own passing code, confirmed by real test runs."], ["Score", "A 100-point score with the evidence behind every mark."]].map(([k, v], i) => (
        <div key={k} className="bg-[#05060e]/85 p-4 backdrop-blur"><div className="font-mono text-[10px] text-slate-500">0{i + 1}</div><div className="mt-1.5 font-medium text-white">{k}</div><p className="mt-1 text-[13px] leading-relaxed text-slate-400">{v}</p></div>))}
    </div> },
  { from: 7.55, to: 8.5, place: `${M} md:left-[7%] md:top-[16%]`, eyebrow: "Scoring", title: "Every point has a reason.",
    body: "Test marks are exact. Prompt marks come from a separate evaluator model against a published rubric, and a reviewer can adjust any mark with a recorded reason.",
    extra: <ul className="mt-6 grid max-w-md grid-cols-4 gap-3">{RUBRIC.map((r) => (
      <li key={r.name}><div className={`h-1 rounded-full ${r.tone}`} /><div className="mt-2 text-2xl font-medium tabular-nums text-white">{r.n}</div><div className="text-[11px] leading-tight text-slate-400">{r.name}</div></li>))}</ul> },
  { from: 8.75, to: 9.7, place: "inset-x-4 top-[11%]", align: "center", eyebrow: "The product", title: "The whole hiring loop, in one place." },
];

/** Small caps label with a ring, as used above every section headline. */
const Eyebrow = ({ children }: { children: string }) => (
  <div className="mb-5 flex items-center gap-2 text-[10.5px] font-medium uppercase tracking-[0.22em] text-slate-400"><span className="h-2 w-2 rounded-full border border-slate-400" aria-hidden />{children}</div>
);
/** A soft black pool behind text that sits over the footage, so it stays readable. */
const Scrim = () => <span className="pointer-events-none absolute -inset-x-16 -inset-y-12 -z-10 bg-[radial-gradient(closest-side,rgba(3,4,10,0.82),rgba(3,4,10,0.5)_60%,transparent)]" aria-hidden />;
const H2 = ({ text, className }: { text: string; className?: string }) => (
  <h2 className={clsx("max-w-[20ch] text-[clamp(2rem,3.6vw,3.25rem)] font-medium leading-[1.06] tracking-[-0.035em] text-white", className)}><Scramble text={text} /></h2>
);

export default function Home() {
  const [me, setMe] = useState<{ role: string } | null>(null);
  const [scrolled, setScrolled] = useState(false);
  const productRef = useRef<HTMLElement>(null);
  const { scrollYProgress } = useScroll({ target: productRef, offset: ["start end", "end start"] });
  const rise = useTransform(scrollYProgress, [0, 0.5], [220, 0]);
  const tilt = useTransform(scrollYProgress, [0, 0.5], [22, 0]);
  const scale = useTransform(scrollYProgress, [0, 0.5], [0.86, 1]);
  const glow = useTransform(scrollYProgress, [0.05, 0.4], [0, 1]);
  useEffect(() => { loadMe().then((m) => setMe({ role: m.user.role })).catch(() => {}); }, []);
  useEffect(() => { const f = () => setScrolled(window.scrollY > 12); f(); window.addEventListener("scroll", f, { passive: true }); return () => window.removeEventListener("scroll", f); }, []);
  const cta = me ? { href: homeFor(me.role), label: "Open dashboard" } : { href: "/login", label: "Sign in" };
  const Pill = ({ big }: { big?: boolean }) => (
    <Link href={cta.href} className={clsx("group inline-flex items-center gap-3 rounded-full bg-white pl-5 pr-1.5 font-medium text-[#05060e] transition hover:shadow-[0_0_0_4px_rgba(139,124,255,0.25),0_10px_40px_-8px_rgba(139,124,255,0.7)]", big ? "h-12 text-[15px]" : "h-10 text-[13px]")}>
      {cta.label}<span className={clsx("grid place-items-center rounded-full bg-[linear-gradient(135deg,#5b6cff,#a78bfa)] text-white transition-transform group-hover:translate-x-0.5", big ? "h-9 w-9" : "h-7 w-7")}><ArrowRight className="h-3.5 w-3.5" /></span>
    </Link>
  );
  const hero = (
    <div className="absolute inset-x-5 bottom-[9%] sm:inset-x-8 md:bottom-auto md:left-[51%] md:right-6 md:top-1/2 md:-translate-y-1/2">
      <div className="relative isolate max-w-[560px]">
        <span className="pointer-events-none absolute -inset-x-16 -inset-y-12 -z-10 bg-[radial-gradient(closest-side,rgba(3,4,10,0.7),rgba(3,4,10,0.35)_60%,transparent)]" aria-hidden />
        <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 1 }}><Eyebrow>AI-assisted coding assessments</Eyebrow></motion.div>
        <h1 className="text-[clamp(2.3rem,4.4vw,4rem)] font-medium leading-[1.02] tracking-[-0.04em] text-white">
          <Scramble text="Hire people who build with AI" duration={1200} /><br /><span className="text-slate-400"><Scramble text="and fix what it breaks." duration={1100} delay={450} /></span>
        </h1>
        <motion.p initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 1.1, duration: 0.8 }} className="mt-6 max-w-[46ch] text-[15px] leading-relaxed text-slate-300">
          Candidates direct an AI that cannot see the problem, so they have to explain it well. Then HexaIQ plants a bug in their own code and switches the AI off.</motion.p>
        <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 1.3, duration: 0.8 }} className="mt-8 flex flex-wrap items-center gap-3">
          <Pill /><Link href="/login?mode=join" className="inline-flex h-10 items-center rounded-full border border-white/12 bg-white/[0.04] px-5 text-[13px] font-medium text-slate-200 backdrop-blur transition hover:border-white/30 hover:text-white">Join with an invitation code</Link>
        </motion.div>
      </div>
    </div>
  );
  return (
    <div className="relative min-h-full overflow-x-clip bg-[#03040a] text-slate-100">
      <div className="pointer-events-none fixed inset-0 bg-[radial-gradient(60rem_40rem_at_15%_50%,rgba(91,108,255,0.10),transparent_70%),radial-gradient(50rem_30rem_at_90%_10%,rgba(167,139,250,0.07),transparent_70%)]" aria-hidden />

      {/* ---------------- nav ---------------- */}
      <header className={clsx("fixed inset-x-0 top-0 z-40 transition-[background-color,backdrop-filter] duration-300", scrolled && "bg-[#03040a]/55 backdrop-blur-md")}>
        <div className="mx-auto flex h-16 max-w-[1320px] items-center justify-between px-5 sm:px-8">
          <Link href="/" aria-label="HexaIQ home"><Logo light size="sm" /></Link>
          <nav className="hidden items-center gap-7 text-[10.5px] font-medium uppercase tracking-[0.2em] text-slate-400 md:flex" aria-label="Page">
            {([["Platform", 2.15], ["The problem", 3.8], ["Scoring", 7.95], ["Product", 10.2]] as const).map(([l, at]) => (
              <button key={l} onClick={() => window.scrollTo({ top: at * window.innerHeight, behavior: "smooth" })} className="uppercase tracking-[0.2em] transition-colors hover:text-white">{l}</button>))}
          </nav>
          <div className="flex items-center gap-2">
            <Link href="/login?mode=join" className="hidden text-[10.5px] font-medium uppercase tracking-[0.2em] text-slate-400 transition-colors hover:text-white sm:inline">Join with code</Link>
            <Link href={cta.href} className="ml-3 inline-flex h-8 items-center rounded-full border border-white/15 bg-white/[0.06] px-4 text-[10.5px] font-semibold uppercase tracking-[0.18em] text-white backdrop-blur transition hover:bg-white hover:text-[#05060e]">{cta.label}</Link>
          </div>
        </div>
      </header>

      <main className="relative">
        <StoryStage hero={hero} chapters={CHAPTERS} />

        {/* the product rises out of the ring of light */}
        <section id="product" ref={productRef} className="relative -mt-[30vh] min-h-[130vh] bg-[#03040a]">
          <div className="sticky top-[10vh] mx-auto max-w-[1180px] px-4 [perspective:1600px] sm:px-8">
            <motion.video style={{ opacity: glow }} src="/landing/iris.mp4" poster="/landing/iris.jpg" muted loop playsInline autoPlay aria-hidden
              className="pointer-events-none absolute -top-[22vh] left-1/2 w-[min(110vw,1100px)] max-w-none -translate-x-1/2 mix-blend-screen brightness-125 [mask-image:radial-gradient(50%_50%_at_50%_55%,black_45%,transparent_100%)]" />
            <motion.div style={{ y: rise, rotateX: tilt, scale }} className="relative overflow-hidden rounded-2xl border border-white/10 bg-[#05060e] shadow-[0_40px_140px_-30px_rgba(91,108,255,0.6)] [transform-origin:50%_0%]">
              <div className="flex items-center gap-1.5 border-b border-white/10 px-4 py-2.5">{["#ff5a6e", "#ffb84d", "#3ddc97"].map((c) => <span key={c} className="h-2.5 w-2.5 rounded-full opacity-70" style={{ background: c }} />)}<span className="ml-3 text-[11px] text-slate-500">hexaiq · candidate workspace</span></div>
              <img src="/landing/workspace.webp" alt="The HexaIQ candidate workspace: the problem on the left, generated code in the editor, passing tests below and the prompt history on the right." className="block w-full" width={1440} height={900} />
            </motion.div>
          </div>
        </section>

        {/* 6 · capabilities */}
        <section className="relative border-t border-white/[0.07] bg-[#03040a] py-28">
          <div className="mx-auto max-w-[1320px] px-5 sm:px-8">
            <div className="grid gap-10 lg:grid-cols-[1fr_2fr]">
              <Reveal><Eyebrow>Platform</Eyebrow><H2 text="Nothing a hiring team has to trust blindly." /></Reveal>
              <div className="grid gap-px overflow-hidden rounded-2xl border border-white/10 bg-white/10 sm:grid-cols-2">
                {CAPS.map(([Icon, t, d], i) => (
                  <Reveal key={t} delay={0.04 * i} className="group relative bg-[#05060e] p-6 transition-colors hover:bg-[#0a0b1a]">
                    <span className="pointer-events-none absolute inset-x-0 top-0 h-px bg-[linear-gradient(90deg,transparent,#8b7cff,transparent)] opacity-0 transition-opacity group-hover:opacity-100" aria-hidden />
                    <Icon className="h-5 w-5 text-[#a5b0ff]" />
                    <h3 className="mt-4 font-medium text-white">{t}</h3>
                    <p className="mt-1.5 text-[13px] leading-relaxed text-slate-400">{d}</p>
                  </Reveal>))}
              </div>
            </div>
          </div>
        </section>

        {/* 7 · companies */}
        <section className="relative bg-[#03040a] pb-28">
          <div className="mx-auto grid max-w-[1320px] gap-12 px-5 sm:px-8 lg:grid-cols-[1fr_1.1fr] lg:items-center">
            <Reveal>
              <Eyebrow>For companies</Eyebrow>
              <H2 text="One platform for every company you hire for." />
              <p className="mt-5 max-w-[48ch] text-[15px] leading-relaxed text-slate-400">Each company gets its own HexaIQ, with its own admin, candidates and results. Billing follows the plan you set: per candidate attempt, by AI usage, or both, with monthly invoices.</p>
            </Reveal>
            <Reveal delay={0.1}>
              <figure className="relative overflow-hidden rounded-2xl border border-white/10 bg-[#05060e] p-7">
                <div className="pointer-events-none absolute -bottom-24 -left-16 h-64 w-64 rounded-full bg-[#5b6cff]/25 blur-3xl" aria-hidden />
                <figcaption className="relative text-[10.5px] uppercase tracking-[0.2em] text-slate-500">What a client sees at month end</figcaption>
                <div className="relative mt-6 space-y-4 text-sm">
                  {[["Acme Technologies", "Per attempt, 5 included", "126 attempts", "₹36,300"], ["Globex Solutions", "Hybrid: fee + AI usage", "74 attempts", "₹7,515"], ["Initech Labs", "Usage + 30% margin", "212 attempts", "₹331"]].map(([n, plan, a, amt]) => (
                    <div key={n} className="flex items-baseline justify-between gap-4 border-b border-white/[0.07] pb-4 last:border-0">
                      <div><div className="text-white">{n}</div><div className="text-slate-500">{plan}</div></div>
                      <div className="text-right"><div className="text-2xl font-medium tabular-nums tracking-[-0.02em] text-white">{amt}</div><div className="text-slate-500">{a}</div></div>
                    </div>))}
                </div>
                <p className="relative mt-5 text-xs text-slate-600">Illustrative figures, before GST.</p>
              </figure>
            </Reveal>
          </div>
        </section>

        {/* 8 · final call */}
        <section className="relative isolate overflow-hidden border-t border-white/[0.07] bg-[#03040a]">
          <div className="absolute inset-0 -z-10 bg-[radial-gradient(46rem_22rem_at_50%_115%,rgba(91,108,255,0.5),rgba(167,139,250,0.12)_50%,transparent_75%)]" aria-hidden />
          <div className="mx-auto max-w-3xl px-5 py-32 text-center sm:px-8">
            <Reveal><div className="flex justify-center"><Eyebrow>Get started</Eyebrow></div><H2 text="See how your next hire works with AI." className="mx-auto" /></Reveal>
            <Reveal delay={0.12} className="mt-9 flex flex-wrap justify-center gap-3"><Pill big />
              <Link href="/login?mode=join" className="inline-flex h-12 items-center rounded-full border border-white/12 bg-white/[0.04] px-6 text-[15px] font-medium text-slate-200 transition hover:border-white/30 hover:text-white">Join with your code</Link></Reveal>
          </div>
        </section>
      </main>
      <footer className="relative border-t border-white/[0.07] bg-[#03040a]"><div className="mx-auto flex max-w-[1320px] flex-wrap items-center justify-between gap-3 px-5 py-7 text-xs text-slate-500 sm:px-8"><Logo light size="sm" /><span>Hexaware Technologies · Mavericks Gen AI Designathon · Team GSVS</span></div></footer>
    </div>
  );
}
