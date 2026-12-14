"use client";
/* Live proctoring during the attempt: periodic still photos plus detection of no face, another person, a phone,
   looking away and sustained talking. Runs on the candidate's device; only stills and signals are sent. */
import { api } from "./api";
import { analyse, loadVision, micLevel, snapshot } from "./vision";
import { Baseline } from "./headpose";

type Opts = { sid: string; video: HTMLVideoElement; stream: MediaStream; camera: boolean; mic: boolean;
  report: (type: string, meta: Record<string, any>) => void; onStatus?: (s: string) => void };

const TICK_MS = 1200, PERIODIC_MS = 60_000, COOLDOWN_MS = 60_000;
// sustained-movement windows; looking down needs longer because candidates look at the keyboard all the time
const NEED = { face_missing: 6000, multiple_faces: 2500, looking_away: 8000, looking_down: 15000, voice_detected: 5000 };
const LABEL: Record<string, string> = { face_missing: "No face in view", multiple_faces: "Another person in view", phone_detected: "Mobile phone detected",
  looking_away: "Looking away from the screen", looking_down: "Looking down for a long time", voice_detected: "Sustained talking detected" };

export function startMonitor(o: Opts): () => void {
  let stopped = false;
  const since: Record<string, number> = {}, lastSent: Record<string, number> = {};
  let phoneHits = 0, lastPeriodic = 0;
  const neutral = new Baseline(8);   // this candidate's own straight-ahead pose, learnt from the first frames
  const mic = o.mic ? (() => { try { return micLevel(o.stream); } catch { return null; } })() : null;
  let voiceMs = 0, lastTick = performance.now();

  const upload = async (kind: "periodic" | "event", event_type: string | null, meta: Record<string, any>) => {
    if (!o.camera || !o.video.videoWidth) return null;
    try { return (await api(`/sessions/${o.sid}/proctor/snapshot`, { body: { kind, event_type, image: snapshot(o.video), meta } })).id as string; }
    catch { return null; }
  };
  const flag = async (type: string, meta: Record<string, any>) => {
    const now = Date.now();
    if (now - (lastSent[type] || 0) < COOLDOWN_MS) return;
    lastSent[type] = now;
    const snapshot_id = await upload("event", type, meta);
    o.report(type, { ...meta, ...(snapshot_id ? { snapshot_id } : {}) });
    o.onStatus?.(`${LABEL[type] || type} — recorded for the evaluator`);
  };
  const hold = (type: keyof typeof NEED, on: boolean, meta: Record<string, any>) => {
    if (!on) { delete since[type]; return; }
    since[type] = since[type] || Date.now();
    if (Date.now() - since[type] >= NEED[type]) { flag(type, { ...meta, seconds: Math.round((Date.now() - since[type]) / 1000) }); delete since[type]; }
  };

  let vision = false;
  if (o.camera) loadVision().then(() => { vision = true; o.onStatus?.("Monitoring active"); }).catch(() => o.onStatus?.("Monitoring active (photos only)"));
  const tick = async () => {
    if (stopped) return;
    const t = performance.now(), dt = t - lastTick; lastTick = t;
    try {
      if (o.camera && Date.now() - lastPeriodic > PERIODIC_MS && o.video.videoWidth) { lastPeriodic = Date.now(); upload("periodic", null, {}); }
      if (o.camera && vision) {
        const f = await analyse(o.video);
        if (f) {
          hold("face_missing", f.faces === 0, { faces: 0 });
          hold("multiple_faces", f.faces > 1, { faces: f.faces });
          if (f.faces === 1 && f.pose) {
            neutral.add(f.pose);
            const dir = neutral.direction(f.pose), d = neutral.delta(f.pose);
            const meta = d ? { direction: dir, yaw: Math.round(d.yaw), pitch: Math.round(d.pitch) } : {};
            hold("looking_away", dir === "left" || dir === "right" || dir === "up", meta);
            hold("looking_down", dir === "down", meta);
          } else {
            // no 3D pose from this browser: fall back to the distance-independent 2D ratio
            hold("looking_away", f.faces === 1 && f.yaw !== null && Math.abs(f.yaw) > 0.55, { yaw: Math.round((f.yaw || 0) * 100) / 100 });
            hold("looking_down", false, {});
          }
          phoneHits = f.phone >= 0.45 ? phoneHits + 1 : 0;
          if (phoneHits >= 2) { phoneHits = 0; flag("phone_detected", { score: Math.round(f.phone * 100) / 100 }); }
        }
      }
      if (mic) {
        const l = mic.read();
        voiceMs = l > 0.15 ? voiceMs + dt : Math.max(0, voiceMs - dt / 2);   // sustained, not a single cough
        if (voiceMs >= NEED.voice_detected) { voiceMs = 0; flag("voice_detected", { level: Math.round(l * 100) / 100, seconds: NEED.voice_detected / 1000 }); }
      }
    } catch { /* skip this frame */ }
    setTimeout(tick, TICK_MS);
  };
  setTimeout(tick, 1500);
  return () => { stopped = true; mic?.close(); };
}
