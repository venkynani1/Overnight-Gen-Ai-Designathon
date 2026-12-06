import type { Metadata } from "next";
import Link from "next/link";
import { LegalPage } from "@/components/legal/legal-page";
import { BUSINESS } from "@/lib/business";

export const metadata: Metadata = { title: "Terms of service · HexaIQ" };
const UL = ({ children }: { children: React.ReactNode }) => <ul className="list-disc space-y-1.5 pl-5">{children}</ul>;

export default function Terms() {
  return (
    <LegalPage title="Terms of service" intro={<p>These terms apply to everyone who uses HexaIQ: companies that run assessments (and their staff) and candidates who take them. A company may also have a separate written agreement with us; where it differs, that agreement applies. By signing in or opening an assessment link you accept these terms and our <Link className="text-[#3346c8] underline" href="/privacy">privacy policy</Link>.</p>} sections={[
      { id: "service", h: "The service", body: <p>HexaIQ lets companies create coding assessments, invite candidates, and review scores with the evidence behind them. Candidates build a solution by prompting an AI assistant, then repair a bug by hand. The service is operated by {BUSINESS.operator}.</p> },
      { id: "companies", h: "Companies and their staff", body: <UL>
        <li>Keep sign-in details safe and use accounts only for your own company&apos;s hiring.</li>
        <li>Invite only people you have a lawful reason to assess, and tell them how results will be used.</li>
        <li>Turn on proctoring only where it is proportionate. Candidates are shown what is monitored and must agree before starting.</li>
        <li>Use scores as one input to a decision made by people. Review evidence before relying on a prompt mark; marks produced automatically are labelled as needing review.</li>
        <li>You own the problems you create and the results of your assessments. You give us permission to host and process them to provide the service, under our <Link className="text-[#3346c8] underline" href="/dpa">data processing agreement</Link>.</li>
      </UL> },
      { id: "candidates", h: "Candidates", body: <UL>
        <li>Do the assessment yourself, in one sitting, and do not share your link or the problem.</li>
        <li>Only the built-in assistant may help you during the build stage; it is switched off for the debug round.</li>
        <li>Taking an assessment is free for candidates. You will never be asked to pay.</li>
      </UL> },
      { id: "use", h: "Acceptable use", body: <p>Do not try to break into the sandbox, attack or overload the service, extract other people&apos;s data, get around proctoring, or use the AI assistant to produce unlawful or harmful content. We may suspend access that breaks these rules.</p> },
      { id: "fees", h: "Fees, billing and refunds", body: <>
        <p>Companies pay according to the plan agreed with them, which is shown on their Plan &amp; billing page: per candidate attempt, by AI usage plus a stated margin, or both. The page also shows any free attempts, monthly minimum, attempt cap, GST rate and payment terms. There are no other charges: every amount appears as a line on the monthly invoice, and GST is added at the stated rate.</p>
        <UL>
          <li>An attempt is billable when a candidate starts an assessment that uses the live AI assistant. Guided demos, the scripted demo assistant and sample data are free.</li>
          <li>Invoices are issued monthly and are due within the payment terms on the invoice.</li>
          <li>If an attempt could not be completed because of a fault on our side (for example the service was unavailable), tell us within 30 days of the invoice and we will credit or refund that attempt.</li>
          <li>Attempts that were started and worked as intended are not refundable. You can stop using the service at any time; you pay only for attempts already started.</li>
        </UL>
      </> },
      { id: "ai", h: "AI output", body: <p>AI-generated code and AI evaluations can be wrong. Test results are computed by running code; prompt marks are an evaluator&apos;s judgement against a published rubric and can be adjusted by a reviewer with a recorded reason.</p> },
      { id: "availability", h: "Availability and changes", body: <p>We aim for 99.5% monthly availability, with service credits if we miss it, as set out in <Link className="text-[#3346c8] underline" href="/sla">service levels</Link>; live figures are on the <Link className="text-[#3346c8] underline" href="/status">status page</Link>. Beyond that we do not promise uninterrupted service. We may improve or change features; we will not change an assessment a candidate is already taking.</p> },
      { id: "liability", h: "Liability", body: <p>To the extent the law allows, HexaIQ is provided as is, we are not liable for indirect or consequential losses or for hiring decisions made using the service, and our total liability to a company is limited to the fees it paid in the three months before the claim. Nothing here limits liability that cannot be limited by law.</p> },
      { id: "ending", h: "Suspension and ending", body: <p>A company can stop using HexaIQ at any time. We may suspend a company that does not pay or that breaks these terms, after notice where possible. Suspended staff cannot sign in and new attempts cannot start; data is handled as described in the privacy policy.</p> },
      { id: "law", h: "Governing law", body: <p>These terms are governed by the laws of {BUSINESS.jurisdiction}. We will try to resolve any dispute informally first; please contact us.</p> },
    ]} />
  );
}
