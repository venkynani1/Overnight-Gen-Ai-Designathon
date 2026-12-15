"use client";
/* Candidate side of live proctoring:
   - the required screen share (the whole screen, asked for at the start; stopping it is a warning and blocks the page
     until it is shared again), and
   - answering a live check: the proctor's camera and requests appear in a corner panel; nothing is recorded. */
import { MonitorUp, ShieldCheck } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { candidateAnswer, type CallState, type Ice } from "@/lib/livecall";
import { Button } from "@/components/ui";

export function useScreenShare(required: boolean, active: boolean, report: (type: string, meta?: Record<string, any>) => void) {
  const [stream, setStream] = useState<MediaStream | null>(null);
  const [error, setError] = useState<string | null>(null);
  const live = useRef<MediaStream | null>(null);
  const share = useCallback(async () => {
    setError(null);
    try {
      const st = await navigator.mediaDevices.getDisplayMedia({ video: { displaySurface: "monitor", frameRate: 5 } as MediaTrackConstraints, audio: false,
        ...({ monitorTypeSurfaces: "include", selfBrowserSurface: "exclude", surfaceSwitching: "exclude" } as any) });
      const track = st.getVideoTracks()[0];
      const surface = (track?.getSettings() as any)?.displaySurface;
      if (surface && surface !== "monitor") {   // a window or a tab: not enough
        st.getTracks().forEach((t) => t.stop());
        setError("Share your entire screen, not a window or a tab. Choose the “Entire screen” option.");
        return;
      }
      track.onended = () => { if (live.current === st) { live.current = null; setStream(null); report("screen_share_stopped"); } };
      live.current = st; setStream(st);
      report("screen_share_started");
    } catch {
      setError("Screen sharing was not allowed. This assessment needs your entire screen shared to continue.");
    }
  }, [report]);
  useEffect(() => () => { live.current?.getTracks().forEach((t) => t.stop()); live.current = null; }, []);
  useEffect(() => { if (!active) { live.current?.getTracks().forEach((t) => t.stop()); live.current = null; setStream(null); } }, [active]);
  return { stream, share, error, needed: required && active && !stream };
}

export function ScreenShareGate({ share, error, first }: { share: () => void; error: string | null; first: boolean }) {
  return (
    <div className="fixed inset-0 z-[60] grid place-items-center bg-slate-950/95 p-6 backdrop-blur" role="dialog" aria-modal="true" aria-label="Share your screen">
      <div className="max-w-md rounded-xl border border-slate-700 bg-slate-900 p-6 text-center">
        <MonitorUp className="mx-auto h-8 w-8 text-teal-300" aria-hidden />
        <h2 className="mt-3 text-lg font-semibold text-slate-50">{first ? "Share your entire screen to begin" : "Screen sharing stopped"}</h2>
        <p className="mt-2 text-sm text-slate-300">This assessment requires your whole screen to be shared for its full length, so a proctor can check it during a live check. Nothing is recorded.
          {first ? "" : " Stopping the share was recorded as a warning. Your timer keeps running."}</p>
        <Button variant="primary" className="mt-4" onClick={share}><MonitorUp className="h-4 w-4" />Share entire screen</Button>
        {error && <p className="mt-3 text-sm text-red-300" role="alert">{error}</p>}
        <p className="mt-3 text-xs text-slate-500">In the browser&apos;s window, choose “Entire screen”, select your screen, then Share.</p>
      </div>
    </div>
  );
}

type Call = { id: string; status: string; ice: Ice };

/** `nudge` changes when the session event stream says a proctor joined ("live.requested"); otherwise the page
    checks once a minute, so hundreds of candidates do not poll the server. */
export function CandidateLiveCall({ sid, enabled, camera, screen, nudge }: { sid: string; enabled: boolean; camera: MediaStream | null; screen: MediaStream | null; nudge: number }) {
  const [call, setCall] = useState<Call | null>(null);
  const [state, setState] = useState<CallState>("connecting");
  const [proctor, setProctor] = useState<MediaStream | null>(null);
  const [msgs, setMsgs] = useState<{ text: string; at: number }[]>([]);
  const conn = useRef<ReturnType<typeof candidateAnswer> | null>(null);
  const v = useRef<HTMLVideoElement>(null);
  const cam = useRef(camera), scr = useRef(screen);
  cam.current = camera; scr.current = screen;

  useEffect(() => {
    if (!enabled) return;
    let stop = false, timer: ReturnType<typeof setTimeout> | null = null;
    const look = async () => {
      if (stop) return;
      if (!conn.current) {
        try {
          const r = await api<{ call: Call | null }>(`/sessions/${sid}/live-call`);
          if (r.call && !conn.current && !stop) {
            setCall(r.call); setState("connecting"); setMsgs([]);
            conn.current = candidateAnswer(r.call, {
              camera: cam.current, screen: scr.current, onState: setState, onProctor: (s) => setProctor(s),
              onMessage: (text) => setMsgs((m) => [{ text, at: Date.now() }, ...m].slice(0, 5)),
              onEnd: () => { conn.current = null; setCall(null); setProctor(null); },
            });
          }
        } catch { /* try again */ }
      }
      timer = setTimeout(look, 60_000);
    };
    look();
    return () => { stop = true; if (timer) clearTimeout(timer); };
  }, [sid, enabled, nudge]);
  useEffect(() => () => { conn.current?.close(); conn.current = null; }, [sid]);
  useEffect(() => { conn.current?.replaceScreen(screen); }, [screen]);
  useEffect(() => { if (v.current) v.current.srcObject = proctor; }, [proctor]);
  if (!call) return null;
  return (
    <div className="fixed bottom-4 right-4 z-[55] w-[20rem] overflow-hidden rounded-xl border border-violet-400/50 bg-slate-900 shadow-2xl" role="region" aria-label="Live check by the proctor">
      <div className="flex items-center gap-2 border-b border-slate-800 bg-violet-500/15 px-3 py-2 text-sm font-semibold text-slate-50">
        <ShieldCheck className="h-4 w-4 text-violet-300" aria-hidden />Live check by the proctor
        <span className="ml-auto text-[11px] font-normal text-slate-300">{state === "connected" ? "Connected" : state === "reconnecting" ? "Reconnecting…" : state === "failed" ? "Connection failed" : "Connecting…"}</span>
      </div>
      <video ref={v} autoPlay playsInline className="aspect-video w-full bg-black object-cover" aria-label="Proctor camera" />
      <div className="space-y-1.5 p-3 text-sm" aria-live="assertive">
        {msgs.length ? msgs.map((m, i) => <p key={m.at} className={i === 0 ? "rounded bg-amber-500/15 px-2 py-1.5 font-medium text-amber-100" : "text-xs text-slate-400"}>{m.text}</p>)
          : <p className="text-xs text-slate-400">A proctor is checking your camera, microphone and screen. Keep working; follow any request shown here. Nothing is recorded.</p>}
      </div>
    </div>
  );
}
