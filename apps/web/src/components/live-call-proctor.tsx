"use client";
/* The proctor's live check: the candidate's camera and shared screen, the proctor's own camera, quick requests,
   evidence stills and stopping the attempt with a note. */
import clsx from "clsx";
import { Camera, Loader2, Mic, MicOff, MonitorUp, PhoneOff, Send, ShieldAlert, Video, VideoOff, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { proctorCall, still, type CallState } from "@/lib/livecall";
import { Button, inputCls, toast } from "@/components/ui";

const ASKS = ["Please turn your laptop slowly to show the whole room.", "Please show your desk and both hands to the camera.",
  "Please show the area to your left and right.", "Please remove the phone from the desk.", "Please face the camera and stay in view."];

function Pane({ stream, label, muted, className, refOut }: { stream: MediaStream | null; label: string; muted?: boolean; className?: string; refOut?: (v: HTMLVideoElement | null) => void }) {
  const v = useRef<HTMLVideoElement>(null);
  useEffect(() => { if (v.current) v.current.srcObject = stream; }, [stream]);
  return (
    <div className={clsx("relative overflow-hidden rounded-lg border border-slate-800 bg-black", className)}>
      <video ref={(el) => { (v as any).current = el; refOut?.(el); }} autoPlay playsInline muted={muted} className="h-full w-full object-contain" aria-label={label} />
      <span className="absolute left-2 top-2 rounded px-2 py-0.5 text-[11px]" style={{ background: "rgba(0,0,0,0.7)", color: "#fff" }}>{label}</span>
      {!stream && <div className="absolute inset-0 grid place-items-center text-xs text-slate-500">Waiting for {label.toLowerCase()}…</div>}
    </div>
  );
}

export function ProctorLiveCall({ sid, candidate, onClose, onStopped }: { sid: string; candidate: string; onClose: () => void; onStopped: () => void }) {
  const [state, setState] = useState<CallState>("connecting");
  const [remote, setRemote] = useState<{ camera?: MediaStream; screen?: MediaStream; mic?: MediaStream }>({});
  const [local, setLocal] = useState<MediaStream | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [warning, setWarning] = useState<string | null>(null);
  const [micOn, setMicOn] = useState(true), [camOn, setCamOn] = useState(true);
  const [msg, setMsg] = useState("");
  const [stopOpen, setStopOpen] = useState(false), [note, setNote] = useState(""), [busy, setBusy] = useState<string | null>(null);
  const [kept, setKept] = useState(0);
  const call = useRef<Awaited<ReturnType<typeof proctorCall>> | null>(null);
  const camV = useRef<HTMLVideoElement | null>(null), scrV = useRef<HTMLVideoElement | null>(null);
  const audio = useRef<HTMLAudioElement>(null);

  useEffect(() => {
    let gone = false, mine: MediaStream | null = null;
    (async () => {
      try { mine = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 360 }, audio: true }); }
      catch { mine = null; setWarning("Your camera or microphone is not available: the candidate will not see or hear you, but you can still watch and type requests."); }
      if (gone) { mine?.getTracks().forEach((t) => t.stop()); return; }
      setLocal(mine);
      try {
        call.current = await proctorCall(sid, {
          local: mine, onState: (s) => !gone && setState(s),
          onRemote: (r) => !gone && setRemote((p) => ({ ...p, ...r })),
          onEnd: (attempt) => { if (!gone && attempt !== "ACTIVE") toast("The attempt has ended.", "info"); },
        });
        if (call.current.warning) setWarning(call.current.warning);
        else if (!call.current.relay) setWarning((w) => w || "No relay server is set up (TURN): calls connect on most networks, but strict company firewalls may block them.");
      } catch (e) { if (!gone) { setErr((e as ApiError).message); setState("failed"); } }
    })();
    return () => { gone = true; call.current?.end(); mine?.getTracks().forEach((t) => t.stop()); };
  }, [sid]);
  useEffect(() => { if (audio.current) audio.current.srcObject = remote.mic || null; }, [remote.mic]);
  useEffect(() => { local?.getAudioTracks().forEach((t) => (t.enabled = micOn)); }, [micOn, local]);
  useEffect(() => { local?.getVideoTracks().forEach((t) => (t.enabled = camOn)); }, [camOn, local]);

  const ask = async (text: string) => { if (!text.trim() || !call.current) return; await call.current.message(text.trim()); setMsg(""); toast("Request shown to the candidate"); };
  const keep = async (which: "camera" | "screen") => {
    const v = which === "camera" ? camV.current : scrV.current;
    const img = v && still(v);
    if (!img || !call.current) { toast(`No ${which} picture yet.`, "warn"); return; }
    setBusy(which);
    try { await api(`/live-calls/${call.current.id}/evidence`, { body: { image: img, label: which, note: note.trim() || null } }); setKept((k) => k + 1); toast("Still saved as evidence"); }
    catch (e) { toast((e as ApiError).message, "error"); } finally { setBusy(null); }
  };
  const stop = async () => {
    setBusy("stop");
    try {
      await api(`/review/sessions/${sid}/stop`, { body: { note: note.trim(), call_id: call.current?.id } });
      toast("Attempt stopped. Your note is with the evaluator.");
      onStopped(); onClose();
    } catch (e) { toast((e as ApiError).message, "error"); } finally { setBusy(null); }
  };
  const end = async () => { await call.current?.end(note.trim() || undefined); onClose(); };

  return (
    <div className="fixed inset-0 z-50 flex flex-col bg-slate-950/95 p-3 backdrop-blur" role="dialog" aria-modal="true" aria-label={`Live check: ${candidate}`}>
      <div className="mb-2 flex items-center gap-3">
        <span className={clsx("h-2.5 w-2.5 rounded-full", state === "connected" ? "bg-lime" : state === "failed" || state === "ended" ? "bg-red-400" : "animate-pulse bg-amber-400")} />
        <h2 className="font-semibold text-slate-50">Live check · {candidate}</h2>
        <span className="text-xs text-slate-400">{{ connecting: "Connecting to the candidate…", connected: "Connected · nothing is recorded", reconnecting: "Connection dropped, reconnecting…", ended: "Call ended", failed: "Could not connect" }[state]}</span>
        <button onClick={end} className="ml-auto rounded p-1 text-slate-400 hover:text-slate-100" aria-label="Close live check"><X className="h-5 w-5" /></button>
      </div>
      {err && <p className="mb-2 rounded border border-red-500/40 bg-red-500/10 px-3 py-2 text-sm text-red-200" role="alert">{err}</p>}
      {warning && <p className="mb-2 rounded border border-amber-500/30 bg-amber-500/10 px-3 py-1.5 text-xs text-amber-100">{warning}</p>}
      <div className="grid min-h-0 flex-1 gap-3 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)_20rem]">
        <Pane stream={remote.camera || null} label="Candidate camera" muted refOut={(el) => (camV.current = el)} className="min-h-[14rem]" />
        <Pane stream={remote.screen || null} label="Candidate screen" muted refOut={(el) => (scrV.current = el)} className="min-h-[14rem]" />
        <aside className="flex min-h-0 flex-col gap-3 overflow-auto">
          <Pane stream={local} label="You" muted className="aspect-video" />
          <div className="flex gap-2">
            <Button size="sm" onClick={() => setMicOn(!micOn)} disabled={!local} aria-pressed={!micOn}>{micOn ? <Mic className="h-3.5 w-3.5" /> : <MicOff className="h-3.5 w-3.5" />}{micOn ? "Mute" : "Unmute"}</Button>
            <Button size="sm" onClick={() => setCamOn(!camOn)} disabled={!local} aria-pressed={!camOn}>{camOn ? <Video className="h-3.5 w-3.5" /> : <VideoOff className="h-3.5 w-3.5" />}{camOn ? "Camera off" : "Camera on"}</Button>
          </div>
          <div>
            <div className="mb-1 text-xs font-medium text-slate-300">Ask the candidate</div>
            <div className="flex flex-wrap gap-1.5">{ASKS.map((a) => <button key={a} onClick={() => ask(a)} disabled={state !== "connected"} className="rounded-full border border-slate-700 px-2.5 py-1 text-left text-[11px] text-slate-300 hover:border-teal-500 disabled:opacity-40">{a}</button>)}</div>
            <div className="mt-2 flex gap-2"><input className={inputCls + " h-8 text-xs"} value={msg} onChange={(e) => setMsg(e.target.value)} maxLength={300} placeholder="Type a request" onKeyDown={(e) => e.key === "Enter" && ask(msg)} aria-label="Request to the candidate" />
              <Button size="sm" onClick={() => ask(msg)} disabled={!msg.trim() || state !== "connected"}><Send className="h-3.5 w-3.5" /></Button></div>
          </div>
          <div>
            <div className="mb-1 text-xs font-medium text-slate-300">Evidence{kept ? ` · ${kept} saved` : ""}</div>
            <div className="flex gap-2"><Button size="sm" busy={busy === "camera"} onClick={() => keep("camera")} disabled={!remote.camera}><Camera className="h-3.5 w-3.5" />Camera still</Button>
              <Button size="sm" busy={busy === "screen"} onClick={() => keep("screen")} disabled={!remote.screen}><MonitorUp className="h-3.5 w-3.5" />Screen still</Button></div>
            <textarea className={inputCls + " mt-2 text-xs"} rows={3} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Note for the record: what you saw (saved with stills, and required to stop the attempt)" aria-label="Note for the record" />
          </div>
          <div className="mt-auto space-y-2 border-t border-slate-800 pt-3">
            {!stopOpen ? <Button variant="danger" className="w-full" onClick={() => setStopOpen(true)}><ShieldAlert className="h-4 w-4" />Stop this attempt…</Button> : (
              <div className="rounded-lg border border-red-500/40 bg-red-500/10 p-2.5 text-xs text-red-100">
                Every problem is submitted as it stands and marked as stopped by the proctor. Your note goes to the evaluator; the candidate only sees that the proctor stopped the attempt.
                <div className="mt-2 flex gap-2"><Button size="sm" variant="danger" busy={busy === "stop"} disabled={note.trim().length < 10} reason="Write a note of at least 10 characters first" onClick={stop}>Stop with this note</Button>
                  <Button size="sm" variant="ghost" onClick={() => setStopOpen(false)}>Cancel</Button></div>
              </div>)}
            <Button className="w-full" onClick={end}><PhoneOff className="h-4 w-4" />End live check</Button>
            {state === "connecting" && <p className="flex items-center gap-1.5 text-[11px] text-slate-500"><Loader2 className="h-3 w-3 animate-spin" />The candidate's page joins within a few seconds while their attempt is open.</p>}
          </div>
        </aside>
      </div>
      <audio ref={audio} autoPlay />
    </div>
  );
}
