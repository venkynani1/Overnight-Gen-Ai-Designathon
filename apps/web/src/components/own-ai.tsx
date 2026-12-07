"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, XCircle } from "lucide-react";
import { useEffect, useState } from "react";
import { api, ApiError, when } from "@/lib/api";
import { Alert, Badge, Button, Card, Field, Spinner, inputCls } from "./ui";

const MODEL_HINT: Record<string, string> = {
  aicredits: "For example anthropic/claude-haiku-5.5 or openai/gpt-6-luna",
  openai: "A model your OpenAI key can use",
  openrouter: "For example anthropic/claude-sonnet-5.5",
  custom: "The model or deployment name your service expects",
};

/** Option 1: the company connects its own AI account. The key is checked before saving and is never shown again. */
export function OwnAiKey() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["own-ai"], queryFn: () => api<any>("/admin/own-ai") });
  const [f, setF] = useState<any>(null);
  const [busy, setBusy] = useState<string | null>(null); const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null); const [checks, setChecks] = useState<any[] | null>(null);
  useEffect(() => { if (q.data && !f) setF({ preset: q.data.preset || "aicredits", base_url: q.data.preset === "custom" ? q.data.base_url : "", api_key: "", model: q.data.model || "", eval_model: q.data.eval_model || "" }); }, [q.data, f]);
  if (!q.data || !f) return <Spinner />;
  const d = q.data;
  const done = (x: any, text: string) => { qc.setQueryData(["own-ai"], x); setMsg(text); setChecks(x.check || null); };
  const save = async () => {
    setBusy("save"); setErr(null); setMsg(null); setChecks(null);
    try {
      const x = await api("/admin/own-ai", { method: "PUT", body: { ...f, base_url: f.preset === "custom" ? f.base_url : null, api_key: f.api_key || null, eval_model: f.eval_model || null } });
      setF({ ...f, api_key: "" });
      done(x, `Key checked and saved.${x.moved_assessments ? ` ${x.moved_assessments} assessment(s) and their waiting candidates now use it.` : ""}`);
    } catch (e) { const a = e as ApiError; setErr(a.message); setChecks((a as any).extra?.checks || null); } finally { setBusy(null); }
  };
  const verify = async () => { setBusy("verify"); setErr(null); setMsg(null); try { const x = await api("/admin/own-ai/verify", { method: "POST" }); done(x, x.ok ? "The key still works." : "The key did not pass the check. See below."); } catch (e) { setErr((e as ApiError).message); } finally { setBusy(null); } };
  const remove = async () => {
    if (!confirm("Remove your AI key? Candidates on your assessments will not get AI help, and prompts will not be scored, until a key is connected again.")) return;
    setBusy("remove"); setErr(null); try { done(await api("/admin/own-ai", { method: "DELETE" }), "Key removed."); } catch (e) { setErr((e as ApiError).message); } finally { setBusy(null); }
  };

  return (
    <div className="grid gap-4 lg:grid-cols-[1.25fr_1fr]">
      <Card className="p-5">
        <div className="mb-2 flex items-center gap-2"><h2 className="text-base font-semibold">Your AI account</h2>
          <Badge tone={d.connected ? "teal" : "amber"}>{d.connected ? "Connected" : "Not connected"}</Badge></div>
        <p className="text-sm text-slate-300">Your plan uses your own AI account. The candidate assistant, prompt scoring and the AI builder run on it, and your AI provider bills you directly. HexaIQ only charges the licence and platform fee.</p>
        {d.connected && <p className="mt-2 text-sm text-slate-400">Key <span className="font-mono">{d.key_hint}</span> · {d.model}{d.eval_model && d.eval_model !== d.model ? ` (scoring: ${d.eval_model})` : ""} · last checked {when(d.verified_at)} · used by {d.assessments_using} assessment(s)</p>}
        <div className="mt-4 space-y-3">
          <fieldset><legend className="mb-1.5 text-sm font-medium text-slate-300">AI service</legend>
            <div className="grid gap-2 sm:grid-cols-2">{d.presets.map((p: any) => (
              <label key={p.id} className={`flex cursor-pointer items-start gap-2 rounded-lg border p-2.5 text-sm ${f.preset === p.id ? "border-teal-700 bg-teal-500/10" : "border-slate-800"}`}>
                <input type="radio" name="preset" className="mt-0.5" checked={f.preset === p.id} onChange={() => setF({ ...f, preset: p.id })} />
                <span><span className="font-medium text-slate-100">{p.label}</span>{p.base_url && <span className="block font-mono text-[11px] text-slate-500">{p.base_url}</span>}</span></label>))}</div></fieldset>
          {f.preset === "custom" && <Field label="Service address" hint="OpenAI-compatible, usually ending in /v1"><input className={inputCls} value={f.base_url} placeholder="https://your-gateway.example.com/v1" onChange={(e) => setF({ ...f, base_url: e.target.value })} /></Field>}
          <Field label="API key" hint={d.connected ? "Leave empty to keep the saved key" : "Shown only while you type; stored encrypted"}>
            <input className={inputCls} type="password" autoComplete="off" value={f.api_key} placeholder={d.connected ? `Saved: ${d.key_hint}` : "Paste your key"} onChange={(e) => setF({ ...f, api_key: e.target.value })} /></Field>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Model that helps candidates" hint={MODEL_HINT[f.preset]}><input className={inputCls} value={f.model} onChange={(e) => setF({ ...f, model: e.target.value })} /></Field>
            <Field label="Model that scores prompts" hint="Optional: blank uses the same model"><input className={inputCls} value={f.eval_model} onChange={(e) => setF({ ...f, eval_model: e.target.value })} /></Field>
          </div>
          {err && <Alert tone="error">{err}</Alert>}
          {msg && <Alert tone="ok">{msg}</Alert>}
          {checks && <ul className="space-y-1 text-sm">{checks.map((c: any) => (
            <li key={c.check} className="flex items-start gap-2">{c.ok ? <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-teal-300" aria-hidden /> : <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-300" aria-hidden />}<span>{c.detail}</span></li>))}</ul>}
          <div className="flex flex-wrap gap-2">
            <Button variant="primary" busy={busy === "save"} disabled={!f.model.trim() || (!d.connected && !f.api_key.trim()) || (f.preset === "custom" && !f.base_url.trim())} reason="Choose a service, paste the key and name the model" onClick={save}>{d.connected ? "Check and save changes" : "Check and connect"}</Button>
            {d.connected && <Button busy={busy === "verify"} onClick={verify}>Check the key again</Button>}
            {d.connected && <Button variant="danger" busy={busy === "remove"} onClick={remove}>Remove key</Button>}
          </div>
        </div>
      </Card>
      <Card className="p-5 text-sm text-slate-300">
        <h2 className="font-semibold text-slate-50">How your key is handled</h2>
        <ul className="mt-2 list-disc space-y-1.5 pl-5">
          <li>Before saving, HexaIQ makes free checks only (the key is accepted, the models exist). No answer is generated and nothing is charged.</li>
          <li>The key is encrypted before it is stored and is never shown again, to you or to HexaIQ staff. Screens show only its first and last characters.</li>
          <li>Only your company&apos;s assessments use it. Your AI provider&apos;s own limits and spending caps apply; set a monthly budget there.</li>
          <li>Changing the model or the key applies to new attempts. Candidates already in an attempt keep what they started with.</li>
        </ul>
      </Card>
    </div>
  );
}
