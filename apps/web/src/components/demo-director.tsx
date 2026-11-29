"use client";
/* Guided auto-demo. One click from the admin header: the platform demonstrates itself on real screens.
   It drives the actual UI (clicks real buttons, types real prompts, runs real tests) on a labelled demo assessment
   that always uses the scripted demo assistant, then returns the presenter to their admin session. */
import { useQueryClient, type QueryClient } from "@tanstack/react-query";
import { Pause, Play, SkipForward, X } from "lucide-react";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, useSyncExternalStore } from "react";
import { api, setCsrf } from "@/lib/api";

type Caption = { title: string; text: string };
type State = { active: boolean; paused: boolean; step: number; total: number; caption: Caption | null; spot: Element | null; error: string | null; done: boolean };
const S: State = { active: false, paused: false, step: 0, total: 0, caption: null, spot: null, error: null, done: false };
let skip = false, cancelled = false, retry: (() => void) | null = null;
const subs = new Set<() => void>();
let snap = { ...S };
const emit = () => { snap = { ...S }; subs.forEach((f) => f()); };
const set = (p: Partial<State>) => { Object.assign(S, p); emit(); };

class Cancelled extends Error {}
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
async function gate() { while (S.paused && !cancelled) await sleep(150); if (cancelled) throw new Cancelled(); }
async function dwell(ms: number) { const end = Date.now() + ms; while (Date.now() < end) { await gate(); if (skip) { skip = false; return; } await sleep(100); } }
const visible = (el: Element | null): el is HTMLElement => !!el && (el as HTMLElement).getClientRects().length > 0;
const label = (el: Element) => `${el.getAttribute("aria-label") || ""} ${el.textContent || ""}`.replace(/\s+/g, " ");
function find(sel: string, re: RegExp, within: ParentNode = document): HTMLElement | null {
  const all = Array.from(within.querySelectorAll(sel)).filter(visible) as HTMLElement[];
  return all.reverse().find((el) => re.test(label(el))) || null;   // last match: the newest message, the open dialog
}
async function waitFor<T>(fn: () => T | null | undefined | false, what: string, timeout = 45000): Promise<T> {
  const end = Date.now() + timeout;
  for (;;) { await gate(); const v = fn(); if (v) return v; if (Date.now() > end) throw new Error(`Waited too long for ${what}.`); await sleep(250); }
}
const el = (sel: string, re: RegExp, what: string, timeout?: number) => waitFor(() => { const e = find(sel, re); return e && !(e as HTMLButtonElement).disabled ? e : null; }, what, timeout);
function spot(e: Element | null) { set({ spot: e }); (e as HTMLElement | null)?.scrollIntoView?.({ block: "center", behavior: "smooth" }); }
async function click(e: HTMLElement, pause = 900) { spot(e); await dwell(pause); await gate(); e.click(); }
async function type(e: HTMLTextAreaElement | HTMLInputElement, text: string) {
  spot(e); e.focus();
  const setter = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(e), "value")!.set!;
  for (let i = 2; i <= text.length + 1; i += 2) { await gate(); setter.call(e, text.slice(0, i)); e.dispatchEvent(new Event("input", { bubbles: true })); await sleep(16); }
}
async function say(title: string, text: string, ms = 5000) { set({ caption: { title, text } }); await dwell(ms); }
const countButtons = (re: RegExp) => Array.from(document.querySelectorAll("button")).filter((b) => visible(b) && re.test(b.textContent || "")).length;
async function askAndApply(box: HTMLTextAreaElement, text: string) {
  await type(box, text);
  const before = countButtons(/Review diff/);
  await click(await el("button", /^\s*Send\s*$/, "Send"), 600);
  await waitFor(() => countButtons(/Review diff/) > before, "the assistant's answer", 90000);
  await click(await el("button", /Review diff/, "the diff"), 1500);
  await waitFor(() => find("[role=dialog]", /Review proposed code/), "the diff");
}
const monacoModel = () => ((window as any).monaco?.editor?.getModels?.() || []).find((m: any) => /solution\.(py|js)$/.test(m.uri.path));

type Ctx = { router: ReturnType<typeof useRouter>; qc: QueryClient; demo?: any; buildCode?: string };
async function go(c: Ctx, path: string) { c.router.push(path); await waitFor(() => location.pathname === path, `the ${path} page`); await sleep(600); }

const STEPS: ((c: Ctx) => Promise<void>)[] = [
  async (c) => { await go(c, "/admin"); spot(null); await say("Welcome to HexaIQ", "AI-powered talent intelligence for coding assessments. This demo runs by itself on the real platform — about four minutes. Pause, skip ahead or exit at any time.", 7000); },
  async () => { spot(await el("main", /Overview/, "the overview")); await say("Administrator overview", "Assessments, candidates and the health of the secure code runner, at a glance."); },
  async (c) => {
    await go(c, "/admin/assessments");
    await say("Assessments", "Each assessment pairs a business problem with its rules. Admins can also upload their own problems with the Excel template.", 4500);
    await click(await el("button", /New assessment/, "the New assessment button"));
    const lang = await waitFor(() => find("[role=dialog] label, [role=dialog] div", /Languages candidates may choose/), "the language choice");
    spot(lang); await say("Configure in one place", "Problem, languages the candidate may choose (Python or JavaScript), time limit, prompt allowance, pass mark and proctoring.", 6000);
    const rub = find("[role=dialog] div", /Scoring rubric \(out of 100/); if (rub) { spot(rub); await say("A fixed, transparent rubric", "Prompt Quality 40 · Prompt Improvement 10 · Test Cases 30 · Debug Test Cases 20.", 5500); }
    await click(await el("[role=dialog] button", /^\s*Cancel\s*$/, "Cancel"), 400);
  },
  async (c) => { await go(c, "/admin/invitations"); spot(await el("main", /Invitations/, "invitations")); await say("Invitations", "Upload a CSV or paste names and emails. Every candidate gets a personal, single-use link by email, with a start deadline and link validity."); },
  async (c) => {
    await go(c, "/admin/ai");
    await click(await el("[role=tab]", /Rubric calibration/, "the calibration tab"), 600);
    await waitFor(() => find("main", /Prompt Quality calibration/), "the calibration report");
    spot(find("div", /Dimension scores within one anchor step/)); await say("Trustworthy scoring", "The prompt scorer is checked against reference marks, so evaluators can see how far to trust it. Token use and AI cost are tracked on this page too.", 6000);
  },
  async (c) => {
    spot(null); await say("Now, the candidate", "HexaIQ creates a fresh attempt on a clearly labelled demo assessment. It uses the scripted demo assistant, so it is free and identical every time.", 5000);
    c.demo = await api("/demo/start", { method: "POST" });
    const r = await api("/auth/join", { body: { token: c.demo.join_token } }); setCsrf(r.csrf_token); c.qc.clear();
    c.router.push(`/session/${c.demo.session_id}/preflight`);
    await waitFor(() => location.pathname.endsWith("/preflight"), "the candidate instructions");
  },
  async () => {
    await waitFor(() => find("main, body", /Score \(100\)/), "the instructions");
    await say("Before the clock starts", "The candidate reads the problem, the rules, the prompt allowance and exactly how the 100 points are awarded. The timer has not started.", 5500);
    await click(await el("label", /I have read the rules/, "the rules checkbox"), 700);
    await click(await el("button", /Start assessment/, "Start assessment"));
    await waitFor(() => find("[role=timer]", /./), "the workspace", 60000);
  },
  async () => {
    spot(await el("[data-testid=prompt-count]", /prompts left/, "the prompt allowance"));
    await say("BUILD stage", "The editor is read-only: code changes only through prompts to the AI assistant — and those prompts are what we score. The counter shows how many prompts are left.", 6500);
  },
  async () => {
    const box = await el("#prompt", /.*/, "the prompt box") as HTMLTextAreaElement;
    await say("First prompt", "The candidate describes the task. The problem statement, current code and latest test results are attached automatically.", 2500);
    await askAndApply(box, "Write solve(payload) that sums settled events up to the cutoff and returns net_paise, count and transaction_ids.");
    await say("Every change is reviewed", "The assistant's code arrives as a diff. Nothing changes until the candidate chooses to apply it.", 4500);
    await click(await el("button", /Apply as new revision/, "Apply"), 500);
  },
  async () => {
    await click(await el("button", /^\s*Run Tests\s*$/, "Run Tests"), 600);
    spot(await el("body *", /✗ fail/, "the test results", 90000));
    await say("Real execution, real feedback", "The code runs in an isolated sandbox with no network. A public test fails: the first version counts a duplicate payment twice.", 6000);
  },
  async () => {
    const box = await el("#prompt", /.*/, "the prompt box") as HTMLTextAreaElement;
    await say("A better prompt", "Good engineers refine with evidence: name the failing test, the cause and the fix, and keep what already works. This is what Prompt Improvement rewards.", 3000);
    await askAndApply(box, "P1 fails: T1 is duplicated and counted twice. Count each transaction_id once and sort transaction_ids lexicographically; keep the cutoff rule unchanged. Verify against P1.");
    await click(await el("button", /Apply as new revision/, "Apply"), 600);
    await click(await el("button", /^\s*Run Tests\s*$/, "Run Tests"), 500);
    await waitFor(() => find("body *", /✓ pass/) && !find("body *", /✗ fail/), "passing tests", 90000);
    spot(find("body *", /✓ pass/)); await say("Public tests pass", "Now the candidate submits BUILD, which also runs the hidden tests.", 4000);
  },
  async (c) => {
    c.buildCode = monacoModel()?.getValue();
    await click(await el("button", /^\s*Submit BUILD\s*$/, "Submit BUILD"), 700);
    const dlg = await waitFor(() => find("[role=dialog]", /Submit BUILD\?/), "the confirmation");
    await click((await waitFor(() => find("button", /^\s*Submit BUILD\s*$/, dlg), "confirm")) as HTMLElement, 700);
    await say("Hidden tests, then a planted bug", "HexaIQ runs every official test, freezes the code and injects one validated bug into the candidate's own solution.", 3000);
    await waitFor(() => find("span", /^\s*DEBUG stage\s*$/) && find("body *", /Debug round/), "the DEBUG stage", 180000);
    spot(find("span", /^\s*DEBUG stage\s*$/));
  },
  async () => {
    await click(await el("button", /^\s*Run Tests\s*$/, "Run Tests"), 500);
    spot(await el("body *", /✗ fail/, "the failing test", 90000));
    await say("DEBUG stage: the AI is switched off", "A test now fails. The assistant is disabled — enforced by the server — so the candidate must find and fix the bug by hand.", 6500);
  },
  async (c) => {
    const model = await waitFor(() => monacoModel(), "the editor");
    const now: string[] = model.getValue().split("\n"), was: string[] = (c.buildCode || "").split("\n");
    const i = now.findIndex((l, k) => l !== was[k]);
    if (i < 0 || !c.buildCode) throw new Error("Could not locate the injected bug.");
    spot(document.querySelector(".monaco-editor"));
    await say("Fixing it by hand", `Line ${i + 1} has a flipped comparison. The candidate corrects that one line.`, 3500);
    const m = (window as any).monaco;
    model.pushEditOperations([], [{ range: new m.Range(i + 1, 1, i + 1, now[i].length + 1), text: was[i] }], () => null);
    await waitFor(() => find("body *", /Saved · rev/), "the auto-save", 20000);
    await click(await el("button", /^\s*Run Tests\s*$/, "Run Tests"), 600);
    await waitFor(() => find("body *", /✓ pass/) && !find("body *", /✗ fail/), "passing tests", 90000);
    spot(find("body *", /✓ pass/)); await say("Fixed", "Every edit is auto-saved as a revision, so the evaluator can replay exactly what happened.", 4000);
  },
  async () => {
    await click(await el("button", /Finish Assessment/, "Finish Assessment"), 600);
    const f = await waitFor(() => find("[role=dialog] label", /What failed\?/)?.querySelector("input,textarea"), "the reflection form") as HTMLInputElement;
    await type(f, "D1: the exact cutoff was excluded by a flipped comparison");
    await click(await el("button", /Finish and submit/, "Finish and submit"), 700);
    spot(await el("body *", /\/ 100/, "the scorecard", 150000));
    await say("Instant, explainable score", "Prompt Quality, Prompt Improvement, Test Cases and Debug Test Cases — out of 100, the moment the candidate finishes.", 6500);
  },
  async (c) => {
    spot(null); await say("Back to the administrator", "Returning to the admin view to see how results are reported.", 2500);
    const r = await api("/demo/return", { body: { token: c.demo.return_token } }); c.demo.returned = true; setCsrf(r.csrf_token); c.qc.clear();
    await go(c, "/admin/results");
    await click(await el("button", /Guided demo/, "the demo assessment"), 700);
    const row = await waitFor(() => Array.from(document.querySelectorAll("tr")).find((t) => t.textContent?.includes(c.demo.candidate || "Demo Candidate") && /Scorecard/.test(t.textContent || "")), "the demo candidate's result", 60000);
    spot(row); await say("Results for every candidate", "Each rubric item per candidate, pass or below the pass mark — and one click exports the Excel score sheet with token use and AI cost.", 6500);
    spot(find("button", /Download score sheet/)); await dwell(2500);
    await click(row.querySelector("a") as HTMLElement, 700);
  },
  async () => {
    const replay = await waitFor(() => document.querySelector("[aria-label='Evidence replay']"), "the evidence", 60000);
    await say("Every mark has evidence", "The scorecard links each mark to the exact prompt, code version and test run. Evaluators confirm or adjust prompt marks with a written reason.", 5000);
    spot(replay); await say("Evidence replay", "The whole attempt, step by step, rebuilt from stored records — including the injected bug and the manual fix.", 6500);
  },
  async () => { spot(null); await say("That's HexaIQ", "Prompt-driven building, validated bug injection, manual debugging and an explainable 100-point score. Thank you!", 8000); set({ done: true }); },
];

let current: Ctx | null = null;
async function backToAdmin() {   // never leave the presenter signed in as the demo candidate
  const c = current;
  if (c?.demo?.return_token && !c.demo.returned) {
    c.demo.returned = true;
    try { const r = await api("/demo/return", { body: { token: c.demo.return_token } }); setCsrf(r.csrf_token); c.qc.clear(); c.router.push("/admin"); } catch { c.router.push("/login"); }
  }
}
async function run(c: Ctx, from = 0) {
  current = c;
  cancelled = false; set({ active: true, paused: false, error: null, done: false, total: STEPS.length });
  for (let i = from; i < STEPS.length; i++) {
    set({ step: i + 1 });
    try { await STEPS[i](c); }
    catch (e) {
      if (e instanceof Cancelled) return;
      set({ error: (e as Error).message || "Something went wrong.", paused: false });
      retry = () => { retry = null; run(c, i); };
      return;
    }
  }
}

let starter: (() => void) | null = null;
export function startDemo() { starter?.(); }

export function DemoDirector() {
  const router = useRouter();
  const qc = useQueryClient();
  const onWorkspace = (usePathname() || "").startsWith("/session/");
  const st = useSyncExternalStore((f) => { subs.add(f); return () => subs.delete(f); }, () => snap, () => snap);
  const [rect, setRect] = useState<DOMRect | null>(null);
  useEffect(() => { starter = () => { if (!S.active) run({ router, qc }); }; return () => { starter = null; }; }, [router, qc]);
  useEffect(() => {
    let raf = 0;
    const tick = () => { setRect(S.spot && (S.spot as HTMLElement).isConnected ? S.spot.getBoundingClientRect() : null); raf = requestAnimationFrame(tick); };
    if (st.active) raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [st.active]);
  if (!st.active) return null;
  const exit = () => { cancelled = true; retry = null; set({ active: false, spot: null, caption: null, error: null }); backToAdmin(); };
  return (
    <>
      {rect && <div aria-hidden className="pointer-events-none fixed z-[60] rounded-lg ring-4 ring-lime transition-all duration-300"
        style={{ left: rect.left - 6, top: rect.top - 6, width: rect.width + 12, height: rect.height + 12, boxShadow: "0 0 0 9999px rgba(10,26,102,0.18)" }} />}
      <div role="dialog" aria-label="Guided demo" className={`fixed bottom-5 z-[70] rounded-2xl ${onWorkspace ? "left-4 w-[min(440px,calc(100vw-2rem))]" : "left-1/2 w-[min(560px,calc(100vw-2rem))] -translate-x-1/2"}`}
        style={{ background: "var(--color-navy)" }}><div className=" rounded-2xl bg-navy p-5 text-white shadow-2xl ring-1 ring-white/10">
        <div className="flex items-center gap-3 text-xs text-blue-200">
          <span className="rounded-full bg-lime px-2 py-0.5 font-bold text-navy">AUTO DEMO</span>
          <span className="tabular-nums">Step {st.step} of {st.total}</span>
          <div className="h-1 flex-1 overflow-hidden rounded bg-white/15"><div className="h-full bg-lime transition-all" style={{ width: `${(100 * st.step) / Math.max(1, st.total)}%` }} /></div>
        </div>
        {st.error ? (
          <div className="mt-3" role="alert"><div className="text-lg font-bold">The demo paused</div><p className="mt-1 text-sm text-blue-100">{st.error}</p></div>
        ) : st.caption && (
          <div className="mt-3" aria-live="polite"><div className="text-lg font-bold leading-snug">{st.caption.title}</div><p className="mt-1 text-sm leading-relaxed text-blue-100">{st.caption.text}</p></div>
        )}
        <div className="mt-4 flex gap-2">
          {st.error ? <button className="inline-flex items-center gap-1.5 rounded-lg bg-lime px-3 py-1.5 text-sm font-semibold text-navy" onClick={() => retry?.()}><Play className="h-4 w-4" aria-hidden />Try this step again</button>
            : st.done ? null
            : <>
              <button className="inline-flex items-center gap-1.5 rounded-lg bg-white/10 px-3 py-1.5 text-sm font-medium hover:bg-white/20" onClick={() => set({ paused: !S.paused })}>
                {st.paused ? <><Play className="h-4 w-4" aria-hidden />Resume</> : <><Pause className="h-4 w-4" aria-hidden />Pause</>}</button>
              <button className="inline-flex items-center gap-1.5 rounded-lg bg-white/10 px-3 py-1.5 text-sm font-medium hover:bg-white/20" onClick={() => { skip = true; }}><SkipForward className="h-4 w-4" aria-hidden />Next</button>
            </>}
          <button className="ml-auto inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium text-blue-100 hover:bg-white/10" onClick={exit}><X className="h-4 w-4" aria-hidden />{st.done ? "Close" : "Exit demo"}</button>
        </div>
      </div></div>
    </>
  );
}
