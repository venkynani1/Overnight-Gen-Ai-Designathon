"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { AuthFrame } from "@/components/auth-frame";
import { Alert, Button, Field, inputCls } from "@/components/ui";

function Reset() {
  const token = useSearchParams().get("token") || "";
  const [pw, setPw] = useState(""); const [pw2, setPw2] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null);
    if (pw !== pw2) { setErr("The two passwords do not match."); return; }
    setBusy(true);
    try { const r = await api("/auth/reset-password", { body: { token, new_password: pw } }); setDone(r.message); }
    catch (x) { setErr((x as ApiError).message); } finally { setBusy(false); }
  };
  if (!token) return <AuthFrame title="Reset link missing"><Alert tone="error">Open the link from your email, or <Link className="underline" href="/forgot-password">request a new one</Link>.</Alert></AuthFrame>;
  return (
    <AuthFrame title="Choose a new password" sub="At least 8 characters, with upper- and lower-case letters and a number.">
      {done ? <><Alert tone="ok">{done}</Alert><Link href="/login" className="mt-4 inline-block text-sm font-medium text-teal-300 underline">Go to sign in</Link></> : (
        <form onSubmit={submit} className="space-y-4">
          {err && <Alert tone="error">{err}</Alert>}
          <Field label="New password"><input className={inputCls} type="password" required minLength={8} value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="new-password" /></Field>
          <Field label="Confirm new password"><input className={inputCls} type="password" required value={pw2} onChange={(e) => setPw2(e.target.value)} autoComplete="new-password" /></Field>
          <Button variant="primary" type="submit" busy={busy} className="h-11 w-full">Update password</Button>
        </form>)}
    </AuthFrame>
  );
}
export default function Page() { return <Suspense><Reset /></Suspense>; }
