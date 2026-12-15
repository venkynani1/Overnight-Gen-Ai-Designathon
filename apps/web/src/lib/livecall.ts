"use client";
/* Live checks: browser-to-browser video between the proctor and the candidate (WebRTC). The server only passes the
   connection set-up messages, which both sides poll for. Nothing is recorded.

   The proctor's browser makes the offer with five media lines in a fixed order, so each side knows which is which:
     0 proctor camera → candidate      1 proctor microphone → candidate
     2 candidate camera → proctor      3 candidate screen → proctor      4 candidate microphone → proctor */
import { api } from "./api";

export type Ice = { iceServers: RTCIceServer[]; relay: boolean; warning?: string };
type Signal = { seq: number; kind: string; payload: any };
export type CallState = "connecting" | "connected" | "reconnecting" | "ended" | "failed";

function pump(cid: string, onSignal: (s: Signal) => void | Promise<void>, onEnd: (attempt: string) => void) {
  let after = 0, stopped = false, t0 = Date.now();
  const loop = async () => {
    if (stopped) return;
    try {
      const r = await api<{ status: string; attempt: string; signals: Signal[]; last: number }>(`/live-calls/${cid}/signals?after=${after}`);
      for (const s of r.signals) await onSignal(s);
      after = r.last;
      if (r.status === "ENDED") { stopped = true; onEnd(r.attempt); return; }
    } catch { /* a missed poll is retried */ }
    setTimeout(loop, Date.now() - t0 < 30_000 ? 700 : 2000);   // quick while connecting, gentle after
  };
  loop();
  return () => { stopped = true; };
}

const send = (cid: string, kind: string, payload: any = {}) => api(`/live-calls/${cid}/signals`, { body: { kind, payload } }).catch(() => null);

function watch(pc: RTCPeerConnection, onState: (s: CallState) => void) {
  pc.onconnectionstatechange = () => {
    const s = pc.connectionState;
    onState(s === "connected" ? "connected" : s === "failed" ? "failed" : s === "disconnected" ? "reconnecting" : s === "closed" ? "ended" : "connecting");
  };
}

function trickle(pc: RTCPeerConnection, cid: string) {
  const early: RTCIceCandidateInit[] = [];
  pc.onicecandidate = (e) => { if (e.candidate) send(cid, "ice", e.candidate.toJSON()); };
  return {
    async add(c: RTCIceCandidateInit) {
      if (!pc.remoteDescription) { early.push(c); return; }
      try { await pc.addIceCandidate(c); } catch { /* stale candidate */ }
    },
    async flush() { for (const c of early.splice(0)) { try { await pc.addIceCandidate(c); } catch { /* stale */ } } },
  };
}

/** Proctor side: start a call to a running attempt and receive the candidate's camera, screen and microphone. */
export async function proctorCall(sid: string, o: {
  local: MediaStream | null;
  onRemote: (r: { camera?: MediaStream; screen?: MediaStream; mic?: MediaStream }) => void;
  onState: (s: CallState) => void; onEnd: (attempt: string) => void;
}) {
  const call = await api<{ id: string; ice: Ice }>(`/review/sessions/${sid}/live-call`, { body: {} });
  const pc = new RTCPeerConnection({ iceServers: call.ice.iceServers });
  watch(pc, o.onState);
  const ice = trickle(pc, call.id);
  const cam = o.local?.getVideoTracks()[0], mic = o.local?.getAudioTracks()[0];
  pc.addTransceiver(cam || "video", { direction: cam ? "sendonly" : "inactive", ...(o.local && cam ? { streams: [o.local] } : {}) });
  pc.addTransceiver(mic || "audio", { direction: mic ? "sendonly" : "inactive", ...(o.local && mic ? { streams: [o.local] } : {}) });
  pc.addTransceiver("video", { direction: "recvonly" });
  pc.addTransceiver("video", { direction: "recvonly" });
  pc.addTransceiver("audio", { direction: "recvonly" });
  const slot = ["", "", "camera", "screen", "mic"] as const;
  pc.ontrack = (e) => {
    const i = pc.getTransceivers().indexOf(e.transceiver);
    const name = slot[i];
    if (name) o.onRemote({ [name]: new MediaStream([e.track]) });
  };
  await pc.setLocalDescription(await pc.createOffer());
  await send(call.id, "offer", pc.localDescription!.toJSON());
  const stop = pump(call.id, async (s) => {
    if (s.kind === "answer") { await pc.setRemoteDescription(s.payload); await ice.flush(); }
    else if (s.kind === "ice") await ice.add(s.payload);
  }, (attempt) => { pc.close(); o.onState("ended"); o.onEnd(attempt); });
  return {
    id: call.id, relay: call.ice.relay, warning: call.ice.warning,
    message: (text: string) => send(call.id, "message", { text }),
    async end(note?: string) { stop(); pc.close(); await api(`/live-calls/${call.id}/end`, { body: { note: note || null } }).catch(() => null); },
  };
}

/** Candidate side: answer the proctor's call with the camera, the shared screen and the microphone. */
export function candidateAnswer(call: { id: string; ice: Ice }, o: {
  camera: MediaStream | null; screen: MediaStream | null;
  onProctor: (s: MediaStream) => void; onMessage: (text: string) => void; onState: (s: CallState) => void; onEnd: () => void;
}) {
  const pc = new RTCPeerConnection({ iceServers: call.ice.iceServers });
  watch(pc, o.onState);
  const ice = trickle(pc, call.id);
  const proctor = new MediaStream();
  pc.ontrack = (e) => { proctor.addTrack(e.track); o.onProctor(proctor); };
  const stop = pump(call.id, async (s) => {
    if (s.kind === "offer") {
      await pc.setRemoteDescription(s.payload);
      await ice.flush();
      const t = pc.getTransceivers();
      const mine: [number, MediaStreamTrack | undefined][] = [[2, o.camera?.getVideoTracks()[0]], [3, o.screen?.getVideoTracks()[0]], [4, o.camera?.getAudioTracks()[0]]];
      for (const [i, track] of mine) {
        if (!t[i]) continue;
        if (track) { await t[i].sender.replaceTrack(track); t[i].direction = "sendonly"; } else t[i].direction = "inactive";
      }
      if (t[0]) t[0].direction = "recvonly";
      if (t[1]) t[1].direction = "recvonly";
      await pc.setLocalDescription(await pc.createAnswer());
      await send(call.id, "answer", pc.localDescription!.toJSON());
    } else if (s.kind === "ice") await ice.add(s.payload);
    else if (s.kind === "message") o.onMessage(String(s.payload?.text || ""));
  }, () => { pc.close(); o.onState("ended"); o.onEnd(); });
  return {
    /** The screen share was restarted: send the new track without a new connection. */
    async replaceScreen(s: MediaStream | null) { const t = pc.getTransceivers()[3]; if (t) await t.sender.replaceTrack(s?.getVideoTracks()[0] || null); },
    close() { stop(); pc.close(); },
  };
}

/** A JPEG still of a video element, for evidence. */
export function still(v: HTMLVideoElement, width = 960): string | null {
  if (!v.videoWidth) return null;
  const c = document.createElement("canvas");
  c.width = Math.min(width, v.videoWidth); c.height = Math.round((c.width * v.videoHeight) / v.videoWidth);
  c.getContext("2d")!.drawImage(v, 0, 0, c.width, c.height);
  return c.toDataURL("image/jpeg", 0.8);
}
