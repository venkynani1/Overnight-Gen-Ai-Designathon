"use client";
/* Accuracy evidence from the company's own reviews: reviewers label detected signals (detection precision) and grade
   prompts blind (AI-vs-human scoring agreement). Numbers appear only once people have labelled or graded. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "@/lib/api";
import { Shell } from "@/components/shell";
import { Alert, Badge, Button, Card, Spinner, Tabs, inputCls, toast, NumInput } from "@/components/ui";

const pct = (x: number | null | undefined) => (x === null || x === undefined ? "—" : `${Math.round(x * 100)}%`);
const num = (x: number | null | undefined) => (x === null || x === undefined ? "—" : x.toFixed(2));
const SEV = { high: "red", medium: "amber", low: "slate" } as const;

function Detection({ aid }: { aid: string }) {
  const qc = useQueryClient();
  const q = (p: string) => `${p}${aid ? `?aid=${aid}` : ""}`;
  const rep = useQuery({ queryKey: ["study-signals", aid], queryFn: () => api<any>(q("/study/signals")) });
  const queue = useQuery({ queryKey: ["study-queue", aid], queryFn: () => api<any[]>(q("/study/signals/queue")) });
  const label = async (id: string, verdict: string) => {
    try { await api(`/review/events/${id}/label`, { body: { verdict } }); qc.invalidateQueries({ queryKey: ["study-signals", aid] }); qc.invalidateQueries({ queryKey: ["study-queue", aid] }); }
    catch { toast("Could not save the label.", "error"); }
  };
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card className="p-4">
        <h3 className="font-semibold text-slate-100">Precision by signal</h3>
        <p className="mb-3 text-sm text-slate-400">How often a raised signal was right, from reviewer labels. Recall needs the recorded ground-truth study (tests/accuracy/PROTOCOL.md).</p>
        {!rep.data ? <Spinner /> : rep.data.labelled === 0 ? <p className="text-sm text-slate-400">No signals labelled yet ({rep.data.raised} raised). Label some on the right.</p> : (
          <table className="w-full text-sm"><thead><tr className="border-b text-left text-slate-400"><th className="py-1.5">Signal</th><th>Severity</th><th className="text-right">Correct</th><th className="text-right">False alarm</th><th className="text-right">Precision</th></tr></thead>
            <tbody>{rep.data.signals.map((s: any) => (<tr key={s.type} className="border-b border-slate-900"><td className="py-1.5">{s.type.replace(/_/g, " ")}</td><td><Badge tone={SEV[s.severity as keyof typeof SEV]}>{s.severity}</Badge></td>
              <td className="text-right tabular-nums">{s.tp}</td><td className="text-right tabular-nums">{s.fp}</td><td className="text-right tabular-nums">{pct(s.precision)}</td></tr>))}
              <tr className="font-semibold"><td className="py-1.5">All signals</td><td /><td className="text-right tabular-nums">{rep.data.overall.tp}</td><td className="text-right tabular-nums">{rep.data.overall.fp}</td><td className="text-right tabular-nums">{pct(rep.data.overall.precision)}</td></tr></tbody></table>)}
      </Card>
      <Card className="p-4">
        <h3 className="font-semibold text-slate-100">Label signals</h3>
        <p className="mb-3 text-sm text-slate-400">Was the signal right? Look at the photo taken at that moment.</p>
        {!queue.data ? <Spinner /> : queue.data.length === 0 ? <p className="text-sm text-slate-400">Nothing left to label.</p> : (
          <ul className="space-y-3">{queue.data.slice(0, 8).map((e) => (
            <li key={e.id} className="flex gap-3 rounded-lg border border-slate-800 p-2">
              {e.still ? <img src={e.still} alt={`Photo when ${e.type.replace(/_/g, " ")} was raised`} className="h-16 w-24 shrink-0 rounded object-cover" /> : <div className="grid h-16 w-24 shrink-0 place-items-center rounded bg-slate-950 text-[11px] text-slate-500">No photo</div>}
              <div className="min-w-0 flex-1 text-sm"><div className="flex items-center gap-2"><span className="font-medium">{e.type.replace(/_/g, " ")}</span><Badge tone={SEV[e.severity as keyof typeof SEV]}>{e.severity}</Badge></div>
                <div className="text-xs text-slate-500">{new Date(e.at).toLocaleString()}</div>
                <div className="mt-1.5 flex gap-2"><Button size="sm" onClick={() => label(e.id, "correct")}>Correct</Button><Button size="sm" variant="ghost" onClick={() => label(e.id, "false_alarm")}>False alarm</Button></div></div>
            </li>))}</ul>)}
      </Card>
    </div>
  );
}

function Agreement({ aid }: { aid: string }) {
  const qc = useQueryClient();
  const q = (p: string) => `${p}${aid ? `?aid=${aid}` : ""}`;
  const rep = useQuery({ queryKey: ["study-agree", aid], queryFn: () => api<any>(q("/study/agreement")) });
  const next = useQuery({ queryKey: ["study-blind", aid], queryFn: () => api<any>(q("/study/blind/next")) });
  const [scores, setScores] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const n = next.data;
  const submit = async () => {
    setBusy(true);
    try {
      await api(`/study/blind/${n.session_id}`, { body: { scores: Object.fromEntries(Object.entries(scores).map(([k, v]) => [k, Number(v)])) } });
      setScores({}); toast("Blind grade saved"); qc.invalidateQueries({ queryKey: ["study-agree", aid] }); qc.invalidateQueries({ queryKey: ["study-blind", aid] });
    } catch (e: any) { toast(e?.message || "Could not save.", "error"); } finally { setBusy(false); }
  };
  const o = rep.data?.overall;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card className="p-4">
        <h3 className="font-semibold text-slate-100">AI vs human on prompt scores</h3>
        <p className="mb-3 text-sm text-slate-400">AI score before any reviewer override, against blind human grades. Kappa above 0.6 is substantial agreement; above 0.8 is near-perfect.</p>
        {!rep.data ? <Spinner /> : !o?.n ? <p className="text-sm text-slate-400">No blind grades yet. Grade a few attempts on the right; aim for at least 30 attempts from two graders.</p> : (<>
          <div className="mb-3 grid grid-cols-3 gap-2 text-center">{[["Pairs", o.n], ["Mean gap (points)", num(o.mae)], ["Within 1 point", pct(o.within_1)], ["Exact", pct(o.exact)], ["Correlation", num(o.pearson)], ["Weighted kappa", num(o.qwk)]].map(([k, v]) => (
            <div key={k as string} className="rounded-lg bg-slate-950 p-2"><div className="text-[11px] text-slate-500">{k}</div><div className="font-display text-xl tabular-nums">{v}</div></div>))}</div>
          <table className="w-full text-sm"><thead><tr className="border-b text-left text-slate-400"><th className="py-1.5">Dimension</th><th className="text-right">Pairs</th><th className="text-right">Gap</th><th className="text-right">Kappa</th><th className="text-right">AI / human mean</th></tr></thead>
            <tbody>{rep.data.dimensions.map((d: any) => (<tr key={d.dimension} className="border-b border-slate-900"><td className="py-1.5">{d.dimension}</td><td className="text-right tabular-nums">{d.n}</td><td className="text-right tabular-nums">{num(d.mae)}</td><td className="text-right tabular-nums">{num(d.qwk)}</td><td className="text-right tabular-nums">{num(d.ai_mean)} / {num(d.human_mean)}</td></tr>))}</tbody></table>
          <p className="mt-2 text-xs text-slate-500">{rep.data.attempts} attempt(s), {rep.data.graders} grader(s). {rep.data.method}</p></>)}
      </Card>
      <Card className="p-4">
        <h3 className="font-semibold text-slate-100">Grade blind</h3>
        <p className="mb-3 text-sm text-slate-400">Score the candidate's prompts on each dimension without seeing the AI's score.</p>
        {!n ? <Spinner /> : !n.session_id ? <p className="text-sm text-slate-400">You have graded every scored attempt here.</p> : (
          <div className="space-y-3 text-sm">
            <div className="text-slate-400">{n.problem} · {n.remaining} left for you</div>
            <ol className="max-h-64 space-y-2 overflow-auto rounded-lg bg-slate-950 p-3">{n.prompts.map((p: any, i: number) => <li key={i}><span className="text-xs text-slate-500">{p.stage} prompt {i + 1}</span><p className="whitespace-pre-wrap text-slate-200">{p.text}</p></li>)}</ol>
            {n.dimensions.map((d: any) => (
              <label key={d.dimension} className="flex items-center justify-between gap-3"><span>{d.dimension}</span>
                <NumInput allowEmpty type="number" min={0} max={d.max} step={0.5} className={inputCls + " !w-24"} aria-label={`${d.dimension}, 0 to ${d.max}`} value={scores[d.dimension] ?? ""} onChange={(e) => setScores({ ...scores, [d.dimension]: e.target.value })} /></label>))}
            <Button variant="primary" busy={busy} disabled={n.dimensions.some((d: any) => scores[d.dimension] === undefined || scores[d.dimension] === "")} reason="Score every dimension" onClick={submit}>Save blind grade</Button>
          </div>)}
      </Card>
    </div>
  );
}

export default function Study() {
  const as = useQuery({ queryKey: ["assessments"], queryFn: () => api<any[]>("/assessments") });
  const [aid, setAid] = useState("");
  const [tab, setTab] = useState<"detection" | "scoring">("detection");
  return (
    <Shell roles={["ADMIN", "EVALUATOR"]} title="Accuracy">
      <div className="space-y-4">
        <Alert tone="info">Accuracy figures come only from your reviewers' labels and blind grades, never from vendor claims. They appear as people label.</Alert>
        <div className="flex flex-wrap items-center gap-3">
          <select className={inputCls + " max-w-md"} aria-label="Assessment" value={aid} onChange={(e) => setAid(e.target.value)}>
            <option value="">All assessments</option>{(as.data || []).filter((a) => !a.is_synthetic).map((a) => <option key={a.id} value={a.id}>{a.title}</option>)}</select>
          <Tabs label="Study" value={tab} onChange={setTab} tabs={[{ id: "detection", label: "Detection accuracy" }, { id: "scoring", label: "Scoring agreement" }]} />
        </div>
        {tab === "detection" ? <Detection key={aid} aid={aid} /> : <Agreement key={aid} aid={aid} />}
      </div>
    </Shell>
  );
}
