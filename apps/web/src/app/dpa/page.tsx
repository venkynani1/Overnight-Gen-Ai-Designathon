import type { Metadata } from "next";
import Link from "next/link";
import { LegalPage } from "@/components/legal/legal-page";
import { BUSINESS } from "@/lib/business";

export const metadata: Metadata = { title: "Data processing agreement · HexaIQ" };
const OL = ({ children }: { children: React.ReactNode }) => <ol className="list-decimal space-y-1.5 pl-5">{children}</ol>;

export default function Dpa() {
  return (
    <LegalPage title="Data processing agreement" intro={<p>This agreement forms part of the terms of service between {BUSINESS.operator} (&quot;HexaIQ&quot;, the processor) and each company that uses HexaIQ (&quot;the company&quot;, which decides why and how candidate data is used). It applies whenever HexaIQ processes candidate personal data for the company, and is written to meet India&apos;s Digital Personal Data Protection Act, 2023, and, where it applies, Article 28 of the GDPR.</p>} sections={[
      { id: "scope", h: "1. What is processed", body: <>
        <p><b>Purpose:</b> running coding assessments the company creates, scoring them, and showing the company the results and evidence.</p>
        <p><b>People:</b> candidates the company invites, and the company&apos;s own staff users.</p>
        <p><b>Data:</b> as listed in the <Link className="text-[#3346c8] underline" href="/privacy">privacy policy</Link>: names, email addresses, prompts, code, test results, scores, workspace events, and, only where the company turns on proctoring and the candidate consents, still camera images and an identity photo.</p>
        <p><b>Duration:</b> for as long as the company uses HexaIQ, then as set out in section 8.</p>
      </> },
      { id: "instructions", h: "2. Acting on instructions", body: <p>HexaIQ processes candidate data only to provide the service and on the company&apos;s documented instructions, which are its settings in HexaIQ and this agreement. HexaIQ tells the company if it believes an instruction breaks data protection law.</p> },
      { id: "staff", h: "3. Confidentiality", body: <p>Everyone at HexaIQ who can access candidate data is bound by confidentiality and accesses it only when needed to provide or support the service.</p> },
      { id: "security", h: "4. Security", body: <p>HexaIQ keeps the measures described in the privacy policy, including encryption in transit, hashed passwords, per-company separation of data, isolated sandboxes for candidate code, an audit log of staff actions, and automatic deletion of proctoring images after the retention period.</p> },
      { id: "subprocessors", h: "5. Sub-processors", body: <p>The company authorises the sub-processors listed on the <Link className="text-[#3346c8] underline" href="/subprocessors">sub-processors page</Link>. HexaIQ gives at least 30 days&apos; notice on that page before adding or replacing one; the company may object on reasonable data protection grounds, and if no solution is found may end the service for the affected part. HexaIQ binds each sub-processor to obligations at least as protective as these and remains responsible for them.</p> },
      { id: "rights", h: "6. Helping with requests", body: <p>HexaIQ gives the company tools to answer candidates&apos; requests (Data requests in the admin area exports or erases a candidate&apos;s data) and helps with other requests, impact assessments and regulator enquiries where reasonably needed.</p> },
      { id: "breach", h: "7. Personal data breaches", body: <p>HexaIQ tells the company without undue delay, and in any case within 48 hours of becoming aware, of a breach affecting its data, with the information it has, and keeps it updated so the company can meet its own reporting duties (including to the Data Protection Board of India within the time the law sets).</p> },
      { id: "end", h: "8. Deletion at the end", body: <p>When the service ends, the company can export its data during 30 days; HexaIQ then deletes it, except where the law requires keeping it (for example invoices). Proctoring images are always deleted after the retention period, whichever comes first.</p> },
      { id: "audit", h: "9. Audits", body: <p>HexaIQ makes available the information needed to show it meets this agreement, and allows a reasonable audit by the company or its auditor, once a year, with 30 days&apos; notice, at the company&apos;s cost, under confidentiality.</p> },
      { id: "transfers", h: "10. International transfers", body: <p>Some sub-processors process data outside India (see the sub-processors page). Transfers rely on the providers&apos; contractual safeguards and are made only to countries not restricted under Indian law; where the GDPR applies, on standard contractual clauses.</p> },
    ]} />
  );
}
