"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { Shell } from "@/components/shell";
import { Alert, Badge, Button, Card, Dialog, Field, inputCls, Markdown, Spinner, Tabs, toast, NumInput } from "@/components/ui";

function Changes({ c, version }: { c: any; version: number }) {
  const items: string[] = [];
  if (c.statement_changed) items.push("Problem statement edited");
  if (c.starter_changed) items.push("Starter code changed");
  if (c.tests_added.length) items.push(`Tests added: ${c.tests_added.join(", ")}`);
  if (c.tests_removed.length) items.push(`Tests removed: ${c.tests_removed.join(", ")}`);
  if (c.tests_changed.length) items.push(`Tests changed: ${c.tests_changed.join(", ")}`);
  if (c.limits_changed.length) items.push(`Changed: ${c.limits_changed.join(", ")}`);
  if (c.rubric_changed) items.push("Prompt-quality rubric wording changed");
  if (c.reference_changed) items.push("Reference solution changed");
  if (c.bug_changed) items.push("Debug bug changed");
  return (
    <Card className="mb-3 p-4">
      <div className="flex flex-wrap items-baseline gap-2"><h2 className="text-sm font-semibold text-slate-100">What changed since version {c.from_version}</h2>
        <Link className="text-xs text-teal-200 underline" href={`/admin/challenges/${c.from_id}`}>Open version {c.from_version}</Link></div>
      {items.length ? <ul className="mt-2 list-disc space-y-0.5 pl-5 text-sm text-slate-300">{items.map((x) => <li key={x}>{x}</li>)}</ul>
        : <p className="mt-2 text-sm text-slate-400">Nothing visible changed from version {c.from_version} to version {version}.</p>}
      {c.statement_changed && c.statement_diff && <details className="mt-2"><summary className="cursor-pointer text-xs font-medium text-slate-400">Show the statement changes line by line</summary>
        <pre className="mt-2 max-h-80 overflow-auto rounded-md border border-slate-800 bg-slate-950 p-3 font-mono text-[11px] leading-relaxed">{c.statement_diff.split("\n").map((l: string, i: number) => (
          <div key={i} className={l.startsWith("+") && !l.startsWith("+++") ? "text-teal-300" : l.startsWith("-") && !l.startsWith("---") ? "text-red-300" : "text-slate-500"}>{l || " "}</div>))}</pre></details>}
    </Card>
  );
}

const STEPS = [{ id: "statement", label: "1 · Statement" }, { id: "tests", label: "2 · Tests" }, { id: "solution", label: "3 · Reference & bug" }, { id: "settings", label: "4 · Limits & rubric" }, { id: "publish", label: "5 · Validate & publish" }] as const;
type Step = (typeof STEPS)[number]["id"];
const mono = inputCls + " font-mono text-xs";

export default function Authoring() {
  const { vid } = useParams<{ vid: string }>();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["cv", vid], queryFn: () => api(`/challenge-versions/${vid}`) });
  const [d, setD] = useState<any>(null);
  const [step, setStep] = useState<Step>("statement");
  const [testsText, setTestsText] = useState(""); const [recipesText, setRecipesText] = useState("");
  const [msg, setMsg] = useState<{ tone: "ok" | "error" | "info"; text: string } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [discardOpen, setDiscardOpen] = useState(false);
  const router = useRouter();
  useEffect(() => { if (q.data) { setD(q.data); setTestsText(JSON.stringify(q.data.tests, null, 1)); setRecipesText(JSON.stringify(q.data.bug_recipes, null, 1)); } }, [q.data]);
  if (!d) return <Shell roles={["ADMIN"]} title="Challenge"><Spinner /></Shell>;
  const draft = d.status === "DRAFT";
  const act = async (name: string, fn: () => Promise<void>) => { setBusy(name); setMsg(null); try { await fn(); } catch (e) { setMsg({ tone: "error", text: e instanceof SyntaxError ? `Invalid JSON: ${e.message}` : (e as ApiError).message }); } finally { setBusy(null); } };
  const save = () => act("save", async () => {
    const body = { statement_md: d.statement_md, starter_code: d.starter_code, time_limit_s: +d.time_limit_s, token_budget: +d.token_budget, warn_thresholds: d.warn_thresholds.map(Number),
      tests: JSON.parse(testsText), reference_code: d.reference_code, bug_recipes: JSON.parse(recipesText), language: "python", rubric_anchors: d.rubric?.anchors || {} };
    const r = await api(`/challenge-versions/${vid}`, { method: "PUT", body }); setD(r); setMsg({ tone: "ok", text: "Draft saved. Validation must be re-run." });
  });
  const validate = () => act("validate", async () => { const r = await api(`/challenge-versions/${vid}/validate`, { method: "POST" }); setD({ ...d, validation_report: r }); setMsg(r.ok ? { tone: "ok", text: "Validation passed on the isolated runner." } : { tone: "error", text: "Validation failed. See the report." }); });
  const publish = () => act("publish", async () => { const r = await api(`/challenge-versions/${vid}/publish`, { method: "POST" }); setD(r); qc.invalidateQueries({ queryKey: ["challenges"] }); setMsg({ tone: "ok", text: "Published. This version is now immutable." }); });
  const discard = () => act("discard", async () => {
    await api(`/challenge-versions/${vid}`, { method: "DELETE" }); qc.invalidateQueries({ queryKey: ["challenges"] });
    toast(`Draft version ${d.version} discarded.`); router.replace("/admin/challenges");
  });
  const rep = d.validation_report;
  const tests = d.tests as any[];
  return (
    <Shell roles={["ADMIN"]} title={`${d.title} — version ${d.version}`} actions={<>
      <Badge tone={draft ? "amber" : "teal"}>{d.status}</Badge>
      {draft && <Button variant="ghost" onClick={() => setDiscardOpen(true)}>Discard draft</Button>}
      {draft && <Button busy={busy === "save"} onClick={save}>Save draft</Button>}
    </>}>
      <Dialog open={discardOpen} onClose={() => setDiscardOpen(false)} title={`Discard draft version ${d.version}?`}>
        <div className="space-y-3 text-sm text-slate-300">
          <p>This deletes the unpublished draft and its tests. Published versions of {d.title} are not affected. This cannot be undone.</p>
          <div className="flex justify-end gap-2"><Button onClick={() => setDiscardOpen(false)}>Keep it</Button>
            <Button variant="danger" busy={busy === "discard"} onClick={() => { setDiscardOpen(false); discard(); }}>Discard draft</Button></div>
        </div>
      </Dialog>
      {d.library ? <Alert tone="info" className="mb-3">A HexaIQ library problem: you can read it and use it in assessments, but not change it. Its {d.hidden_tests} hidden test(s), reference solution and debug bug stay private.</Alert>
        : !draft && <Alert tone="info" className="mb-3">Published versions stay fixed so attempts in progress never change. Use “Edit content” in the problem library to make a new version, then choose it in each assessment.</Alert>}
      {d.changes && <Changes c={d.changes} version={d.version} />}
      {msg && <Alert tone={msg.tone} className="mb-3">{msg.text}</Alert>}
      <Card>
        <Tabs label="Authoring steps" tabs={(d.library ? STEPS.filter((x) => x.id !== "solution" && x.id !== "publish").map((x) => ({ ...x, label: x.label.replace(/^\d+ · /, "") })) : STEPS) as any} value={step} onChange={setStep} />
        <div className="p-4">
          {step === "statement" && (
            <div className="grid gap-4 lg:grid-cols-2">
              <Field label="Public statement (Markdown)" hint="Shown to candidates and pinned to every AI request. State the solve(payload) input/output contract."><textarea className={mono} rows={24} readOnly={!draft} value={d.statement_md} onChange={(e) => setD({ ...d, statement_md: e.target.value })} /></Field>
              <div><div className="mb-1 text-sm font-medium text-slate-300">Candidate preview</div><div className="rounded-md border border-slate-800 bg-slate-950 p-3"><Markdown text={d.statement_md} /></div>
                <div className="mt-4"><Field label="Starter code"><textarea className={mono} rows={5} readOnly={!draft} value={d.starter_code} onChange={(e) => setD({ ...d, starter_code: e.target.value })} /></Field></div>
                <div className="mt-3"><Field label="Language" hint="Only implemented runtimes are selectable."><select className={inputCls} disabled value="python"><option value="python">Python (ready)</option><option disabled>JavaScript — not implemented</option><option disabled>Java — not implemented</option></select></Field></div></div>
            </div>
          )}
          {step === "tests" && (
            <div className="grid gap-4 lg:grid-cols-2">
              <div>
                <div className="mb-2 text-sm text-slate-300">{["BUILD", "DEBUG"].map((su) => <span key={su} className="mr-4">{su}: <b>{tests.filter((t) => t.suite === su && t.visibility === "PUBLIC").length}</b> public, <b>{tests.filter((t) => t.suite === su && t.visibility === "HIDDEN").length}</b> hidden</span>)}</div>
                <div className="max-h-[32rem] overflow-auto rounded border border-slate-800"><table className="w-full text-xs"><thead className="sticky top-0 bg-slate-900 text-left"><tr><th className="p-1.5">Suite</th><th>Key</th><th>Visibility</th><th>Weight</th><th>Tags</th><th>Name</th></tr></thead>
                  <tbody>{tests.map((t) => <tr key={t.suite + t.key} className="border-t border-slate-900"><td className="p-1.5">{t.suite}</td><td className="font-mono">{t.key}</td><td><Badge tone={t.visibility === "PUBLIC" ? "blue" : "slate"}>{t.visibility}</Badge></td><td>{t.weight}</td><td>{(t.tags || []).join(", ")}</td><td>{t.name}</td></tr>)}</tbody></table></div>
                <p className="mt-2 text-xs text-slate-500">DEBUG tests tagged <code>defect</code> must fail on the injected bug; tests tagged <code>stable</code> must keep passing. Weights are fixed before any session starts.</p>
              </div>
              <Field label="Test cases (JSON)" hint="suite, visibility, key, name, input, expected, weight, tags. Hidden tests are private to administrators and evaluators."><textarea className={mono} rows={30} readOnly={!draft} value={testsText} onChange={(e) => setTestsText(e.target.value)} spellCheck={false} /></Field>
            </div>
          )}
          {step === "solution" && (
            <div className="grid gap-4 lg:grid-cols-2">
              <Field label="Reference solution (private)" hint="Must pass every test on the real runner before publication. Never sent to the assistant or candidates."><textarea className={mono} rows={22} readOnly={!draft} value={d.reference_code} onChange={(e) => setD({ ...d, reference_code: e.target.value })} spellCheck={false} /></Field>
              <Field label="Bug recipes (JSON, ordered catalog, private)" hint="cmp_swap mutates one comparison operator in the candidate's accepted code; prepared_variant is the disclosed fallback debug starter. Each is validated against the DEBUG suite."><textarea className={mono} rows={22} readOnly={!draft} value={recipesText} onChange={(e) => setRecipesText(e.target.value)} spellCheck={false} /></Field>
            </div>
          )}
          {step === "settings" && (
            <div className="grid max-w-3xl gap-4 sm:grid-cols-2">
              <Field label="Time limit (minutes)"><NumInput className={inputCls} type="number" min={5} max={240} readOnly={!draft} value={Math.round(d.time_limit_s / 60)} onChange={(e) => setD({ ...d, time_limit_s: +e.target.value * 60 })} /></Field>
              <Field label="Default token budget" hint="Processed input + output tokens of candidate workspace requests."><NumInput className={inputCls} type="number" min={1000} readOnly={!draft} value={d.token_budget} onChange={(e) => setD({ ...d, token_budget: e.target.value })} /></Field>
              <Field label="Warning thresholds (% of budget)" hint="Comma separated, e.g. 70, 90"><input className={inputCls} readOnly={!draft} value={d.warn_thresholds.map((t: number) => Math.round(t * 100)).join(", ")} onChange={(e) => setD({ ...d, warn_thresholds: e.target.value.split(",").map((x) => +x.trim() / 100).filter((x) => x > 0 && x < 1) })} /></Field>
              <Field label="AI policy"><input className={inputCls} readOnly value={`AI enabled in: ${Object.entries(d.ai_policy || {}).filter(([, v]) => v).map(([k]) => k).join(", ")}`} /></Field>
              <div className="sm:col-span-2 rounded-md border border-slate-800 bg-slate-950 p-3 text-sm">
                <div className="font-semibold">Prompt-quality rubric wording</div>
                <p className="mt-1 text-xs text-slate-400">What the evaluator looks for in each dimension of this problem. The points for each part of the score (40 / 10 / 30 / 20 by default) are set per assessment.</p>
                <div className="mt-2 space-y-2">{["task_output_clarity", "constraints_edge_cases", "appropriate_guidance", "verification_awareness"].map((k) => (
                  <Field key={k} label={k.replace(/_/g, " ")}><textarea className={inputCls} rows={2} maxLength={600} readOnly={!draft} value={d.rubric?.anchors?.[k] || ""}
                    onChange={(e) => setD({ ...d, rubric: { ...(d.rubric || {}), anchors: { ...(d.rubric?.anchors || {}), [k]: e.target.value } } })} /></Field>))}</div>
                <p className="mt-2 text-xs text-slate-500">Token usage, integrity signals and reflections are separate analytics and never change the total.</p>
              </div>
            </div>
          )}
          {step === "publish" && (
            <div className="space-y-3">
              <p className="text-sm text-slate-300">Validation runs the reference solution and every bug recipe on the isolated runner. Publishing requires a passing report for the current content.</p>
              <div className="flex gap-2"><Button busy={busy === "validate"} disabled={!draft} reason="Already published" onClick={validate}>Run validation</Button>
                <Button variant="primary" busy={busy === "publish"} disabled={!draft || !rep?.ok} reason={!draft ? "Already published" : "Run a passing validation first"} onClick={publish}>Publish immutable version</Button></div>
              {rep && (
                <div className="rounded-md border border-slate-800 p-3 text-sm">
                  <div className="mb-2 flex items-center gap-2"><Badge tone={rep.ok ? "teal" : "red"}>{rep.ok ? "✓ validation passed" : "✗ validation failed"}</Badge><span className="text-xs text-slate-500">{rep.validated_at} · runner: {rep.runner?.runtime_label || rep.runner?.reason}</span></div>
                  {rep.errors.map((e: string) => <Alert key={e} tone="error" className="mb-2">{e}</Alert>)}
                  {rep.checks?.reference && <div>Reference solution: {rep.checks.reference.passed}/{rep.checks.reference.total} tests pass. Starter passes {rep.checks.starter_build_passes} BUILD tests.</div>}
                  {rep.checks?.recipes && <ul className="mt-2 list-disc pl-5">{rep.checks.recipes.map((r: any) => <li key={r.ordinal}>Recipe {r.ordinal} ({r.operator}): {!r.applies_to_reference ? "does not apply to the reference form (may apply to candidates’ code)" : r.valid ? `valid — fails ${r.defect_tests_failing.join(", ")}, public failing example ${r.public_failing}` : "INVALID"}</li>)}</ul>}
                </div>
              )}
            </div>
          )}
        </div>
      </Card>
    </Shell>
  );
}
