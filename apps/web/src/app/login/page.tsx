"use client";
import { useQueryClient } from "@tanstack/react-query";
import { motion } from "motion/react";
import Link from "next/link";
import { FilamentField } from "@/components/filament-field";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { api, ApiError, homeFor, setCsrf } from "@/lib/api";
import { Logo } from "@/components/brand";
import { ProductLoop } from "@/components/product-loop";
import { LegalLinks } from "@/components/legal/legal-page";
import { BUSINESS } from "@/lib/business";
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
  const SSO_ERR: Record<string, string> = { no_account: "That Google or Microsoft account is not a HexaIQ staff account. Sign in with your email and password, or ask your administrator.",
    state: "The sign-in took too long or was interrupted. Please try again.", suspended: "Your company's HexaIQ account is suspended. Contact HexaIQ to restore access.",
    not_configured: "Single sign-on is not set up for HexaIQ yet.", email: "Your provider did not share a verified email address.", token: "The sign-in provider refused the request. Please try again.", provider: "The sign-in provider could not be reached. Please try again." };
  const [err, setErr] = useState<string | null>(params.get("sso_error") ? SSO_ERR[params.get("sso_error") as string] || "Single sign-on failed." : null);
  const [sso, setSso] = useState<{ id: string; label: string }[]>([]);
  useEffect(() => { api<{ id: string; label: string }[]>("/auth/sso/providers").then(setSso).catch(() => {}); }, []);
  const [busy, setBusy] = useState<string | null>(null);
  const [demo, setDemo] = useState<{ label: string; email: string }[]>([]);
  useEffect(() => { api<any>("/auth/demo-accounts").then((d) => setDemo(d.demo_mode ? d.buttons || [] : [])).catch(() => {}); }, []);
  const demoLogin = async (b: { label: string; email: string }) => {
    setErr(null); setTab("signin"); setEmail(b.email); setPassword("demo-account"); setBusy(b.email);
    try { const r = await api("/auth/demo-login", { body: { email: b.email } }); done(r, homeFor(r.user.role)); }
    catch (x) { setErr((x as ApiError).message); setBusy(null); }
  };
  const [portal, setPortal] = useState<string | null>(null);
  useEffect(() => { api<any>("/demo-portal/demo").then((d) => setPortal(d.available ? d.username : null)).catch(() => {}); }, []);
  const portalLogin = async () => {
    setErr(null); setBusy("portal");
    try { const r = await api<{ token: string }>("/demo-portal/demo-login", { body: {} }); sessionStorage.setItem("hexaiq-portal-token", r.token); router.push("/portal"); }
    catch (x) { setErr((x as ApiError).message); setBusy(null); }
  };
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
    <div className="app-canvas relative grid min-h-full lg:grid-cols-[1.1fr_1fr]">
      <div className="hex-lattice lattice-fade pointer-events-none absolute inset-0 opacity-[0.07]" aria-hidden />
      <aside className="theme-dark relative hidden flex-col justify-between overflow-hidden border-r border-slate-800/80 bg-[#060a1f] p-12 lg:flex">
        <FilamentField className="pointer-events-none absolute inset-0 h-full w-full opacity-70 [mask-image:linear-gradient(90deg,black_40%,transparent_95%)]" density={0.8} tilt={-0.3} centre={0.42} />
        <div className="pointer-events-none absolute inset-0 bg-gradient-to-r from-transparent via-ink/30 to-ink/70" aria-hidden />
        <Link href="/" className="relative w-fit"><Logo light /></Link>
        <div className="relative">
          <h1 className="max-w-[16ch] font-[family-name:var(--font-display)] text-[44px] font-semibold leading-[1.02] tracking-[-0.03em] text-white">Hire people who build with AI <span className="text-slate-500">and can fix what it breaks.</span></h1>
          <ProductLoop className="mt-10 max-w-[620px]" />
        </div>
        <div className="relative flex flex-wrap items-center justify-between gap-3 text-xs text-slate-400"><span>{BUSINESS.operator}</span><LegalLinks /></div>
      </aside>
      <main id="main" className="relative flex items-center justify-center px-6 py-12">
        <motion.div className="w-full max-w-sm" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.55, ease: [0.22, 1, 0.36, 1] }}>
          <Link href="/" className="mb-10 inline-block lg:hidden"><Logo light /></Link>
          {invited && !staff ? (
            <div>
              <div className="mb-4 inline-flex items-center gap-2 rounded-full border border-lime/30 bg-lime/10 px-3 py-1 text-xs font-medium text-lime"><span className="h-1.5 w-1.5 rounded-full bg-lime" style={{ animation: "signal 1.4s infinite" }} />Personal invitation</div>
              <h2 className="font-[family-name:var(--font-display)] text-3xl font-semibold tracking-[-0.02em] text-white">You&apos;re invited to an assessment</h2>
              <p className="mt-3 text-sm leading-relaxed text-slate-400">No account or password is needed. This link is personal and works once. Press the button to read your instructions; the timer does not start yet.</p>
              {err && <Alert tone="error" className="mt-4">{err}</Alert>}
              <form onSubmit={join} className="mt-7"><Button variant="primary" size="lg" type="submit" busy={busy === "join"} className="w-full">Join assessment</Button><p className="mt-3 text-center text-xs leading-relaxed text-slate-400">By continuing you agree to the <Link className="text-slate-200 underline underline-offset-2" href="/terms">terms of service</Link> and confirm you have read the <Link className="text-slate-200 underline underline-offset-2" href="/privacy">privacy policy</Link>.</p></form>
              <button type="button" className="mt-6 text-xs text-slate-500 underline decoration-slate-700 underline-offset-4 hover:text-slate-300" onClick={() => setStaff(true)}>Administrator? Sign in instead</button>
            </div>
          ) : (
            <div>
              <h2 className="font-[family-name:var(--font-display)] text-3xl font-semibold tracking-[-0.02em] text-white">{tab === "signin" ? "Welcome back" : "Join an assessment"}</h2>
              <p className="mt-2 text-sm text-slate-400">{tab === "signin" ? "Sign in to your HexaIQ account." : "Enter the code from your invitation email."}</p>
              <div role="tablist" className="relative mt-7 grid grid-cols-2 rounded-[11px] border border-slate-800 bg-slate-950/70 p-1 text-sm font-medium">
                {(["signin", "join"] as const).map((t) => <button key={t} role="tab" aria-selected={tab === t} type="button" onClick={() => { setTab(t); setErr(null); }}
                  className={`relative rounded-lg py-2 transition-colors ${tab === t ? "text-white" : "text-slate-500 hover:text-slate-300"}`}>
                  {tab === t && <motion.span layoutId="login-tab" className="absolute inset-0 rounded-lg border border-slate-700 bg-slate-800" transition={{ type: "spring", stiffness: 500, damping: 40 }} />}
                  <span className="relative">{t === "signin" ? "Sign in" : "Invitation code"}</span></button>)}
              </div>
              {err && <Alert tone="error" className="mt-4">{err}</Alert>}
              {tab === "signin" && demo.length > 0 && (
                <section aria-label="Demo logins" className="mt-6 rounded-xl border border-dashed border-teal-700/60 bg-teal-500/[0.06] p-3">
                  <h3 className="text-xs font-semibold text-teal-200">Demo logins</h3>
                  <p className="mt-0.5 text-[11px] text-slate-400">One click fills the form and signs you in to a demo account.</p>
                  <div className="mt-2.5 grid grid-cols-2 gap-1.5">{demo.map((b) => (
                    <button key={b.email} type="button" disabled={!!busy} onClick={() => demoLogin(b)} title={b.email}
                      className="flex h-9 items-center justify-center rounded-lg border border-slate-700 bg-slate-900 px-2 text-xs font-medium text-slate-100 transition hover:border-teal-500 disabled:opacity-50">
                      {busy === b.email ? "Signing in…" : b.label}</button>))}</div>
                  {portal && <div className="mt-2.5 border-t border-teal-800/40 pt-2.5">
                    <button type="button" disabled={!!busy} onClick={portalLogin}
                      className="flex h-9 w-full items-center justify-center rounded-lg border border-slate-700 bg-slate-900 px-2 text-xs font-medium text-slate-100 transition hover:border-teal-500 disabled:opacity-50">
                      {busy === "portal" ? "Opening…" : "Results portal (sample HR system)"}</button>
                    <p className="mt-1 text-[11px] text-slate-400">Where webhook results arrive. Portal user <span className="font-mono text-slate-300">{portal}</span>; this is its own sign-in, not a HexaIQ account.</p></div>}
                </section>
              )}
              {tab === "signin" ? (
                <form onSubmit={login} className="mt-6 space-y-4">
                  <Field label="Email"><input className={inputCls + " h-11"} type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="username" placeholder="you@hexaware.com" /></Field>
                  <Field label="Password"><input className={inputCls + " h-11"} type="password" value={password} onChange={(e) => setPassword(e.target.value)} required autoComplete="current-password" /></Field>
                  <Button variant="primary" size="lg" type="submit" busy={busy === "login"} className="w-full">Sign in</Button><p className="mt-3 text-center text-xs leading-relaxed text-slate-400">By continuing you agree to the <Link className="text-slate-200 underline underline-offset-2" href="/terms">terms of service</Link> and confirm you have read the <Link className="text-slate-200 underline underline-offset-2" href="/privacy">privacy policy</Link>.</p>
                  {sso.length > 0 && (<div className="space-y-2"><div className="flex items-center gap-3 text-xs text-slate-400"><span className="h-px flex-1 bg-slate-800" />or<span className="h-px flex-1 bg-slate-800" /></div>
                    {sso.map((p) => <a key={p.id} href={`/api/auth/sso/${p.id}/start`} className="flex h-11 w-full items-center justify-center rounded-lg border border-slate-700 bg-slate-900 text-sm font-medium text-slate-100 transition hover:border-slate-500">Continue with {p.label}</a>)}
                    <p className="text-center text-xs text-slate-400">For company staff. Candidates use their invitation link.</p></div>)}
                  <p className="text-center text-sm text-slate-400">New to HexaIQ? <Link href="/contact?topic=sales" className="font-medium text-teal-300 underline underline-offset-4">Book a demo</Link></p>
                  <p className="text-center text-sm"><Link href="/forgot-password" className="text-slate-400 underline decoration-slate-700 underline-offset-4 hover:text-white">Forgot password?</Link></p>
                </form>
              ) : null}
              {tab === "signin" ? null : (
                <form onSubmit={join} className="mt-6 space-y-4">
                  <Field label="Join code" hint="Single use; it opens your own session only."><input className={inputCls + " h-11 font-mono tracking-wider"} value={token} onChange={(e) => setToken(e.target.value)} required autoComplete="off" /></Field>
                  <Button variant="primary" size="lg" type="submit" busy={busy === "join"} className="w-full">Join</Button><p className="mt-3 text-center text-xs leading-relaxed text-slate-400">By continuing you agree to the <Link className="text-slate-200 underline underline-offset-2" href="/terms">terms of service</Link> and confirm you have read the <Link className="text-slate-200 underline underline-offset-2" href="/privacy">privacy policy</Link>.</p>
                </form>
              )}
            </div>
          )}
        </motion.div>
      </main>
    </div>
  );
}

export default function Page() { return <Suspense><Login /></Suspense>; }
