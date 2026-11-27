"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { api, ApiError, homeFor, setCsrf } from "@/lib/api";
import { Alert, Badge, Button, Card, Field, inputCls } from "@/components/ui";

function Login() {
  const router = useRouter();
  const qc = useQueryClient();
  const params = useSearchParams();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [token, setToken] = useState(params.get("join") || "");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState<"login" | "join" | null>(null);
  const invited = !!params.get("join");   // arrived from an invitation link: show only the join step
  const [staff, setStaff] = useState(false);
  const demo = useQuery({ queryKey: ["demo-accounts"], queryFn: () => api("/auth/demo-accounts") });
  useEffect(() => { qc.removeQueries({ queryKey: ["me"] }); }, [qc]);

  const done = (r: any, to: string) => { setCsrf(r.csrf_token); qc.clear(); router.replace(to); };
  const login = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null); setBusy("login");
    try { const r = await api("/auth/login", { body: { email, password } }); done(r, homeFor(r.user.role)); }
    catch (x) { setErr((x as ApiError).message); } finally { setBusy(null); }
  };
  const join = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null); setBusy("join");
    try { const r = await api("/auth/join", { body: { token } }); done(r, `/session/${r.session_id}/preflight`); }
    catch (x) { setErr((x as ApiError).message); } finally { setBusy(null); }
  };
  return (
    <div className="mx-auto flex min-h-full max-w-4xl flex-col justify-center px-4 py-10">
      <div className="mb-6">
        <div className="text-2xl font-bold tracking-tight">Forge<span className="text-teal-700">IQ</span></div>
        <p className="text-sm text-slate-600">AI-assisted coding assessments with evidence for every score.</p>
      </div>
      {err && <Alert tone="error" className="mb-4">{err}</Alert>}
      {invited && !staff ? (
        <Card className="mx-auto w-full max-w-md p-6 text-center">
          <h1 className="text-lg font-semibold">You have been invited to an assessment</h1>
          <p className="mt-2 text-sm text-slate-600">No account or password is needed. This link is personal and works once; press the button to open your instructions. The timer does not start yet.</p>
          <form onSubmit={join} className="mt-5"><Button variant="primary" type="submit" busy={busy === "join"} className="w-full">Join assessment</Button></form>
          <button type="button" className="mt-4 text-xs text-slate-500 underline" onClick={() => setStaff(true)}>Administrator or evaluator? Sign in instead</button>
        </Card>
      ) : (
      <div className="grid gap-4 md:grid-cols-2">
        <Card className="p-5">
          <h1 className="mb-3 text-base font-semibold">Join an assessment</h1>
          <form onSubmit={join} className="space-y-3">
            <Field label="Join code" hint="From your invitation link. Single use; it signs you in to your own session only.">
              <input className={inputCls} value={token} onChange={(e) => setToken(e.target.value)} required autoComplete="off" />
            </Field>
            <Button variant="primary" type="submit" busy={busy === "join"}>Join</Button>
          </form>
        </Card>
        <Card className="p-5">
          <h2 className="mb-3 text-base font-semibold">Sign in</h2>
          <form onSubmit={login} className="space-y-3">
            <Field label="Email"><input className={inputCls} type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="username" /></Field>
            <Field label="Password"><input className={inputCls} type="password" value={password} onChange={(e) => setPassword(e.target.value)} required autoComplete="current-password" /></Field>
            <Button variant="primary" type="submit" busy={busy === "login"}>Sign in</Button>
          </form>
          {demo.data?.demo_mode && (
            <div className="mt-4 border-t border-slate-200 pt-3 text-xs text-slate-600">
              <Badge tone="amber">Demo environment</Badge>
              <p className="mt-2">Seeded accounts (passwords are set in the server environment, see README):</p>
              <ul className="mt-1 space-y-1">
                {demo.data.accounts.map((a: any) => (
                  <li key={a.email}><button type="button" className="font-mono text-teal-800 underline" onClick={() => setEmail(a.email)}>{a.email}</button> — {a.role.toLowerCase()}</li>
                ))}
              </ul>
            </div>
          )}
        </Card>
      </div>
      )}
    </div>
  );
}

export default function Page() { return <Suspense><Login /></Suspense>; }
