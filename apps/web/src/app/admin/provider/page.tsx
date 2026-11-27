"use client";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, ApiError } from "@/lib/api";
import { Shell } from "@/components/shell";
import { Alert, Badge, Button, Card, Spinner } from "@/components/ui";

const tone = (s: string) => (/Verified|Done/.test(s) ? "teal" : /Blocked/.test(s) ? "amber" : "blue");

export default function Provider() {
  const q = useQuery({ queryKey: ["provider"], queryFn: () => api("/admin/provider") });
  const [verify, setVerify] = useState<any>(null);
  const [live, setLive] = useState<any>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [ok, setOk] = useState(false);
  const d = q.data;
  if (!d) return <Shell roles={["ADMIN"]} title="AI provider"><Spinner /></Shell>;
  const st = d.state;
  const run = async (what: "verify" | "live") => {
    setBusy(what); setErr(null);
    try { what === "verify" ? setVerify(await api("/admin/provider/verify", { method: "POST" })) : setLive(await api("/admin/provider/live-test", { body: { confirm: true } })); }
    catch (e) { setErr((e as ApiError).message); } finally { setBusy(null); }
  };
  return (
    <Shell roles={["ADMIN"]} title="AI provider">
      <div className="grid gap-4 lg:grid-cols-2">
        <Card className="p-4">
          <div className="mb-2 flex flex-wrap items-center gap-2"><h2 className="text-sm font-semibold">Current state</h2>
            <Badge tone={st.mode === "LIVE" ? (st.ready ? "teal" : "amber") : st.mode === "REPLAY" ? "amber" : "red"}>{st.mode}</Badge>
            <Badge tone={st.ready ? "teal" : "amber"}>{st.mode === "LIVE" ? (st.ready ? "configured" : "not configured") : st.state}</Badge></div>
          {st.mode === "LIVE" && !st.ready && <Alert tone="warn" title="Provider not configured">{st.reason} New live assessments cannot be launched until this is fixed. The platform does not fall back to replay on its own.</Alert>}
          {st.mode === "REPLAY" && <Alert tone="info">Replay mode: authored deterministic responses, labelled as replay everywhere. Generated code still runs on the real isolated runner. No AI provider is called.</Alert>}
          <dl className="mt-3 grid grid-cols-[11rem_1fr] gap-y-1 text-sm">
            <dt className="text-slate-500">Configured provider</dt><dd>{d.configured_provider}</dd>
            <dt className="text-slate-500">Model</dt><dd>{d.model || "—"}</dd>
            {Object.entries(d.environment).map(([k, v]) => <div key={k} className="contents"><dt className="font-mono text-xs text-slate-500">{k}</dt><dd className="font-mono text-xs">{String(v)}</dd></div>)}
          </dl>
          <p className="mt-2 text-xs text-slate-500">Secrets are never shown here; a key is reported only as set or missing. Set values on the forgeiq-api service, then redeploy.</p>
          <div className="mt-3 flex flex-wrap gap-2">
            <Button size="sm" busy={busy === "verify"} onClick={() => run("verify")}>Test connection (free)</Button>
            <label className="flex items-center gap-1.5 text-xs text-slate-600"><input type="checkbox" checked={ok} onChange={(e) => setOk(e.target.checked)} />I authorise one small paid request</label>
            <Button size="sm" busy={busy === "live"} disabled={!ok || d.environment.AICREDITS_API_KEY === "missing"} reason={d.environment.AICREDITS_API_KEY === "missing" ? "Add the API key first" : "Tick the authorisation box"} onClick={() => run("live")}>Run one live generation</Button>
          </div>
          {err && <Alert tone="error" className="mt-3">{err}</Alert>}
          {verify && <div className="mt-3 space-y-1 text-sm">{verify.checks?.map((c: any) => <div key={c.check} className="flex gap-2"><Badge tone={c.ok ? "teal" : "red"}>{c.ok ? "pass" : "fail"}</Badge><span>{c.check.replace(/_/g, " ")} — {c.detail}</span></div>)}<p className="text-xs text-slate-500">{verify.note}</p></div>}
          {live && <pre className="mt-3 overflow-auto rounded bg-slate-900 p-2 text-xs text-slate-100">{JSON.stringify(live, null, 2)}</pre>}
        </Card>
        <Card className="p-4">
          <h2 className="mb-2 text-sm font-semibold">Modes</h2>
          <dl className="space-y-2 text-sm">{Object.entries(d.modes).map(([k, v]) => <div key={k}><dt className="font-semibold">{k}</dt><dd className="text-slate-600">{String(v)}</dd></div>)}</dl>
          <h2 className="mb-2 mt-4 text-sm font-semibold">Adapter capabilities</h2>
          <dl className="grid grid-cols-[11rem_1fr] gap-y-1 text-sm">{Object.entries(d.capabilities).map(([k, v]) => <div key={k} className="contents"><dt className="text-slate-500">{k.replace(/_/g, " ")}</dt><dd>{String(v)}</dd></div>)}</dl>
        </Card>
        <Card className="p-4 lg:col-span-2">
          <h2 className="mb-2 text-sm font-semibold">Provider readiness checklist</h2>
          <table className="w-full text-sm"><thead><tr className="border-b text-left text-xs uppercase text-slate-500"><th className="py-1.5">Item</th><th>Status now</th><th>Live verification</th></tr></thead>
            <tbody>{d.checklist.map((c: any) => <tr key={c.item} className="border-b border-slate-100 align-top"><td className="py-1.5 pr-3">{c.item}</td><td className="pr-3"><Badge tone={tone(c.status)}>{c.status}</Badge></td><td className="text-slate-600">{c.live}</td></tr>)}</tbody></table>
          <h2 className="mb-2 mt-4 text-sm font-semibold">Activation steps once the key is available</h2>
          <ol className="ml-5 list-decimal space-y-0.5 text-sm text-slate-700">{d.activation_steps.map((s: string) => <li key={s}>{s}</li>)}</ol>
        </Card>
      </div>
    </Shell>
  );
}
