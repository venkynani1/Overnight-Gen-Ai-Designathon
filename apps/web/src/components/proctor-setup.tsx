"use client";
import { CheckCircle2, Circle, Mic, Volume2, XCircle } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { analyse, type Check, type Frame, loadVision, micLevel, selfieChecks, snapshot } from "@/lib/vision";
import { createFaceId, type Liveness } from "@/lib/faceid";
import { Button, Dialog } from "./ui";
import { IdCheck, type IdCheckResult } from "./id-check";

const GUIDE: [string, string, string][] = [
  ["Fill the oval with your face", "Move closer or back until your forehead is near the top of the oval and your chin near the bottom.", "Too far away · Too close"],
  ["Keep your face in the middle", "Centre your face in the oval, not to one side.", "Off-centre"],
  ["Make sure no one else is in view", "Only you may appear. Posters, photos and screens showing faces count as another face.", "More than one face"],
  ["Keep your whole face visible", "Take off a mask, scarf or cap. Nothing should cover your face, hairline or chin.", "Mask or scarf · Cap or hat"],
  ["Keep your eyes open", "Look at the camera with your eyes open. Take off sunglasses or tinted glasses.", "Sunglasses · Eyes closed"],
  ["Find good light", "Face a lamp or a window. A bright light behind you leaves your face in shadow.", "Light behind you · Too dark"],
  ["Hold still", "Stay still while the photo is taken. Moving makes it blurry.", "Blurry"],
  ["Look straight at the camera", "Face the camera directly and keep your head level.", "Head turned · Head tilted"],
];

export type SetupResult = { selfie: string; checks: "automatic" | "manual"; audio: boolean; embedding: number[] | null; liveness: Liveness | null; idCheck: IdCheckResult | null };

/** Camera selfie with live guideline checks, then a microphone and speaker check. Calls onDone when both pass. */
export function ProctorSetup({ stream, needCamera, needMic, identity = false, idCheck = false, names = [], onDone }: { stream: MediaStream; needCamera: boolean; needMic: boolean; identity?: boolean; idCheck?: boolean; names?: string[]; onDone: (r: SetupResult) => void }) {
  const [step, setStep] = useState<"selfie" | "id" | "audio" | "done">(needCamera ? "selfie" : needMic ? "audio" : "done");
  const [idResult, setIdResult] = useState<IdCheckResult | null>(null);
  const [selfie, setSelfie] = useState("");
  const [mode, setMode] = useState<"automatic" | "manual">("automatic");
  const [face, setFace] = useState<{ embedding: number[] | null; liveness: Liveness | null }>({ embedding: null, liveness: null });
  useEffect(() => { if (step === "done") onDone({ selfie, checks: mode, audio: needMic, ...face, idCheck: idResult }); }, [step]); // eslint-disable-line
  const afterId = needMic ? "audio" : "done";
  return (
    <div className="mt-3 rounded-lg border border-slate-800 bg-slate-900 p-4 text-slate-200">
      <ol className="mb-4 flex items-center gap-2 text-xs font-medium text-slate-500" aria-label="Setup steps">
        {needCamera && <li className={step === "selfie" ? "text-slate-50" : "text-teal-300"}>1 · Selfie check</li>}
        {needCamera && idCheck && <><li aria-hidden className="h-px w-8 bg-slate-700" /><li className={step === "id" ? "text-slate-50" : step === "audio" || step === "done" ? "text-teal-300" : ""}>2 · ID check</li></>}
        {needCamera && needMic && <li aria-hidden className="h-px w-8 bg-slate-700" />}
        {needMic && <li className={step === "audio" ? "text-slate-50" : step === "done" ? "text-teal-300" : ""}>{needCamera ? (idCheck ? "3" : "2") : "1"} · Audio check (mic &amp; speaker)</li>}
      </ol>
      {step === "selfie" && <Selfie stream={stream} identity={identity} onDone={(img, m, f) => { setSelfie(img); setMode(m); setFace(f); setStep(idCheck ? "id" : needMic ? "audio" : "done"); }} />}
      {step === "id" && <IdCheck stream={stream} names={names} onDone={(r) => { setIdResult(r); setStep(afterId); }} />}
      {step === "audio" && <Audio stream={stream} onDone={() => setStep("done")} />}
      {step === "done" && <div className="flex items-center gap-3 text-sm text-teal-200"><CheckCircle2 className="h-5 w-5" aria-hidden />Setup complete.{selfie && <img src={selfie} alt="Your selfie" className="h-12 rounded" />}</div>}
    </div>
  );
}

const CHALLENGE: Record<string, string> = { eyes: "Close your eyes for a second, then open them", turn: "Turn your head to one side, then look back at the camera" };

function Selfie({ stream, identity, onDone }: { stream: MediaStream; identity: boolean; onDone: (img: string, mode: "automatic" | "manual", face: { embedding: number[] | null; liveness: Liveness | null }) => void }) {
  const [challenge, setChallenge] = useState<string | null>(null);
  const [enrolling, setEnrolling] = useState(false);
  const video = useRef<HTMLVideoElement>(null);
  const [checks, setChecks] = useState<Check[] | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "failed">("loading");
  const [guide, setGuide] = useState(false);
  const [held, setHeld] = useState(0);
  const prev = useRef<Frame | null>(null);
  useEffect(() => { if (video.current) { video.current.srcObject = stream; video.current.play().catch(() => {}); } }, [stream]);
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    // Some company networks hold large downloads open instead of refusing them. Never leave the candidate waiting:
    // offer the manual photo after 12 s and switch to it at 30 s.
    let done = false;
    const t1 = setTimeout(() => { if (!done) setSlow(true); }, 12000);
    const t2 = setTimeout(() => { if (!done) { done = true; setState("failed"); } }, 30000);
    loadVision().then(() => { if (!done) { done = true; setState("ready"); } }).catch(() => { if (!done) { done = true; setState("failed"); } });
    return () => { done = true; clearTimeout(t1); clearTimeout(t2); };
  }, []);
  // Identity assessments: after the guideline checks, two liveness challenges in random order, then the selfie and a
  // face descriptor for the re-checks during the attempt. A failed challenge does not block the candidate; the server
  // records it for the evaluator.
  const capture = useCallback(async (m: "automatic" | "manual", f?: Frame | null, liveness?: Liveness | null) => {
    if (!video.current) return;
    const img = snapshot(video.current, 480, 0.75);
    let embedding: number[] | null = null;
    if (identity && f) {
      setEnrolling(true);
      try { embedding = await createFaceId().describe(video.current, f); } catch { embedding = null; }
      setEnrolling(false);
    }
    onDone(img, m, { embedding, liveness: identity ? liveness || { required: ["eyes", "turn"], passed: [] } : null });
  }, [onDone, identity]);
  useEffect(() => {
    if (state !== "ready") return;
    let stop = false, okSince = 0;
    const order = Math.random() < 0.5 ? ["eyes", "turn"] : ["eyes", "turn"].reverse();
    const live = { required: [...order], passed: [] as string[] };
    let phase: "checks" | "challenge" | "final" = "checks", idx = 0, since = 0, saw = false, base: number | null = null;
    const yawOf = (f: Frame) => (f.pose ? f.pose.yaw : f.yaw !== null ? f.yaw * 45 : null);
    const next = () => { idx++; saw = false; base = null; since = Date.now(); if (idx >= order.length) { phase = "final"; setChallenge(null); okSince = 0; } else setChallenge(order[idx]); };
    const tick = async () => {
      if (stop || !video.current) return;
      try {
        const f = await analyse(video.current);
        if (f) {
          const c = selfieChecks(f, prev.current); prev.current = f; setChecks(c);
          const all = c.every((x) => x.ok);
          if (phase === "challenge") {
            const ch = order[idx];
            if (ch === "eyes") {
              if (f.faces === 1 && f.eyesOpen === false) saw = true;
              else if (saw && f.eyesOpen === true) { live.passed.push("eyes"); next(); }
            } else {
              const y = yawOf(f);
              if (y !== null && f.faces === 1) {
                base = base ?? y;
                if (Math.abs(y - base) > 18) saw = true;
                else if (saw && Math.abs(y - base) < 8) { live.passed.push("turn"); next(); }
              }
            }
            if (phase === "challenge" && Date.now() - since > 15000) next();   // give up on this one; the evaluator sees it
          } else {
            okSince = all ? okSince || Date.now() : 0;
            setHeld(okSince ? Date.now() - okSince : 0);
            if (okSince && Date.now() - okSince > 1500) {
              if (identity && phase === "checks") { phase = "challenge"; idx = -1; next(); setHeld(0); }
              else { stop = true; capture("automatic", f, live); return; }
            }
          }
        }
      } catch { /* a bad frame: try the next one */ }
      setTimeout(tick, 250);
    };
    tick();
    return () => { stop = true; };
  }, [state, capture]);
  const passed = checks?.filter((c) => c.ok).length || 0;
  return (
    <div className="grid gap-4 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <div className="relative overflow-hidden rounded-lg bg-slate-100">
        <video ref={video} muted playsInline className="aspect-[4/3] w-full -scale-x-100 object-cover" aria-label="Your camera" />
        <svg viewBox="0 0 400 300" className="pointer-events-none absolute inset-0 h-full w-full" aria-hidden>
          <defs><mask id="oval"><rect width="400" height="300" fill="white" /><ellipse cx="200" cy="150" rx="78" ry="104" fill="black" /></mask></defs>
          <rect width="400" height="300" fill="rgba(10,26,102,0.45)" mask="url(#oval)" />
          <ellipse cx="200" cy="150" rx="78" ry="104" fill="none" strokeWidth="4" stroke={checks && passed === checks.length ? "#d7f12c" : "white"} strokeDasharray={checks && passed === checks.length ? "0" : "8 6"} />
        </svg>
        {held > 0 && <div className="absolute bottom-2 left-1/2 -translate-x-1/2 rounded-full bg-lime px-3 py-1 text-xs font-semibold text-slate-950">Hold still… {Math.max(0, Math.ceil((1500 - held) / 500))}</div>}
        {challenge && <div role="status" aria-live="assertive" className="absolute inset-x-3 top-3 rounded-lg bg-slate-950/85 px-3 py-2 text-center text-sm font-semibold text-lime">{CHALLENGE[challenge]}</div>}
        {enrolling && <div role="status" className="absolute inset-x-3 top-3 rounded-lg bg-slate-950/85 px-3 py-2 text-center text-sm text-slate-100">Saving your face check… this can take a few seconds</div>}
      </div>
      <div className="text-sm">
        <div className="mb-2 flex items-center justify-between"><h3 className="font-semibold text-slate-50">Selfie check</h3><button type="button" className="text-xs font-medium text-teal-300 underline" onClick={() => setGuide(true)}>Selfie guidelines</button></div>
        {state === "loading" && (<div className="space-y-2"><p className="text-slate-500">Loading the face check…</p>
          {slow && (<><p className="text-amber-200">This is taking longer than usual; your network may be slowing the download. You can wait, or take the photo yourself and an evaluator will review it.</p>
            <Button size="sm" variant="secondary" onClick={() => capture("manual")}>Take selfie myself</Button></>)}</div>)}
        {state === "failed" && (<div className="space-y-2"><p className="text-amber-200">The automatic face check could not load on this device. Follow the guidelines and take the photo yourself; an evaluator will review it.</p>
          <Button size="sm" variant="primary" onClick={() => capture("manual")}>Take selfie</Button></div>)}
        {state === "ready" && (
          <>
            <ul className="space-y-1.5">{(checks || []).map((c) => (
              <li key={c.id} className="flex items-start gap-2">{c.ok ? <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-teal-300" aria-hidden /> : <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-400" aria-hidden />}
                <span><span className={c.ok ? "text-slate-300" : "font-medium text-slate-100"}>{c.label}</span>{!c.ok && <span className="block text-xs text-red-300">{c.hint}</span>}</span></li>))}
              {!checks && <li className="flex items-center gap-2 text-slate-500"><Circle className="h-4 w-4" aria-hidden />Looking for your face…</li>}</ul>
            <p className="mt-3 text-xs text-slate-500">The photo is taken automatically when every item is green. {passed}/{checks?.length || 8} done.</p>
          </>
        )}
      </div>
      <Dialog open={guide} onClose={() => setGuide(false)} title="Selfie guidelines" wide>
        <p className="mb-3 text-sm text-slate-400">Follow these steps so your selfie is accepted the first time.</p>
        <ol className="space-y-3">{GUIDE.map(([t, d, bad], i) => (
          <li key={t} className="flex gap-3 rounded-lg border border-slate-800 p-3"><span className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-teal-500/10 text-xs font-bold text-teal-300">{String(i + 1).padStart(2, "0")}</span>
            <div className="text-sm"><div className="font-semibold text-slate-50">{t}</div><div className="text-slate-400">{d}</div><div className="mt-1 text-xs text-red-300">Not accepted: {bad}</div></div></li>))}</ol>
        <p className="mt-3 text-xs text-slate-500">Stay on this page while the photo is checked.</p>
        <div className="mt-3 flex justify-end"><Button variant="primary" onClick={() => setGuide(false)}>Back to selfie</Button></div>
      </Dialog>
    </div>
  );
}

function Audio({ stream, onDone }: { stream: MediaStream; onDone: () => void }) {
  const [digits] = useState(() => Array.from({ length: 4 }, () => 1 + Math.floor(Math.random() * 9)).join("  "));
  const [rec, setRec] = useState(false);
  const [level, setLevel] = useState(0);
  const [spoken, setSpoken] = useState(0);   // ms of voice-level sound heard
  const [heard, setHeard] = useState<boolean | null>(null);
  const [played, setPlayed] = useState(false);
  useEffect(() => {
    if (!rec) return;
    const m = micLevel(stream);
    let raf = 0, last = performance.now(), total = 0;
    const loop = (t: number) => { const l = m.read(); setLevel(l); if (l > 0.12) total += t - last; last = t; setSpoken(total); raf = requestAnimationFrame(loop); };
    raf = requestAnimationFrame(loop);
    return () => { cancelAnimationFrame(raf); m.close(); };
  }, [rec, stream]);
  const micOk = spoken > 1200;
  const [playing, setPlaying] = useState(false);
  // A clear 3-note chime (about 1.6 s) and then a spoken sentence. The old 0.7 s beep at low volume was easy to miss,
  // and Bluetooth headsets often swallow the first half second. The audio engine is resumed explicitly because a
  // browser may create it paused.
  const beep = async () => {
    setPlaying(true); setPlayed(true);
    try {
      const ctx = new (window.AudioContext || (window as any).webkitAudioContext)();
      if (ctx.state !== "running") await ctx.resume();
      const t0 = ctx.currentTime + 0.35;                 // a short lead-in so wireless headsets wake up first
      [523.25, 659.25, 783.99].forEach((f, i) => {
        const o = ctx.createOscillator(), g = ctx.createGain(), at = t0 + i * 0.45;
        o.type = "triangle"; o.frequency.value = f;
        g.gain.setValueAtTime(0.0001, at); g.gain.exponentialRampToValueAtTime(0.6, at + 0.03); g.gain.exponentialRampToValueAtTime(0.0001, at + 0.42);
        o.connect(g); g.connect(ctx.destination); o.start(at); o.stop(at + 0.45);
      });
      setTimeout(() => ctx.close(), 2200);
    } catch { /* no Web Audio: the spoken check below still plays */ }
    setTimeout(() => {
      try {
        const u = new SpeechSynthesisUtterance("Sound check. If you can hear this, press I heard it.");
        u.rate = 1; u.volume = 1; u.onend = () => setPlaying(false); u.onerror = () => setPlaying(false);
        window.speechSynthesis.cancel(); window.speechSynthesis.speak(u);
        setTimeout(() => setPlaying(false), 6000);
      } catch { setPlaying(false); }
    }, 1900);
  };
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <div className="rounded-lg bg-slate-950 p-4 text-center">
        <h3 className="mb-2 text-sm font-semibold text-slate-50">Microphone</h3>
        {!rec ? <><p className="mb-3 text-sm text-slate-400">Press the mic button, then read the numbers out loud in a normal voice.</p>
          <button type="button" onClick={() => setRec(true)} className="mx-auto grid h-14 w-14 place-items-center rounded-full bg-slate-900 shadow ring-1 ring-slate-800 hover:ring-teal-500" aria-label="Start the microphone check"><Mic className="h-6 w-6 text-teal-300" aria-hidden /></button></>
          : <>
            <p className="text-sm text-slate-400">Please read these numbers out loud</p>
            <p className="my-2 text-3xl font-bold tracking-widest text-slate-50">{digits}</p>
            <div className="mx-auto h-2 w-48 overflow-hidden rounded bg-slate-800" role="img" aria-label="Microphone level"><div className="h-full bg-teal-600 transition-all" style={{ width: `${Math.round(level * 100)}%` }} /></div>
            <p className={`mt-2 text-sm ${micOk ? "font-medium text-teal-200" : "text-slate-500"}`}>{micOk ? "✓ We can hear you" : "Listening…"}</p>
          </>}
      </div>
      <div className="rounded-lg bg-slate-950 p-4 text-center">
        <h3 className="mb-2 text-sm font-semibold text-slate-50">Speaker</h3>
        <p className="mb-3 text-sm text-slate-400">Turn your volume up, play the test sound (a chime, then a voice) and confirm you heard it.</p>
        <Button size="sm" onClick={beep} disabled={playing}><Volume2 className={playing ? "h-4 w-4 animate-pulse text-teal-300" : "h-4 w-4"} aria-hidden />{playing ? "Playing…" : played ? "Play again" : "Play test sound"}</Button>
        {played && <div className="mt-3 flex justify-center gap-2"><Button size="sm" variant={heard ? "primary" : "secondary"} onClick={() => setHeard(true)}>I heard it</Button><Button size="sm" onClick={() => { setHeard(false); }}>I didn&apos;t hear it</Button></div>}
        {heard === false && <p className="mt-2 text-xs text-red-300">Check that the volume is up and not muted, and that the right output is selected (laptop speakers or your headset: click the speaker icon in the taskbar). Then play it again.</p>}
      </div>
      <div className="md:col-span-2 flex justify-end"><Button variant="primary" disabled={!micOk || !heard} reason={!micOk ? "Read the numbers out loud first" : "Confirm you heard the test sound"} onClick={onDone}>Continue</Button></div>
    </div>
  );
}
