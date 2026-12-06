"use client";
import { CheckCircle2, Circle, Mic, Volume2, XCircle } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { analyse, type Check, type Frame, loadVision, micLevel, selfieChecks, snapshot } from "@/lib/vision";
import { Button, Dialog } from "./ui";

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

export type SetupResult = { selfie: string; checks: "automatic" | "manual"; audio: boolean };

/** Camera selfie with live guideline checks, then a microphone and speaker check. Calls onDone when both pass. */
export function ProctorSetup({ stream, needCamera, needMic, onDone }: { stream: MediaStream; needCamera: boolean; needMic: boolean; onDone: (r: SetupResult) => void }) {
  const [step, setStep] = useState<"selfie" | "audio" | "done">(needCamera ? "selfie" : needMic ? "audio" : "done");
  const [selfie, setSelfie] = useState("");
  const [mode, setMode] = useState<"automatic" | "manual">("automatic");
  useEffect(() => { if (step === "done") onDone({ selfie, checks: mode, audio: needMic }); }, [step]); // eslint-disable-line
  return (
    <div className="mt-3 rounded-lg border border-slate-800 bg-slate-900 p-4 text-slate-200">
      <ol className="mb-4 flex items-center gap-2 text-xs font-medium text-slate-500" aria-label="Setup steps">
        {needCamera && <li className={step === "selfie" ? "text-slate-50" : "text-teal-300"}>1 · Selfie check</li>}
        {needCamera && needMic && <li aria-hidden className="h-px w-8 bg-slate-700" />}
        {needMic && <li className={step === "audio" ? "text-slate-50" : step === "done" ? "text-teal-300" : ""}>{needCamera ? "2" : "1"} · Audio check (mic &amp; speaker)</li>}
      </ol>
      {step === "selfie" && <Selfie stream={stream} onDone={(img, m) => { setSelfie(img); setMode(m); setStep(needMic ? "audio" : "done"); }} />}
      {step === "audio" && <Audio stream={stream} onDone={() => setStep("done")} />}
      {step === "done" && <div className="flex items-center gap-3 text-sm text-teal-200"><CheckCircle2 className="h-5 w-5" aria-hidden />Setup complete.{selfie && <img src={selfie} alt="Your selfie" className="h-12 rounded" />}</div>}
    </div>
  );
}

function Selfie({ stream, onDone }: { stream: MediaStream; onDone: (img: string, mode: "automatic" | "manual") => void }) {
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
  const capture = useCallback((m: "automatic" | "manual") => { if (video.current) onDone(snapshot(video.current, 480, 0.75), m); }, [onDone]);
  useEffect(() => {
    if (state !== "ready") return;
    let stop = false, okSince = 0;
    const tick = async () => {
      if (stop || !video.current) return;
      try {
        const f = await analyse(video.current);
        if (f) {
          const c = selfieChecks(f, prev.current); prev.current = f; setChecks(c);
          const all = c.every((x) => x.ok);
          okSince = all ? okSince || Date.now() : 0;
          setHeld(okSince ? Date.now() - okSince : 0);
          if (okSince && Date.now() - okSince > 1500) { stop = true; capture("automatic"); return; }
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
        {held > 0 && <div className="absolute bottom-2 left-1/2 -translate-x-1/2 rounded-full bg-lime px-3 py-1 text-xs font-semibold text-slate-50">Hold still… {Math.max(0, Math.ceil((1500 - held) / 500))}</div>}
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
  const beep = () => {
    const ctx = new (window.AudioContext || (window as any).webkitAudioContext)();
    const o = ctx.createOscillator(), g = ctx.createGain(); o.frequency.value = 660; g.gain.value = 0.15; o.connect(g); g.connect(ctx.destination);
    o.start(); setTimeout(() => { o.stop(); ctx.close(); }, 700); setPlayed(true);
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
        <p className="mb-3 text-sm text-slate-400">Play a short tone and confirm you heard it.</p>
        <Button size="sm" onClick={beep}><Volume2 className="h-4 w-4" aria-hidden />Play test sound</Button>
        {played && <div className="mt-3 flex justify-center gap-2"><Button size="sm" variant={heard ? "primary" : "secondary"} onClick={() => setHeard(true)}>I heard it</Button><Button size="sm" onClick={() => { setHeard(false); }}>I didn&apos;t hear it</Button></div>}
        {heard === false && <p className="mt-2 text-xs text-red-300">Check your volume and output device, then play it again.</p>}
      </div>
      <div className="md:col-span-2 flex justify-end"><Button variant="primary" disabled={!micOk || !heard} reason={!micOk ? "Read the numbers out loud first" : "Confirm you heard the test sound"} onClick={onDone}>Continue</Button></div>
    </div>
  );
}
