"use client";
import { Copy } from "lucide-react";
import { useState } from "react";
import { Alert, Button } from "./ui";

export function Credentials({ c, onDone }: { c: any; onDone?: () => void }) {
  const [copied, setCopied] = useState(false);
  const text = `HexaIQ sign-in: ${typeof window !== "undefined" ? window.location.origin : ""}/login\nEmail: ${c.email}\nTemporary password: ${c.temporary_password}`;
  return (
    <Alert tone="ok" title="Login created: share these details securely">
      <div className="mt-2 rounded-lg border border-emerald-500/30 bg-slate-900 p-3 font-mono text-xs text-slate-200" data-testid="credentials">
        <div>Email: <b>{c.email}</b></div><div>Temporary password: <b>{c.temporary_password}</b></div></div>
      <p className="mt-2 text-xs">This password is shown only once. The admin must choose their own password at first sign-in.
        {c.email_status === "SENT" ? " The details were also emailed to them." : c.email_status === "NOT_CONFIGURED" ? " Email is not configured, so nothing was emailed." : ""}</p>
      <div className="mt-2 flex gap-2">
        <Button size="sm" onClick={() => { navigator.clipboard?.writeText(text); setCopied(true); }}><Copy className="h-3.5 w-3.5" aria-hidden />{copied ? "Copied" : "Copy details"}</Button>
        {onDone && <Button size="sm" variant="primary" onClick={onDone}>Done</Button>}
      </div>
    </Alert>
  );
}

