"use client";
/* Live proctoring during the attempt: periodic still photos plus detection of no face, another person, a phone,
   looking away and sustained talking. Runs on the candidate's device; only stills and signals are sent. */
import { api } from "./api";
import { createAnalyser, micLevel, snapshot, type Analyser, type Frame } from "./vision";
import { Baseline } from "./headpose";
import { createFaceId } from "./faceid";

type Opts = { sid: string; video: HTMLVideoElement; stream: MediaStream; camera: boolean; identity?: boolean; mic: boolean;
  report: (type: string, meta: Record<string, any>) => void; onStatus?: (s: string) => void };

const TICK_MS = 1200, PERIODIC_MS = 60_000, COOLDOWN_MS = 60_000;
// Adaptive rate: a check slower than SLOW_MS (a weak laptop) spaces the next one out, up to MAX_TICK_MS.
const SLOW_MS = 150, MAX_TICK_MS = 3600;
const FACE_RECHECK_MS = 600_000;   // identity re-check every 10 minutes, and when a face comes back into view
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

  let analyser: Analyser | null = null, nextTick = TICK_MS, checks = 0;
  const faceId = o.identity ? createFaceId() : null;
  let lastFaceCheck = Date.now(), faceGone = 0, checking = false;
  const verifyFace = async (f: Frame, reason: "periodic" | "face_returned") => {
    if (!faceId || checking) return;
    checking = true; lastFaceCheck = Date.now();
    try {
      const vec = await faceId.describe(o.video, f);
      if (vec) {
        const r = await api<{ enrolled: boolean; match?: boolean }>(`/sessions/${o.sid}/identity/verify`, { body: { embedding: vec, reason } });
        if (r.enrolled && r.match === false) { await upload("event", "identity_mismatch", {}); o.onStatus?.("Face check did not match — recorded for the evaluator"); }
      }
    } catch { /* the server notices missing re-checks on its own */ } finally { checking = false; }
  };
  if (o.camera) createAnalyser().then((a) => { if (stopped) a.close(); else { analyser = a; o.onStatus?.("Monitoring active"); } })
    .catch(() => o.onStatus?.("Monitoring active (photos only)"));
  const tick = async () => {
    if (stopped) return;
    const t = performance.now(), dt = t - lastTick; lastTick = t;
    try {
      if (o.camera && Date.now() - lastPeriodic > PERIODIC_MS && o.video.videoWidth) { lastPeriodic = Date.now(); upload("periodic", null, {}); }
      if (o.camera && analyser) {
        // In a worker the phone detector runs on every check; on the main thread or a slow laptop, every second
        // check, and always right after a possible phone so two detections in a row still confirm it quickly.
        const fast = analyser.mode === "worker" && nextTick === TICK_MS;
        const withObjects = fast || checks % 2 === 0 || phoneHits > 0;
        checks++;
        const f = await analyser.analyse(o.video, withObjects);
        if (f?.ms !== undefined) nextTick = f.ms > SLOW_MS * 2 ? MAX_TICK_MS : f.ms > SLOW_MS ? TICK_MS * 2 : TICK_MS;
        if (f) {
          hold("face_missing", f.faces === 0, { faces: 0 });
          if (faceId) {
            if (f.faces === 0) faceGone = faceGone || Date.now();
            else if (f.faces === 1 && f.box) {
              const back = faceGone && Date.now() - faceGone > 6000;
              if (faceGone) faceGone = 0;
              if (back) verifyFace(f, "face_returned");
              else if (Date.now() - lastFaceCheck > FACE_RECHECK_MS) verifyFace(f, "periodic");
            }
          }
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
          if (f.phone >= 0) phoneHits = f.phone >= 0.45 ? phoneHits + 1 : 0;   // -1: detector skipped this check
          if (phoneHits >= 2) { phoneHits = 0; flag("phone_detected", { score: Math.round(f.phone * 100) / 100 }); }
        }
      }
      if (mic) {
        const l = mic.read();
        voiceMs = l > 0.15 ? voiceMs + dt : Math.max(0, voiceMs - dt / 2);   // sustained, not a single cough
        if (voiceMs >= NEED.voice_detected) { voiceMs = 0; flag("voice_detected", { level: Math.round(l * 100) / 100, seconds: NEED.voice_detected / 1000 }); }
      }
    } catch { /* skip this frame */ }
    setTimeout(tick, nextTick);
  };
  setTimeout(tick, 1500);
  return () => { stopped = true; mic?.close(); analyser?.close(); faceId?.close(); };
}
