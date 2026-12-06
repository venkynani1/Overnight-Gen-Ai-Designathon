"use client";
/* Motion for the landing's scrolling sections. Everything here animates transforms and opacity only, and each
   piece starts when it scrolls into view, so nothing has to be pinned and nothing competes with the scroll. */
import clsx from "clsx";
import { Check, Minus, X } from "lucide-react";
import { animate, motion, useInView, useReducedMotion, useScroll, useSpring, useTransform } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { Filament3D } from "./filament-3d";

/** A thread of light down the left edge of the story that fills as you read, with a lime spark at its tip. */
export function ScrollThread({ target }: { target: React.RefObject<HTMLElement | null> }) {
  const { scrollYProgress } = useScroll({ target, offset: ["start 70%", "end 60%"] });
  const p = useSpring(scrollYProgress, { stiffness: 120, damping: 28, mass: 0.4 });
  const top = useTransform(p, (v) => `${Math.min(100, Math.max(0, v * 100))}%`);
  return (
    <div className="pointer-events-none absolute inset-y-0 hidden w-px lg:block" style={{ left: "max(1rem, calc((100vw - 1320px) / 2 + 1rem))" }} aria-hidden>
      <div className="absolute inset-0 bg-white/[0.06]" />
      <motion.div className="absolute inset-x-0 top-0 origin-top bg-[linear-gradient(180deg,#5b6cff,#a78bfa_70%,#d7f12c)]" style={{ scaleY: p, height: "100%" }} />
      <motion.div className="absolute -left-[3px] h-[7px] w-[7px] -translate-y-1/2 rounded-full bg-[#d7f12c] shadow-[0_0_12px_3px_rgba(215,241,44,0.55)]" style={{ top }} />
    </div>
  );
}

/** Counts up to `to` once it is on screen. */
export function CountUp({ to, className }: { to: number; className?: string }) {
  const ref = useRef<HTMLSpanElement>(null);
  const seen = useInView(ref, { once: true, margin: "-40px" });
  const reduce = useReducedMotion();
  const [n, setN] = useState(reduce ? to : 0);
  useEffect(() => {
    if (!seen || reduce) return;
    const c = animate(0, to, { duration: 1.3, ease: [0.22, 1, 0.36, 1], onUpdate: (v) => setN(Math.round(v)) });
    return () => c.stop();
  }, [seen, reduce, to]);
  return <span ref={ref} className={className}>{n}</span>;
}

/** The problem: what each way of hiring actually shows, filled in mark by mark. */
const ROWS = ["Uses AI the way the job does", "Shows how they explain a task", "Catches the AI's mistakes", "Leaves evidence for each mark"];
const COLS: [string, ("y" | "n" | "p")[]][] = [["Take-home", ["y", "n", "n", "n"]], ["Live coding", ["n", "p", "n", "p"]], ["HexaIQ", ["y", "y", "y", "y"]]];
export function ProblemGrid() {
  const ref = useRef<HTMLDivElement>(null);
  const seen = useInView(ref, { once: true, margin: "-80px" });
  return (
    <div ref={ref} className="mt-10 overflow-hidden rounded-2xl border border-white/10 [perspective:900px]">
      <div className="grid grid-cols-[1.6fr_repeat(3,1fr)] border-b border-white/10 bg-white/[0.02] text-[12px] text-slate-400">
        <div className="p-3 sm:px-4" />
        {COLS.map(([c]) => <div key={c} className={clsx("p-3 text-center sm:px-4", c === "HexaIQ" && "font-medium text-white")}>{c}</div>)}
      </div>
      {ROWS.map((r, ri) => (
        <motion.div key={r} className="grid origin-top grid-cols-[1.6fr_repeat(3,1fr)] border-b border-white/[0.06] last:border-0 [backface-visibility:hidden]"
          initial={{ rotateX: -88, opacity: 0 }} animate={seen ? { rotateX: 0, opacity: 1 } : {}} transition={{ delay: ri * 0.14, duration: 0.7, ease: [0.22, 1, 0.36, 1] }}>
          <div className="p-3 text-[13px] text-slate-300 sm:px-4">{r}</div>
          {COLS.map(([c, marks], ci) => {
            const m = marks[ri], Icon = m === "y" ? Check : m === "n" ? X : Minus;
            return (
              <div key={c} className={clsx("grid place-items-center p-3", c === "HexaIQ" && "bg-[#5b6cff]/[0.07]")}>
                <motion.span initial={{ opacity: 0, scale: 0.4 }} animate={seen ? { opacity: 1, scale: 1 } : {}} transition={{ delay: 0.15 + ri * 0.16 + ci * 0.07, type: "spring", stiffness: 380, damping: 20 }}
                  className={clsx("grid h-6 w-6 place-items-center rounded-full", m === "y" ? (c === "HexaIQ" ? "bg-[#d7f12c] text-[#05060e]" : "bg-white/10 text-slate-200") : m === "n" ? "text-slate-600" : "text-slate-500")}>
                  <Icon className="h-3.5 w-3.5" strokeWidth={2.5} aria-label={m === "y" ? "yes" : m === "n" ? "no" : "partly"} />
                </motion.span>
              </div>);
          })}
        </motion.div>))}
    </div>
  );
}

/** The solution: three stages that light up in turn, with a signal travelling along their top edge. */
const STAGES = [["Build", "An AI that has not seen the problem. Each prompt must carry the full requirement."], ["Debug", "A realistic bug planted in their own passing code, confirmed by real test runs."], ["Score", "A 100-point score with the evidence behind every mark."]];
export function StageTrack() {
  const ref = useRef<HTMLDivElement>(null);
  const seen = useInView(ref, { margin: "-80px" });
  const reduce = useReducedMotion();
  const [on, setOn] = useState(0);
  useEffect(() => {
    if (!seen || reduce) return;
    const id = setInterval(() => setOn((v) => (v + 1) % 3), 2200);
    return () => clearInterval(id);
  }, [seen, reduce]);
  return (
    <div ref={ref} className="relative mx-auto mt-6 max-w-4xl text-left">
      <Filament3D variant="braid" className="h-[220px] w-full sm:h-[260px]" />
      <div className="relative mx-auto max-w-3xl overflow-hidden rounded-2xl border border-white/10">
        <div className="absolute inset-x-0 top-0 z-10 h-px overflow-hidden" aria-hidden>
          {!reduce && seen && <motion.div className="h-px w-1/3 bg-[linear-gradient(90deg,transparent,#d7f12c,transparent)]" initial={{ x: "-100%" }} animate={{ x: "300%" }} transition={{ duration: 6.6, ease: "linear", repeat: Infinity }} />}
        </div>
        <div className="grid gap-px bg-white/10 sm:grid-cols-3">
          {STAGES.map(([k, v], i) => (
            <div key={k} className="relative bg-[#05060e] p-5">
              <motion.div className="pointer-events-none absolute inset-0 bg-[radial-gradient(80%_70%_at_50%_0%,rgba(91,108,255,0.22),transparent)]" animate={{ opacity: on === i ? 1 : 0 }} transition={{ duration: 0.6 }} aria-hidden />
              <div className="relative flex items-center gap-2 font-medium text-white"><span className="h-2 w-2 rounded-full" style={{ background: ["#5b6cff", "#a78bfa", "#d7f12c"][i] }} />{k}
                <motion.span className="h-1.5 w-1.5 rounded-full bg-[#d7f12c]" animate={{ opacity: on === i ? 1 : 0.15, scale: on === i ? 1 : 0.6 }} aria-hidden /></div>
              <p className="relative mt-1.5 text-[13px] leading-relaxed text-slate-400">{v}</p>
            </div>))}
        </div>
      </div>
    </div>
  );
}

/** Scoring: the 100 points as one bar whose four parts grow into place, with each share counting up. */
export function ScoreBar({ parts }: { parts: { n: number; name: string; what: string; tone: string }[] }) {
  const ref = useRef<HTMLDivElement>(null);
  const seen = useInView(ref, { once: true, margin: "-60px" });
  return (
    <div ref={ref} className="mt-6 max-w-xl">
      <Filament3D variant="ring" reveal className="-mx-4 h-[260px] w-[calc(100%+2rem)] sm:h-[300px]" />
      <ul className="mt-6 grid grid-cols-2 gap-x-6 gap-y-5 sm:grid-cols-4">
        {parts.map((r) => (
          <li key={r.name}>
            <div className="flex items-center gap-2"><span className={clsx("h-2 w-2 rounded-full", r.tone)} /><CountUp to={r.n} className="text-2xl font-medium tabular-nums text-white" /></div>
            <div className="mt-1 text-[12px] leading-tight text-slate-300">{r.name}</div>
            <div className="mt-1 text-[11px] leading-snug text-slate-500">{r.what}</div>
          </li>))}
      </ul>
    </div>
  );
}

/** Leans its child toward the pointer in 3D, and swings it up into place when it first scrolls into view. */
export function Tilt3D({ children, className }: { children: React.ReactNode; className?: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const seen = useInView(ref, { once: true, margin: "-60px" });
  const reduce = useReducedMotion();
  const [r, setR] = useState({ x: 0, y: 0 });
  return (
    <div ref={ref} className={clsx("[perspective:1200px]", className)}
      onPointerMove={(e) => { if (reduce) return; const b = e.currentTarget.getBoundingClientRect(); setR({ x: ((e.clientY - b.top) / b.height - 0.5) * -10, y: ((e.clientX - b.left) / b.width - 0.5) * 14 }); }}
      onPointerLeave={() => setR({ x: 0, y: 0 })}>
      <motion.div className="[transform-style:preserve-3d]" initial={{ rotateX: 28, rotateY: -16, y: 60, opacity: 0 }}
        animate={seen ? { rotateX: 6 + r.x, rotateY: -10 + r.y, y: 0, opacity: 1 } : {}} transition={{ type: "spring", stiffness: 90, damping: 18 }}>
        {children}
      </motion.div>
    </div>
  );
}
