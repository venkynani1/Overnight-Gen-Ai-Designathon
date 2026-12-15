"use client";
/* Live proctoring during the attempt: periodic still photos plus detection of no face, another person, a phone,
   looking away and sustained talking. Runs on the candidate's device; only stills and signals are sent. */
import { api } from "./api";
import { createAnalyser, micLevel, snapshot, type Analyser, type Frame } from "./vision";
import { Baseline } from "./headpose";
import { createFaceId } from "./faceid";

type Opts = { sid: string; video: HTMLVideoElement; stream: MediaStream; camera: boolean; identity?: boolean; mic: boolean;
  report: (type: string, meta: Record<string, any>) => void; onStatus?: (s: string) => void };

const TICK_MS = 500, PERIODIC_MS = 60_000, COOLDOWN_MS = 30_000;
// Adaptive rate: a check slower than SLOW_MS (a weak laptop) spaces the next one out, up to MAX_TICK_MS.
const SLOW_MS = 150, MAX_TICK_MS = 2400;
const DEEP_EVERY = 3;              // the larger phone detector runs on every 3rd check (worker only)
const FACE_RECHECK_MS = 600_000;   // identity re-check every 10 minutes, and when a face comes back into view
// sustained-movement windows; looking down needs longer because candidates look at the keyboard all the time
const NEED = { face_missing: 3000, multiple_faces: 1500, looking_away: 3000, looking_down: 8000, voice_detected: 5000, background_noise: 8000,
  eyes_off_screen: 3000, lip_movement: 6000 };
const PHONE_SCORE = 0.28;          // a phone in 2 of the last 4 checks at this score (hand-held phones score low)
const PHONE_SURE = 0.5;            // one check this sure is enough
const GAZE_OFF = 0.55;             // eyes turned well to the side (or up) while the head faces the screen
const TURNS_IN = 30_000, TURNS_NEED = 4;   // 4 separate turns of the head away within 30 s
const JAW_MOVING = 0.06;           // spread of mouth opening over the last 3 s that means talking or mouthing
const NOISE_LEARN_MS = 8000;       // quiet-room level learnt over the first seconds, so a noisy room is judged against itself
const LABEL: Record<string, string> = { face_missing: "No face in view", multiple_faces: "Another person in view", phone_detected: "Mobile phone detected",
  looking_away: "Looking away from the screen", looking_down: "Looking down for a long time", voice_detected: "Sustained talking detected", background_noise: "Loud background noise",
  eyes_off_screen: "Eyes off the screen", head_turning: "Head turning away repeatedly", lip_movement: "Mouth moving as if talking" };

export function startMonitor(o: Opts): () => void {
  let stopped = false;
  const since: Record<string, number> = {}, lastSent: Record<string, number> = {};
  let phoneHist: number[] = [], lastPeriodic = 0;
  const debug = (() => { try { return localStorage.getItem("hexaiq-debug-vision") === "1"; } catch { return false; } })();
  let lastDir: string | null = null, turns: number[] = [], jawHist: { t: number; v: number }[] = [];
  const neutral = new Baseline(8);   // this candidate's own straight-ahead pose, learnt from the first frames
  const mic = o.mic ? (() => { try { return micLevel(o.stream); } catch { return null; } })() : null;
  let voiceMs = 0, noiseMs = 0, lastTick = performance.now();
  const started = performance.now(), learnt: number[] = [];
  let quiet = -1;   // the room's normal level, once learnt
  let blindSince = 0, degradedSent = false;
  const degraded = (reason: string) => {
    if (degradedSent) return;
    degradedSent = true;
    o.report("monitoring_degraded", { reason });
    o.onStatus?.("Camera checks are not running on this device — recorded for the evaluator");
  };
  if (o.mic && !mic) degraded("microphone_analyser_failed");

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
  if (o.camera) createAnalyser().then((a) => { if (debug) console.debug("[vision] analyser", a.mode); if (stopped) a.close(); else { analyser = a; o.onStatus?.("Monitoring active"); } })
    .catch((e) => { o.onStatus?.("Monitoring active (photos only)"); degraded(`vision_failed: ${String(e?.message || e).slice(0, 120)}`); });
  const tick = async () => {
    if (stopped) return;
    const t = performance.now(), dt = t - lastTick; lastTick = t;
    try {
      if (o.camera && Date.now() - lastPeriodic > PERIODIC_MS && o.video.videoWidth) { lastPeriodic = Date.now(); upload("periodic", null, {}); }
      if (o.camera && analyser) {
        // In a worker the phone detector runs on every check; on the main thread or a slow laptop, every second
        // check, and always right after a possible phone so two detections in a row still confirm it quickly.
        const fast = analyser.mode === "worker" && nextTick <= TICK_MS * 2;
        const withObjects = fast || checks % 2 === 0 || phoneHist.some((x) => x >= PHONE_SCORE);
        const deep = analyser.mode === "worker" && withObjects && (checks % DEEP_EVERY === 0 || phoneHist.some((x) => x >= 0.15));
        checks++;
        const f = await analyser.analyse(o.video, withObjects, deep);
        if (f?.ms !== undefined) nextTick = f.ms > SLOW_MS * 2 ? MAX_TICK_MS : f.ms > SLOW_MS ? TICK_MS * 2 : TICK_MS;
        if (!f) { blindSince = blindSince || Date.now(); if (Date.now() - blindSince > 30_000) degraded("no_frames_30s"); }
        if (f && debug) console.debug("[vision]", JSON.stringify({ faces: f.faces, phone: f.phone, deep: f.deep, people: f.people, ms: Math.round(f.ms || 0), gaze: f.gaze, jaw: f.jaw }));
        if (f) {
          blindSince = 0;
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
          // another face close up, or another body anywhere in view (the face model only sees faces near the camera)
          const people = f.people ?? -1;
          if (people >= 0 || f.faces > 1) hold("multiple_faces", f.faces > 1 || people >= 2, { faces: f.faces, ...(people >= 0 ? { people } : {}) });
          if (f.faces === 1 && f.pose) {
            neutral.add(f.pose);
            const dir = neutral.direction(f.pose), d = neutral.delta(f.pose);
            const meta = d ? { direction: dir, yaw: Math.round(d.yaw), pitch: Math.round(d.pitch) } : {};
            hold("looking_away", dir === "left" || dir === "right" || dir === "up", meta);
            hold("looking_down", dir === "down", meta);
            // glancing away again and again (notes, another screen, someone off camera), even if each glance is short
            const side = dir === "left" || dir === "right" ? dir : null;
            if (side && side !== lastDir) {
              const now = Date.now();
              turns = [...turns.filter((x) => now - x < TURNS_IN), now];
              if (turns.length >= TURNS_NEED) { flag("head_turning", { turns: turns.length, seconds: TURNS_IN / 1000 }); turns = []; }
            }
            lastDir = side;
            // eyes turned to the side or up while the head still faces the screen
            const g = f.gaze;
            const eyeSide = g && !dir ? (g.left > GAZE_OFF ? "left" : g.right > GAZE_OFF ? "right" : g.up > GAZE_OFF ? "up" : null) : null;
            hold("eyes_off_screen", !!eyeSide, eyeSide ? { direction: eyeSide } : {});
          } else {
            // no 3D pose from this browser: fall back to the distance-independent 2D ratio
            hold("looking_away", f.faces === 1 && f.yaw !== null && Math.abs(f.yaw) > 0.55, { yaw: Math.round((f.yaw || 0) * 100) / 100 });
            hold("looking_down", false, {});
          }
          // mouth opening and closing for several seconds: talking or mouthing answers, even with no sound
          if (f.faces === 1 && f.jaw !== null && f.jaw !== undefined) {
            const now = Date.now();
            jawHist = [...jawHist.filter((x) => now - x.t < 3000), { t: now, v: f.jaw }];
            const vs = jawHist.map((x) => x.v), mean = vs.reduce((a, b) => a + b, 0) / vs.length;
            const spread = Math.sqrt(vs.reduce((a, b) => a + (b - mean) ** 2, 0) / vs.length);
            hold("lip_movement", vs.length >= 4 && spread > JAW_MOVING, { spread: Math.round(spread * 100) / 100 });
          } else hold("lip_movement", false, {});
          if (f.phone >= 0) {   // -1: detector skipped this check
            phoneHist = [...phoneHist, f.phone].slice(-4);
            if (f.phone >= PHONE_SURE || phoneHist.filter((x) => x >= PHONE_SCORE).length >= 2) {
              flag("phone_detected", { score: Math.round(Math.max(...phoneHist) * 100) / 100, ...(f.deep ? { detector: "large" } : {}) });
              phoneHist = [];
            }
          }
        }
      }
      if (mic) {
        const l = mic.read();
        voiceMs = l > 0.15 ? voiceMs + dt : Math.max(0, voiceMs - dt / 2);   // sustained, not a single cough
        if (voiceMs >= NEED.voice_detected) { voiceMs = 0; flag("voice_detected", { level: Math.round(l * 100) / 100, seconds: NEED.voice_detected / 1000 }); }
        if (quiet < 0) {
          learnt.push(l);
          if (t - started > NOISE_LEARN_MS) { const v = [...learnt].sort((a, b) => a - b); quiet = v[Math.floor(v.length / 2)] || 0; }
        } else {
          // well above this room's normal level for 8 s: a TV, people talking nearby, traffic
          const loud = l > Math.max(0.06, quiet * 3);
          noiseMs = loud ? noiseMs + dt : Math.max(0, noiseMs - dt / 2);
          if (noiseMs >= NEED.background_noise) { noiseMs = 0; flag("background_noise", { level: Math.round(l * 100) / 100, room: Math.round(quiet * 100) / 100 }); }
        }
      }
    } catch { /* skip this frame */ }
    setTimeout(tick, nextTick);
  };
  setTimeout(tick, 1000);
  return () => { stopped = true; mic?.close(); analyser?.close(); faceId?.close(); };
}
