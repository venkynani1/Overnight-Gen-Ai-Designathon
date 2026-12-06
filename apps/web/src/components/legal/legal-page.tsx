/* Shared frame for the legal pages: a light, readable page with a contents list, so the text is easy to scan. */
import Link from "next/link";
import { Logo } from "@/components/brand";
import { BUSINESS } from "@/lib/business";

export const LEGAL_LINKS = [["/contact", "Contact"], ["/privacy", "Privacy policy"], ["/terms", "Terms of service"], ["/cookies", "Cookie policy"], ["/dpa", "Data processing"], ["/subprocessors", "Sub-processors"], ["/status", "Status"]] as const;

export function LegalPage({ title, intro, sections }: { title: string; intro: React.ReactNode; sections: { id: string; h: string; body: React.ReactNode }[] }) {
  return (
    <div className="min-h-full bg-[#f6f7fb] text-[#1d2340]">
      <header className="border-b border-[#e3e6f2] bg-white">
        <div className="mx-auto flex h-16 max-w-5xl items-center justify-between px-5">
          <Link href="/"><Logo size="sm" /></Link>
          <nav aria-label="Legal" className="hidden flex-wrap justify-end gap-x-4 gap-y-1 text-sm md:flex">{LEGAL_LINKS.map(([h, l]) => <Link key={h} href={h} className="text-[#3346c8] underline-offset-4 hover:underline">{l}</Link>)}</nav>
        </div>
      </header>
      <main id="main" className="mx-auto grid max-w-5xl gap-10 px-5 py-12 lg:grid-cols-[220px_1fr]">
        <nav aria-label="On this page" className="hidden lg:block"><ol className="sticky top-8 space-y-1.5 text-sm text-[#4a5280]">
          {sections.map((s) => <li key={s.id}><a href={`#${s.id}`} className="hover:text-[#3346c8] hover:underline">{s.h}</a></li>)}</ol></nav>
        <article className="legal max-w-[70ch]">
          <h1 className="text-[2rem] font-semibold leading-tight tracking-[-0.02em] text-[#11163a]">{title}</h1>
          <p className="mt-2 text-sm text-[#5a6290]">Last updated {BUSINESS.updated}</p>
          <div className="mt-6 text-[15.5px] leading-[1.7]">{intro}</div>
          {sections.map((s) => (
            <section key={s.id} id={s.id} className="scroll-mt-6">
              <h2 className="mt-10 text-xl font-semibold text-[#11163a]">{s.h}</h2>
              <div className="mt-3 space-y-3 text-[15.5px] leading-[1.7]">{s.body}</div>
            </section>))}
          <Contact />
        </article>
      </main>
    </div>
  );
}

export function Contact() {
  return (
    <section id="contact" className="mt-12 rounded-xl border border-[#e3e6f2] bg-white p-5 text-[15px] leading-relaxed">
      <h2 className="text-lg font-semibold text-[#11163a]">Contact</h2>
      {BUSINESS.demo && <p className="mt-2 rounded-md bg-[#fff4d6] px-3 py-2 text-sm text-[#6b4a00]">Demo details: the address and contacts below are placeholders for this demonstration and will be replaced with real ones before launch.</p>}
      <p className="mt-2"><b>{BUSINESS.operator}</b>{BUSINESS.address ? <><br />{BUSINESS.address}</> : null}</p>
      {BUSINESS.gstin && <p>GSTIN: {BUSINESS.gstin}</p>}
      {BUSINESS.email && <p>Email: <a className="text-[#3346c8] underline" href={`mailto:${BUSINESS.email}`}>{BUSINESS.email}</a></p>}
      {BUSINESS.grievanceOfficer && <p>Grievance officer: {BUSINESS.grievanceOfficer}</p>}
      <p className="mt-2 text-[#4a5280]">Candidates: for anything about a specific assessment, contact the company that invited you first. It decides how your results are used.</p>
    </section>
  );
}

/** Small row of legal links for footers. */
export function LegalLinks({ className = "" }: { className?: string }) {
  return <nav aria-label="Legal" className={`flex flex-wrap gap-x-4 gap-y-1 ${className}`}>{LEGAL_LINKS.map(([h, l]) => <Link key={h} href={h} className="underline-offset-4 hover:underline">{l}</Link>)}</nav>;
}
