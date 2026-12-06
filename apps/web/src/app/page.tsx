"use client";
import clsx from "clsx";
import { ArrowRight, Boxes, Bug, Building2, Cpu, FileSpreadsheet, Mail, ScanFace, ShieldCheck, Sparkles, Wand2 } from "lucide-react";
import { motion, useMotionValue, useScroll, useSpring, useTransform } from "motion/react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Logo } from "@/components/brand";
import type { Phase } from "@/components/hero-scene";
import { ProductLoop } from "@/components/product-loop";
import { Reveal } from "@/components/ui";
import { homeFor, loadMe } from "@/lib/api";

const HeroScene = dynamic(() => import("@/components/hero-scene"), { ssr: false });

const PHASE: Record<Phase, { dot: string; text: string }> = {
  build: { dot: "bg-lime", text: "Building with the AI. It only knows what the candidate tells it." },
  debug: { dot: "bg-[#ff5a6e]", text: "A bug is planted in their own code. The AI is switched off." },
  fixed: { dot: "bg-lime", text: "Fixed by hand. Every test passes." },
};
const RUBRIC = [
  { n: 40, name: "Prompt quality", what: "How clearly the task, rules and edge cases were explained to the AI", tone: "bg-[#338ced]" },
  { n: 10, name: "Prompt improvement", what: "Using test failures to ask better", tone: "bg-[#e76624]" },
  { n: 30, name: "Build tests", what: "Public and hidden tests on the final code", tone: "bg-[#00a888]" },
  { n: 20, name: "Debug tests", what: "Repairing the planted bug without AI", tone: "bg-[#d28e05]" },
];
const STAGES = [
  { k: "Build", icon: Sparkles, title: "Direct an AI that cannot see the problem.", body: "The editor is read-only. Every rule, input and edge case has to come from the candidate's own prompt, and the code lands in the editor without an approval step. Earlier prompts are never resent, so each one must be complete.", tone: "from-[#2f49ff]/25" },
  { k: "Debug", icon: Bug, title: "Fix a bug planted in their own code, by hand.", body: "Once every build test passes, one realistic bug is planted in the code they just built: a reversed rule, an off-by-one, a wrong comparison. Each bug is confirmed by real test runs first. The AI is off.", tone: "from-[#ff5a6e]/20" },
  { k: "Score", icon: ShieldCheck, title: "A score out of 100 you can defend.", body: "Test marks are exact. Prompt marks come from a separate evaluator model against a published rubric, with evidence quoted from the prompts. A reviewer can adjust any mark with a recorded reason.", tone: "from-lime/15" },
];
const FACTS = [["7", "languages, one solve(payload) contract"], ["0", "network access inside the test sandbox"], ["50", "live candidates in parallel, no errors"], ["100", "point score, every mark explained"]];

/** Magnetic call to action: drifts toward the pointer a few pixels. */
function Magnetic({ children, className, href }: { children: React.ReactNode; className: string; href: string }) {
  const x = useMotionValue(0), y = useMotionValue(0);
  const sx = useSpring(x, { stiffness: 300, damping: 20 }), sy = useSpring(y, { stiffness: 300, damping: 20 });
  return (
    <motion.span style={{ x: sx, y: sy }} className="inline-block"
      onMouseMove={(e) => { const r = e.currentTarget.getBoundingClientRect(); x.set((e.clientX - r.left - r.width / 2) * 0.18); y.set((e.clientY - r.top - r.height / 2) * 0.28); }}
      onMouseLeave={() => { x.set(0); y.set(0); }}>
      <Link href={href} className={className}>{children}</Link>
    </motion.span>
  );
}

export default function Home() {
  const [me, setMe] = useState<{ role: string } | null>(null);
  const [phase, setPhase] = useState<Phase>("build");
  const [scrolled, setScrolled] = useState(false);
  const [showScene, setShowScene] = useState(false);
  const sceneRef = useRef<HTMLDivElement>(null);
  const heroRef = useRef<HTMLDivElement>(null);
  const mx = useMotionValue(0.5), my = useMotionValue(0.3);
  const tiltX = useSpring(useTransform(my, [0, 1], [7, -5]), { stiffness: 120, damping: 20 });
  const tiltY = useSpring(useTransform(mx, [0, 1], [-9, 9]), { stiffness: 120, damping: 20 });
  const { scrollYProgress } = useScroll({ target: heroRef, offset: ["start start", "end start"] });
  const heroFade = useTransform(scrollYProgress, [0, 0.8], [1, 0.2]);
  const heroLift = useTransform(scrollYProgress, [0, 1], [0, -60]);
  useEffect(() => { loadMe().then((m) => setMe({ role: m.user.role })).catch(() => {}); }, []);
  useEffect(() => { const f = () => setScrolled(window.scrollY > 12); f(); window.addEventListener("scroll", f, { passive: true }); return () => window.removeEventListener("scroll", f); }, []);
  useEffect(() => {   // the 3D sitting is heavy: mount it only when its section comes near the viewport
    const el = sceneRef.current; if (!el) return;
    const io = new IntersectionObserver(([e]) => { if (e.isIntersecting) { setShowScene(true); io.disconnect(); } }, { rootMargin: "300px" });
    io.observe(el); return () => io.disconnect();
  }, []);
  const cta = me ? { href: homeFor(me.role), label: "Open your dashboard" } : { href: "/login", label: "Sign in" };
  const p = PHASE[phase];
  const spot = (e: React.MouseEvent<HTMLElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    e.currentTarget.style.setProperty("--mx", `${e.clientX - r.left}px`); e.currentTarget.style.setProperty("--my", `${e.clientY - r.top}px`);
    mx.set((e.clientX - r.left) / r.width); my.set((e.clientY - r.top) / r.height);
  };
  return (
    <div className="min-h-full overflow-x-clip bg-ink text-slate-100">
      {/* ---------------- nav ---------------- */}
      <header className={clsx("fixed inset-x-0 top-0 z-40 transition-[background-color,border-color,backdrop-filter] duration-300", scrolled ? "border-b border-slate-800/80 bg-ink/75 backdrop-blur-xl" : "border-b border-transparent")}>
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-5 sm:px-8">
          <Link href="/" aria-label="HexaIQ home"><Logo light size="sm" /></Link>
          <nav className="hidden items-center gap-1 text-sm text-slate-400 md:flex" aria-label="Page">
            {[["#how", "How it works"], ["#platform", "Platform"], ["#score", "Scoring"], ["#companies", "For companies"]].map(([h, l]) => <a key={h} href={h} className="rounded-lg px-3 py-1.5 transition-colors hover:bg-white/5 hover:text-white">{l}</a>)}
          </nav>
          <div className="flex items-center gap-2">
            <Link href="/login?mode=join" className="hidden h-9 items-center rounded-full px-4 text-sm text-slate-300 transition-colors hover:text-white sm:inline-flex">Join with a code</Link>
            <Link href={cta.href} className="inline-flex h-9 items-center gap-1.5 rounded-full bg-white px-4 text-sm font-semibold text-ink transition hover:bg-lime">{cta.label}</Link>
          </div>
        </div>
      </header>

      {/* ---------------- hero ---------------- */}
      <section ref={heroRef} onMouseMove={spot} className="group/hero relative isolate overflow-hidden pt-16 [--mx:70%] [--my:30%]">
        <div className="absolute inset-0 -z-10 bg-[radial-gradient(70rem_40rem_at_70%_-10%,rgba(47,73,255,0.35),transparent_65%),radial-gradient(40rem_30rem_at_0%_100%,rgba(215,241,44,0.05),transparent_70%)]" aria-hidden />
        <div className="hex-lattice absolute inset-0 -z-10 opacity-[0.10] [mask-image:radial-gradient(34rem_26rem_at_var(--mx)_var(--my),black,transparent_70%)]" aria-hidden />
        <div className="hex-lattice absolute inset-0 -z-10 opacity-[0.035]" aria-hidden />
        <motion.div style={{ opacity: heroFade, y: heroLift }} className="mx-auto grid min-h-[calc(100svh-4rem)] max-w-7xl items-center gap-12 px-5 py-14 sm:px-8 lg:grid-cols-[1.05fr_1fr] lg:py-10 xl:gap-16">
          <div>
            <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.6, ease: [0.22, 1, 0.36, 1] }}
              className="mb-7 inline-flex items-center gap-2 rounded-full border border-slate-700/80 bg-slate-900/70 py-1 pl-1 pr-3 text-xs text-slate-300 backdrop-blur">
              <span className="rounded-full bg-lime px-2 py-0.5 text-[11px] font-semibold text-ink">New</span>AI assessment builder and multi-problem sittings</motion.div>
            <h1 className="font-[family-name:var(--font-display)] text-[clamp(2.7rem,5.4vw,5.1rem)] font-semibold leading-[0.95] tracking-[-0.045em] text-white">
              {["Hire people", "who"].map((w, i) => <motion.span key={w} className="mr-[0.22em] inline-block" initial={{ opacity: 0, y: 28, filter: "blur(8px)" }} animate={{ opacity: 1, y: 0, filter: "blur(0px)" }} transition={{ duration: 0.8, delay: 0.08 + i * 0.08, ease: [0.22, 1, 0.36, 1] }}>{w}</motion.span>)}
              <motion.span className="text-aurora inline-block pr-[0.06em]" initial={{ opacity: 0, y: 28, filter: "blur(8px)" }} animate={{ opacity: 1, y: 0, filter: "blur(0px)" }} transition={{ duration: 0.8, delay: 0.24, ease: [0.22, 1, 0.36, 1] }}>build with AI</motion.span>{" "}
              <motion.span className="inline-block text-slate-500" initial={{ opacity: 0, y: 28, filter: "blur(8px)" }} animate={{ opacity: 1, y: 0, filter: "blur(0px)" }} transition={{ duration: 0.8, delay: 0.34, ease: [0.22, 1, 0.36, 1] }}>and fix what it breaks.</motion.span>
            </h1>
            <motion.p initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.7, delay: 0.5 }} className="mt-7 max-w-[44ch] text-lg leading-relaxed text-slate-400">
              Candidates direct an AI that cannot see the problem, so they have to explain it well. Then HexaIQ plants a bug in their own code and switches the AI off.
            </motion.p>
            <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.7, delay: 0.62 }} className="mt-9 flex flex-wrap items-center gap-3">
              <Magnetic href={cta.href} className="group inline-flex h-12 items-center gap-2 rounded-full bg-lime px-7 font-semibold text-ink shadow-[0_0_0_1px_rgba(215,241,44,0.4),0_10px_40px_-10px_rgba(215,241,44,0.6)] transition hover:shadow-[0_0_0_1px_rgba(215,241,44,0.6),0_14px_50px_-8px_rgba(215,241,44,0.8)]">
                {cta.label}<ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" aria-hidden /></Magnetic>
              <Link href="/login?mode=join" className="inline-flex h-12 items-center rounded-full border border-slate-700 bg-slate-900/50 px-7 font-medium text-white backdrop-blur transition hover:border-slate-500 hover:bg-slate-800/60">Join with an invitation code</Link>
            </motion.div>
          </div>
          <motion.div initial={{ opacity: 0, y: 30, scale: 0.97 }} animate={{ opacity: 1, y: 0, scale: 1 }} transition={{ duration: 1, delay: 0.3, ease: [0.22, 1, 0.36, 1] }} className="relative [perspective:1400px]">
            <div className="absolute -inset-10 -z-10 rounded-[40px] bg-[radial-gradient(closest-side,rgba(47,73,255,0.45),transparent)] blur-2xl" aria-hidden />
            <motion.div style={{ rotateX: tiltX, rotateY: tiltY }} className="[transform-style:preserve-3d]">
              <ProductLoop />
            </motion.div>
          </motion.div>
        </motion.div>
      </section>

      {/* ---------------- facts ---------------- */}
      <section className="border-y border-slate-800/80 bg-[#070c24]/60">
        <dl className="mx-auto grid max-w-7xl grid-cols-2 divide-slate-800/80 px-5 sm:px-8 lg:grid-cols-4 lg:divide-x">
          {FACTS.map(([n, t], i) => (
            <Reveal key={t} delay={i * 0.06} className="px-2 py-8 lg:px-8">
              <dt className="font-[family-name:var(--font-display)] text-4xl font-semibold tracking-[-0.03em] text-white tabular-nums">{n}</dt>
              <dd className="mt-1 text-sm text-slate-400">{t}</dd>
            </Reveal>))}
        </dl>
      </section>

      {/* ---------------- how it works ---------------- */}
      <section id="how" className="relative mx-auto max-w-7xl scroll-mt-20 px-5 py-28 sm:px-8">
        <Reveal><h2 className="max-w-[18ch] font-[family-name:var(--font-display)] text-4xl font-semibold leading-[1.02] tracking-[-0.03em] text-white sm:text-6xl">One sitting. Three stages. Nowhere to hide.</h2></Reveal>
        <ol className="mt-16 grid gap-4 lg:grid-cols-3">
          {STAGES.map((st, i) => (
            <Reveal as="li" key={st.k} delay={i * 0.08} className={clsx("edge-lit group relative overflow-hidden rounded-3xl border border-slate-800 bg-gradient-to-b to-slate-900/40 p-7 transition-colors hover:border-slate-700", st.tone)}>
              <div className="flex items-center justify-between">
                <span className="grid h-11 w-11 place-items-center rounded-xl border border-slate-700 bg-slate-950/70 text-white"><st.icon className="h-5 w-5" /></span>
                <span className="font-mono text-sm text-slate-600">{String(i + 1).padStart(2, "0")}</span>
              </div>
              <div className="mt-8 font-[family-name:var(--font-display)] text-5xl font-semibold tracking-[-0.04em] text-white">{st.k}</div>
              <h3 className="mt-3 text-lg font-medium text-slate-100">{st.title}</h3>
              <p className="mt-3 leading-relaxed text-slate-400">{st.body}</p>
            </Reveal>))}
        </ol>
      </section>

      {/* ---------------- live 3D sitting ---------------- */}
      <section ref={sceneRef} className="relative isolate h-[78svh] min-h-[520px] overflow-hidden border-y border-slate-800/80">
        <div className="absolute inset-0 -z-10 bg-[radial-gradient(120%_90%_at_60%_40%,#1a2fa8_0%,#0a1a66_42%,#060a1f_100%)]" aria-hidden />
        {showScene && <div className="absolute inset-0"><HeroScene onPhase={setPhase} /></div>}
        <div className="pointer-events-none absolute inset-0 bg-gradient-to-b from-ink via-transparent to-ink" aria-hidden />
        <div className="relative mx-auto flex h-full max-w-7xl flex-col justify-between px-5 py-12 sm:px-8">
          <Reveal><h2 className="max-w-[20ch] font-[family-name:var(--font-display)] text-3xl font-semibold tracking-[-0.02em] text-white sm:text-4xl">Watch a sitting.</h2>
            <p className="mt-2 max-w-md text-slate-300">Every desk is a candidate. The orb is the AI: it only knows what each of them tells it.</p></Reveal>
          <div className="flex w-fit max-w-full items-center gap-3 rounded-full border border-white/15 bg-ink/70 py-2 pl-3 pr-5 text-sm text-slate-100 backdrop-blur" aria-live="polite">
            <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${p.dot} shadow-[0_0_12px_currentColor]`} aria-hidden />{p.text}
          </div>
        </div>
      </section>

      {/* ---------------- platform bento ---------------- */}
      <section id="platform" className="mx-auto max-w-7xl scroll-mt-20 px-5 py-28 sm:px-8">
        <Reveal><h2 className="max-w-[20ch] font-[family-name:var(--font-display)] text-4xl font-semibold leading-[1.02] tracking-[-0.03em] text-white sm:text-6xl">Everything a hiring team needs, nothing it has to trust blindly.</h2></Reveal>
        <div className="mt-14 grid auto-rows-[minmax(220px,auto)] gap-4 md:grid-cols-6">
          <Reveal className="edge-lit relative overflow-hidden rounded-3xl border border-slate-800 bg-slate-900 p-7 md:col-span-4 md:row-span-2">
            <div className="pointer-events-none absolute -right-20 -top-20 h-72 w-72 rounded-full bg-lime/10 blur-3xl" aria-hidden />
            <Wand2 className="h-6 w-6 text-lime" />
            <h3 className="mt-5 font-[family-name:var(--font-display)] text-2xl font-semibold text-white">Build an assessment by describing it.</h3>
            <p className="mt-2 max-w-lg text-slate-400">The admin asks for “three problems and a debug round”. The AI asks about difficulty, tests and duration, drafts every problem, and the platform runs the reference solution to compute every expected output. Nothing is published until you approve.</p>
            <div className="mt-7 space-y-2.5 text-sm">
              {[["admin", "Create an assessment with 3 problems and a debug round at the end."], ["ai", "Sure. What difficulty, and how many public and hidden tests per problem?"], ["admin", "Medium, 3 public and 5 hidden, 2 hours."]].map(([r, t], i) => (
                <motion.div key={i} initial={{ opacity: 0, y: 8 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} transition={{ delay: 0.3 + i * 0.35 }}
                  className={clsx("max-w-[78%] rounded-2xl px-4 py-2.5", r === "admin" ? "ml-auto bg-[#2f49ff] text-white" : "border border-slate-700 bg-slate-950 text-slate-200")}>{t}</motion.div>))}
            </div>
          </Reveal>
          {[[ScanFace, "Proctored, not recorded", "Face, phone and second-person checks run on the candidate's device. Only stills and signals are kept, never video.", "md:col-span-2"],
            [Cpu, "An isolated machine per run", "Every test runs in a fresh sandbox with no network, so code can never reach out or leak.", "md:col-span-2"],
            [Boxes, "Several problems, one debug round", "Candidates build each problem with prompts, then fix a bug planted in each passing solution.", "md:col-span-2"],
            [FileSpreadsheet, "Results you can export", "Scorecards with quoted evidence, reviewer adjustments and one-click Excel score sheets.", "md:col-span-2"],
            [Building2, "Every company, its own HexaIQ", "Separate admins, candidates and results, a shared problem library, and plans that invoice monthly.", "md:col-span-2"]].map(([Icon, t, d, span]: any, i) => (
            <Reveal key={t} delay={0.05 * i} className={clsx("edge-lit group relative overflow-hidden rounded-3xl border border-slate-800 bg-slate-900 p-6 transition-colors hover:border-slate-700", span)}>
              <span className="pointer-events-none absolute inset-x-0 top-0 h-px bg-[linear-gradient(90deg,transparent,#7f8dff,transparent)] opacity-0 transition-opacity group-hover:opacity-100" aria-hidden />
              <Icon className="h-5 w-5 text-teal-300" />
              <h3 className="mt-4 text-lg font-semibold text-white">{t}</h3>
              <p className="mt-2 text-sm leading-relaxed text-slate-400">{d}</p>
            </Reveal>))}
        </div>
      </section>

      {/* ---------------- score ---------------- */}
      <section id="score" className="scroll-mt-20 border-y border-slate-800/80 bg-[#070c24]/60 py-28">
        <div className="mx-auto max-w-7xl px-5 sm:px-8">
          <div className="flex flex-wrap items-end justify-between gap-6">
            <Reveal><h2 className="max-w-[16ch] font-[family-name:var(--font-display)] text-4xl font-semibold leading-[1.02] tracking-[-0.03em] text-white sm:text-6xl">Every point has a reason.</h2></Reveal>
            <Reveal delay={0.1}><p className="max-w-[44ch] text-slate-400">Test marks are exact. Prompt marks come from a separate evaluator model against a published rubric, and a reviewer can adjust any mark with a recorded reason.</p></Reveal>
          </div>
          <div className="mt-14 flex h-16 w-full gap-[3px] overflow-hidden rounded-2xl" role="img" aria-label="Score split: prompt quality 40, prompt improvement 10, build tests 30, debug tests 20">
            {RUBRIC.map((r, i) => <motion.div key={r.name} className={`${r.tone} h-full`} initial={{ width: 0 }} whileInView={{ width: `${r.n}%` }} viewport={{ once: true }} transition={{ duration: 1.1, delay: i * 0.12, ease: [0.22, 1, 0.36, 1] }} />)}
          </div>
          <div className="mt-6 grid gap-8 sm:grid-cols-2 lg:grid-cols-[40fr_10fr_30fr_20fr] lg:gap-4">
            {RUBRIC.map((r) => (
              <div key={r.name} className="min-w-0">
                <div className="flex items-center gap-2"><i className={`h-2.5 w-2.5 rounded-sm ${r.tone}`} aria-hidden /><span className="font-[family-name:var(--font-display)] text-5xl font-semibold tracking-[-0.03em] text-white tabular-nums">{r.n}</span></div>
                <div className="mt-1 font-medium text-slate-100">{r.name}</div>
                <div className="mt-1 text-sm text-slate-400">{r.what}</div>
              </div>))}
          </div>
        </div>
      </section>

      {/* ---------------- companies ---------------- */}
      <section id="companies" className="mx-auto grid max-w-7xl scroll-mt-20 gap-12 px-5 py-28 sm:px-8 lg:grid-cols-[1fr_1.1fr] lg:items-center">
        <Reveal>
          <h2 className="max-w-[16ch] font-[family-name:var(--font-display)] text-4xl font-semibold leading-[1.02] tracking-[-0.03em] text-white sm:text-5xl">One platform for every company you hire for.</h2>
          <p className="mt-6 max-w-[48ch] text-lg leading-relaxed text-slate-400">Each company gets its own HexaIQ, with its own admin, candidates and results, plus a shared library of validated problems. Billing follows the plan you set: per candidate attempt, by AI usage, or both, with monthly invoices.</p>
        </Reveal>
        <Reveal delay={0.1}>
          <figure className="edge-lit relative overflow-hidden rounded-3xl border border-slate-800 bg-slate-900 p-8">
            <div className="pointer-events-none absolute -bottom-24 -left-24 h-64 w-64 rounded-full bg-[#2f49ff]/25 blur-3xl" aria-hidden />
            <figcaption className="relative text-sm text-slate-500">What a client sees at month end</figcaption>
            <div className="relative mt-6 space-y-4 text-sm">
              {[["Acme Technologies", "Per attempt, 5 included", "126 attempts", "₹36,300"], ["Globex Solutions", "Hybrid: fee + AI usage", "74 attempts", "₹7,515"], ["Initech Labs", "Usage + 30% margin", "212 attempts", "₹331"]].map(([n, plan, a, amt]) => (
                <div key={n} className="flex items-baseline justify-between gap-4 border-b border-slate-800 pb-4 last:border-0">
                  <div><div className="font-medium text-white">{n}</div><div className="text-slate-500">{plan}</div></div>
                  <div className="text-right"><div className="font-[family-name:var(--font-display)] text-2xl font-semibold tabular-nums text-white">{amt}</div><div className="text-slate-500">{a}</div></div>
                </div>))}
            </div>
            <p className="relative mt-6 text-xs text-slate-600">Illustrative figures, before GST.</p>
          </figure>
        </Reveal>
      </section>

      {/* ---------------- final CTA ---------------- */}
      <section className="relative isolate overflow-hidden border-t border-slate-800/80">
        <div className="absolute inset-0 -z-10 bg-[radial-gradient(50rem_26rem_at_50%_120%,rgba(47,73,255,0.45),transparent_70%)]" aria-hidden />
        <div className="hex-lattice absolute inset-0 -z-10 opacity-[0.06] [mask-image:radial-gradient(40rem_20rem_at_50%_100%,black,transparent)]" aria-hidden />
        <div className="mx-auto max-w-4xl px-5 py-28 text-center sm:px-8">
          <Reveal><h2 className="font-[family-name:var(--font-display)] text-4xl font-semibold leading-[1.02] tracking-[-0.035em] text-white sm:text-6xl">See how your next hire works with AI.</h2></Reveal>
          <Reveal delay={0.1}><p className="mx-auto mt-5 max-w-[46ch] text-lg text-slate-400">Invited to an assessment? Open the link in your invitation email, or enter your code to begin.</p></Reveal>
          <Reveal delay={0.18} className="mt-9 flex flex-wrap justify-center gap-3">
            <Magnetic href={cta.href} className="group inline-flex h-12 items-center gap-2 rounded-full bg-lime px-7 font-semibold text-ink shadow-[0_10px_40px_-10px_rgba(215,241,44,0.6)]">{cta.label}<ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" aria-hidden /></Magnetic>
            <Link href="/login?mode=join" className="inline-flex h-12 items-center gap-2 rounded-full border border-slate-700 bg-slate-900/50 px-7 font-medium text-white transition hover:border-slate-500"><Mail className="h-4 w-4" aria-hidden />Join with your code</Link>
          </Reveal>
        </div>
      </section>
      <footer className="border-t border-slate-800/80"><div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-5 py-7 text-sm text-slate-500 sm:px-8"><Logo light size="sm" /><span>Hexaware Technologies · Mavericks Gen AI Designathon · Team GSVS</span></div></footer>
    </div>
  );
}
