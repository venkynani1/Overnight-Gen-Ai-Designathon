import type { Metadata } from "next";
import { LegalPage } from "@/components/legal/legal-page";

export const metadata: Metadata = { title: "Sub-processors · HexaIQ" };
const ROWS = [
  ["Vercel Inc.", "Hosting of the website and API; isolated sandboxes that run candidate code", "United States (web), Singapore (API)", "All service data in transit; candidate code during test runs"],
  ["Supabase Inc.", "Database", "Singapore", "All stored service data"],
  ["AICredits (api.aicredits.in)", "Access to AI models for the coding assistant and the prompt evaluator", "Gateway location not published; the model providers it routes to may process in the United States", "Candidates' prompts and code; the problem statement for scoring. No names or email addresses."],
  ["Email provider (Gmail SMTP or Resend, as configured)", "Sending invitation and account emails", "United States", "Recipient name and email address, invitation link"],
];

export default function Subprocessors() {
  return (
    <LegalPage title="Sub-processors" intro={<p>Companies that HexaIQ uses to provide the service and that may process personal data. We give at least 30 days&apos; notice here before adding or replacing one. HexaIQ uses no advertising or analytics providers.</p>} sections={[
      { id: "list", h: "Current list", body: (
        <div className="overflow-x-auto"><table className="w-full border-collapse text-left text-[14px]">
          <thead><tr className="border-b border-[#d9dcec] [&>th]:py-2 [&>th]:pr-4 [&>th]:text-[#11163a]"><th scope="col">Company</th><th scope="col">What for</th><th scope="col">Where</th><th scope="col">Data involved</th></tr></thead>
          <tbody>{ROWS.map((r) => <tr key={r[0]} className="border-b border-[#e8eaf4] align-top [&>td]:py-2 [&>td]:pr-4">{r.map((c, i) => <td key={i} className={i === 0 ? "font-medium" : ""}>{c}</td>)}</tr>)}</tbody>
        </table></div>) },
      { id: "local", h: "Processed on the candidate's device", body: <p>Proctoring checks (face, phone and second-person detection) run in the candidate&apos;s browser with models served by HexaIQ itself. No outside service receives the camera feed.</p> },
    ]} />
  );
}
