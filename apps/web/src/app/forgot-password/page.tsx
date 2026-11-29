"use client";
import { useState } from "react";
import { api, ApiError } from "@/lib/api";
import { AuthFrame } from "@/components/auth-frame";
import { Alert, Button, Field, inputCls } from "@/components/ui";

export default function Forgot() {
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr(null);
    try { const r = await api("/auth/forgot-password", { body: { email } }); setMsg(r.message); }
    catch (x) { setErr((x as ApiError).message); } finally { setBusy(false); }
  };
  return (
    <AuthFrame title="Forgot your password?" sub="Enter your account email and we'll send you a link to choose a new one.">
      {msg ? <Alert tone="ok">{msg}</Alert> : (
        <form onSubmit={submit} className="space-y-4">
          {err && <Alert tone="error">{err}</Alert>}
          <Field label="Email"><input className={inputCls} type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" /></Field>
          <Button variant="primary" type="submit" busy={busy} className="h-11 w-full">Send reset link</Button>
        </form>)}
      <p className="mt-4 text-xs text-slate-500">Candidates don't need a password: use the link in your invitation email.</p>
    </AuthFrame>
  );
}
