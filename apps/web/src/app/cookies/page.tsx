import type { Metadata } from "next";
import { LegalPage } from "@/components/legal/legal-page";

export const metadata: Metadata = { title: "Cookie policy · HexaIQ" };

export default function Cookies() {
  return (
    <LegalPage title="Cookie policy" intro={<p>HexaIQ uses one cookie to keep you signed in, plus a second, short-lived one only while staff sign in with Google or Microsoft. We do not use advertising, analytics or tracking cookies, and we do not load third-party trackers, so there is nothing to opt in to.</p>} sections={[
      { id: "list", h: "The cookies we set", body: (
        <div className="overflow-x-auto"><table className="w-full border-collapse text-left text-[14.5px]">
          <thead><tr className="border-b border-[#d9dcec] [&>th]:text-[#11163a]"><th scope="col" className="py-2 pr-4">Name</th><th scope="col" className="py-2 pr-4">Purpose</th><th scope="col" className="py-2 pr-4">Type</th><th scope="col" className="py-2">Lasts</th></tr></thead>
          <tbody><tr className="border-b border-[#e8eaf4] align-top"><td className="py-2 pr-4 font-mono text-[13px]">fq_session</td><td className="py-2 pr-4">Keeps you signed in and protects your actions against cross-site requests. Secure and HTTP-only, so page scripts cannot read it.</td><td className="py-2 pr-4">Strictly necessary</td><td className="py-2">12 hours, or until you sign out</td></tr>
            <tr className="border-b border-[#e8eaf4] align-top"><td className="py-2 pr-4 font-mono text-[13px]">fq_sso_state</td><td className="py-2 pr-4">Only when company staff choose “Continue with Google/Microsoft”: a random value that proves the sign-in response belongs to the request you started.</td><td className="py-2 pr-4">Strictly necessary</td><td className="py-2">10 minutes, removed after sign-in</td></tr></tbody>
        </table></div>) },
      { id: "storage", h: "Other storage on your device", body: <p>HexaIQ does not store anything else in your browser. The code editor and the on-device proctoring models are served from HexaIQ itself, not from outside sites.</p> },
      { id: "control", h: "Your choices", body: <p>You can block or delete cookies in your browser settings, but you will not be able to sign in or take an assessment without them.</p> },
    ]} />
  );
}
