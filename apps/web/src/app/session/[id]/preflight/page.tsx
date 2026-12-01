"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { useMe } from "@/components/shell";
import { Alert, Button, Card, inputCls, ModeBadge, Spinner } from "@/components/ui";
import { ProctorSetup } from "@/components/proctor-setup";
import { langLabel } from "@/lib/langs";

export default function Preflight() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  useMe(["CANDIDATE"]);
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["session", id], queryFn: () => api(`/sessions/${id}`) });
  const [agree, setAgree] = useState(false);
  const [consent, setConsent] = useState(false);
  const [lang, setLang] = useState("");
  const [media, setMedia] = useState<"idle" | "ok" | "denied">("idle");
  const [photo, setPhoto] = useState(""); const [fullName, setFullName] = useState("");
  const [setupDone, setSetupDone] = useState(false);
  const videoRef = useRef<HTMLVideoElement>(null); const streamRef = useRef<MediaStream | null>(null);
  useEffect(() => () => streamRef.current?.getTracks().forEach((t) => t.stop()), []);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const s = q.data;
  useEffect(() => { if (s && s.status !== "READY") router.replace(s.status === "ACTIVE" || s.status === "TRANSITIONING" ? `/session/${id}` : `/session/${id}/result`); }, [s, id, router]);
  const p = s?.proctoring;
  const needsMedia = !!(p?.enabled && (p.webcam || p.microphone || p.identity));
  const enableMedia = async () => {   // only ever called from the candidate's own click, after the disclosure above it
    try {
      const st = await navigator.mediaDevices.getUserMedia({ video: !!(p.webcam || p.identity), audio: !!p.microphone });
      streamRef.current = st; setMedia("ok");
      if (videoRef.current) { videoRef.current.srcObject = st; videoRef.current.play().catch(() => {}); }
    } catch { setMedia("denied"); }
  };
  const takePhoto = () => {
    const v = videoRef.current; if (!v || !v.videoWidth) return;
    const c = document.createElement("canvas"); c.width = 320; c.height = Math.round((320 * v.videoHeight) / v.videoWidth);
    c.getContext("2d")!.drawImage(v, 0, 0, c.width, c.height); setPhoto(c.toDataURL("image/jpeg", 0.7));
  };
  if (!s) return q.error ? <Alert tone="error" className="m-6">{(q.error as Error).message}</Alert> : <Spinner />;
  const start = async () => {
    setBusy(true); setErr(null);
    try {
      if (s.proctoring?.enabled && s.proctoring.fullscreen) { try { await document.documentElement.requestFullscreen(); } catch { /* the workspace will prompt again */ } }
      const r = await api(`/sessions/${id}/start`, { body: { consent, language: lang || s.languages[0], identity_name: fullName || null, identity_photo: photo || null } }); qc.setQueryData(["session", id], r); router.replace(`/session/${id}`); }
    catch (e) { setErr((e as ApiError).message); setBusy(false); }
  };
  const Row = ({ k, children }: { k: string; children: React.ReactNode }) => <div className="grid grid-cols-3 gap-3 border-t border-slate-100 py-2.5 text-sm"><dt className="font-medium text-slate-700">{k}</dt><dd className="col-span-2 text-slate-800">{children}</dd></div>;
  return (
    <div className="mx-auto max-w-3xl px-4 py-8">
      <div className="mb-1 flex flex-wrap items-center gap-2"><h1 className="text-xl font-semibold">{s.title}</h1><ModeBadge mode={s.mode} /></div>
      <p className="mb-4 text-sm text-slate-600">{s.challenge.title} · {s.languages.length > 1 ? `${s.languages.length} languages` : langLabel(s.languages[0])} · {Math.round(s.time_limit_s / 60)} minutes. Read this before you start; the timer begins when you press Start.</p>
      <Card className="px-5 py-2">
        <dl>
          <Row k="How it works"><b>Build:</b> direct the AI assistant to write <code>solve(payload)</code>, review each proposal as a diff, apply it, run the tests and refine your requests until a submission check passes every build test. <b>Debug:</b> a defect is then introduced; find it, repair it and resubmit.</Row>
          <Row k="Score (100)">Prompt Quality 40 · Prompt Improvement 10 · Test Cases 30 · Debug Test Cases 20. Token usage, focus changes and reflections are shown to evaluators as separate information and never change the score.</Row>
          <Row k="Prompts">You have <b>{s.prompts.limit} prompts</b>. Each request you send to the assistant uses one, whatever its length. Running tests, applying a suggestion and saving the verification note use none. When they run out you can still apply a finished suggestion, run tests and submit.</Row>
          <Row k="BUILD stage">The code editor is read-only. You type prompts, review what the assistant proposes and press Apply. Pasting into the prompt box is switched off.</Row>
          <Row k="DEBUG stage">The assistant is off. The platform introduces a defect into your passing solution and you repair it by hand. The clock is paused while the defect is prepared.</Row>
          <Row k="AI use">The assistant is allowed in {Object.entries(s.challenge.ai_policy || {}).filter(([, v]) => v).map(([k]) => k).join(" and ")}. Using it is expected and is not penalised. <b>The assistant cannot see the problem statement or any test</b>: explain the rules, inputs, edge cases and expected output in your own prompts. How well you do that is what Prompt Quality measures.{s.mode === "REPLAY" && <b> This session uses a scripted replay assistant, not a live model.</b>}</Row>
          <Row k="Tests">“Run Tests” shows full detail for public tests. “Submit BUILD” runs every official test and shows only how many hidden tests pass. If all pass, DEBUG starts automatically; “Finish Assessment” ends the attempt. You can run tests as often as you need within the time limit.</Row>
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
            <li>You have {s.proctoring.max_warnings ?? 3} warning{(s.proctoring.max_warnings ?? 3) === 1 ? "" : "s"}. After that {s.proctoring.policy === "auto_submit" ? "your work is submitted automatically" : "your session is flagged for the evaluator"}.</li>
            {s.proctoring.webcam && <li>Your camera must stay on. A still photo is taken about once a minute and whenever a possible issue is detected: no face, another person, a mobile phone, or looking away for a long time. Turning the camera off is counted.</li>}
            {s.proctoring.webcam && <li>Phone use, another person in view and leaving the camera count as warnings. Looking away is noted for the evaluator only.</li>}
            {s.proctoring.microphone && <li>Your microphone must stay on. It is checked for sustained talking, which is noted for the evaluator; no audio is recorded or uploaded.</li>}
            {s.proctoring.identity && <li>A selfie and your typed full name are stored for the evaluator to confirm your identity (kept {s.policy.retention_days} days).</li>}
            <li>There is no screen recording. Face and phone detection run on your own device; only the still photos and the signals are sent. These are review evidence and do not change your score.</li>
          </ul>
          <label className="mt-3 flex items-start gap-2 font-medium"><input type="checkbox" className="mt-1" checked={consent} onChange={(e) => { setConsent(e.target.checked); if (!e.target.checked) { streamRef.current?.getTracks().forEach((t) => t.stop()); setMedia("idle"); setPhoto(""); } }} />I consent to this monitoring for the duration of the assessment.</label>
          {needsMedia && consent && (
            <div className="mt-3 rounded-md border border-sky-200 bg-white p-3 text-slate-800">
              {media !== "ok" && <Button size="sm" variant="primary" onClick={enableMedia}>Allow {[(p.webcam || p.identity) && "camera", p.microphone && "microphone"].filter(Boolean).join(" and ")}</Button>}
              {media === "denied" && <p className="mt-2 text-sm text-red-700">Access was blocked. Allow it in your browser's site settings, then press the button again. You cannot start without it.</p>}
              {media === "ok" && streamRef.current && (
                <>
                  {p.identity && <input className={inputCls + " max-w-sm"} placeholder="Your full name" aria-label="Your full name" value={fullName} onChange={(e) => setFullName(e.target.value)} />}
                  <ProctorSetup stream={streamRef.current} needCamera={!!(p.webcam || p.identity)} needMic={!!p.microphone}
                    onDone={(r) => { setPhoto(r.selfie); setSetupDone(true); }} />
                </>
              )}
            </div>
          )}
        </Card>
      )}
      {s.languages.length > 1 && (
        <Card className="mt-4 px-5 py-4"><label className="block text-sm"><span className="mb-1 block font-semibold">Choose your programming language</span>
          <select className={inputCls + " max-w-xs"} value={lang || s.languages[0]} onChange={(e) => setLang(e.target.value)}>{s.languages.map((l: string) => <option key={l} value={l}>{langLabel(l)}</option>)}</select>
          <span className="mt-1 block text-xs text-slate-500">The starter code, runtime and assistant follow this choice. It cannot be changed after you start.</span></label></Card>
      )}
      {s.deadline_to_start && <p className="mt-3 text-sm text-slate-600">Start before {new Date(s.deadline_to_start).toLocaleString()}.</p>}
      {err && <Alert tone="error" className="mt-4">{err}</Alert>}
      <label className="mt-4 flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1" checked={agree} onChange={(e) => setAgree(e.target.checked)} />I have read the rules, the prompt allowance and what is recorded.</label>
      <div className="mt-4"><Button variant="primary" disabled={!agree || (p?.enabled && !consent) || (needsMedia && (media !== "ok" || !setupDone)) || (p?.enabled && p.identity && (!photo || fullName.trim().length < 2))} reason={!agree ? "Confirm that you have read the rules first" : !consent ? "Monitoring consent is required for this assessment" : media !== "ok" ? "Allow camera/microphone access first" : !setupDone ? "Finish the selfie and audio check first" : "Enter your full name and take the identity photo"} busy={busy} onClick={start}>Start assessment</Button></div>
    </div>
  );
}
