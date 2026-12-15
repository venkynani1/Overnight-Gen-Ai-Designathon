/* Pure frame analysis shared by the page and the proctoring Web Worker. No DOM access here. */
import type { FaceLandmarkerResult, ObjectDetectorResult } from "@mediapipe/tasks-vision";
import { poseFromMatrix, type Pose } from "./headpose";

export type Box = { x: number; y: number; w: number; h: number };

export type Frame = {
  faces: number;
  box: Box | null;         // normalised face box of the main face
  eyesOpen: boolean | null;
  yaw: number | null;      // -1..1, 0 = facing the camera
  roll: number | null;     // degrees
  pose: Pose | null;       // 3D yaw / pitch / roll in degrees from the facial transformation matrix
  lowerFaceVisible: boolean | null;
  brightness: number;      // 0..255 average of the frame
  faceBrightness: number | null;
  phone: number;           // best "cell phone" score, 0 if none; -1 when the phone detector was skipped this check
  otherDevice: string | null;
  gaze: { left: number; right: number; up: number } | null;   // eye-direction blendshapes 0..1, null without blendshapes
  jaw: number | null;      // jawOpen blendshape 0..1, for mouth movement
  deep?: boolean;          // the larger phone detector also ran on this check
  people?: number;         // people found by the object detector (any distance); -1 when it was skipped this check
  ms?: number;             // time the analysis took
};

export const FACE_OPTIONS = {
  baseOptions: { modelAssetPath: "/vision/face_landmarker.task", delegate: "CPU" as const }, runningMode: "VIDEO" as const, numFaces: 4,
  outputFaceBlendshapes: true, outputFacialTransformationMatrixes: true, minFaceDetectionConfidence: 0.5, minFacePresenceConfidence: 0.5,
};
/** The larger detector (448 px input) finds small, distant or hand-held phones the fast one misses; it runs every
    few checks in the worker. Benchmarked on our phone photos: smallest phone 0.41 vs 0, no false alarms on empty rooms. */
export const OBJECT2_PATH = "/vision/efficientdet_lite2.tflite";
export const OBJECT_OPTIONS = {
  baseOptions: { modelAssetPath: "/vision/efficientdet_lite0.tflite", delegate: "CPU" as const }, runningMode: "VIDEO" as const,
  // "person" catches people the face model cannot: far behind the candidate, side-on or partly in view.
  // A phone held in the hand is often labelled "remote" by this model, so both count as a phone.
  scoreThreshold: 0.3, maxResults: 10, categoryAllowlist: ["cell phone", "remote", "laptop", "book", "person"],
};

/** Average luminance of the whole frame and of the face box, from a small RGBA copy of the frame. */
export function luminance(d: Uint8ClampedArray, w: number, h: number, box: Box | null): [number, number | null] {
  let all = 0, face = 0, fn = 0;
  for (let i = 0, p = 0; i < d.length; i += 4, p++) {
    const l = 0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2];
    all += l;
    if (box) { const x = (p % w) / w, y = Math.floor(p / w) / h; if (x >= box.x && x <= box.x + box.w && y >= box.y && y <= box.y + box.h) { face += l; fn++; } }
  }
  return [all / Math.max(1, d.length / 4), fn ? face / fn : null];
}

export function faceSummary(fr: FaceLandmarkerResult) {
  const lms = fr.faceLandmarks || [];
  let box: Box | null = null, yaw: number | null = null, roll: number | null = null, eyesOpen: boolean | null = null,
    lower: boolean | null = null, pose: Pose | null = null, gaze: Frame["gaze"] = null, jaw: number | null = null;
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
    if (bs.length) {
      // both eyes turned the same way: towards the subject's left the left eye looks out and the right eye looks in
      gaze = { left: (g("eyeLookOutLeft") + g("eyeLookInRight")) / 2, right: (g("eyeLookInLeft") + g("eyeLookOutRight")) / 2, up: (g("eyeLookUpLeft") + g("eyeLookUpRight")) / 2 };
      jaw = g("jawOpen");
    }
    const chin = p[152], mouth = p[13];
    lower = chin.y <= 1.02 && mouth.y < chin.y;
  }
  return { faces: lms.length, box, yaw, roll, pose, eyesOpen, lowerFaceVisible: lower, gaze, jaw };
}

export function objectSummary(obj: ObjectDetectorResult | null, extra: ObjectDetectorResult | null = null) {
  if (!obj) return { phone: -1, otherDevice: null, people: -1 };
  const dets = [...(obj.detections || []), ...(extra?.detections || [])];
  const name = (d: (typeof dets)[number]) => d.categories[0]?.categoryName, score = (d: (typeof dets)[number]) => d.categories[0]?.score ?? 0;
  const phone = Math.max(0, ...dets.filter((d) => name(d) === "cell phone").map(score), ...dets.filter((d) => name(d) === "remote").map((d) => score(d) * 0.9));
  // people from the fast detector only: the two detectors would count the same person twice
  const people = (obj.detections || []).filter((d) => name(d) === "person" && score(d) >= 0.4).length;
  const other = dets.find((d) => (name(d) === "laptop" || name(d) === "book") && score(d) > 0.5);
  return { phone, otherDevice: other ? name(other) || null : null, people };
}


/** MediaPipe's loader script ends with a UMD block that calls the page's AMD `define` when one exists. The code
    editor (Monaco) installs one, which turns that call into an error. Hiding only the `amd` marker while the models
    load makes the script use its plain global instead; Monaco's own modules never check the marker. */
export async function withoutAmd<T>(fn: () => Promise<T>): Promise<T> {
  const d = typeof window !== "undefined" ? (window as any).define : undefined;
  const amd = d?.amd;
  if (amd) d.amd = undefined;
  try { return await fn(); } finally { if (amd) d.amd = amd; }
}
