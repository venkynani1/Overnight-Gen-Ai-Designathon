"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { useMe } from "@/components/shell";
import { Alert, Button, Card, ModeBadge, Spinner } from "@/components/ui";

export default function Preflight() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  useMe(["CANDIDATE"]);
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["session", id], queryFn: () => api(`/sessions/${id}`) });
  const [agree, setAgree] = useState(false);
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const s = q.data;
  useEffect(() => { if (s && s.status !== "READY") router.replace(s.status === "ACTIVE" || s.status === "TRANSITIONING" ? `/session/${id}` : `/session/${id}/result`); }, [s, id, router]);
  if (!s) return q.error ? <Alert tone="error" className="m-6">{(q.error as Error).message}</Alert> : <Spinner />;
  const start = async () => {
    setBusy(true); setErr(null);
    try {
      if (s.proctoring?.enabled && s.proctoring.fullscreen) { try { await document.documentElement.requestFullscreen(); } catch { /* the workspace will prompt again */ } }
      const r = await api(`/sessions/${id}/start`, { body: { consent } }); qc.setQueryData(["session", id], r); router.replace(`/session/${id}`); }
    catch (e) { setErr((e as ApiError).message); setBusy(false); }
  };
  const Row = ({ k, children }: { k: string; children: React.ReactNode }) => <div className="grid grid-cols-3 gap-3 border-t border-slate-100 py-2.5 text-sm"><dt className="font-medium text-slate-700">{k}</dt><dd className="col-span-2 text-slate-800">{children}</dd></div>;
  return (
    <div className="mx-auto max-w-3xl px-4 py-8">
      <div className="mb-1 flex flex-wrap items-center gap-2"><h1 className="text-xl font-semibold">{s.title}</h1><ModeBadge mode={s.mode} /></div>
      <p className="mb-4 text-sm text-slate-600">{s.challenge.title} · Python · {Math.round(s.time_limit_s / 60)} minutes. Read this before you start; the timer begins when you press Start.</p>
      <Card className="px-5 py-2">
        <dl>
          <Row k="How it works"><b>Build:</b> direct the AI assistant to write <code>solve(payload)</code>, review each proposal as a diff, apply it, run the tests and refine your requests until a submission check passes every build test. <b>Debug:</b> a defect is then introduced; find it, repair it and resubmit.</Row>
          <Row k="Score (100)">Prompt Quality 40 · Prompt Improvement 10 · Test Cases 30 · Debug Test Cases 20. Token usage, focus changes and reflections are shown to evaluators as separate information and never change the score.</Row>
          <Row k="AI credits">You start with 100% of your AI credits. Each request consumes credits according to its size, including context that is sent again. Credits are held when you send a request and settled when the answer arrives. At 0% you can still edit and run tests.</Row>
          <Row k="AI use">The assistant is allowed in {Object.entries(s.challenge.ai_policy || {}).filter(([, v]) => v).map(([k]) => k).join(" and ")}. Using it is expected and is not penalised. It does not know the hidden tests.{s.mode === "REPLAY" && <b> This session uses a scripted replay assistant, not a live model.</b>}</Row>
          <Row k="Tests">“Run public tests” shows full detail for public tests. “Check submission” runs the official suite and shows only how many hidden tests pass ({s.quotas.checks.limit} checks, {s.quotas.public_runs.limit} public runs).</Row>
          <Row k="Time and saving">The server keeps the time; reloading does not reset it. Code is saved automatically. {s.policy.expiry}</Row>
          <Row k="What is recorded">{s.policy.recorded} Kept for {s.policy.retention_days} days; visible to this organisation’s administrators and evaluators.</Row>
        </dl>
      </Card>
      {s.proctoring?.enabled && (
        <Card className="mt-4 border-sky-200 bg-sky-50 px-5 py-4 text-sm text-sky-950">
          <h2 className="font-semibold">This assessment is monitored</h2>
          <ul className="mt-2 list-disc space-y-1 pl-5">
            {s.proctoring.tab_switch && <li>Leaving this browser tab or window is detected and counted.</li>}
            {s.proctoring.fullscreen && <li>You must stay in full-screen mode; leaving it is counted.</li>}
            {s.proctoring.paste && <li>Large pastes are counted. Only their size is recorded, never the content.</li>}
            <li>You have {s.proctoring.max_warnings} warning(s). After that {s.proctoring.policy === "auto_submit" ? "your work is submitted automatically" : "your session is flagged for the evaluator"}.</li>
            <li>No webcam, microphone or screen recording is used. These signals are review evidence and do not change your score.</li>
          </ul>
          <label className="mt-3 flex items-start gap-2 font-medium"><input type="checkbox" className="mt-1" checked={consent} onChange={(e) => setConsent(e.target.checked)} />I consent to this monitoring for the duration of the assessment.</label>
        </Card>
      )}
      {s.deadline_to_start && <p className="mt-3 text-sm text-slate-600">Start before {new Date(s.deadline_to_start).toLocaleString()}.</p>}
      {err && <Alert tone="error" className="mt-4">{err}</Alert>}
      <label className="mt-4 flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1" checked={agree} onChange={(e) => setAgree(e.target.checked)} />I have read the rules, the budget definition and what is recorded.</label>
      <div className="mt-4"><Button variant="primary" disabled={!agree || (s.proctoring?.enabled && !consent)} reason={!agree ? "Confirm that you have read the rules first" : "Monitoring consent is required for this assessment"} busy={busy} onClick={start}>Start assessment</Button></div>
    </div>
  );
}
