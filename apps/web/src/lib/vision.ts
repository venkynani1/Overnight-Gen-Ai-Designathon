"use client";
/* In-browser proctoring vision. Models are served from this site (/vision) so an exam never depends on a third-party CDN.
   Nothing here uploads video: callers decide when a single still frame is sent as evidence. */
import type { FaceLandmarker as FL, ObjectDetector as OD } from "@mediapipe/tasks-vision";
import { poseFromMatrix, type Pose } from "./headpose";

let loading: Promise<{ face: FL; objects: OD }> | null = null;

export function loadVision() {
  if (!loading) {
    loading = (async () => {
      const { FilesetResolver, FaceLandmarker, ObjectDetector } = await import("@mediapipe/tasks-vision");
      const files = await FilesetResolver.forVisionTasks("/vision");
      const face = await FaceLandmarker.createFromOptions(files, {
        baseOptions: { modelAssetPath: "/vision/face_landmarker.task", delegate: "CPU" }, runningMode: "VIDEO", numFaces: 4,
        outputFaceBlendshapes: true, outputFacialTransformationMatrixes: true, minFaceDetectionConfidence: 0.5, minFacePresenceConfidence: 0.5,
      });
      const objects = await ObjectDetector.createFromOptions(files, {
        baseOptions: { modelAssetPath: "/vision/efficientdet_lite0.tflite", delegate: "CPU" }, runningMode: "VIDEO",
        scoreThreshold: 0.35, maxResults: 5, categoryAllowlist: ["cell phone", "laptop", "book"],
      });
      return { face, objects };
    })();
    loading.catch(() => { loading = null; });
  }
  return loading;
}

export type Frame = {
  faces: number;
  box: { x: number; y: number; w: number; h: number } | null;   // normalised face box of the main face
  eyesOpen: boolean | null;
  yaw: number | null;      // -1..1, 0 = facing the camera
  roll: number | null;     // degrees
  pose: Pose | null;       // 3D yaw / pitch / roll in degrees from the facial transformation matrix
  lowerFaceVisible: boolean | null;
  brightness: number;      // 0..255 average of the frame
  faceBrightness: number | null;
  phone: number;           // best "cell phone" score, 0 if none
  otherDevice: string | null;
};

let canvas: HTMLCanvasElement | null = null;
function luminance(video: HTMLVideoElement, box: Frame["box"]): [number, number | null] {
  canvas = canvas || document.createElement("canvas");
  const w = 64, h = Math.max(1, Math.round((64 * video.videoHeight) / Math.max(1, video.videoWidth)));
  canvas.width = w; canvas.height = h;
  const ctx = canvas.getContext("2d", { willReadFrequently: true })!;
  ctx.drawImage(video, 0, 0, w, h);
  const d = ctx.getImageData(0, 0, w, h).data;
  let all = 0, face = 0, fn = 0;
  for (let i = 0, p = 0; i < d.length; i += 4, p++) {
    const l = 0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2];
    all += l;
    if (box) { const x = (p % w) / w, y = Math.floor(p / w) / h; if (x >= box.x && x <= box.x + box.w && y >= box.y && y <= box.y + box.h) { face += l; fn++; } }
  }
  return [all / (d.length / 4), fn ? face / fn : null];
}

export async function analyse(video: HTMLVideoElement, ts = performance.now()): Promise<Frame | null> {
  if (!video.videoWidth || video.readyState < 2) return null;
  const { face, objects } = await loadVision();
  const fr = face.detectForVideo(video, ts);
  const obj = objects.detectForVideo(video, ts + 0.1);
  const lms = fr.faceLandmarks || [];
  let box: Frame["box"] = null, yaw: number | null = null, roll: number | null = null, eyesOpen: boolean | null = null, lower: boolean | null = null, pose: Pose | null = null;
  if (lms.length) {
    // the largest face is the candidate
    const boxes = lms.map((pts) => { const xs = pts.map((p) => p.x), ys = pts.map((p) => p.y); const x = Math.min(...xs), y = Math.min(...ys); return { x, y, w: Math.max(...xs) - x, h: Math.max(...ys) - y }; });
    const i = boxes.reduce((b, cur, k) => (cur.w * cur.h > boxes[b].w * boxes[b].h ? k : b), 0);
    box = boxes[i];
    const p = lms[i];
    const L = p[33], R = p[263], N = p[1];            // eye corners and nose tip (MediaPipe face mesh indices)
    const mid = (L.x + R.x) / 2, span = Math.max(1e-3, Math.abs(R.x - L.x));
    yaw = Math.max(-1, Math.min(1, ((N.x - mid) / span) * 2));
    roll = (Math.atan2(R.y - L.y, R.x - L.x) * 180) / Math.PI;
    const mx = fr.facialTransformationMatrixes?.[i]?.data;
    pose = mx ? poseFromMatrix(mx) : null;
    const bs = fr.faceBlendshapes?.[i]?.categories || [];
    const g = (n: string) => bs.find((c) => c.categoryName === n)?.score ?? 0;
    eyesOpen = bs.length ? Math.max(g("eyeBlinkLeft"), g("eyeBlinkRight")) < 0.55 : null;
    const chin = p[152], mouth = p[13];
    lower = chin.y <= 1.02 && mouth.y < chin.y;
  }
  const [brightness, faceBrightness] = luminance(video, box);
  const dets = obj.detections || [];
  const phone = Math.max(0, ...dets.filter((d) => d.categories[0]?.categoryName === "cell phone").map((d) => d.categories[0].score));
  const other = dets.find((d) => d.categories[0]?.categoryName !== "cell phone" && d.categories[0].score > 0.5)?.categories[0].categoryName || null;
  return { faces: lms.length, box, eyesOpen, yaw, roll, pose, lowerFaceVisible: lower, brightness, faceBrightness, phone, otherDevice: other };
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
