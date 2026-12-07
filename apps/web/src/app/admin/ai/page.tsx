"use client";
import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, CircleAlert, XCircle } from "lucide-react";
import { useState } from "react";
import { api, ApiError } from "@/lib/api";
import { CostPanel } from "@/components/cost-panel";
import { OwnAiKey } from "@/components/own-ai";
import { Shell } from "@/components/shell";
import { Alert, Badge, Button, Card, Spinner, Tabs } from "@/components/ui";

function Line({ ok, warn, label, detail }: { ok: boolean; warn?: boolean; label: string; detail: string }) {
  const Icon = ok ? CheckCircle2 : warn ? CircleAlert : XCircle;
  return <li className="flex items-start gap-2 py-1.5 text-sm"><Icon className={`mt-0.5 h-4 w-4 shrink-0 ${ok ? "text-teal-300" : warn ? "text-amber-400" : "text-red-300"}`} aria-hidden />
    <div><div className="font-medium">{label}</div><div className="text-slate-400">{detail}</div></div></li>;
}

function Connection() {
  const q = useQuery({ queryKey: ["provider"], queryFn: () => api("/admin/provider") });
  const [verify, setVerify] = useState<any>(null); const [live, setLive] = useState<any>(null);
  const [busy, setBusy] = useState<string | null>(null); const [err, setErr] = useState<string | null>(null); const [ok, setOk] = useState(false);
  const d = q.data;
  if (!d) return <Spinner />;
  const env = d.environment; const st = d.state;
  const run = async (what: "verify" | "live") => {
    setBusy(what); setErr(null);
    try { what === "verify" ? setVerify(await api("/admin/provider/verify", { method: "POST" })) : setLive(await api("/admin/provider/live-test", { body: { confirm: true } })); }
    catch (e) { setErr((e as ApiError).message); } finally { setBusy(null); }
  };
  const check = (name: string) => verify?.checks?.find((c: any) => c.check === name);
  const plain = st.mode === "REPLAY" ? "Demo mode: candidates get scripted, clearly labelled answers. No AI is called and nothing is charged."
    : st.mode === "LIVE" && st.ready ? "Live: candidates use the real AI models below." : "Live mode is selected, but the AI connection is not ready, so new assessments cannot start.";
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card className="p-5">
        <div className="mb-3 flex items-center gap-2"><h2 className="text-base font-semibold">AI connection</h2><Badge tone={st.mode === "LIVE" && st.ready ? "teal" : "amber"}>{st.mode === "REPLAY" ? "Demo (replay)" : st.ready ? "Live" : "Not ready"}</Badge></div>
        <p className="mb-3 text-sm text-slate-300">{plain}</p>
        <ul className="divide-y divide-slate-900">
          <Line ok={env.AICREDITS_API_KEY === "set"} label="AICredits API key" detail={env.AICREDITS_API_KEY === "set" ? "Added on the server (never shown here)." : "Not added yet."} />
          <Line ok={env.AICREDITS_MODEL !== "missing"} label="Model that helps candidates" detail={env.AICREDITS_MODEL} />
          <Line ok={!String(env.AICREDITS_EVAL_MODEL).startsWith("not set")} warn label="Model that scores prompts" detail={env.AICREDITS_EVAL_MODEL} />
          {verify && <>
            <Line ok={!!check("gateway_health")?.ok} label="AICredits reachable" detail={check("gateway_health")?.detail || ""} />
            <Line ok={!!check("credentials")?.ok} label="Key and wallet" detail={check("credentials")?.ok ? "Key accepted and wallet readable." : (check("credentials")?.detail || "")} />
          </>}
        </ul>
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <Button busy={busy === "verify"} onClick={() => run("verify")}>Test connection (free)</Button>
          <label className="flex items-center gap-1.5 text-xs text-slate-400"><input type="checkbox" checked={ok} onChange={(e) => setOk(e.target.checked)} />Allow one small paid test</label>
          <Button busy={busy === "live"} disabled={!ok || env.AICREDITS_API_KEY !== "set"} reason={env.AICREDITS_API_KEY !== "set" ? "Add the API key first" : "Tick the box first"} onClick={() => run("live")}>Run one live answer</Button>
        </div>
        {err && <Alert tone="error" className="mt-3">{err}</Alert>}
        {live && <Alert tone="ok" className="mt-3" title="Live answer received">“{live.text}” · {live.stream_chunks} streamed parts · usage {live.usage_reported_by_provider ? "reported by AICredits" : "not reported (estimated)"}</Alert>}
      </Card>
      <Card className="p-5 text-sm">
        <h2 className="mb-2 text-base font-semibold">How to switch to live AI</h2>
        <ol className="ml-5 list-decimal space-y-1 text-slate-300">
          <li>Top up the AICredits wallet (or raise the key's budget) in the AICredits dashboard.</li>
          <li>Ask the platform owner to set <code>AI_MODE=live</code> on the API service and redeploy.</li>
          <li>Press <b>Test connection</b>: every line above should turn green.</li>
          <li>Run one live answer, then create assessments as usual.</li>
        </ol>
        <details className="mt-4"><summary className="cursor-pointer font-medium">Technical details</summary>
          <table className="mt-2 w-full text-xs"><tbody>{d.checklist.map((c: any) => <tr key={c.item} className="border-b border-slate-900 align-top"><td className="py-1 pr-2">{c.item}</td><td className="pr-2">{c.status}</td><td className="text-slate-500">{c.live}</td></tr>)}</tbody></table>
        </details>
      </Card>
    </div>
  );
}

const DIM: Record<string, string> = { task_output_clarity: "Clarity", constraints_edge_cases: "Constraints", appropriate_guidance: "Guidance", verification_awareness: "Verification" };
function Calibration() {
  const q = useQuery({ queryKey: ["calibration"], queryFn: () => api("/admin/calibration") });
  if (q.isLoading) return <Spinner />;
  if (q.error) return <Alert tone="error">{(q.error as ApiError).message}</Alert>;
  const d = q.data;
  return (
    <div className="space-y-4">
      {d.sets.map((s: any) => (
        <Card key={s.challenge} className="p-5">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h2 className="text-lg font-semibold text-slate-50">Prompt Quality calibration · {s.challenge}</h2>
            <span className="text-xs text-slate-500">Scorer: {d.scorer}</span></div>
          <div className="mt-3 grid grid-cols-3 gap-3 text-center">{[["Dimension scores within one anchor step", `${Math.round(100 * s.agreement)}%`], ["Mean difference per dimension", `${s.mean_abs_error} pts`], ["Prompt totals within 8 of /40", `${s.total_within_8} / ${s.count}`]].map(([k, v]) => (
            <div key={k} className="rounded-lg bg-slate-950 p-3"><div className="text-2xl font-bold text-slate-50">{v}</div><div className="text-xs text-slate-500">{k}</div></div>))}</div>
          <div className="mt-4 overflow-x-auto"><table className="w-full text-left text-xs">
            <thead><tr className="border-b text-slate-500"><th className="py-2 pr-2">Prompt</th>{Object.values(DIM).map((x) => <th key={x} className="px-2">{x}<div className="font-normal">ref / scorer</div></th>)}<th className="px-2">Total /40</th></tr></thead>
            <tbody>{s.items.map((i: any) => (
              <tr key={i.id} className="border-b align-top"><td className="max-w-xs py-2 pr-2 text-slate-300">{i.prompt}</td>
                {i.dimensions.map((x: any) => <td key={x.dimension} className={`px-2 py-2 tabular-nums ${x.within_tolerance ? "" : "font-semibold text-amber-300"}`}>{x.human} / {x.scorer}</td>)}
                <td className="px-2 py-2 tabular-nums">{i.human_total} / {i.scorer_total}</td></tr>))}</tbody></table></div>
          <p className="mt-3 text-xs text-slate-500">{s.note} Amber cells differ by more than {s.tolerance} points.</p>
        </Card>))}
      <Alert tone="info">{d.limits}</Alert>
    </div>
  );
}

export default function AiAndCost() {
  const [tab, setTab] = useState<"ai" | "cost" | "cal">("ai");
  const own = useQuery({ queryKey: ["own-ai"], queryFn: () => api<any>("/admin/own-ai") });
  return (
    <Shell roles={["ADMIN"]} title="AI & Cost">
      <div className="mb-4"><Tabs label="AI and cost" value={tab} onChange={setTab} tabs={[{ id: "ai", label: "AI connection" }, { id: "cost", label: "Cost calculator" }, { id: "cal", label: "Rubric calibration" }]} /></div>
      {tab === "ai" ? (!own.data ? <Spinner /> : own.data.applies ? <OwnAiKey /> : <Connection />) : tab === "cost" ? <CostPanel /> : <Calibration />}
    </Shell>
  );
}
