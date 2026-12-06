import type { Metadata } from "next";
import Link from "next/link";
import { LegalPage } from "@/components/legal/legal-page";

export const metadata: Metadata = { title: "Service levels · HexaIQ" };
const UL = ({ children }: { children: React.ReactNode }) => <ul className="list-disc space-y-1.5 pl-5">{children}</ul>;

export default function Sla() {
  return (
    <LegalPage title="Service levels" intro={<p>What companies on a paid plan can expect from HexaIQ. Live figures are on the <Link className="text-[#3346c8] underline" href="/status">status page</Link>.</p>} sections={[
      { id: "uptime", h: "Availability target", body: <>
        <p>We aim for <b>99.5% monthly availability</b> of the website, database and code runner, measured by the checks shown on the status page. Planned maintenance is announced at least 48 hours ahead and scheduled outside 09:00–19:00 India time.</p>
        <p>If availability in a month falls below the target, a company that reports it within 30 days receives a credit on its next invoice:</p>
        <UL><li>below 99.5%: 10% of that month&apos;s fees;</li><li>below 99.0%: 25%;</li><li>below 95.0%: 50%.</li></UL>
        <p>Credits are the only remedy for missed availability and cannot exceed the month&apos;s fees.</p>
      </> },
      { id: "attempts", h: "Attempts affected by an outage", body: <p>An attempt that could not be completed because of a fault on our side is not billed, and the candidate can be invited again at no charge. A candidate&apos;s timer does not run while the assessment cannot start.</p> },
      { id: "support", h: "Support response times", body: <UL>
        <li>Service unavailable for everyone: first response within 2 business hours.</li>
        <li>A feature not working for some users: within 1 business day.</li>
        <li>Questions and requests: within 2 business days.</li>
        <li>Business hours: Monday to Friday, 09:00–18:00 India time, except public holidays.</li>
      </UL> },
      { id: "exclusions", h: "Not covered", body: <p>Problems caused by a company&apos;s or candidate&apos;s own network, browser or devices; suspension for non-payment or misuse; and outages of third-party AI or email providers, which are shown as degraded on the status page while assessments keep running where possible.</p> },
    ]} />
  );
}
