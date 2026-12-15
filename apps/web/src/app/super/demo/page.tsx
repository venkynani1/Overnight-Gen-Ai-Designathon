"use client";
/* Demo access: a shareable admin login for a prospective company, with two sample assessments, for a set number of days. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Copy, KeyRound } from "lucide-react";
import { useState } from "react";
import { api, ApiError } from "@/lib/api";
import { Shell } from "@/components/shell";
import { Alert, Badge, Button, Card, Field, Spinner, inputCls, toast, NumInput } from "@/components/ui";

type Demo = { id: string; company: string; contact_name: string | null; contact_email: string | null; logins: string[]; expires_at: string | null;
  state: "ACTIVE" | "ENDED"; assessments: number; attempts: number; created_at: string | null };
type Login = { email: string; password: string };

function CopyLogin({ login, company }: { login: Login; company: string }) {
  const [done, setDone] = useState(false);
  const text = `HexaIQ demo for ${company}\nSign in: ${window.location.origin}/login\nEmail: ${login.email}\nPassword: ${login.password}`;
  return (
    <div className="rounded-lg border border-teal-500/40 bg-teal-500/10 p-3 text-sm">
      <div className="font-medium text-slate-50">Login for {company}</div>
      <pre className="mt-2 whitespace-pre-wrap rounded bg-slate-950 p-2 font-mono text-xs text-slate-200">{text}</pre>
      <div className="mt-2 flex items-center gap-2">
        <Button size="sm" onClick={async () => { await navigator.clipboard.writeText(text); setDone(true); }}>{done ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}{done ? "Copied" : "Copy login details"}</Button>
        <span className="text-xs text-slate-400">Shown once. Share it only with the company&apos;s contact; anyone with it can use the demo until it ends.</span>
      </div>
    </div>
  );
}

export default function DemoAccess() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["demos"], queryFn: () => api<{ demos: Demo[] }>("/super/demo-access") });
  const [f, setF] = useState({ company: "", contact_name: "", contact_email: "", login_email: "", days: 14, send_email: false });
  const [busy, setBusy] = useState<string | null>(null);
  const [made, setMade] = useState<{ login: Login; company: string; assessments: number; email_status?: string } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const create = async () => {
    setBusy("create"); setErr(null);
    try {
      const r = await api<any>("/super/demo-access", { body: { ...f, login_email: f.login_email || null, contact_email: f.contact_email || null, contact_name: f.contact_name || null } });
      setMade({ login: r.login, company: r.demo.company, assessments: r.assessments, email_status: r.email_status });
      setF({ company: "", contact_name: "", contact_email: "", login_email: "", days: 14, send_email: false });
      qc.invalidateQueries({ queryKey: ["demos"] });
    } catch (e) { setErr((e as ApiError).message); } finally { setBusy(null); }
  };
  const act = async (d: Demo, what: "extend" | "end" | "password") => {
    setBusy(`${what}:${d.id}`);
    try {
      const r = await api<any>(`/super/demo-access/${d.id}/${what}`, { body: what === "extend" ? { days: 7 } : {} });
      if (what === "password") setMade({ login: r.login, company: d.company, assessments: d.assessments });
      toast(what === "extend" ? "Extended by 7 days" : what === "end" ? "Demo ended: its login no longer works" : "New password created; the old one stopped working");
      qc.invalidateQueries({ queryKey: ["demos"] });
    } catch (e) { toast((e as ApiError).message, "error"); } finally { setBusy(null); }
  };
  const set = (p: Partial<typeof f>) => setF((x) => ({ ...x, ...p }));
  return (
    <Shell roles={["SUPER_ADMIN"]} title="Demo access">
      <div className="grid gap-4 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <Card className="p-4">
          <h2 className="font-semibold text-slate-50">Give a company a demo</h2>
          <p className="mt-1 text-sm text-slate-400">Creates a separate demo company with one admin login you can share. It comes with two sample assessments (one problem; two problems with camera, microphone and screen proctoring), and the company can create its own. The login stops working when the demo ends. Demos are not billed.</p>
          <div className="mt-3 space-y-3">
            <Field label="Company name"><input className={inputCls} value={f.company} onChange={(e) => set({ company: e.target.value })} placeholder="For example Acme Analytics" /></Field>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Contact name (optional)"><input className={inputCls} value={f.contact_name} onChange={(e) => set({ contact_name: e.target.value })} /></Field>
              <Field label="Contact email (optional)"><input className={inputCls} type="email" value={f.contact_email} onChange={(e) => set({ contact_email: e.target.value })} /></Field>
            </div>
            <Field label="Login email (optional)" hint="Leave empty to use a generated demo address, so the contact's own email stays free for a real account later."><input className={inputCls} type="email" value={f.login_email} onChange={(e) => set({ login_email: e.target.value })} /></Field>
            <Field label="Days the demo lasts"><NumInput className={inputCls} type="number" min={1} max={60} value={f.days} onChange={(e) => set({ days: Math.max(1, Math.min(60, +e.target.value || 14)) })} /></Field>
            <label className="flex items-center gap-2 text-sm text-slate-300"><input type="checkbox" checked={f.send_email} disabled={!f.contact_email} onChange={(e) => set({ send_email: e.target.checked })} />Also email the login to the contact</label>
            {err && <Alert tone="error">{err}</Alert>}
            <Button variant="primary" busy={busy === "create"} disabled={f.company.trim().length < 2} reason="Enter the company name first" onClick={create}><KeyRound className="h-4 w-4" />Create demo access</Button>
          </div>
        </Card>
        <div className="space-y-4">
          {made && <div className="space-y-2"><CopyLogin login={made.login} company={made.company} />
            {made.assessments < 2 && <Alert tone="warn">Only {made.assessments} of the 2 sample assessments could be created here (sample problems need the live AI connection).</Alert>}
            {made.email_status && made.email_status !== "NOT_SENT" && <p className="text-xs text-slate-400">Email: {made.email_status === "SENT" ? "sent to the contact" : made.email_status.toLowerCase().replace("_", " ")}</p>}</div>}
          <Card className="overflow-x-auto">
            <div className="border-b px-4 py-3 text-sm font-semibold text-slate-50">Demos</div>
            {q.isLoading ? <Spinner /> : !q.data?.demos.length ? <p className="p-4 text-sm text-slate-400">No demos yet.</p> : (
              <table className="w-full text-sm"><thead><tr className="border-b text-left text-xs text-slate-500"><th className="p-2.5">Company</th><th>Login</th><th>Ends</th><th>Use</th><th className="p-2.5 text-right">Actions</th></tr></thead>
                <tbody>{q.data.demos.map((d) => (
                  <tr key={d.id} className="border-b border-slate-900 align-top">
                    <td className="p-2.5"><div className="font-medium text-slate-100">{d.company}</div><div className="text-xs text-slate-500">{d.contact_name || ""}{d.contact_email ? ` · ${d.contact_email}` : ""}</div></td>
                    <td className="py-2.5 font-mono text-xs">{d.logins.join(", ")}</td>
                    <td className="py-2.5 text-xs"><Badge tone={d.state === "ACTIVE" ? "teal" : "slate"}>{d.state === "ACTIVE" ? "Active" : "Ended"}</Badge><div className="mt-1 text-slate-400">{d.expires_at ? new Date(d.expires_at).toLocaleDateString() : ""}</div></td>
                    <td className="py-2.5 text-xs text-slate-400">{d.assessments} assessments<br />{d.attempts} attempts started</td>
                    <td className="p-2.5 text-right"><div className="flex flex-wrap justify-end gap-1.5">
                      <Button size="sm" busy={busy === `extend:${d.id}`} onClick={() => act(d, "extend")}>Extend 7 days</Button>
                      <Button size="sm" busy={busy === `password:${d.id}`} onClick={() => act(d, "password")}>New password</Button>
                      {d.state === "ACTIVE" && <Button size="sm" variant="danger" busy={busy === `end:${d.id}`} onClick={() => act(d, "end")}>End now</Button>}</div></td>
                  </tr>))}</tbody></table>)}
          </Card>
        </div>
      </div>
    </Shell>
  );
}
