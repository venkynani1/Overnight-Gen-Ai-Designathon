"use client";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, ApiError, when } from "@/lib/api";
import { Shell } from "@/components/shell";
import { Alert, Badge, Button, Card, Dialog, Field, Spinner, inputCls, toast } from "@/components/ui";

export default function PrivacyRequests() {
  const q = useQuery({ queryKey: ["data-requests"], queryFn: () => api<any[]>("/admin/privacy/requests") });
  const [email, setEmail] = useState(""); const [note, setNote] = useState("");
  const [err, setErr] = useState<string | null>(null); const [busy, setBusy] = useState<string | null>(null); const [confirm, setConfirm] = useState(false);
  const go = async (kind: "export" | "erase") => {
    setBusy(kind); setErr(null); setConfirm(false);
    try {
      const r = await api("/admin/privacy/requests", { body: { email, kind, note } });
      if (kind === "export" && r.data?.candidate) {
        const url = URL.createObjectURL(new Blob([JSON.stringify(r.data, null, 2)], { type: "application/json" }));
        const a = document.createElement("a"); a.href = url; a.download = `hexaiq-data-${email.split("@")[0]}.json`; a.click(); URL.revokeObjectURL(url);
      }
      toast(r.status === "NO_DATA" ? "No data is held for that address in your company." : kind === "export" ? "Data file downloaded." : `Erased: ${r.result.attempts_deleted} attempt(s).`);
      setEmail(""); setNote(""); q.refetch();
    } catch (e) { setErr((e as ApiError).message); } finally { setBusy(null); }
  };
  const valid = /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email);
  return (
    <Shell roles={["ADMIN"]} title="Candidate data requests">
      <Card className="mb-4 max-w-4xl p-4 text-sm text-slate-300">
        <h2 className="font-semibold text-slate-50">What a data request is</h2>
        <p className="mt-1">Under India&apos;s Digital Personal Data Protection Act 2023 (and the GDPR for candidates in Europe), a person can ask a company for a copy of the personal data it holds about them, or ask for it to be erased. Candidates usually ask by email to HR or your privacy contact. This page is where you act on such a request for HexaIQ data.</p>
        <ul className="mt-2 list-disc space-y-1 pl-5 text-slate-400">
          <li><b className="text-slate-200">Download their data</b> gives you one file with what HexaIQ holds about that candidate in your company: each attempt, every prompt they wrote, every version of their code, their scores with the reasons, and your hiring decision. Photos are not in the file; it lists how many are held, and you can show them on request. Send the file to the candidate.</li>
          <li><b className="text-slate-200">Erase their data</b> permanently deletes their attempts, photos, ID images and scores in your company. It cannot be undone, and their results disappear from your reports.</li>
          <li>Every request is written to the log on the right (who, when, what), which is your record that the request was handled. Other companies&apos; data is never touched.</li>
          <li>Separately from requests, photos and identity data are deleted automatically after your retention period.</li>
        </ul>
      </Card>
      <div className="grid gap-4 lg:grid-cols-[1fr_1.2fr]">
        <Card className="p-5">
          <h2 className="font-semibold text-slate-50">Handle a request</h2>
          <p className="mt-1 text-sm text-slate-400">When a candidate asks for a copy of their data or for it to be deleted, enter their email. Only your company&apos;s records are affected.</p>
          <div className="mt-4 space-y-3">
            <Field label="Candidate email"><input className={inputCls} type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="candidate@example.com" /></Field>
            <Field label="Note (optional)" hint="For example how and when the request arrived."><input className={inputCls} value={note} maxLength={1000} onChange={(e) => setNote(e.target.value)} /></Field>
            {err && <Alert tone="error">{err}</Alert>}
            <div className="flex flex-wrap gap-2"><Button variant="primary" disabled={!valid} reason="Enter an email address" busy={busy === "export"} onClick={() => go("export")}>Download their data</Button>
              <Button variant="danger" disabled={!valid} reason="Enter an email address" busy={busy === "erase"} onClick={() => setConfirm(true)}>Erase their data</Button></div>
          </div>
        </Card>
        <Card className="overflow-x-auto">
          <div className="border-b px-4 py-3 text-sm font-semibold text-slate-50">Request log</div>
          {!q.data ? <Spinner /> : q.data.length === 0 ? <p className="p-4 text-sm text-slate-400">No requests yet.</p> : (
            <table className="w-full text-sm"><thead><tr className="border-b text-left"><th className="p-2.5">When</th><th>Candidate</th><th>Request</th><th>Outcome</th><th className="pr-2.5">By</th></tr></thead>
              <tbody>{q.data.map((r) => (
                <tr key={r.id} className="border-b border-slate-900 align-top"><td className="p-2.5 text-xs">{when(r.at)}</td><td>{r.email}</td><td>{r.kind === "ERASE" ? "Erase" : "Copy"}</td>
                  <td><Badge tone={r.status === "DONE" ? "teal" : "slate"}>{r.status === "DONE" ? (r.kind === "ERASE" ? `${r.result.attempts_deleted} attempt(s) erased` : `${r.result.attempts} attempt(s)`) : "no data held"}</Badge>{r.note && <div className="mt-1 text-xs text-slate-400">{r.note}</div>}</td>
                  <td className="pr-2.5 text-xs">{r.by}</td></tr>))}</tbody></table>)}
        </Card>
      </div>
      <Dialog open={confirm} onClose={() => setConfirm(false)} title="Erase this candidate's data?">
        <p className="text-sm text-slate-300">Every attempt by <b>{email}</b> in your company is deleted for good: prompts, code, test runs, scores, events, camera stills and invitations. Their sign-in is removed too unless another company also invited them. This cannot be undone.</p>
        <div className="mt-4 flex justify-end gap-2"><Button onClick={() => setConfirm(false)}>Cancel</Button><Button variant="danger" onClick={() => go("erase")}>Erase permanently</Button></div>
      </Dialog>
    </Shell>
  );
}
