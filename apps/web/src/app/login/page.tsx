"use client";
import { useQueryClient } from "@tanstack/react-query";
import { CheckCircle2 } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { api, ApiError, homeFor, setCsrf } from "@/lib/api";
import { Logo } from "@/components/brand";
import { Alert, Button, Field, inputCls } from "@/components/ui";

function Login() {
  const router = useRouter();
  const qc = useQueryClient();
  const params = useSearchParams();
  const invited = !!params.get("join");   // arrived from an invitation link: show only the join step
  const [tab, setTab] = useState<"signin" | "join">(params.get("mode") === "join" ? "join" : "signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [token, setToken] = useState(params.get("join") || "");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState<"login" | "join" | null>(null);
  const [staff, setStaff] = useState(false);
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
    <div className="grid min-h-full lg:grid-cols-2">
      <aside className="relative hidden overflow-hidden bg-navy p-12 text-white lg:flex lg:flex-col lg:justify-between">
        <div className="pointer-events-none absolute -right-32 -top-32 h-96 w-96 rounded-full bg-teal-700/50 blur-3xl" aria-hidden />
        <Link href="/" className="relative"><Logo light /></Link>
        <div className="relative max-w-md">
          <h1 className="text-4xl font-extrabold leading-tight tracking-tight">AI-powered talent intelligence for coding assessments</h1>
          <ul className="mt-8 space-y-3 text-blue-100">{["Prompt-driven build with an AI assistant", "Validated bug injection and manual debugging", "Explainable 100-point score with evidence", "Excel score sheets in one click"].map((t) => (
            <li key={t} className="flex items-center gap-3"><CheckCircle2 className="h-5 w-5 shrink-0 text-lime" aria-hidden />{t}</li>))}</ul>
        </div>
        <p className="relative text-xs text-blue-200/70">© Hexaware Technologies · Mavericks Gen AI Designathon</p>
      </aside>
      <main className="flex items-center justify-center bg-white px-6 py-12">
        <div className="w-full max-w-sm">
          <Link href="/" className="mb-10 inline-block lg:hidden"><Logo /></Link>
          {invited && !staff ? (
            <div>
              <h2 className="text-2xl font-bold tracking-tight text-navy">You're invited to an assessment</h2>
              <p className="mt-2 text-sm leading-relaxed text-slate-600">No account or password is needed. This link is personal and works once. Press the button to read your instructions; the timer does not start yet.</p>
              {err && <Alert tone="error" className="mt-4">{err}</Alert>}
              <form onSubmit={join} className="mt-6"><Button variant="primary" type="submit" busy={busy === "join"} className="h-11 w-full">Join assessment</Button></form>
              <button type="button" className="mt-6 text-xs text-slate-500 underline" onClick={() => setStaff(true)}>Administrator? Sign in instead</button>
            </div>
          ) : (
            <div>
              <h2 className="text-2xl font-bold tracking-tight text-navy">{tab === "signin" ? "Welcome back" : "Join an assessment"}</h2>
              <p className="mt-1 text-sm text-slate-600">{tab === "signin" ? "Sign in to your HexaIQ account." : "Enter the code from your invitation email."}</p>
              <div role="tablist" className="mt-6 grid grid-cols-2 rounded-lg bg-slate-100 p-1 text-sm font-medium">
                {(["signin", "join"] as const).map((t) => <button key={t} role="tab" aria-selected={tab === t} type="button" onClick={() => { setTab(t); setErr(null); }}
                  className={`rounded-md py-2 ${tab === t ? "bg-white text-navy shadow-sm" : "text-slate-500 hover:text-slate-700"}`}>{t === "signin" ? "Sign in" : "Invitation code"}</button>)}
              </div>
              {err && <Alert tone="error" className="mt-4">{err}</Alert>}
              {tab === "signin" ? (
                <form onSubmit={login} className="mt-6 space-y-4">
                  <Field label="Email"><input className={inputCls} type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="username" placeholder="you@hexaware.com" /></Field>
                  <Field label="Password"><input className={inputCls} type="password" value={password} onChange={(e) => setPassword(e.target.value)} required autoComplete="current-password" /></Field>
                  <Button variant="primary" type="submit" busy={busy === "login"} className="h-11 w-full">Sign in</Button>
                  <p className="text-center text-sm"><Link href="/forgot-password" className="text-teal-700 underline">Forgot password?</Link></p>
                </form>
              ) : (
                <form onSubmit={join} className="mt-6 space-y-4">
                  <Field label="Join code" hint="Single use; it opens your own session only."><input className={inputCls} value={token} onChange={(e) => setToken(e.target.value)} required autoComplete="off" /></Field>
                  <Button variant="primary" type="submit" busy={busy === "join"} className="h-11 w-full">Join</Button>
                </form>
              )}
            </div>
          )}
        </div>
      </main>
    </div>
  );
}

export default function Page() { return <Suspense><Login /></Suspense>; }
