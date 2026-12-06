"use client";
/* Unsubscribe from assessment invitation emails. The link in every invitation carries a signed token; nothing is
   changed until the person confirms, so a mail scanner opening the link does not unsubscribe anyone. */
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Logo } from "@/components/brand";
import { LegalLinks } from "@/components/legal/legal-page";
import { api, ApiError } from "@/lib/api";

function OptOut() {
  const q = useSearchParams();
  const e = q.get("e") || "", t = q.get("t") || "";
  const [state, setState] = useState<{ done?: boolean; email?: string; unsubscribed?: boolean; err?: string; busy?: boolean }>({});
  const go = async (subscribe: boolean) => {
    setState((s) => ({ ...s, busy: true, err: undefined }));
    try { const r = await api("/email/opt-out", { body: { e, t, subscribe } }); setState({ done: true, email: r.email, unsubscribed: r.unsubscribed }); }
    catch (x) { setState({ err: (x as ApiError).message }); }
  };
  return (
    <div className="min-h-full bg-[#f6f7fb] text-[#1d2340]">
      <main id="main" className="mx-auto max-w-lg px-5 py-16">
        <Link href="/"><Logo size="sm" /></Link>
        <h1 className="mt-8 text-2xl font-semibold text-[#11163a]">Assessment invitation emails</h1>
        {!e || !t ? <p className="mt-4">This link is incomplete. Use the unsubscribe link from the bottom of an invitation email.</p>
          : state.done ? (
            <div role="status" className="mt-4 space-y-3">
              <p>{state.unsubscribed ? <>Done. <b>{state.email}</b> will not receive assessment invitation emails from companies on HexaIQ.</> : <>You are subscribed again: <b>{state.email}</b> can receive invitation emails.</>}</p>
              <p className="text-sm text-[#4a5280]">Any assessment link you already have keeps working. A company can still share a link with you another way.</p>
              {state.unsubscribed && <button className="rounded-md border border-[#c9cee6] bg-white px-4 py-2 text-sm font-medium hover:bg-[#eef0f8] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#3346c8]" onClick={() => go(true)}>Undo, keep sending me invitations</button>}
            </div>)
          : (
            <div className="mt-4 space-y-4">
              <p>Stop receiving emails that invite you to coding assessments on HexaIQ, from every company that uses it.</p>
              {state.err && <p role="alert" className="rounded-md bg-[#fde8eb] p-3 text-sm text-[#9b1c2e]">{state.err}</p>}
              <button disabled={state.busy} className="rounded-md bg-[#2440f2] px-5 py-2.5 text-sm font-medium text-white hover:bg-[#3346c8] disabled:opacity-60 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#2440f2]" onClick={() => go(false)}>Unsubscribe</button>
            </div>)}
        <LegalLinks className="mt-12 text-sm text-[#3346c8]" />
      </main>
    </div>
  );
}

export default function Page() { return <Suspense><OptOut /></Suspense>; }
