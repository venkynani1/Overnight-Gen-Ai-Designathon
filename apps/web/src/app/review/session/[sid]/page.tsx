"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { useParams } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError, fmt, score, when } from "@/lib/api";
import { DiffView } from "@/components/diff-view";
import { ProctorEvidence } from "@/components/proctor-evidence";
import { langLabel } from "@/lib/langs";
import { Shell, StatusBadge } from "@/components/shell";
import { Alert, Badge, Button, Card, Field, inputCls, ModeBadge, Spinner, Tabs, NumInput } from "@/components/ui";

const LABEL: Record<string, string> = { PROMPT_QUALITY: "Prompt Quality", PROMPT_IMPROVEMENT: "Prompt Improvement", TEST_CASES: "Test Cases", DEBUG_TEST_CASES: "Debug Test Cases" };
const ORIGIN: Record<string, string> = { STARTER: "Starter code", GENERATED: "AI-generated code applied by candidate", MANUAL: "Manual DEBUG edit by the candidate", MUTATED: "Platform-injected defect (debug round)", PREPARED_VARIANT: "Prepared debug variant (fallback)", RESTORED: "Restored earlier version" };
const SOURCE: Record<string, string> = { deterministic: "Deterministic (test results)", heuristic_replay: "Heuristic (replay mode) — needs review", model_evaluator: "Model evaluator — provisional", synthetic_fixture: "Synthetic fixture" };

export default function ReviewSession() {
  const { sid } = useParams<{ sid: string }>();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["review", sid], queryFn: () => api(`/review/sessions/${sid}`) });
  const d = q.data;
  const [sel, setSel] = useState<string | null>(null);
  const [resuming, setResuming] = useState(false); const [rescoring, setRescoring] = useState(false); const [rescoreMsg, setRescoreMsg] = useState<string | null>(null);
  const [resumeMsg, setResumeMsg] = useState<string | null>(null);
  const [focusId, setFocusId] = useState<string | null>(null);
  const [tab, setTab] = useState<"replay" | "timeline" | "tokens" | "events" | "proctor">("replay");
  const [ov, setOv] = useState<Record<string, { points: string; reason: string }>>({});
  const [comment, setComment] = useState(""); const [err, setErr] = useState<string | null>(null); const [busy, setBusy] = useState(false);
  const refs = useRef<Record<string, HTMLElement | null>>({});

  const timeline = useMemo(() => {
    if (!d) return [];
    const snapById: Record<string, any> = Object.fromEntries(d.snapshots.map((s: any) => [s.id, s]));
    const items: any[] = [
      ...d.messages.map((m: any) => ({ t: m.created_at, kind: "message", id: m.id, m })),
      ...d.snapshots.map((s: any, i: number) => ({ t: s.created_at, kind: "snapshot", id: s.id, s, prev: i > 0 ? d.snapshots[i - 1] : null })),
      ...d.runs.map((r: any) => ({ t: r.created_at, kind: "run", id: r.id, r, snap: snapById[r.snapshot_id] })),
    ];
    return items.sort((a, b) => (a.t < b.t ? -1 : a.t > b.t ? 1 : 0));
  }, [d]);
  // Evidence Replay: the story of the attempt, built only from persisted events, messages, runs and code versions.
  const replay = useMemo(() => {
    if (!d) return [];
    const out: { t: string; label: string; detail?: string; tone: string; focus?: string }[] = [];
    const start = d.events.find((e: any) => e.type === "session.started");
    if (start) out.push({ t: start.at, label: "Assessment started", tone: "slate" });
    for (const it of timeline) {
      if (it.kind === "message") {
        const m = it.m;
        if (m.role === "candidate" && m.kind === "DRAFT") out.push({ t: it.t, label: "Verification note saved (not sent)", detail: m.text.slice(0, 90), tone: "amber", focus: m.id });
        else if (m.role === "candidate") out.push({ t: it.t, label: `Prompt ${m.stage === "BUILD" ? "" : "(" + m.stage + ")"}`.trim(), detail: m.text.slice(0, 90), tone: "blue", focus: m.id });
        else out.push({ t: it.t, label: m.code_artifact ? "Generated response with code" : "Generated response", tone: "slate", focus: m.id });
      } else if (it.kind === "snapshot") {
        const o = it.s.origin;
        if (o === "GENERATED") out.push({ t: it.t, label: `Applied generated code — revision ${it.s.revision}`, tone: "teal", focus: it.id });
        else if (o === "MUTATED" || o === "PREPARED_VARIANT") out.push({ t: it.t, label: "Validated bug injected — DEBUG begins", detail: d.mutation ? `${d.mutation.operator}, public test ${d.mutation.public_failing_key} now fails` : undefined, tone: "violet", focus: "mutation" });
        else if (o === "MANUAL") out.push({ t: it.t, label: `Manual DEBUG revision ${it.s.revision}`, tone: "violet", focus: it.id });
      } else if (it.kind === "run") {
        const r = it.r; const pass = r.passed_count === r.total_count && r.status === "COMPLETED";
        const name = r.kind === "CHECK" ? (r.stage === "BUILD" ? "BUILD submission" : "Official DEBUG check") : r.kind === "FINAL" ? "Final evaluation" : "Test run";
        out.push({ t: it.t, label: `${name}: ${r.status !== "COMPLETED" ? r.status.toLowerCase().replace(/_/g, " ") : `${r.passed_count} of ${r.total_count} passed`}`, tone: pass ? "teal" : "red", focus: it.id });
      }
    }
    for (const e of d.events) {
      if (e.type === "build.passed") out.push({ t: e.at, label: "BUILD frozen — marks, code and prompt evidence locked", tone: "teal" });
      if (e.type === "session.submitted") out.push({ t: e.at, label: "Final submission", tone: "slate" });
      if (e.type === "deadline.expired") out.push({ t: e.at, label: "Time expired — last saved code frozen", tone: "amber" });
      if (e.type === "session.interrupted") out.push({ t: e.at, label: "Sent to technical review (platform could not prepare DEBUG)", tone: "red" });
      if (e.type === "score.ready") out.push({ t: e.at, label: "Scorecard produced", tone: "slate" });
      if (e.type === "review.updated") out.push({ t: e.at, label: `Review confirmed${e.payload?.by ? " by " + e.payload.by : ""}`, tone: "teal" });
    }
    return out.sort((a, b) => (a.t < b.t ? -1 : a.t > b.t ? 1 : 0));
  }, [d, timeline]);
  useEffect(() => { if (focusId) { setTab("timeline"); setTimeout(() => refs.current[focusId]?.scrollIntoView({ behavior: "smooth", block: "center" }), 50); } }, [focusId]);

  if (!d) return <Shell roles={["ADMIN", "EVALUATOR"]} title="Scorecard">{q.error ? <Alert tone="error">{(q.error as Error).message}</Alert> : <Spinner />}</Shell>;
  const card = d.scorecard; const s = d.session;
  const all = card ? Object.entries(card.components).flatMap(([k, c]: any) => c.criteria.map((x: any) => ({ ...x, component: k }))) : [];
  const selected = all.find((c: any) => c.id === sel);
  const jump = (e: any) => setFocusId(e.type === "mutation" ? "mutation" : e.id);
  const confirm = async () => {
    setBusy(true); setErr(null);
    try {
      const overrides = Object.entries(ov).filter(([, v]) => v.points !== "").map(([criterion_id, v]) => ({ criterion_id, points: +v.points, reason: v.reason }));
      await api(`/review/sessions/${sid}/review`, { body: { overrides, comment } }); setOv({}); setComment(""); qc.invalidateQueries({ queryKey: ["review", sid] });
    } catch (e) { setErr((e as ApiError).message); } finally { setBusy(false); }
  };
  const hl = (id: string) => clsx("rounded-md border p-3 transition-shadow", focusId === id ? "border-teal-600 shadow-[0_0_0_3px_rgba(13,148,136,.25)]" : "border-slate-800");
  const workspaceLedger = d.ledger.filter((e: any) => e.entry_type !== "RESERVE");

  return (
    <Shell roles={["ADMIN", "EVALUATOR"]} title={`${s.candidate} — evidence scorecard`}>
      <div className="mb-4 flex flex-wrap items-center gap-2 text-sm text-slate-400"><ModeBadge mode={s.mode} /><StatusBadge s={s.status} />{s.title} · {s.challenge} v{s.challenge_version} · stage {s.stage} · model {s.model} · runtime {s.runtime?.runtime_label || "—"}</div>
      {s.interruption_note && <Alert tone="warn" className="mb-4" title="Platform interruption">{s.interruption_note}
        {s.status === "INTERRUPTED" && <div className="mt-2 flex flex-wrap items-center gap-2">
          <Button size="sm" variant="primary" busy={resuming} onClick={async () => { setResuming(true); try { const r = await api(`/admin/sessions/${sid}/resume`, { body: { reason: "Resumed from the scorecard page after a platform interruption" } }); setResumeMsg(`Resumed. ${Math.round(r.seconds_returned / 60)} minute(s) returned to the candidate.`); qc.invalidateQueries(); } catch (e) { setResumeMsg((e as Error).message); } finally { setResuming(false); } }}>Resume session</Button>
          <span className="text-xs text-slate-400">Retries the step that failed and gives the candidate back the paused time. The action is recorded.</span></div>}
        {resumeMsg && <div className="mt-2 text-sm font-medium">{resumeMsg}</div>}</Alert>}
      <div className="grid gap-4 xl:grid-cols-5 [&>*]:min-w-0">
        {/* -------- scorecard -------- */}
        <div className="space-y-3 xl:col-span-2">
          {!card ? <Card className="p-4 text-sm text-slate-400">No scorecard yet. Scores appear after submission or expiry.</Card> : (<>
            <Card className="p-4">
              <div className="flex items-baseline justify-between"><div><div className="text-xs text-slate-500">Total</div><div className="text-3xl font-semibold tabular-nums">{score(card.total)}<span className="text-base font-normal text-slate-500"> / 100</span></div></div>
                <div className="text-right"><StatusBadge s={card.status} /><div className="mt-1 text-xs text-slate-500">scorecard v{card.version} · rubric {card.rubric_version}</div></div></div>
              <p className="mt-2 text-xs text-slate-500">{card.formula}</p>
            </Card>
            {card.evaluator_meta?.error && card.status !== "REVIEWED" && <Alert tone="warn" title="Prompt marks were not worked out">
              The AI evaluator could not score this candidate's prompts ({card.evaluator_meta.error}), so those marks show 0 for now. Test marks are unaffected.
              <div className="mt-2 flex flex-wrap items-center gap-2"><Button size="sm" variant="primary" busy={rescoring} onClick={async () => {
                setRescoring(true); setRescoreMsg(null);
                try { const r = await api(`/sessions/${sid}/rescore`, { method: "POST" }); setRescoreMsg(r.error ? `Still not scored: ${r.error} Try again in a moment, or set the marks yourself below.` : "Prompts scored."); qc.invalidateQueries(); }
                catch (e) { setRescoreMsg((e as Error).message); } finally { setRescoring(false); } }}>Score prompts again</Button>
                <span className="text-xs">or set the prompt marks yourself below.</span></div>
              {rescoreMsg && <div className="mt-2 text-sm font-medium">{rescoreMsg}</div>}</Alert>}
            {Object.entries(LABEL).map(([k, label]) => {
              const c = card.components[k]; if (!c) return null;
              return (
                <Card key={k} className="p-3">
                  <div className="mb-2 flex items-baseline justify-between"><h2 className="text-sm font-semibold">{label}</h2><span className="tabular-nums"><b>{score(c.points)}</b> / {c.max}</span></div>
                  <ul className="space-y-1">{c.criteria.map((x: any) => (
                    <li key={x.id}><button onClick={() => setSel(sel === x.id ? null : x.id)} aria-expanded={sel === x.id}
                      className={clsx("flex w-full items-center justify-between gap-2 rounded-md border px-2 py-1.5 text-left text-sm hover:bg-slate-950", sel === x.id ? "border-teal-600 bg-teal-500/10" : "border-slate-800")}>
                      <span>{x.dimension}{x.needs_review && <Badge tone="amber" className="ml-2">needs review</Badge>}{x.original_points !== null && <Badge tone="blue" className="ml-2">adjusted from {score(x.original_points)}</Badge>}</span>
                      <span className="shrink-0 tabular-nums">{score(x.points)} / {x.max}</span></button>
                      {sel === x.id && (
                        <div className="mt-1 space-y-2 rounded-md bg-slate-950 p-2.5 text-sm">
                          <div className="flex flex-wrap gap-2 text-xs"><Badge>{x.state}</Badge><span className="text-slate-500">{SOURCE[x.source] || x.source}</span></div>
                          <p className="text-slate-200">{x.rationale}</p>
                          {x.evidence.length > 0 && <div><div className="text-xs font-semibold text-slate-500">Evidence — click to replay</div>
                            <ul className="mt-1 space-y-1">{x.evidence.map((e: any, i: number) => (
                              <li key={i}><button className="text-left text-teal-200 underline" onClick={() => jump(e)}>{e.label || e.type}{e.points !== undefined ? ` — ${e.points}/10 (${e.anchor})` : ""}</button>
                                {e.excerpt && <blockquote className="mt-0.5 border-l-2 border-slate-700 pl-2 text-xs italic text-slate-400">“{e.excerpt}”</blockquote>}</li>
                            ))}</ul></div>}
                          {["PROMPT_QUALITY", "PROMPT_IMPROVEMENT"].includes(k) && (
                            <div className="grid grid-cols-4 gap-2 border-t border-slate-800 pt-2">
                              <Field label="Adjust to"><NumInput allowEmpty className={inputCls} type="number" min={0} max={x.max} step={0.5} placeholder={String(x.points)} value={ov[x.id]?.points ?? ""} onChange={(e) => setOv({ ...ov, [x.id]: { points: e.target.value, reason: ov[x.id]?.reason ?? "" } })} /></Field>
                              <div className="col-span-3"><Field label="Reason (required for an adjustment)"><input className={inputCls} value={ov[x.id]?.reason ?? ""} onChange={(e) => setOv({ ...ov, [x.id]: { points: ov[x.id]?.points ?? "", reason: e.target.value } })} /></Field></div>
                            </div>
                          )}
                          {["TEST_CASES", "DEBUG_TEST_CASES"].includes(k) && <p className="border-t border-slate-800 pt-2 text-xs text-slate-500">Computed deterministically from official test results; not adjustable.</p>}
                        </div>
                      )}</li>
                  ))}</ul>
                </Card>
              );
            })}
            <Card className="p-3">
              <h2 className="mb-2 text-sm font-semibold">Evaluator review</h2>
              {err && <Alert tone="error" className="mb-2">{err}</Alert>}
              <p className="mb-2 text-xs text-slate-400">{Object.values(ov).filter((v) => v.points !== "").length} adjustment(s) pending. Confirming creates a new REVIEWED scorecard version; the earlier version and original values are retained.</p>
              <Field label="Comment (optional)"><input className={inputCls} value={comment} onChange={(e) => setComment(e.target.value)} /></Field>
              <Button variant="primary" className="mt-2" busy={busy} onClick={confirm}>{card.status === "REVIEWED" ? "Save a further review" : "Confirm review"}</Button>
              {card.review_actions.length > 0 && <ul className="mt-3 space-y-1 border-t border-slate-800 pt-2 text-xs text-slate-400">{card.review_actions.map((a: any, i: number) => (
                <li key={i}>{when(a.at)} · {a.reviewer} · {a.action === "OVERRIDE" ? `${a.dimension}: ${score(a.old_points)} → ${score(a.new_points)} — ${a.reason}` : `confirmed${a.reason ? ` — ${a.reason}` : ""}`}</li>))}</ul>}
            </Card>
          </>)}
          <Card className="p-3 text-sm">
            <h2 className="mb-1 text-sm font-semibold">Separate analytics (not scored)</h2>
            <dl className="grid grid-cols-2 gap-x-3 gap-y-1"><dt className="text-slate-500">Prompts used</dt><dd className="tabular-nums">{s.prompts?.used ?? s.ai_calls} of {s.prompts?.limit ?? "—"}</dd><dt className="text-slate-500">Workspace tokens</dt><dd className="tabular-nums">{fmt(s.tokens_used)}</dd>
              <dt className="text-slate-500">Platform tokens (grading)</dt><dd className="tabular-nums">{fmt(s.platform_tokens)}</dd><dt className="text-slate-500">Estimated cost</dt><dd>{s.estimated_cost === null ? "Cost unavailable" : `${s.estimated_cost.toFixed(4)} (${s.pricing_version})`}</dd></dl>
            <div className="mt-2 border-t border-slate-800 pt-2 text-xs">Language: <b>{langLabel(s.language)}</b></div>
            {s.identity && <div className="mt-2 flex items-center gap-3 border-t border-slate-800 pt-2 text-xs"><img src={s.identity.photo} alt="Identity photo captured at start" className="h-20 rounded border border-slate-800" />
              <div><div className="font-semibold text-slate-500">Identity confirmation (captured with consent)</div><div>Name given: {s.identity.name}</div><div className="text-slate-500">Compare with your records. Not used in scoring.</div></div></div>}
            {s.reflection && <div className="mt-2 border-t border-slate-800 pt-2 text-xs"><div className="font-semibold text-slate-500">Candidate reflection (unscored)</div>
              <div>What failed: {s.reflection.what_failed || "—"}</div><div>What changed: {s.reflection.what_changed || "—"}</div><div>Regression check: {s.reflection.regression_check || "—"}</div></div>}
          </Card>
        </div>

        {/* -------- evidence -------- */}
        <Card className="min-w-0 overflow-hidden xl:col-span-3">
          <Tabs label="Evidence" value={tab} onChange={setTab} tabs={[{ id: "replay", label: "Evidence Replay" }, { id: "timeline", label: "Evidence detail" }, { id: "tokens", label: "Token ledger & context" }, { id: "events", label: "Events & integrity" }, { id: "proctor", label: "Proctoring" }]} />
          <div className="max-h-[75vh] space-y-3 overflow-auto p-3">
            {tab === "replay" && (
              <div>
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500"><span>The attempt in order, from stored records only. Select a step to open its code version, prompt or test result. Selecting a score on the left opens its evidence.</span>
                  <a className="text-teal-200 underline" href={`/review/session/${sid}/context`}>Open the Context Optimisation Inspector</a></div>
                {!replay.length && <p className="text-sm text-slate-500">No recorded activity for this session yet.</p>}
                <ol className="relative ml-2 space-y-2 border-l-2 border-slate-800 pl-4" aria-label="Evidence replay">
                  {replay.map((r, i) => (
                    <li key={i} className="relative">
                      <span className={clsx("absolute -left-[1.45rem] top-1.5 h-3 w-3 rounded-full border-2 border-white", { teal: "bg-teal-600", red: "bg-red-600", blue: "bg-sky-600", violet: "bg-violet-600", amber: "bg-amber-500", slate: "bg-slate-600" }[r.tone])} aria-hidden />
                      <button disabled={!r.focus} onClick={() => r.focus && setFocusId(r.focus)} className={clsx("w-full rounded-md border border-slate-800 bg-slate-900 px-3 py-1.5 text-left text-sm", r.focus ? "hover:border-teal-600" : "cursor-default")}>
                        <span className="font-medium">{r.label}</span><span className="ml-2 text-xs text-slate-500">{when(r.t)}</span>
                        {r.detail && <div className="truncate text-xs text-slate-400">{r.detail}</div>}
                      </button>
                    </li>))}
                </ol>
              </div>
            )}
            {tab === "timeline" && (<>
              {selected && <Alert tone="info">Showing evidence for <b>{LABEL[selected.component]} — {selected.dimension}</b>. Click an evidence link on the left to jump here.</Alert>}
              {timeline.map((it) => it.kind === "message" ? (
                <div key={it.id} ref={(el) => { refs.current[it.id] = el; }} className={hl(it.id)}>
                  <div className="mb-1 flex flex-wrap items-center gap-2 text-xs text-slate-500"><Badge tone={it.m.role === "candidate" ? "teal" : "slate"}>{it.m.role === "candidate" ? `Candidate prompt #${it.m.ordinal}` : "Assistant reply"}</Badge><Badge>{it.m.stage}</Badge>{it.m.kind === "DRAFT" && <Badge tone="amber">Draft, not sent</Badge>}{it.m.evidence?.late && <Badge tone="amber">arrived after deadline</Badge>}{when(it.t)}
                    {it.m.role === "candidate" && it.m.evidence?.failing_public?.length > 0 && <span>responding to failing public test(s) {it.m.evidence.failing_public.join(", ")}</span>}{it.m.applied_revision && <span>applied as rev {it.m.applied_revision}</span>}</div>
                  <div className="whitespace-pre-wrap break-words text-sm">{it.m.text}</div>
                </div>
              ) : it.kind === "snapshot" ? (
                <div key={it.id} ref={(el) => { refs.current[it.id] = el; if (it.s.origin === "MUTATED" || it.s.origin === "PREPARED_VARIANT") refs.current["mutation"] = el; }} className={clsx(hl(it.id), focusId === "mutation" && (it.s.origin === "MUTATED" || it.s.origin === "PREPARED_VARIANT") && "border-teal-600")}>
                  <div className="mb-1 flex flex-wrap items-center gap-2 text-xs text-slate-500"><Badge tone={it.s.origin === "GENERATED" ? "blue" : it.s.origin === "MUTATED" || it.s.origin === "PREPARED_VARIANT" ? "violet" : "slate"}>Code rev {it.s.revision}</Badge>{ORIGIN[it.s.origin]} · {it.s.stage} · {it.s.sha} · {when(it.t)}
                    {it.id === s.build_frozen_snapshot_id && <Badge tone="teal">frozen build snapshot</Badge>}{it.id === s.final_snapshot_id && <Badge tone="teal">final submission</Badge>}</div>
                  {(it.s.origin === "MUTATED" || it.s.origin === "PREPARED_VARIANT") && d.mutation && (
                    <div className="mb-2 rounded bg-violet-500/10 p-2 text-xs text-violet-200">Reproducible debug round{d.mutation.is_synthetic ? " (synthetic record)" : ""}: operator <b>{d.mutation.operator === "ai_bug" ? "AI-planted bug" : d.mutation.operator}</b>{d.mutation.recipe?.summary ? ` (${d.mutation.recipe.summary})` : ""}, seed {d.mutation.seed}, source {d.mutation.source_sha.slice(0, 12)} → mutated {d.mutation.mutated_sha.slice(0, 12)}.
                      Clean baseline: {Object.entries(d.mutation.clean_validation).map(([k, v]) => `${k} ${v}`).join(", ")}. Mutated: {Object.entries(d.mutation.mutated_validation).map(([k, v]) => `${k} ${v}`).join(", ")}. Public failing example: {d.mutation.public_failing_key}.</div>
                  )}
                  {it.prev ? <DiffView before={it.prev.content} after={it.s.content} maxH="max-h-64" /> : <pre className="max-h-40 overflow-auto rounded bg-slate-950 p-2 font-mono text-xs">{it.s.content}</pre>}
                </div>
              ) : (
                <div key={it.id} ref={(el) => { refs.current[it.id] = el; }} className={hl(it.id)}>
                  <div className="mb-1 flex flex-wrap items-center gap-2 text-xs text-slate-500"><Badge tone={it.r.status === "INFRA_ERROR" ? "red" : it.r.passed_count === it.r.total_count ? "teal" : "amber"}>{it.r.kind === "PUBLIC" ? "Public test run" : it.r.kind === "CHECK" ? "Submission check" : "Final evaluation"}</Badge>{it.r.suite} suite · code rev {it.snap?.revision ?? "?"} ({it.r.code_sha}) · {when(it.t)}{it.r.is_synthetic && <Badge tone="violet">synthetic record</Badge>}</div>
                  {it.r.status === "INFRA_ERROR" ? <span className="text-sm text-red-200">Infrastructure error — not a candidate failure.</span> : (
                    <div className="flex flex-wrap gap-1 text-xs">{[...it.r.public.map((t: any) => ({ ...t, vis: "public" })), ...(it.r.hidden || []).filter(Boolean).map((t: any) => ({ ...t, vis: "hidden" }))].map((t: any) => (
                      <span key={t.key} title={`${t.name} (${t.vis})`} className={clsx("rounded border px-1.5 py-0.5 font-mono", t.outcome === "PASS" ? "border-teal-500/45 bg-teal-500/10 text-teal-200" : "border-red-500/45 bg-red-500/10 text-red-200")}>{t.outcome === "PASS" ? "✓" : "✗"} {t.key}{t.vis === "hidden" ? " (hidden)" : ""}{t.outcome !== "PASS" && t.outcome !== "FAIL" ? ` ${t.outcome.toLowerCase()}` : ""}</span>
                    ))}<span className="ml-2 self-center text-slate-400">{it.r.passed_count}/{it.r.total_count} passed</span></div>
                  )}
                </div>
              ))}
            </>)}
            {tab === "tokens" && (<>
              <div className="overflow-x-auto"><table className="w-full text-xs"><thead><tr className="border-b border-slate-800 text-left text-slate-500"><th className="py-1.5">Time</th><th>Entry</th><th>Purpose</th><th className="text-right">Input</th><th className="text-right">Cache write</th><th className="text-right">Cache read</th><th className="text-right">Output</th><th className="text-right">Processed</th><th className="px-2">Source / status</th><th className="text-right">Est. cost</th></tr></thead>
                <tbody>{workspaceLedger.map((e: any) => <tr key={e.id} className="border-b border-slate-900"><td className="py-1.5">{when(e.at)}</td><td>{e.entry_type}</td><td>{e.purpose}</td><td className="text-right tabular-nums">{fmt(e.uncached_input_tokens)}</td><td className="text-right tabular-nums">{fmt(e.cache_write_input_tokens)}</td><td className="text-right tabular-nums">{fmt(e.cache_read_input_tokens)}</td><td className="text-right tabular-nums">{fmt(e.output_tokens)}</td><td className="text-right font-semibold tabular-nums">{fmt(e.consumed_delta)}</td><td className="px-2">{e.usage_source} · {e.reconciliation_status}{e.reason ? ` — ${e.reason}` : ""}</td><td className="text-right tabular-nums">{e.estimated_cost === null ? "n/a" : e.estimated_cost.toFixed(5)}</td></tr>)}</tbody></table></div>
              <p className="text-xs text-slate-500">processed = input + cache write + cache read + output. Tokens are tracked for cost only; the candidate allowance is a prompt count. GRADING entries are platform cost. Reservation entries are omitted here and included in the export.</p>
              {d.contexts.length > 0 && (<><h3 className="pt-2 text-sm font-semibold">Context reduction per request (counterfactual input estimates)</h3>
                <table className="w-full text-xs"><thead><tr className="border-b border-slate-800 text-left text-slate-500"><th className="py-1.5">Request</th><th className="text-right">Full history</th><th className="text-right">Optimised (sent)</th><th className="text-right">Avoided</th><th className="px-2">Exchanges kept / summarised</th><th>Packer · counter</th></tr></thead>
                  <tbody>{d.contexts.map((c: any, i: number) => <tr key={c.id} className="border-b border-slate-900"><td className="py-1.5">#{i + 1}</td><td className="text-right tabular-nums">{fmt(c.full_history_estimate)}</td><td className="text-right tabular-nums">{fmt(c.optimized_estimate)}</td><td className="text-right tabular-nums">{fmt(c.full_history_estimate - c.optimized_estimate)} ({c.full_history_estimate ? Math.round((1000 * (c.full_history_estimate - c.optimized_estimate)) / c.full_history_estimate) / 10 : 0}%)</td><td className="px-2">{c.retained / 2} / {c.omitted / 2}</td><td>{c.packer_version} · {c.counting_method}</td></tr>)}</tbody></table>
                <p className="text-xs text-slate-500">The full-history request was never sent; these are input estimates only, not output-token or cost savings.</p></>)}
            </>)}
            {tab === "proctor" && <ProctorEvidence sid={sid} />}
            {tab === "events" && (<>
              <Alert tone="info">{d.integrity_note}</Alert>
              <h3 className="text-sm font-semibold">Integrity signals</h3>
              {d.integrity.length === 0 ? <p className="text-sm text-slate-500">None recorded.</p> : <ul className="space-y-1 text-xs">{d.integrity.map((i: any, n: number) => <li key={n} className="rounded border border-slate-800 px-2 py-1">{when(i.at)} · <b>{i.type.replace(/_/g, " ")}</b> {Object.entries(i.meta).map(([k, v]) => `${k}=${v}`).join(" ")}</li>)}</ul>}
              <h3 className="pt-2 text-sm font-semibold">Session events</h3>
              <ol className="space-y-1 text-xs">{d.events.map((e: any) => <li key={e.seq} className="flex gap-2 rounded border border-slate-800 px-2 py-1"><span className="w-8 shrink-0 tabular-nums text-slate-500">{e.seq}</span><span className="w-40 shrink-0 text-slate-500">{when(e.at)}</span><span className="font-mono">{e.type}</span></li>)}</ol>
            </>)}
          </div>
        </Card>
      </div>
    </Shell>
  );
}
