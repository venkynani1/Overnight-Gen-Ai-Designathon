"use client";
import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { api, ApiError, homeFor, loadMe } from "@/lib/api";
import { Shell } from "@/components/shell";
import { Alert, Button, Card, Field, inputCls } from "@/components/ui";

export default function Account() {
  const [cur, setCur] = useState(""); const [pw, setPw] = useState(""); const [pw2, setPw2] = useState("");
  const [busy, setBusy] = useState(false);
  const [ok, setOk] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const qc = useQueryClient(); const router = useRouter();
  const me = qc.getQueryData<any>(["me"]);
  const first = !!me?.user?.must_change_password;
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null); setOk(null);
    if (pw !== pw2) { setErr("The two new passwords do not match."); return; }
    setBusy(true);
    try {
      const r = await api("/auth/change-password", { body: { current_password: cur, new_password: pw } }); setOk(r.message); setCur(""); setPw(""); setPw2("");
      if (first) { const m = await loadMe(); qc.setQueryData(["me"], m); router.replace(homeFor(m.user.role)); }
    }
    catch (x) { setErr((x as ApiError).message); } finally { setBusy(false); }
  };
  return (
    <Shell roles={["ADMIN", "EVALUATOR", "SUPER_ADMIN", "CANDIDATE"]} title="Account">
      {first && <Alert tone="warn" className="mb-4 max-w-md" title="Choose your own password">You signed in with a temporary password from HexaIQ. Set your own password to continue; the temporary one stops working.</Alert>}
      <Card className="max-w-md p-6">
        <h2 className="text-lg font-semibold text-slate-50">Change password</h2>
        <p className="mt-1 text-sm text-slate-400">At least 8 characters, with upper- and lower-case letters and a number. Other devices will be signed out.</p>
        <form onSubmit={submit} className="mt-5 space-y-4">
          {ok && <Alert tone="ok">{ok}</Alert>}
          {err && <Alert tone="error">{err}</Alert>}
          <Field label={first ? "Temporary password" : "Current password"}><input className={inputCls} type="password" required value={cur} onChange={(e) => setCur(e.target.value)} autoComplete="current-password" /></Field>
          <Field label="New password"><input className={inputCls} type="password" required minLength={8} value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="new-password" /></Field>
          <Field label="Confirm new password"><input className={inputCls} type="password" required value={pw2} onChange={(e) => setPw2(e.target.value)} autoComplete="new-password" /></Field>
          <Button variant="primary" type="submit" busy={busy}>Change password</Button>
        </form>
      </Card>
    </Shell>
  );
}
