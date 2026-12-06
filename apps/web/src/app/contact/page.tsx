"use client";
/* Contact HexaIQ: sales and demos, customer support, partnerships, data and privacy. Each message gets a reference and
   lands in the HexaIQ team's enquiry inbox, where the sales process begins. */
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Logo } from "@/components/brand";
import { LegalLinks } from "@/components/legal/legal-page";
import { api, ApiError } from "@/lib/api";
import { BUSINESS } from "@/lib/business";

const TOPICS = [
  ["SALES", "Talk to sales or book a demo", "See HexaIQ with your own hiring needs, plans and a free pilot."],
  ["SUPPORT", "Customer support", "Something not working, a question about an assessment or billing."],
  ["PARTNERSHIP", "Partnerships", "Resellers, recruitment firms, training partners and integrations."],
  ["PRIVACY", "Data and privacy", "Access, correct or delete personal data, or a privacy question."],
] as const;
const field = "mt-1 w-full rounded-lg border border-[#c9cee6] bg-white px-3 py-2.5 text-[15px] text-[#11163a] placeholder:text-[#6b7398] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#2440f2]";

function Contact() {
  const q = useSearchParams();
  const start = (q.get("topic") || "SALES").toUpperCase();
  const [kind, setKind] = useState<string>(TOPICS.some((t) => t[0] === start) ? start : "SALES");
  const [f, setF] = useState({ name: "", email: "", company: "", phone: "", team_size: "", message: "", consent: false, website: "" });
  const [busy, setBusy] = useState(false); const [err, setErr] = useState<string | null>(null);
  const [done, setDone] = useState<{ ref: string; next_steps: string[] } | null>(null);
  const set = (k: string, v: any) => setF((x) => ({ ...x, [k]: v }));
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr(null);
    try { setDone(await api("/contact", { body: { ...f, kind } })); window.scrollTo({ top: 0 }); } catch (x) { setErr((x as ApiError).message); } finally { setBusy(false); }
  };
  const sales = kind === "SALES" || kind === "PARTNERSHIP";
  return (
    <div className="min-h-full bg-[#f6f7fb] text-[#1d2340]">
      <header className="border-b border-[#e3e6f2] bg-white"><div className="mx-auto flex h-16 max-w-5xl items-center justify-between px-5"><Link href="/"><Logo size="sm" /></Link>
        <Link href="/login" className="text-sm font-medium text-[#3346c8] underline-offset-4 hover:underline">Sign in</Link></div></header>
      <main id="main" className="mx-auto grid max-w-5xl gap-10 px-5 py-12 lg:grid-cols-[1.25fr_1fr]">
        {done ? (
          <section role="status" className="lg:col-span-2 max-w-2xl">
            <h1 className="text-3xl font-semibold text-[#11163a]">Thanks, we have your message</h1>
            <p className="mt-3 text-[15.5px]">Your reference is <b className="font-mono">{done.ref}</b>. We have sent nothing else to you yet; a person from HexaIQ will reply to {f.email}.</p>
            <h2 className="mt-8 text-lg font-semibold text-[#11163a]">What happens next</h2>
            <ol className="mt-3 space-y-3">{done.next_steps.map((s, i) => (
              <li key={i} className="flex gap-3"><span className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-[#e6e9ff] text-sm font-semibold text-[#1f2a9e]">{i + 1}</span><span className="pt-0.5">{s}</span></li>))}</ol>
            <Link href="/" className="mt-8 inline-block text-[#3346c8] underline">Back to HexaIQ</Link>
          </section>
        ) : (<>
          <section>
            <h1 className="text-3xl font-semibold text-[#11163a]">Contact HexaIQ</h1>
            <p className="mt-2 text-[15.5px] text-[#4a5280]">Tell us what you need and the right person will reply within one business day.</p>
            <form onSubmit={submit} className="mt-6 space-y-4">
              <fieldset><legend className="text-sm font-medium text-[#11163a]">What is it about?</legend>
                <div className="mt-2 grid gap-2 sm:grid-cols-2">{TOPICS.map(([k, t, d]) => (
                  <label key={k} className={`cursor-pointer rounded-xl border p-3 transition has-[:focus-visible]:outline has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-[#2440f2] ${kind === k ? "border-[#2440f2] bg-[#eef0ff] ring-1 ring-[#2440f2]" : "border-[#d9dcec] bg-white hover:border-[#9aa3d6]"}`}>
                    <input type="radio" name="kind" value={k} checked={kind === k} onChange={() => setKind(k)} className="sr-only" />
                    <span className="block font-medium text-[#11163a]">{t}</span><span className="mt-0.5 block text-sm text-[#4a5280]">{d}</span></label>))}</div></fieldset>
              <div className="grid gap-4 sm:grid-cols-2">
                <label className="block text-sm font-medium text-[#11163a]">Your name<input className={field} required minLength={2} autoComplete="name" value={f.name} onChange={(e) => set("name", e.target.value)} /></label>
                <label className="block text-sm font-medium text-[#11163a]">Work email<input className={field} required type="email" autoComplete="email" value={f.email} onChange={(e) => set("email", e.target.value)} /></label>
                <label className="block text-sm font-medium text-[#11163a]">Company{sales ? "" : " (optional)"}<input className={field} required={sales} autoComplete="organization" value={f.company} onChange={(e) => set("company", e.target.value)} /></label>
                {sales ? <label className="block text-sm font-medium text-[#11163a]">Developers you hire in a year<select className={field} value={f.team_size} onChange={(e) => set("team_size", e.target.value)}>
                  <option value="">Choose…</option><option>1–10</option><option>11–50</option><option>51–200</option><option>201–1000</option><option>1000+</option></select></label>
                  : <label className="block text-sm font-medium text-[#11163a]">Phone (optional)<input className={field} type="tel" autoComplete="tel" value={f.phone} onChange={(e) => set("phone", e.target.value)} /></label>}
              </div>
              <label className="block text-sm font-medium text-[#11163a]">{kind === "SUPPORT" ? "What happened? Include the assessment name or reference if you have it." : kind === "PRIVACY" ? "Your request" : "How can we help?"}
                <textarea className={field} required minLength={10} maxLength={4000} rows={5} value={f.message} onChange={(e) => set("message", e.target.value)} /></label>
              <label className="hidden" aria-hidden>Website<input tabIndex={-1} autoComplete="off" value={f.website} onChange={(e) => set("website", e.target.value)} /></label>
              <label className="flex items-start gap-2.5 text-sm"><input type="checkbox" className="mt-1 h-4 w-4" required checked={f.consent} onChange={(e) => set("consent", e.target.checked)} />
                <span>HexaIQ may contact me about this message. My details are used only to reply, as described in the <Link className="text-[#3346c8] underline" href="/privacy" target="_blank">privacy policy</Link>.</span></label>
              {err && <p role="alert" className="rounded-md bg-[#fde8eb] p-3 text-sm text-[#9b1c2e]">{err}</p>}
              <button disabled={busy} className="rounded-lg bg-[#2440f2] px-6 py-3 text-[15px] font-medium text-white hover:bg-[#3346c8] disabled:opacity-60 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#2440f2]">{busy ? "Sending…" : "Send message"}</button>
            </form>
          </section>
          <aside className="space-y-4 text-[15px]">
            <div className="rounded-xl border border-[#e3e6f2] bg-white p-5">
              <h2 className="font-semibold text-[#11163a]">How getting started works</h2>
              <ol className="mt-3 space-y-2.5">{["A short call about the roles you hire for.", "A 30-minute demo, with your own problem if you like.", "A free pilot with a few included attempts.", "Pick a plan; your admin login arrives by email and you can invite candidates the same day."].map((s, i) => (
                <li key={i} className="flex gap-3"><span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-[#e6e9ff] text-xs font-semibold text-[#1f2a9e]">{i + 1}</span><span>{s}</span></li>))}</ol>
            </div>
            <div className="rounded-xl border border-[#e3e6f2] bg-white p-5">
              <h2 className="font-semibold text-[#11163a]">Taking an assessment?</h2>
              <p className="mt-2 text-[#4a5280]">Questions about a specific assessment are best sent to the company that invited you. For a technical problem, choose Customer support.</p>
            </div>
            <div className="rounded-xl border border-[#e3e6f2] bg-white p-5 text-sm">
              <h2 className="font-semibold text-[#11163a]">{BUSINESS.operator}</h2>
              {BUSINESS.address && <p className="mt-1 text-[#4a5280]">{BUSINESS.address}</p>}
              {BUSINESS.email && <p className="mt-1"><a className="text-[#3346c8] underline" href={`mailto:${BUSINESS.email}`}>{BUSINESS.email}</a></p>}
              {BUSINESS.demo && <p className="mt-2 text-xs text-[#6b4a00]">Demo contact details. Messages sent with this form reach the HexaIQ team.</p>}
              <p className="mt-2"><Link className="text-[#3346c8] underline" href="/status">Service status</Link></p>
            </div>
          </aside>
        </>)}
      </main>
      <div className="mx-auto max-w-5xl px-5 pb-10"><LegalLinks className="text-sm text-[#3346c8]" /></div>
    </div>
  );
}

export default function Page() { return <Suspense><Contact /></Suspense>; }
