"use client";
import clsx from "clsx";
import { Check, Loader2, RefreshCw, Send, Sparkles } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { Shell } from "@/components/shell";
import { Alert, Badge, Button, Card, inputCls } from "@/components/ui";

type Msg = { role: "admin" | "ai"; text: string };
type Draft = { status: "waiting" | "busy" | "ok" | "error"; problem?: any; errors?: string[]; counts?: any };

const GREETING = "Tell me what you need: how many problems, the topics and the level. I'll ask about anything missing (difficulty, number of tests, duration, prompts), then draft every problem for you to review before anything is published.";
const STARTERS = ["Create an assessment with 3 problems and a debug round at the end", "One medium Python problem about invoices, 45 minutes", "Use defaults for the rest"];
const LANG: Record<string, string> = { python: "Python", javascript: "JavaScript", java: "Java", cpp: "C++", c: "C", csharp: "C#", go: "Go" };
const short = (v: any) => { const s = JSON.stringify(v); return s.length > 120 ? s.slice(0, 117) + "…" : s; };

export default function Builder() {
  const [msgs, setMsgs] = useState<Msg[]>([{ role: "ai", text: GREETING }]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [mode, setMode] = useState<string | null>(null);
  const [spec, setSpec] = useState<any>(null);
  const [drafts, setDrafts] = useState<Draft[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [approving, setApproving] = useState(false);
  const [created, setCreated] = useState<any>(null);
  const [approveErrs, setApproveErrs] = useState<string[]>([]);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [msgs.length, busy]);

  const draftOne = async (sp: any, i: number, avoid: string[]): Promise<Draft> => {
    setDrafts((d) => d.map((x, j) => (j === i ? { status: "busy" } : x)));
    let out: Draft;
    try {
      const r = await api("/builder/draft", { body: { spec: sp, index: i, avoid } });
      out = r.ok ? { status: "ok", problem: r.problem, counts: r.counts } : { status: "error", errors: r.errors, problem: r.problem };
    } catch (e) { out = { status: "error", errors: [(e as ApiError).message] }; }
    setDrafts((d) => d.map((x, j) => (j === i ? out : x)));
    return out;
  };
  const draftAll = async (sp: any) => {
    setDrafts(sp.problems.map(() => ({ status: "waiting" })));
    const titles: string[] = [];
    for (let i = 0; i < sp.problems.length; i++) {   // one at a time, so each problem differs from the ones before it
      const d = await draftOne(sp, i, titles);
      if (d.problem?.title) titles.push(d.problem.title);
    }
  };
  const send = async (t = text) => {
    const msg = t.trim(); if (!msg || busy) return;
    const next: Msg[] = [...msgs, { role: "admin", text: msg }];
    setMsgs(next); setText(""); setBusy(true); setErr(null);
    try {
      const r = await api("/builder/chat", { body: { messages: next.slice(1) } });   // the greeting is client-side only
      setMode(r.mode);
      setMsgs((m) => [...m, { role: "ai", text: r.reply }]);
      if (r.spec) { setSpec(r.spec); setCreated(null); setApproveErrs([]); draftAll(r.spec); }
    } catch (e) { setErr((e as ApiError).message); }
    finally { setBusy(false); }
  };
  const edit = (i: number, patch: any) => setDrafts((d) => d.map((x, j) => (j === i ? { ...x, problem: { ...x.problem, ...patch } } : x)));
  const approve = async () => {
    setApproving(true); setApproveErrs([]);
    try {
      const r = await api("/builder/approve", { body: { spec, problems: drafts.map((d) => d.problem) } });
      if (r.ok) setCreated(r); else setApproveErrs(r.errors || ["The problems did not pass validation."]);
    } catch (e) { setApproveErrs([(e as ApiError).message]); }
    finally { setApproving(false); }
  };
  const allOk = drafts.length > 0 && drafts.every((d) => d.status === "ok");

  return (
    <Shell roles={["ADMIN"]} title="Build an assessment with AI"
      actions={<Link href="/admin/assessments" className="inline-flex h-9 items-center rounded-md border border-slate-700 px-3 text-sm hover:bg-slate-950">Create manually instead</Link>}>
      {mode === "SCRIPTED" && <Alert tone="warn" className="mb-4">Demo builder: no AI model is connected in this environment, so a scripted helper asks the questions and drafts from the built-in sample problems. Samples keep their own tests and text; with the live AI every problem is written to your plan.</Alert>}
      <div className="grid gap-4 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        {/* ---- chat ---- */}
        <Card className="flex h-[calc(100vh-11rem)] min-h-[28rem] flex-col p-0">
          <div className="flex items-center gap-2 border-b border-slate-900 px-4 py-3"><Sparkles className="h-4 w-4 text-teal-300" aria-hidden /><span className="font-semibold">Assessment assistant</span></div>
          <div className="min-h-0 flex-1 space-y-3 overflow-auto px-4 py-3 text-sm" aria-live="polite">
            {msgs.map((m, i) => (
              <div key={i} className={clsx("max-w-[90%] whitespace-pre-wrap rounded-lg px-3 py-2", m.role === "admin" ? "ml-auto bg-teal-700 text-white" : "bg-slate-900 text-slate-100")}>{m.text}</div>
            ))}
            {busy && <div className="flex items-center gap-2 text-slate-500"><Loader2 className="h-4 w-4 animate-spin" aria-hidden />Thinking…</div>}
            {msgs.length === 1 && (
              <div className="flex flex-wrap gap-2 pt-1">{STARTERS.slice(0, 2).map((s) => (
                <button key={s} onClick={() => send(s)} className="rounded-full border border-slate-700 px-3 py-1 text-xs text-slate-300 hover:border-teal-600 hover:text-teal-200">{s}</button>))}</div>
            )}
            <div ref={end} />
          </div>
          {err && <Alert tone="error" className="mx-4 mb-2">{err}</Alert>}
          <div className="border-t border-slate-900 p-3">
            <textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} placeholder="Describe the assessment, or answer the questions above…" aria-label="Message to the assessment assistant"
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }} className={inputCls + " resize-none"} />
            <div className="mt-2 flex items-center gap-2">
              <Button variant="primary" size="sm" busy={busy} disabled={!text.trim()} reason="Type a message first" onClick={() => send()}><Send className="h-3.5 w-3.5" aria-hidden />Send</Button>
              {msgs.length > 1 && !spec && <button className="text-xs text-teal-200 underline" onClick={() => send(STARTERS[2])}>Use defaults for the rest</button>}
              <span className="ml-auto text-[11px] text-slate-500">Enter to send · Shift+Enter for a new line</span>
            </div>
          </div>
        </Card>

        {/* ---- plan and drafts ---- */}
        <div className="space-y-4">
          {!spec ? (
            <Card className="p-6 text-sm text-slate-400">
              <h2 className="mb-2 text-base font-semibold text-slate-100">The plan appears here</h2>
              <p>Once you confirm the plan in the chat, every problem is drafted: statement, starter code, a reference solution and tests. Expected outputs are worked out by running the reference solution in the isolated runner, never guessed.</p>
              <p className="mt-2">Nothing is published until you approve. Each problem then goes through the same checks as an uploaded template.</p>
            </Card>
          ) : (<>
            <Card className="p-4">
              <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1"><h2 className="text-base font-semibold">{spec.title}</h2>
                <span className="text-sm text-slate-400">{spec.problems.length} problem{spec.problems.length > 1 ? "s" : ""} + debug round · {spec.minutes} min · {spec.prompts} prompts per problem · pass {spec.pass_mark}% · {spec.languages.map((l: string) => LANG[l] || l).join(", ")}</span></div>
            </Card>
            {drafts.map((d, i) => (
              <Card key={i} className="p-4">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-[linear-gradient(135deg,#2f49ff,#7f8dff)] text-xs font-semibold text-white shadow-[0_0_14px_-2px_rgba(47,73,255,0.7)]">{i + 1}</span>
                  {d.problem ? <input className={inputCls + " max-w-md font-semibold"} aria-label={`Problem ${i + 1} title`} value={d.problem.title} onChange={(e) => edit(i, { title: e.target.value })} disabled={mode === "SCRIPTED"} />
                    : <span className="font-semibold text-slate-500">{spec.problems[i].topic}</span>}
                  <Badge>{spec.problems[i].difficulty}</Badge>
                  {d.status === "ok" && <span className="flex items-center gap-1 text-xs text-teal-300"><Check className="h-3.5 w-3.5" aria-hidden />reference passes every test</span>}
                  <span className="ml-auto">{(d.status === "ok" || d.status === "error") && <Button size="sm" variant="ghost" onClick={() => draftOne(spec, i, drafts.filter((_, j) => j !== i).map((x) => x.problem?.title).filter(Boolean))}><RefreshCw className="h-3.5 w-3.5" aria-hidden />Regenerate</Button>}</span>
                </div>
                {(d.status === "waiting" || d.status === "busy") && <p className="mt-3 flex items-center gap-2 text-sm text-slate-500">{d.status === "busy" ? <><Loader2 className="h-4 w-4 animate-spin" aria-hidden />Drafting the problem and running the reference solution…</> : "Waiting for the problem before it…"}</p>}
                {d.status === "error" && <Alert tone="error" className="mt-3"><ul className="ml-4 list-disc">{(d.errors || []).map((x) => <li key={x}>{x}</li>)}</ul></Alert>}
                {d.problem && d.status === "ok" && (
                  <div className="mt-3 space-y-3 text-sm">
                    <details open={i === 0}><summary className="cursor-pointer font-medium">Problem statement</summary>
                      <textarea rows={10} className={inputCls + " mt-2 font-mono text-xs"} value={d.problem.statement_md} onChange={(e) => edit(i, { statement_md: e.target.value })} disabled={mode === "SCRIPTED"} aria-label={`Problem ${i + 1} statement`} /></details>
                    <details><summary className="cursor-pointer font-medium">Tests ({d.counts?.public} public, {d.counts?.hidden} hidden)</summary>
                      <div className="mt-2 overflow-x-auto"><table className="w-full text-left text-xs">
                        <thead className="text-slate-500"><tr><th className="py-1 pr-2">Test</th><th className="pr-2">Checks</th><th className="pr-2">Input</th><th>Expected (computed)</th></tr></thead>
                        <tbody>{d.problem.tests.map((t: any) => (
                          <tr key={t.key} className="border-t border-slate-900 align-top"><td className="py-1 pr-2 font-mono">{t.key}</td><td className="pr-2">{t.name}</td><td className="pr-2 font-mono text-[11px] text-slate-400">{short(t.input)}</td><td className="font-mono text-[11px] text-slate-400">{short(t.expected)}</td></tr>))}</tbody>
                      </table></div></details>
                    <details><summary className="cursor-pointer font-medium">Reference solution</summary>
                      <pre className="mt-2 max-h-72 overflow-auto rounded bg-slate-50 p-3 font-mono text-xs text-slate-900">{d.problem.reference_solution}</pre></details>
                  </div>
                )}
              </Card>
            ))}
            {approveErrs.length > 0 && <Alert tone="error" title="Not published"><ul className="ml-4 list-disc">{approveErrs.map((x) => <li key={x}>{x}</li>)}</ul></Alert>}
            {created ? (
              <Alert tone="ok" title="Assessment created">{created.problems} problem{created.problems > 1 ? "s" : ""} published and the assessment is ready. <Link className="underline" href={`/admin/invitations?a=${created.assessment_id}`}>Invite candidates</Link> or <Link className="underline" href="/admin/assessments">review its settings</Link>.</Alert>
            ) : (
              <div className="flex items-center gap-3">
                <Button variant="primary" busy={approving} disabled={!allOk} reason="Wait until every problem is drafted without errors" onClick={approve}>Approve and create assessment</Button>
                <span className="text-xs text-slate-500">Each problem is validated again on approval. If any check fails, nothing is published.</span>
              </div>
            )}
          </>)}
        </div>
      </div>
    </Shell>
  );
}
