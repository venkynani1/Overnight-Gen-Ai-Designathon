import type { Metadata } from "next";
import Link from "next/link";
import { LegalPage } from "@/components/legal/legal-page";
import { BUSINESS } from "@/lib/business";

export const metadata: Metadata = { title: "Privacy policy · HexaIQ" };
const UL = ({ children }: { children: React.ReactNode }) => <ul className="list-disc space-y-1.5 pl-5">{children}</ul>;

export default function Privacy() {
  return (
    <LegalPage title="Privacy policy" intro={<>
      <p>HexaIQ is a platform that companies use to assess software developers: candidates build a solution by directing an AI assistant, then fix a bug by hand. This policy explains what personal data HexaIQ handles, why, who it is shared with and how long it is kept.</p>
      <p className="mt-3"><b>Who is responsible.</b> When a company invites you to an assessment, that company decides why your data is used and how your results inform its hiring decision. HexaIQ processes the assessment data on the company&apos;s behalf. For the accounts of company staff, and for billing, {BUSINESS.operator} is responsible.</p>
    </>} sections={[
      { id: "collect", h: "What we collect", body: <>
        <p><b>If you are a candidate</b></p>
        <UL>
          <li>Your name and email address, provided by the company that invited you.</li>
          <li>What you do in the assessment: the prompts you send, the code the assistant writes, every code version, test runs and results, your chosen programming language, timings, and workspace events such as leaving the tab, large pastes and restoring code. The contents of your clipboard are never read.</li>
          <li>Your scores, how each mark was reached, and any reviewer notes or adjustments.</li>
          <li><b>Only when the company turns on proctoring and you agree on the consent screen:</b> whether the tab and full screen stay in use; camera and microphone presence checks, which run on your own device; still camera images taken from time to time or when a possible issue is detected (for example a second person or a phone in view); and, if identity confirmation is on, one photo and the name you type at the start. Video and audio are never recorded.</li>
        </UL>
        <p><b>If you are company staff</b>: your name, work email, role, a protected (hashed) password, sign-in sessions, a log of the changes you make (the action and the record, not what you typed), and for billing the company&apos;s name, contact, address, GSTIN and invoices. If you sign in with Google or Microsoft, we receive only your email address from them.</p>
        <p><b>If you contact us</b> through the contact form or in-app support: your name, email, company, optional phone number and team size, and your message, used only to reply and, for sales enquiries, to set up your company account.</p>
        <p><b>Technical data</b>: one sign-in cookie (see the <Link className="text-[#3346c8] underline" href="/cookies">cookie policy</Link>). To limit sign-in abuse we keep a short-lived counter keyed by a one-way hash of your IP address; the address itself is not stored by HexaIQ. Our hosting provider keeps standard request logs.</p>
        <p>We do not use advertising, analytics or tracking tools, and we do not collect data we do not need for the purposes below.</p>
      </> },
      { id: "why", h: "Why we use it", body: <UL>
        <li>To run the assessment: show the problem, generate code from your prompts, run tests in an isolated sandbox and plant the debug-round bug.</li>
        <li>To score it: tests are scored automatically; prompt marks come from an AI evaluator against a published rubric and can be checked and adjusted by a person.</li>
        <li>To support a fair assessment where the company asked for proctoring, with your consent.</li>
        <li>To keep accounts secure, send invitation emails, bill companies, and meet legal obligations.</li>
      </UL> },
      { id: "ai", h: "AI processing and decisions", body: <>
        <p>Your prompts and code are sent to an AI model, through our AI provider AICredits, to write code for you and to evaluate your prompts. The assistant sees only your prompts and code, not your name or email. Please do not put personal information in prompts.</p>
        <p>HexaIQ produces scores and evidence. It does not decide whether you are hired: that decision is made by people at the company that invited you, who can review every mark and the evidence behind it.</p>
      </> },
      { id: "share", h: "Who we share it with", body: <>
        <p>We do not sell personal data. We share it only with:</p>
        <UL>
          <li>The company that invited you, which sees your results, prompts, code, events and, if proctoring was on, the stills and identity photo.</li>
          <li>Service providers that run HexaIQ for us, listed on the <Link className="text-[#3346c8] underline" href="/subprocessors">sub-processors page</Link>: Vercel (hosting and the isolated code sandbox), Supabase (database, Singapore region), AICredits and the AI model providers it connects to (code generation and evaluation), and our email provider (invitations).</li>
          <li>Other tools the company connects, such as its applicant-tracking system through a webhook, or people it gives a read-only scorecard link to. These show results, not your email, prompts, code or images (a webhook includes your name and email so the company can match you).</li>
          <li>Authorities, where the law requires it.</li>
        </UL>
        <p>Some of these providers process data outside India, including in Singapore and the United States, under their own security and contractual safeguards.</p>
      </> },
      { id: "keep", h: "How long we keep it", body: <UL>
        <li>Proctoring still images and identity photos are deleted automatically 90 days after an attempt ends (or the shorter period the company sets).</li>
        <li>Other assessment records are kept while the company keeps the assessment, so it can review and compare results. A company can erase everything it holds about a candidate at any time, for example when the candidate asks.</li>
        <li>Expired sign-in sessions are removed automatically. Billing records are kept as long as tax law requires.</li>
        <li>Contact-form messages are kept while we handle them and for up to two years after, unless you ask us to delete them sooner.</li>
      </UL> },
      { id: "rights", h: "Your rights", body: <>
        <p>Depending on where you live (for example under India&apos;s Digital Personal Data Protection Act, 2023, or the GDPR), you can ask to see, correct or delete your personal data, withdraw consent you gave, and raise a complaint. If you withdraw consent during a proctored assessment (for example by turning the camera off), the company is told and, depending on its settings, the attempt is flagged or submitted.</p>
        <p>As a candidate, contact the company that invited you first; it controls your assessment data and can download or erase it for you in HexaIQ. You can also contact us using the details below. You may also complain to the data protection authority where you live.</p>
        <p>Every invitation email has an unsubscribe link. Unsubscribing stops invitation emails from all companies on HexaIQ.</p>
      </> },
      { id: "security", h: "Security", body: <p>Data is encrypted in transit. Passwords are stored only as strong one-way hashes. Sign-in uses a secure, HTTP-only cookie with protection against cross-site requests. Candidate code runs in a fresh, isolated sandbox with no network access. Access to assessment data is limited to the company that owns it.</p> },
      { id: "children", h: "Children", body: <p>HexaIQ is for adults taking part in recruitment. It is not meant for anyone under 18.</p> },
      { id: "changes", h: "Changes to this policy", body: <p>We will update this page when our practices change and show the date at the top. Significant changes will be announced to company administrators.</p> },
    ]} />
  );
}
