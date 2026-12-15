"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams, useRouter } from "next/navigation";
import { motion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { PROCTOR_AUDIO } from "@/lib/vision";
import { api, ApiError } from "@/lib/api";
import { useMe } from "@/components/shell";
import { Alert, Button, Card, inputCls, ModeBadge, Spinner } from "@/components/ui";
import { ProctorSetup } from "@/components/proctor-setup";
import { PhoneCheckin } from "@/components/phone-checkin";
import { langLabel } from "@/lib/langs";
import { enterFullscreen, screenCheckSupported, screensExtended, watchScreens } from "@/lib/guard";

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
  const [idCheck, setIdCheck] = useState<any>(null);
  const [phoneC, setPhoneC] = useState<any>(null);   // phone check-in: ID photo and room scan
  const [face, setFace] = useState<{ embedding: number[] | null; liveness: { required: string[]; passed: string[] } | null }>({ embedding: null, liveness: null });
  const [setupDone, setSetupDone] = useState(false);
  const videoRef = useRef<HTMLVideoElement>(null); const streamRef = useRef<MediaStream | null>(null);
  useEffect(() => () => streamRef.current?.getTracks().forEach((t) => t.stop()), []);
  const [busy, setBusy] = useState(false);
  const [display, setDisplay] = useState<"ok" | "extended" | "unsupported" | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const s = q.data;
  useEffect(() => { if (s && s.status !== "READY") router.replace(s.status === "ACTIVE" || s.status === "TRANSITIONING" ? `/session/${id}` : `/session/${id}/result`); }, [s, id, router]);
  const p = s?.proctoring;
  const needsMedia = !!(p?.enabled && (p.webcam || p.microphone || p.identity));
  const enableMedia = async () => {   // only ever called from the candidate's own click, after the disclosure above it
    try {
      const st = await navigator.mediaDevices.getUserMedia({ video: !!(p.webcam || p.identity), audio: !!p.microphone ? PROCTOR_AUDIO : false });
      streamRef.current = st; setMedia("ok");
      if (videoRef.current) { videoRef.current.srcObject = st; videoRef.current.play().catch(() => {}); }
    } catch { setMedia("denied"); }
  };
  const takePhoto = () => {
    const v = videoRef.current; if (!v || !v.videoWidth) return;
    const c = document.createElement("canvas"); c.width = 320; c.height = Math.round((320 * v.videoHeight) / v.videoWidth);
    c.getContext("2d")!.drawImage(v, 0, 0, c.width, c.height); setPhoto(c.toDataURL("image/jpeg", 0.7));
  };
  const secureDisplay = !!(s?.proctoring?.enabled && s.proctoring.fullscreen && !s.proctoring.in_seb);   // SEB enforces one display itself
  const sebOutside = !!(s?.proctoring?.enabled && s.proctoring.seb && !s.proctoring.in_seb);
  // eslint-disable-next-line react-hooks/rules-of-hooks
  useEffect(() => {
    if (!secureDisplay) return;
    const read = () => setDisplay(!screenCheckSupported() ? "unsupported" : screensExtended() ? "extended" : "ok");
    read();
    return watchScreens(read);
  }, [secureDisplay]);
  if (!s) return q.error ? <Alert tone="error" className="m-6">{(q.error as Error).message}</Alert> : <Spinner />;
  const start = async () => {
    setBusy(true); setErr(null);
    try {
      if (s.proctoring?.enabled && s.proctoring.fullscreen) await enterFullscreen();   // the workspace prompts again if refused
      const r = await api(`/sessions/${id}/start`, { body: { consent, language: lang || s.languages[0], identity_name: fullName || null, identity_photo: photo || null, identity_embedding: face.embedding, liveness: face.liveness, id_check: idCheck } }); qc.setQueryData(["session", id], r); router.replace(`/session/${id}`); }
    catch (e) { setErr((e as ApiError).message); setBusy(false); }
  };
  const g = s.group;
  const nProblems = g ? g.problem_count : 1;
  const mins = Math.round(s.time_limit_s / 60);
  const KEY = [
    { v: `${mins} min`, k: "Duration", note: "one timer for the whole assessment" },
    { v: String(nProblems), k: nProblems === 1 ? "Problem" : "Problems", note: "then one debug round" },
    { v: String(s.prompts.limit), k: "Prompts", note: nProblems > 1 ? "per problem" : "to the AI assistant" },
    { v: `#${s.attempt ?? 1}`, k: "Attempt", note: "starts when you press Start" },
  ];
  const STEPS: [string, string][] = [
    ["Read the problem statement and public tests.", "Left panel"],
    ["Describe the full requirement to the AI in one prompt.", "Type in the box → Send"],
    ["The code appears in the editor straight away.", "No approval needed"],
    ["Run the public tests and improve your prompt.", "Run Tests (after the first prompt)"],
    ["Submit when every official test passes.", "Submit BUILD"],
    ...(nProblems > 1 ? [["Repeat for every problem.", "Problem tabs at the top"] as [string, string]] : []),
    ["Find and fix the planted bug by hand, AI off.", nProblems > 1 ? "Start debug round" : "Opens automatically"],
    ["Submit your work.", "Finish Assessment"],
  ];
  const RULES = [
    "The AI writes code only. It does not answer in words.",
    "Earlier prompts are not sent to the AI again: include the full requirement every time. Your last prompt stays in the box to build on.",
    "Pasting into the prompt box, and copying from the workspace, are switched off.",
    "The editor is read-only in BUILD. In the debug round you edit by hand and the AI is off.",
    "Run Tests unlocks after your first prompt. You get a reminder every 5 prompts.",
    "If your code passes first time, write the verification note in BUILD (above the prompt box). It uses no prompt and is how you earn Prompt Improvement marks.",
    "The server keeps the time; reloading does not reset it. Code is saved automatically.",
  ];
  return (
    <div className="app-canvas relative min-h-full">
    <div className="hex-lattice lattice-fade pointer-events-none absolute inset-0 opacity-[0.07]" aria-hidden />
    <motion.main id="main" className="relative mx-auto max-w-5xl px-4 py-10 sm:px-6" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.6, ease: [0.22, 1, 0.36, 1] }}>
      <div className="mb-3 inline-flex items-center gap-2 rounded-full border border-slate-700 bg-slate-900/70 px-3 py-1 text-xs text-slate-300"><span className="h-1.5 w-1.5 rounded-full bg-lime" style={{ animation: "signal 1.4s infinite" }} />Before you start</div>
      <div className="mb-2 flex flex-wrap items-center gap-3"><h1 className="font-[family-name:var(--font-display)] text-3xl font-semibold tracking-[-0.02em] text-white sm:text-4xl">{s.title}</h1><ModeBadge mode={s.mode} /></div>
      <p className="mb-7 max-w-3xl text-[15px] text-slate-400">{g ? g.problems.map((x: any) => x.title).join(", ") : s.challenge.title} · {s.languages.length > 1 ? `${s.languages.length} languages` : langLabel(s.languages[0])}. Read this before you start: the timer begins when you press Start.</p>

      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {KEY.map((x) => (
          <div key={x.k} className="edge-lit relative flex flex-col overflow-hidden rounded-[14px] border border-teal-400/25 bg-[linear-gradient(160deg,rgba(47,73,255,0.18),rgba(255,255,255,0.95)_70%)] px-4 py-4">
            <dt className="order-2 mt-1 text-sm font-medium text-teal-200">{x.k}</dt>
            <dd className="order-1 font-[family-name:var(--font-display)] text-3xl font-semibold tracking-[-0.02em] tabular-nums text-white">{x.v}</dd>
            <dd className="order-3 text-xs text-slate-400">{x.note}</dd>
          </div>
        ))}
      </dl>

      <div className="mt-5 grid gap-4 lg:grid-cols-[1.15fr_1fr]">
        <Card className="overflow-hidden p-0">
          <img src="/onboarding-workspace.gif" alt="The assessment workspace: problem on the left, code editor in the middle, prompt box on the right. A prompt is sent and the code appears in the editor." className="block w-full bg-ink" width={960} height={540} />
          <p className="px-4 py-2 text-xs text-slate-500">Problem on the left, your code in the middle, the prompt box on the right.</p>
        </Card>
        <Card className="px-4 py-3">
          <h2 className="mb-2 font-semibold">How it works</h2>
          <ol className="space-y-1.5">
            {STEPS.map(([step, action], i) => (
              <li key={step} className="grid grid-cols-[1.5rem_1fr] gap-x-2 text-sm">
                <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-[linear-gradient(135deg,#2f49ff,#7f8dff)] text-xs font-semibold text-white shadow-[0_0_14px_-2px_rgba(47,73,255,0.7)]">{i + 1}</span>
                <span className="text-slate-200">{step}<span className="mt-0.5 block text-xs font-medium text-teal-300">{action}</span></span>
              </li>
            ))}
          </ol>
        </Card>
      </div>

      <Card className="mt-4 px-5 py-4">
        <h2 className="mb-2 font-semibold">Assessment rules</h2>
        <ul className="list-disc space-y-1 pl-5 text-sm text-slate-200">{RULES.map((r) => <li key={r}>{r}</li>)}</ul>
        <details className="mt-3 text-sm text-slate-300">
          <summary className="cursor-pointer font-medium text-slate-200">Scoring and what is recorded</summary>
          <p className="mt-2">Score out of 100: Prompt Quality 40 · Prompt Improvement 10 · Test Cases 30 · Debug Test Cases 20.{nProblems > 1 && " Each problem is scored, and your result is the average."} The AI cannot see the problem or the tests, so how clearly you describe the rules, inputs, edge cases and output is what Prompt Quality measures. Using the AI is expected and not penalised.{s.mode === "REPLAY" && <b> This session uses a scripted replay assistant, not a live model.</b>}</p>
          <p className="mt-2">{s.policy.expiry}</p>
          <p className="mt-2">{s.policy.recorded} Kept for {s.policy.retention_days} days; visible to this organisation’s administrators and evaluators.</p>
        </details>
      </Card>
      {sebOutside && (
        <Card className="mt-4 border-teal-500/40 bg-teal-500/10 px-5 py-4 text-sm text-slate-100">
          <h2 className="font-semibold text-slate-50">This assessment opens in Safe Exam Browser</h2>
          <p className="mt-1">Safe Exam Browser is a free app that locks your computer to the assessment. Everything else (your consent, the camera, microphone and ID checks) happens inside it, so there is nothing to do in this browser except open it.</p>
          <ol className="mt-3 list-decimal space-y-2 pl-5">
            <li><a className="font-medium text-teal-200 underline" href="https://safeexambrowser.org/download_en.html" target="_blank" rel="noopener noreferrer">Install Safe Exam Browser</a> (Windows 10/11 or macOS). If your company laptop does not allow installing it, ask your IT team.</li>
            <li><a className="font-medium text-teal-200 underline" href={`/api/sessions/${id}/seb-config`}>Download your assessment file</a> and open it. Safe Exam Browser starts and signs you in to this attempt by itself. The file is personal and works for 2 hours; download it again if it expires.</li>
            <li>Inside Safe Exam Browser, read the rules, give consent and complete the checks, then start.</li>
          </ol>
        </Card>
      )}
      {s.proctoring?.enabled && !sebOutside && (
        <Card className="mt-4 border-sky-500/30 bg-sky-500/10 px-5 py-4 text-sm text-sky-100">
          <h2 className="font-semibold">Proctoring rules</h2><p className="mt-1">This assessment is monitored. Read what is checked, then give your consent.</p>
          <ul className="mt-2 list-disc space-y-1 pl-5">
            {s.proctoring.tab_switch && <li>Leaving this browser tab or window is detected and counted.</li>}
            {s.proctoring.fullscreen && <li>You must stay in full-screen mode. Leaving it pauses your workspace until you return, and is counted. In Chrome and Edge, hold Esc to leave full screen.</li>}
            {s.proctoring.fullscreen && <li>Use one display only, in Chrome or Edge. A second monitor or projector blocks the start, and connecting one later pauses your workspace and is counted.</li>}
            {s.proctoring.tab_switch && <li>Keep this attempt open in one tab only. Opening it in a second tab is counted.</li>}
            <li>The monitoring on this page checks in with the server every 20 seconds. Blocking it, using browser developer tools or a virtual camera, or inserting text you did not type is recorded for the evaluator.</li>
            {s.proctoring.paste && <li>Large pastes are counted. Only their size is recorded, never the content.</li>}
            <li>You have {s.proctoring.max_warnings ?? 3} warning{(s.proctoring.max_warnings ?? 3) === 1 ? "" : "s"}. After that {s.proctoring.policy === "auto_submit" ? "your work is submitted automatically" : "your session is flagged for the evaluator"}.</li>
            {s.proctoring.webcam && <li>Your camera must stay on. A still photo is taken about once a minute and whenever a possible issue is detected: no face, another person, a mobile phone, or looking away for a long time. Turning the camera off is counted.</li>}
            {s.proctoring.webcam && <li>Phone use, another person in view and leaving the camera count as warnings. Looking away is noted for the evaluator only.</li>}
            {s.proctoring.microphone && <li>Your microphone must stay on. It is checked for sustained talking and loud background noise, which are noted for the evaluator; no audio is recorded or uploaded.</li>}
            {s.proctoring.room_scan && <li>Before you start, you scan a QR code and use your phone to photograph your ID{s.proctoring.id_check ? "" : " (if asked)"} and your room: in front of you, left, right, behind you and your desk. Nobody else may be in the room and no other phone or device within reach. The photos are kept with your attempt for the reviewer. Afterwards put your phone away, out of reach.</li>}
            {s.proctoring.screen_share && <li>You must share your entire screen when the assessment starts and keep sharing until you finish. Stopping the share is counted and pauses your workspace until you share again.</li>}
            {s.proctoring.webcam && <li>A proctor may join a live check at any time: they see your camera{s.proctoring.screen_share ? " and screen" : ""}, hear your microphone, and you see and hear them. They may ask you to show the room or your desk, and may stop the attempt if they see a rule being broken. Live checks are not recorded; the proctor may save a still photo as evidence.</li>}
            {s.proctoring.identity && <li>A selfie and your typed full name are stored for the evaluator to confirm your identity, and an encrypted face descriptor (128 numbers, not a photo) is used to check every 10 minutes that the same person is working. Both are deleted after {s.policy.retention_days} days.</li>}
            {s.proctoring.id_check && <li>You will show one government photo ID to the camera: Aadhaar, PAN, passport, driving licence or voter ID (your choice; Aadhaar is not required). It is read on your computer. Only a copy with the numbers hidden (for Aadhaar, all but the last 4 digits) is kept, with the name on the card, and compared with your name and selfie for the evaluator. For Aadhaar, the QR code is checked to confirm the card was issued by UIDAI. It is deleted with your other identity data after the retention period.</li>}
            {s.proctoring.evidence_clips && s.proctoring.webcam
              ? <li>Short video clips are saved only around a serious signal (a phone, another person, sustained talking or your face leaving the camera): about 5 to 15 seconds{s.proctoring.microphone ? ", with sound" : ""}, at most 10 per attempt. Otherwise nothing is recorded as video. Detection runs on your own device. Clips, photos and signals are review evidence and do not change your score.</li>
              : <li>Nothing is recorded as video. Face and phone detection run on your own device; only the still photos and the signals are sent. These are review evidence and do not change your score.</li>}
          </ul>
          <label className="mt-3 flex items-start gap-2 font-medium"><input type="checkbox" className="mt-1" checked={consent} onChange={(e) => { setConsent(e.target.checked); if (!e.target.checked) { streamRef.current?.getTracks().forEach((t) => t.stop()); setMedia("idle"); setPhoto(""); } }} />I consent to this monitoring for the duration of the assessment.</label>
          {consent && (p.room_scan || p.id_check) && (
            <div className="mt-3"><PhoneCheckin sid={id} roomRequired={!!p.room_scan} onChange={setPhoneC} /></div>
          )}
          {needsMedia && consent && (
            <div className="mt-3 rounded-md border border-sky-500/30 bg-slate-900 p-3 text-slate-200">
              {media !== "ok" && <Button size="sm" variant="primary" onClick={enableMedia}>Allow {[(p.webcam || p.identity) && "camera", p.microphone && "microphone"].filter(Boolean).join(" and ")}</Button>}
              {media === "denied" && <p className="mt-2 text-sm text-red-300">Access was blocked. Allow it in your browser's site settings, then press the button again. You cannot start without it.</p>}
              {media === "ok" && streamRef.current && (
                <>
                  {p.identity && <input className={inputCls + " max-w-sm"} placeholder="Your full name" aria-label="Your full name" value={fullName} onChange={(e) => setFullName(e.target.value)} />}
                  <ProctorSetup stream={streamRef.current} needCamera={!!(p.webcam || p.identity)} needMic={!!p.microphone} identity={!!p.identity} idCheck={!!p.id_check && !phoneC?.id_done} names={[s.invited_name || "", fullName]}
                    onDone={(r) => { setPhoto(r.selfie); setFace({ embedding: r.embedding, liveness: r.liveness }); setIdCheck(r.idCheck); setSetupDone(true); }} />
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
      {s.deadline_to_start && <p className="mt-3 text-sm text-slate-400">Start before {new Date(s.deadline_to_start).toLocaleString()}.</p>}
      {secureDisplay && display === "unsupported" && <Alert tone="error" className="mt-4" title="Use Google Chrome or Microsoft Edge">This assessment checks that only one display is connected, which this browser cannot do. Open the same link in an up-to-date Chrome or Edge.</Alert>}
      {secureDisplay && display === "extended" && <Alert tone="error" className="mt-4" title="Disconnect the second display">More than one display is connected. Unplug the extra monitor or projector (mirroring counts as one display), then wait a moment; this message clears by itself.</Alert>}
      {err && <Alert tone="error" className="mt-4">{err}</Alert>}
      <label className="mt-4 flex items-start gap-2 rounded-lg border border-slate-800 bg-slate-900 p-3 text-sm font-medium"><input type="checkbox" className="mt-1" checked={agree} onChange={(e) => setAgree(e.target.checked)} /><span>I have read the assessment rules{s.proctoring?.enabled ? " and the monitoring rules" : ""}, and I will follow them. <span className="font-normal text-slate-400">How your prompts, code{s.proctoring?.enabled ? ", camera stills" : ""} and results are used is explained in the <a className="underline underline-offset-2" href="/privacy" target="_blank" rel="noopener">privacy policy</a>.</span></span></label>
      <div className="mt-4 flex items-center gap-3"><Button variant="primary" disabled={(p?.enabled && p.seb && !p.in_seb) || (secureDisplay && display !== "ok") || !agree || (p?.enabled && !consent) || (needsMedia && (media !== "ok" || !setupDone)) || (p?.enabled && p.identity && (!photo || fullName.trim().length < 2)) || (p?.enabled && p.id_check && !idCheck && !phoneC?.id_done) || (p?.enabled && p.room_scan && !phoneC?.complete)} reason={p?.enabled && p.room_scan && !phoneC?.complete && consent && agree ? "Finish the phone check-in (ID and room scan) first" : p?.enabled && p.seb && !p.in_seb ? "Open this assessment in Safe Exam Browser" : secureDisplay && display !== "ok" ? "Use Chrome or Edge with a single display" : !agree ? "Confirm that you have read the rules first" : !consent ? "Monitoring consent is required for this assessment" : media !== "ok" ? "Allow camera/microphone access first" : !setupDone ? "Finish the selfie and audio check first" : p?.enabled && p.id_check && !idCheck ? "Finish the ID check first" : "Enter your full name and take the identity photo"} busy={busy} onClick={start}>Start assessment</Button><span className="text-xs text-slate-500">The {mins}-minute timer starts now{nProblems > 1 ? ` and covers all ${nProblems} problems, which open one at a time` : ""}.</span></div>
    </motion.main>
    </div>
  );
}
