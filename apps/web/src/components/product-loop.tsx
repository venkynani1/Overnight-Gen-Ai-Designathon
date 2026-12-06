"use client";
/* An animated illustration of one HexaIQ sitting, used on the landing and sign-in pages:
   prompt → code lands in the editor → tests pass → a bug is planted with the AI off → fixed by hand.
   Purely presentational (no data, no API). With reduced motion it shows the finished state. */
import clsx from "clsx";
import { Bot, Check, Lock, Play, X } from "lucide-react";
import { AnimatePresence, motion, useInView, useReducedMotion } from "motion/react";
import { useEffect, useRef, useState } from "react";

const PROMPT = "Sum amount_paise of SETTLED events at or before cutoff_s. Count each transaction_id once; return the ids sorted.";
type Tok = [string, string];
const C = { k: "#c792ff", f: "#d7f12c", s: "#ffcf7a", v: "#e2e6fa", n: "#7fd8ff", c: "#5c6799" };
const CODE: Tok[][] = [
  [["def ", C.k], ["solve", C.f], ["(payload):", C.v]],
  [["    seen, net = ", C.v], ["set", C.n], ["(), ", C.v], ["0", C.n]],
  [["    for ", C.k], ["e ", C.v], ["in ", C.k], ["payload[", C.v], ["\"events\"", C.s], ["]:", C.v]],
  [["        if ", C.k], ["e[", C.v], ["\"status\"", C.s], ["] != ", C.v], ["\"SETTLED\"", C.s], [": ", C.v], ["continue", C.k]],
  [["        if ", C.k], ["e[", C.v], ["\"settled_at_s\"", C.s], ["] > ", C.v], ["payload[", C.v], ["\"cutoff_s\"", C.s], ["]: ", C.v], ["continue", C.k]],
  [["        if ", C.k], ["e[", C.v], ["\"id\"", C.s], ["] ", C.v], ["in ", C.k], ["seen: ", C.v], ["continue", C.k]],
  [["        seen.add(e[", C.v], ["\"id\"", C.s], ["]); net += e[", C.v], ["\"amount_paise\"", C.s], ["]", C.v]],
  [["    return ", C.k], ["{", C.v], ["\"net_paise\"", C.s], [": net, ", C.v], ["\"ids\"", C.s], [": ", C.v], ["sorted", C.n], ["(seen)}", C.v]],
];
const BUG_LINE = 4;
// phases (ms from loop start)
const T = { type: 0, code: 3300, tests: 5600, passed: 7400, bug: 8800, fix: 11400, fixed: 12600, end: 15500 };
type Phase = "type" | "code" | "tests" | "passed" | "bug" | "fix" | "fixed";
const LABEL: Record<Phase, string> = { type: "Candidate describes the whole requirement", code: "AI writes the code straight into the editor", tests: "Running tests in an isolated sandbox",
  passed: "BUILD passed — code frozen", bug: "Debug round: a bug is planted, AI switched off", fix: "Fixed by hand", fixed: "All tests pass again" };

export function ProductLoop({ className, compact }: { className?: string; compact?: boolean }) {
  const reduce = useReducedMotion();
  const [t, setT] = useState(reduce ? T.fixed + 1 : 0);
  const box = useRef<HTMLDivElement>(null);
  const seen = useInView(box, { margin: "-40px" });             // starts when scrolled to, pauses off screen
  useEffect(() => {
    if (reduce || !seen) return;
    let base = performance.now();
    setT((cur) => { base -= cur; return cur; });
    const id = setInterval(() => setT((performance.now() - base) % T.end), 70);   // ~14 updates/s is plenty for typing and reveals
    return () => clearInterval(id);
  }, [reduce, seen]);
  const phase: Phase = t >= T.fixed ? "fixed" : t >= T.fix ? "fix" : t >= T.bug ? "bug" : t >= T.passed ? "passed" : t >= T.tests ? "tests" : t >= T.code ? "code" : "type";
  const typed = PROMPT.slice(0, Math.floor(Math.min(1, t / (T.code - 500)) * PROMPT.length));
  const lines = phase === "type" ? 0 : Math.min(CODE.length, Math.floor((t - T.code) / 230) + 1);
  const testsDone = phase === "type" || phase === "code" ? 0 : Math.min(6, Math.floor((t - T.tests) / 260) + 1);
  const debug = ["bug", "fix", "fixed"].includes(phase);
  const broken = phase === "bug";
  const aiOn = !debug;
  return (
    <div ref={box} className={clsx("relative select-none overflow-hidden rounded-2xl border border-slate-700/80 bg-[#0a0f2a]/95 text-left shadow-[0_40px_120px_-30px_rgba(47,73,255,0.55),0_0_0_1px_rgba(127,141,255,0.08)]", className)} aria-hidden>
      {/* window chrome */}
      <div className="flex items-center gap-2 border-b border-slate-800 bg-[#080c22] px-3.5 py-2.5">
        <span className="flex gap-1.5">{["#ff5a6e", "#ffb84d", "#3ddc97"].map((c) => <span key={c} className="h-2.5 w-2.5 rounded-full" style={{ background: c, opacity: 0.8 }} />)}</span>
        <span className="ml-2 font-mono text-[11px] text-slate-500">solution.py</span>
        <span className={clsx("ml-auto rounded-md border px-1.5 py-0.5 text-[10px] font-semibold transition-colors", debug ? "border-violet-400/40 bg-violet-400/10 text-violet-200" : "border-teal-400/30 bg-teal-500/10 text-teal-200")}>{debug ? "DEBUG" : "BUILD"}</span>
        <span className="font-mono text-[11px] tabular-nums text-slate-400">{debug ? "31:08" : "44:" + String(59 - Math.floor(t / 1000) % 60).padStart(2, "0")}</span>
      </div>
      <div className={clsx("grid", compact ? "grid-cols-1" : "grid-cols-[minmax(0,1.45fr)_minmax(0,1fr)]")}>
        {/* editor */}
        <div className="relative min-h-[244px] border-r border-slate-800/80 py-3 font-mono text-[11.5px] leading-[20px] sm:text-[12.5px]">
          {CODE.map((ln, i) => {
            const shown = i < lines || debug || phase === "passed" || phase === "tests";
            const bad = broken && i === BUG_LINE; const good = (phase === "fix" || phase === "fixed") && i === BUG_LINE;
            return (
              <motion.div key={i} initial={false} animate={{ opacity: shown ? 1 : 0, x: shown ? 0 : -6 }} transition={{ duration: 0.25 }}
                className={clsx("relative flex whitespace-pre pr-3 transition-colors duration-500", bad && "bg-[#ff5a6e]/15", good && "bg-lime/10")}>
                <span className="w-8 shrink-0 pr-3 text-right text-[#3a4578]">{i + 1}</span>
                <span className="overflow-hidden text-ellipsis whitespace-pre">{ln.map(([txt, col], k) => {
                  const shownTxt = i === BUG_LINE && broken && txt === "] > " ? "] >= " : txt;
                  return <span key={k} style={{ color: bad ? "#ffb3bd" : col }}>{shownTxt}</span>;
                })}</span>
                {bad && <span className="absolute right-2 top-0 text-[10px] font-sans font-semibold text-[#ff8a99]">D1 fails</span>}
              </motion.div>);
          })}
          {phase === "code" && <div className="ai-sweep absolute inset-x-0 bottom-0 h-px" />}
          {/* tests bar */}
          <div className="absolute inset-x-0 bottom-0 flex items-center gap-2 border-t border-slate-800/80 bg-[#080c22]/90 px-3 py-2 font-sans text-[11px]">
            <Play className="h-3 w-3 text-slate-500" />
            <span className="flex gap-1">{Array.from({ length: 6 }).map((_, i) => {
              const done = i < testsDone || debug; const fail = broken && i === 2;
              return <motion.span key={i} animate={{ scale: done ? 1 : 0.7, opacity: done ? 1 : 0.35 }} className={clsx("grid h-3.5 w-3.5 place-items-center rounded-[4px]", fail ? "bg-[#ff5a6e]" : done ? "bg-[#3ddc97]" : "bg-slate-700")}>
                {done && (fail ? <X className="h-2.5 w-2.5 text-[#2a0710]" strokeWidth={3} /> : <Check className="h-2.5 w-2.5 text-[#05261a]" strokeWidth={3} />)}</motion.span>;
            })}</span>
            <span className={clsx("ml-1 font-medium", broken ? "text-[#ff8a99]" : testsDone === 6 || debug ? "text-[#5ee6aa]" : "text-slate-400")}>{broken ? "5 / 6 pass" : testsDone ? `${testsDone} / 6 pass` : "not run"}</span>
          </div>
        </div>
        {/* AI panel */}
        {!compact && (
          <div className="relative flex flex-col p-3 pb-12 font-sans text-[12px]">
            <div className="mb-2 flex items-center gap-1.5 text-[11px] text-slate-400">
              <Bot className={clsx("h-3.5 w-3.5", aiOn ? "text-lime" : "text-slate-500")} />{aiOn ? "Assistant" : "Assistant off"}
              {!aiOn && <Lock className="ml-auto h-3 w-3 text-slate-500" />}
            </div>
            <div className={clsx("rounded-lg border p-2.5 leading-[1.5] transition-opacity duration-500", aiOn ? "border-slate-700 bg-slate-900/80 text-slate-200" : "border-slate-800 bg-slate-950/60 text-slate-500")}>
              {typed}{phase === "type" && <span className="ml-px inline-block h-3.5 w-[2px] translate-y-0.5 animate-pulse bg-lime" />}
            </div>
            <AnimatePresence>
              {lines > 0 && (
                <motion.div initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} className="mt-2 flex items-center gap-1.5 px-1 text-[11px]">
                  {phase === "code" ? <><span className="h-1.5 w-1.5 rounded-full bg-lime" style={{ animation: "signal 1s infinite" }} /><span className="text-slate-300">Writing code…</span></>
                    : <><Check className="h-3 w-3 text-lime" /><span className="text-slate-300">Code updated</span><span className="text-[#5ee6aa]">+8</span><span className="text-[#ff8a99]">−3</span></>}
                </motion.div>)}
            </AnimatePresence>
          </div>
        )}
      </div>
      {/* phase caption */}
      <div className="flex items-center gap-2 border-t border-slate-800 bg-[#080c22] px-3.5 py-2 text-[11.5px]">
        <span className={clsx("h-2 w-2 shrink-0 rounded-full", broken ? "bg-[#ff5a6e] shadow-[0_0_10px_#ff5a6e]" : "bg-lime shadow-[0_0_10px_#d7f12c]")} />
        <AnimatePresence mode="wait"><motion.span key={phase} initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -4 }} transition={{ duration: 0.25 }} className="text-slate-300">{LABEL[phase]}</motion.span></AnimatePresence>
      </div>
    </div>
  );
}
