"use client";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api, ApiError, when } from "@/lib/api";
import { Shell } from "@/components/shell";
import { Alert, Badge, Button, Card, Field, Spinner, inputCls, toast } from "@/components/ui";

const LABEL: Record<string, string> = { "attempt.scored": "An attempt is scored", "candidate.decision": "A hiring decision is recorded" };

export default function Integrations() {
  const q = useQuery({ queryKey: ["webhook"], queryFn: () => api("/admin/integrations/webhook") });
  const [f, setF] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  useEffect(() => { if (q.data && !f) setF({ url: q.data.url, enabled: q.data.enabled, events: q.data.events }); }, [q.data, f]);
  const save = async (rotate = false) => {
    setBusy(rotate ? "rotate" : "save"); setErr(null);
    try { await api("/admin/integrations/webhook", { method: "PUT", body: { ...f, rotate_secret: rotate } }); await q.refetch(); toast(rotate ? "New signing secret created." : "Webhook saved."); }
    catch (e) { setErr((e as ApiError).message); } finally { setBusy(null); }
  };
  const resend = async (id: string) => { setBusy(id); setErr(null); try { const r = await api(`/admin/integrations/webhook/deliveries/${id}/resend`, { body: {} }); await q.refetch(); r.ok ? toast("Delivered.") : setErr(r.error); } catch (e) { setErr((e as ApiError).message); } finally { setBusy(null); } };
  const test = async () => { setBusy("test"); setErr(null); try { const r = await api("/admin/integrations/webhook/test", { body: {} }); await q.refetch(); r.ok ? toast("Test event delivered.") : setErr(r.error); } catch (e) { setErr((e as ApiError).message); } finally { setBusy(null); } };
  return (
    <Shell roles={["ADMIN"]} title="Integrations">
      <Card className="mb-4 max-w-3xl p-4 text-sm text-slate-300">
        <h2 className="font-semibold text-slate-50">What this page is for</h2>
        <p className="mt-1">If your company tracks applicants in a hiring system (Zoho Recruit, Greenhouse, Lever, Darwinbox or your own), HexaIQ can send each candidate&apos;s score there automatically the moment it is ready, and again when you mark someone hired or rejected. Recruiters then see results in the tool they already use, without copying scores by hand.</p>
        <p className="mt-1.5 text-slate-400">It is optional. If you only use HexaIQ&apos;s Results page and Excel downloads, you can ignore this page. Setting it up is a one-time task for your IT team.</p>
      </Card>
      <EmailTest />
      <DemoPortal onChange={() => { setF(null); q.refetch(); }} />
      {!q.data || !f ? <Spinner /> : (
        <div className="grid gap-4 lg:grid-cols-[1.3fr_1fr]">
          <Card className="p-5">
            <h2 className="font-semibold text-slate-50">Webhook</h2>
            <p className="mt-1 text-sm text-slate-400">HexaIQ sends a signed POST request to your address when these things happen. Use it to update an applicant-tracking system such as Greenhouse, Lever or Zoho Recruit (directly, or through Zapier or Make).</p>
            <div className="mt-4 space-y-3">
              <Field label="Address (https)"><input className={inputCls} value={f.url} placeholder="https://hooks.example.com/hexaiq" onChange={(e) => setF({ ...f, url: e.target.value })} /></Field>
              <fieldset><legend className="mb-1.5 text-sm font-medium text-slate-300">Send when</legend>{q.data.available_events.map((ev: string) => (
                <label key={ev} className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.events.includes(ev)} onChange={(e) => setF({ ...f, events: e.target.checked ? [...f.events, ev] : f.events.filter((x: string) => x !== ev) })} />{LABEL[ev] || ev}</label>))}</fieldset>
              <label className="flex items-center gap-2 text-sm font-medium"><input type="checkbox" checked={f.enabled} onChange={(e) => setF({ ...f, enabled: e.target.checked })} />Webhook on</label>
              {err && <Alert tone="error">{err}</Alert>}
              <div className="flex flex-wrap gap-2"><Button variant="primary" busy={busy === "save"} onClick={() => save()}>Save</Button><Button busy={busy === "test"} onClick={test}>Send a test event</Button></div>
            </div>
            <div className="mt-5 rounded-lg border border-slate-800 bg-slate-950 p-3 text-sm">
              <div className="font-medium text-slate-200">Signing secret</div>
              <code className="mt-1 block break-all font-mono text-xs text-slate-300">{q.data.secret}</code>
              <p className="mt-2 text-xs text-slate-400">Each request has an <code>X-HexaIQ-Signature: sha256=…</code> header: the HMAC-SHA256 of the raw body with this secret. Check it before trusting the data.</p>
              <Button size="sm" className="mt-2" busy={busy === "rotate"} onClick={() => save(true)}>Create a new secret</Button>
            </div>
          </Card>
          <div className="space-y-4">
            <Card className="p-5">
              <h2 className="font-semibold text-slate-50">Recent deliveries</h2>
              {q.data.deliveries.length === 0 ? <p className="mt-2 text-sm text-slate-400">Nothing sent yet.</p> : (
                <ul className="mt-2 divide-y divide-slate-800 text-sm">{q.data.deliveries.map((d: any) => (
                  <li key={d.id} className="flex items-center justify-between gap-2 py-2"><span><span className="font-mono text-xs">{d.event}</span><span className="block text-xs text-slate-400">{when(d.at)}{d.error ? ` · ${d.error}` : ""}</span></span>
                    <span className="flex shrink-0 items-center gap-2">
                      {!d.ok && d.event !== "test" ? <Button variant="ghost" disabled={busy === d.id} onClick={() => resend(d.id)}>{busy === d.id ? "Resending…" : "Resend"}</Button> : null}
                      <Badge tone={d.ok ? "teal" : d.next_attempt_at ? "amber" : "red"}>{d.ok ? `delivered ${d.status_code}` : d.next_attempt_at ? `retrying (try ${d.attempts})` : "failed"}</Badge>
                    </span></li>))}</ul>)}
            </Card>
            <Card className="p-5 text-sm text-slate-300">
              <h2 className="font-semibold text-slate-50">Other ways to connect</h2>
              <ul className="mt-2 list-disc space-y-1.5 pl-5">
                <li><b>Share a scorecard:</b> in Results, “Share” copies a read-only link (valid 14 days, can be withdrawn) to paste into a candidate&apos;s ATS profile.</li>
                <li><b>Spreadsheets:</b> Results offers the score sheet and full report as Excel files.</li>
                <li><b>Single sign-on:</b> staff can sign in with Google or Microsoft once HexaIQ is given your OAuth client details.</li>
              </ul>
            </Card>
          </div>
        </div>)}
    </Shell>
  );
}


/* Invitation emails: check the configured provider end to end with one short message. */
function EmailTest() {
  const [to, setTo] = useState("");
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<{ sent: boolean; error: string | null; provider: any } | null>(null);
  const send = async () => {
    setBusy(true); setRes(null);
    try { setRes(await api("/admin/email/test", { body: { to } })); }
    catch (e) { setRes({ sent: false, error: (e as ApiError).message, provider: null }); }
    finally { setBusy(false); }
  };
  return (
    <Card className="mb-4 max-w-3xl p-4 text-sm text-slate-300">
      <h2 className="font-semibold text-slate-50">Invitation emails</h2>
      <p className="mt-1 text-slate-400">Send one test message to check that candidates will receive their invitations.</p>
      <form className="mt-3 flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); send(); }}>
        <Field label="Send a test email to"><input type="email" required className={inputCls + " !w-72"} value={to} onChange={(e) => setTo(e.target.value)} placeholder="you@hexaware.com" /></Field>
        <Button type="submit" busy={busy}>Send test email</Button>
      </form>
      {res && (res.sent
        ? <Alert tone="ok" className="mt-3">Accepted by {res.provider?.provider === "smtp" ? res.provider.host : res.provider?.provider} for delivery. Check the inbox (and spam) of {to}.</Alert>
        : <Alert tone="error" className="mt-3">Not sent. {res.error}</Alert>)}
    </Card>
  );
}

function DemoPortal({ onChange }: { onChange: () => void }) {
  const q = useQuery({ queryKey: ["demo-portal"], queryFn: () => api<{ portal: any }>("/admin/integrations/demo-portal") });
  const [made, setMade] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const create = async () => {
    setBusy(true); setErr(null);
    try { const r = await api<{ portal: any }>("/admin/integrations/demo-portal", { body: {} }); setMade(r.portal); q.refetch(); onChange(); toast("Demo portal ready. The webhook now sends results to it."); }
    catch (e) { setErr((e as ApiError).message); } finally { setBusy(false); }
  };
  const p = q.data?.portal;
  return (
    <Card className="mb-4 max-w-3xl p-4 text-sm">
      <h2 className="font-semibold text-slate-50">Try it with a demo results portal</h2>
      <p className="mt-1 text-slate-400">Not connected to a hiring system yet? Create a sample portal that stands in for one. HexaIQ sends your webhook events to it exactly as it would to a real system; the portal checks each signature and keeps what arrived, behind its own sign-in. Creating it points your webhook at the portal.</p>
      {p && !made && <p className="mt-2 text-slate-300">Portal user <span className="font-mono">{p.username}</span> · {p.events} event(s) received · {p.connected ? <Badge tone="teal">webhook connected</Badge> : <Badge tone="slate">webhook points elsewhere</Badge>} · <a className="text-teal-200 underline" href="/portal" target="_blank" rel="noreferrer">Open portal</a></p>}
      {made && <div className="mt-3 rounded-lg border border-teal-500/40 bg-teal-500/10 p-3">
        <div className="font-medium text-slate-50">Portal sign-in (shown once)</div>
        <div className="mt-1 font-mono text-xs text-slate-200">Address: {made.url}<br />Username: {made.username}<br />Password: {made.password}</div>
        <p className="mt-1.5 text-xs text-slate-400">Results are sent to {made.receives_at}. Press “Send a test event” on the webhook card below to see one arrive.</p></div>}
      {err && <Alert tone="error" className="mt-2">{err}</Alert>}
      <Button className="mt-3" busy={busy} onClick={create}>{p ? "Create a new portal (new sign-in, events cleared)" : "Create demo portal"}</Button>
    </Card>
  );
}
