"use client";
/* In-browser proctoring vision. Models are served from this site (/vision) so an exam never depends on a third-party CDN.
   Nothing here uploads video: callers decide when a single still frame is sent as evidence. */
import type { FaceLandmarker as FL, ObjectDetector as OD } from "@mediapipe/tasks-vision";
import { FACE_OPTIONS, OBJECT_OPTIONS, faceSummary, luminance, objectSummary, withoutAmd, type Box, type Frame } from "./vision-core";

let loading: Promise<{ face: FL; objects: OD }> | null = null;

export type { Frame } from "./vision-core";

export function loadVision() {
  if (!loading) {
    loading = (async () => {
      const { FilesetResolver, FaceLandmarker, ObjectDetector } = await import("@mediapipe/tasks-vision");
      return withoutAmd(async () => {
        const files = await FilesetResolver.forVisionTasks("/vision");
        const face = await FaceLandmarker.createFromOptions(files, FACE_OPTIONS);
        const objects = await ObjectDetector.createFromOptions(files, OBJECT_OPTIONS);
        return { face, objects };
      });
    })();
    loading.catch(() => { loading = null; });
  }
  return loading;
}

let canvas: HTMLCanvasElement | null = null;
function frameLuminance(video: HTMLVideoElement, box: Box | null): [number, number | null] {
  canvas = canvas || document.createElement("canvas");
  const w = 64, h = Math.max(1, Math.round((64 * video.videoHeight) / Math.max(1, video.videoWidth)));
  canvas.width = w; canvas.height = h;
  const ctx = canvas.getContext("2d", { willReadFrequently: true })!;
  ctx.drawImage(video, 0, 0, w, h);
  return luminance(ctx.getImageData(0, 0, w, h).data, w, h, box);
}

/** Main-thread analysis (selfie check, and the fallback when Web Workers are unavailable). */
export async function analyse(video: HTMLVideoElement, ts = performance.now(), withObjects = true): Promise<Frame | null> {
  if (!video.videoWidth || video.readyState < 2) return null;
  const { face, objects } = await loadVision();
  const t0 = performance.now();
  const f = faceSummary(face.detectForVideo(video, ts));
  const o = objectSummary(withObjects ? objects.detectForVideo(video, ts + 0.1) : null);
  const [brightness, faceBrightness] = frameLuminance(video, f.box);
  return { ...f, ...o, brightness, faceBrightness, ms: performance.now() - t0 };
}

export type Analyser = { mode: "worker" | "main"; analyse: (video: HTMLVideoElement, withObjects: boolean, deep?: boolean) => Promise<Frame | null>; close: () => void };

/** Runs the models in a Web Worker when the browser can (Chrome and Edge can), otherwise on the main thread. */
export async function createAnalyser(): Promise<Analyser> {
  const main: Analyser = { mode: "main", analyse: (v, o) => analyse(v, performance.now(), o), close: () => {} };
  if (typeof Worker === "undefined" || typeof OffscreenCanvas === "undefined" || typeof createImageBitmap === "undefined") {
    await loadVision();
    return main;
  }
  try {
    const worker = new Worker(new URL("./vision.worker.ts", import.meta.url), { type: "module" });
    const pending = new Map<number, (f: Frame | null) => void>();
    let seq = 0;
    await new Promise<void>((resolve, reject) => {
      const t = setTimeout(() => reject(new Error("worker start timed out")), 45000);
      worker.onmessage = (e) => {
        const m = e.data;
        if (m.type === "ready") { clearTimeout(t); resolve(); }
        else if (m.type === "frame") { pending.get(m.id)?.(m.frame); pending.delete(m.id); }
        else if (m.type === "error") {
          if (m.id < 0) { clearTimeout(t); reject(new Error(m.message)); }
          else { pending.get(m.id)?.(null); pending.delete(m.id); }
        }
      };
      worker.onerror = (ev) => { clearTimeout(t); reject(new Error(ev.message || "worker failed")); };
      worker.postMessage({ type: "init" });
    });
    return {
      mode: "worker",
      async analyse(video, withObjects, deep = false) {
        if (!video.videoWidth || video.readyState < 2) return null;
        const bmp = await createImageBitmap(video);
        const id = ++seq;
        return new Promise<Frame | null>((resolve) => {
          pending.set(id, resolve);
          worker.postMessage({ type: "frame", id, bmp, ts: performance.now(), objects: withObjects, deep }, [bmp]);
        });
      },
      close() { worker.terminate(); pending.forEach((r) => r(null)); pending.clear(); },
    };
  } catch (err) {
    console.warn("[vision] worker unavailable, using the main thread:", String((err as Error)?.message || err));
    await loadVision();   // workers blocked (policy or old browser): same models on the main thread
    return main;
  }
}

export type Check = { id: string; label: string; ok: boolean; hint: string };

/** The eight selfie guidelines, judged on the latest frame (and movement since the previous one). */
export function selfieChecks(f: Frame, prev: Frame | null): Check[] {
  const b = f.box;
  const cx = b ? b.x + b.w / 2 : 0, cy = b ? b.y + b.h / 2 : 0;
  const moved = b && prev?.box ? Math.abs(cx - (prev.box.x + prev.box.w / 2)) + Math.abs(cy - (prev.box.y + prev.box.h / 2)) : 1;
  const lit = f.brightness > 60 && (f.faceBrightness ?? 0) > 70 && (f.faceBrightness ?? 0) > f.brightness * 0.75;
  return [
    { id: "fill", label: "Fill the oval with your face", ok: !!b && b.h > 0.32 && b.h < 0.8, hint: b && b.h <= 0.32 ? "Move closer" : b && b.h >= 0.8 ? "Move back" : "Show your face" },
    { id: "centre", label: "Keep your face in the middle", ok: !!b && Math.abs(cx - 0.5) < 0.13 && Math.abs(cy - 0.5) < 0.16, hint: "Centre your face in the oval" },
    { id: "alone", label: "No one else in view", ok: f.faces === 1, hint: f.faces > 1 ? "Only you may appear" : "No face found" },
    { id: "visible", label: "Whole face visible (no mask, scarf or cap)", ok: f.faces === 1 && f.lowerFaceVisible === true && !!b && b.y > -0.02, hint: "Uncover your face, hairline and chin" },
    { id: "eyes", label: "Eyes open, no sunglasses", ok: f.eyesOpen === true, hint: "Look at the camera with your eyes open" },
    { id: "light", label: "Good light on your face", ok: lit, hint: f.brightness <= 60 ? "Too dark — face a lamp or window" : "Light is behind you — turn towards it" },
    { id: "still", label: "Hold still", ok: moved < 0.02, hint: "Stay still for a moment" },
    { id: "straight", label: "Look straight at the camera", ok: f.yaw !== null && Math.abs(f.yaw) < 0.3 && Math.abs(f.roll ?? 0) < 12, hint: "Face the camera, head level" },
  ];
}

export function snapshot(video: HTMLVideoElement, width = 320, quality = 0.6): string {
  const c = document.createElement("canvas");
  c.width = width; c.height = Math.round((width * video.videoHeight) / Math.max(1, video.videoWidth));
  c.getContext("2d")!.drawImage(video, 0, 0, c.width, c.height);
  return c.toDataURL("image/jpeg", quality);
}

/** Microphone level 0..1 (RMS), for the audio check and for detecting sustained talking. */
export function micLevel(stream: MediaStream) {
  const AC = (window.AudioContext || (window as any).webkitAudioContext) as typeof AudioContext;
  const ctx = new AC();
  const src = ctx.createMediaStreamSource(stream);
  const an = ctx.createAnalyser(); an.fftSize = 1024; src.connect(an);
  const buf = new Float32Array(an.fftSize);
  return {
    read() { an.getFloatTimeDomainData(buf); let s = 0; for (const v of buf) s += v * v; return Math.min(1, Math.sqrt(s / buf.length) * 6); },
    close() { try { src.disconnect(); ctx.close(); } catch { /* already closed */ } },
  };
}

/** Microphone settings for proctoring: the browser's noise suppression and auto gain hide exactly the background
    noise and voices the check must hear, so they are off. Nothing is recorded; only the level is read. */
export const PROCTOR_AUDIO: MediaTrackConstraints = { noiseSuppression: false, echoCancellation: false, autoGainControl: false };
