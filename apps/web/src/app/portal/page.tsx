"use client";
/* Demo results portal: a stand-in "HR system" that receives a company's HexaIQ webhook events. It has its own sign-in,
   separate from HexaIQ, like a real third-party system would. */
import { CheckCircle2, LogOut, RefreshCw, ShieldX } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

type Ev = { id: string; event: string; delivery_id: string | null; signature_ok: boolean; received_at: string; body: any };
const KEY = "hexaiq-portal-token";
const LABEL: Record<string, string> = { "attempt.scored": "Result received", "candidate.decision": "Decision received", test: "Test event" };

async function call(path: string, init: RequestInit = {}) {
  const tok = sessionStorage.getItem(KEY) || "";
  const r = await fetch(`/api${path}`, { ...init, headers: { "content-type": "application/json", ...(tok ? { "x-portal-token": tok } : {}), ...(init.headers || {}) } });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(j?.error?.message || "Something went wrong."), { status: r.status });
  return j;
}

function pick(b: any, ...paths: string[]) {
  for (const p of paths) { const v = p.split(".").reduce((o, k) => (o == null ? o : o[k]), b); if (v !== undefined && v !== null && v !== "") return v; }
  return "";
}

export default function Portal() {
  const [data, setData] = useState<{ company: string; username: string; events: Ev[] } | null>(null);
  const [form, setForm] = useState({ username: "", password: "" });
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const load = useCallback(async () => {
    try { setData(await call("/demo-portal/results")); setErr(null); }
    catch (e: any) { if (e.status === 401) { sessionStorage.removeItem(KEY); setData(null); } else setErr(e.message); }
  }, []);
  useEffect(() => { if (sessionStorage.getItem(KEY)) load(); }, [load]);
  useEffect(() => { if (!data) return; const t = setInterval(load, 10_000); return () => clearInterval(t); }, [data, load]);
  const login = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr(null);
    try { const r = await call("/demo-portal/login", { method: "POST", body: JSON.stringify(form) }); sessionStorage.setItem(KEY, r.token); await load(); }
    catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };
  const logout = async () => { await call("/demo-portal/logout", { method: "POST" }).catch(() => null); sessionStorage.removeItem(KEY); setData(null); };
  return (
    <main className="min-h-screen bg-[#f3f5f9] text-[#1c2433]" style={{ fontFamily: "system-ui, sans-serif" }}>
      <header className="border-b border-[#dde3ec] bg-white">
        <div className="mx-auto flex max-w-6xl items-center gap-3 px-5 py-3">
          <div className="grid h-8 w-8 place-items-center rounded bg-[#2b5cb8] text-sm font-bold text-white">HR</div>
          <div><div className="font-semibold">Sample HR portal</div><div className="text-xs text-[#5b6577]">Receives assessment results from HexaIQ by webhook · for trying the integration</div></div>
          {data && <div className="ml-auto flex items-center gap-3 text-sm"><span className="text-[#5b6577]">{data.company} · {data.username}</span>
            <button onClick={load} className="inline-flex items-center gap-1 rounded border border-[#cfd7e3] px-2.5 py-1 hover:bg-[#f3f5f9]"><RefreshCw className="h-3.5 w-3.5" />Refresh</button>
            <button onClick={logout} className="inline-flex items-center gap-1 rounded border border-[#cfd7e3] px-2.5 py-1 hover:bg-[#f3f5f9]"><LogOut className="h-3.5 w-3.5" />Sign out</button></div>}
        </div>
      </header>
      {!data ? (
        <form onSubmit={login} className="mx-auto mt-16 max-w-sm rounded-lg border border-[#dde3ec] bg-white p-6 shadow-sm">
          <h1 className="text-lg font-semibold">Sign in to the HR portal</h1>
          <p className="mt-1 text-sm text-[#5b6577]">Use the portal username and password from HexaIQ&apos;s Integrations page. This is not your HexaIQ login.</p>
          <label className="mt-4 block text-sm font-medium">Username<input className="mt-1 w-full rounded border border-[#cfd7e3] px-3 py-2" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} autoComplete="username" /></label>
          <label className="mt-3 block text-sm font-medium">Password<input type="password" className="mt-1 w-full rounded border border-[#cfd7e3] px-3 py-2" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} autoComplete="current-password" /></label>
          {err && <p className="mt-3 text-sm text-[#b42318]" role="alert">{err}</p>}
          <button disabled={busy || !form.username || !form.password} className="mt-4 w-full rounded bg-[#2b5cb8] py-2 font-medium text-white disabled:opacity-50">{busy ? "Signing in…" : "Sign in"}</button>
        </form>
      ) : (
        <div className="mx-auto max-w-6xl px-5 py-6">
          <h1 className="text-xl font-semibold">Assessment results</h1>
          <p className="mt-1 text-sm text-[#5b6577]">Every webhook delivery HexaIQ sent here, newest first. “Verified” means the signature matched your company&apos;s webhook secret, so the data really came from HexaIQ and was not changed on the way.</p>
          {err && <p className="mt-3 text-sm text-[#b42318]">{err}</p>}
          <div className="mt-4 overflow-x-auto rounded-lg border border-[#dde3ec] bg-white">
            <table className="w-full text-sm"><thead><tr className="border-b border-[#dde3ec] bg-[#f8fafc] text-left text-xs text-[#5b6577]">
              <th className="p-3">Received</th><th>What</th><th>Candidate</th><th>Assessment</th><th>Score</th><th>Status / decision</th><th>Signature</th><th className="p-3" /></tr></thead>
              <tbody>{data.events.length === 0 ? <tr><td colSpan={8} className="p-6 text-center text-[#5b6577]">Nothing has arrived yet. In HexaIQ, press “Send a test event” on the Integrations page, or wait for an attempt to be scored.</td></tr> :
                data.events.map((e) => { const b = e.body?.data ?? e.body; return [
                  <tr key={e.id} className="border-b border-[#eef1f6] align-top">
                    <td className="p-3 text-xs text-[#5b6577]">{new Date(e.received_at).toLocaleString()}</td>
                    <td className="py-3">{LABEL[e.event] || e.event}</td>
                    <td className="py-3">{pick(b, "candidate.name", "candidate_name")}<div className="text-xs text-[#5b6577]">{pick(b, "candidate.email", "candidate_email")}</div></td>
                    <td className="py-3">{pick(b, "assessment.title", "assessment_title", "assessment")}</td>
                    <td className="py-3 font-semibold">{pick(b, "score.total", "total", "score")}</td>
                    <td className="py-3">{pick(b, "decision", "review_status", "status", "message")}{b?.passed === true ? " · passed" : b?.passed === false ? " · below pass mark" : ""}</td>
                    <td className="py-3">{e.signature_ok ? <span className="inline-flex items-center gap-1 text-[#067647]"><CheckCircle2 className="h-4 w-4" />Verified</span> : <span className="inline-flex items-center gap-1 text-[#b42318]"><ShieldX className="h-4 w-4" />Not verified</span>}</td>
                    <td className="p-3 text-right"><button className="text-xs text-[#2b5cb8] underline" onClick={() => setOpen(open === e.id ? null : e.id)}>{open === e.id ? "Hide" : "Raw data"}</button></td></tr>,
                  open === e.id && <tr key={e.id + "-raw"}><td colSpan={8} className="bg-[#f8fafc] p-3"><pre className="max-h-80 overflow-auto whitespace-pre-wrap text-xs">{JSON.stringify(e.body, null, 2)}</pre></td></tr>]; })}</tbody></table>
          </div>
        </div>)}
    </main>
  );
}
