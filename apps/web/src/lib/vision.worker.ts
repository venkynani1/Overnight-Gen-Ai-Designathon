/* Proctoring inference off the main thread. The page sends one ImageBitmap per check (transferred, not copied) and
   gets back a small Frame summary, so typing in the editor never waits for the models. */
import { FaceLandmarker, FilesetResolver, ObjectDetector } from "@mediapipe/tasks-vision";
import { FACE_OPTIONS, OBJECT_OPTIONS, OBJECT2_PATH, faceSummary, luminance, objectSummary, type Frame } from "./vision-core";

type In = { type: "init" } | { type: "frame"; id: number; bmp: ImageBitmap; ts: number; objects: boolean; deep?: boolean };

let face: FaceLandmarker | null = null, objects: ObjectDetector | null = null, deep: ObjectDetector | null = null;
let canvas: OffscreenCanvas | null = null;
const scope = self as unknown as { ModuleFactory?: unknown; postMessage: (m: unknown) => void; onmessage: ((e: MessageEvent<In>) => void) | null };

async function create(files: Awaited<ReturnType<typeof FilesetResolver.forVisionTasks>>, wasm?: unknown) {
  // MediaPipe clears ModuleFactory after creating each task, so with the ES-module loader it is set before each one.
  if (wasm) scope.ModuleFactory = wasm;
  face = await FaceLandmarker.createFromOptions(files, FACE_OPTIONS);
  if (wasm) scope.ModuleFactory = wasm;
  objects = await ObjectDetector.createFromOptions(files, OBJECT_OPTIONS);
  try {   // optional: without it the fast detector still runs on every check
    if (wasm) scope.ModuleFactory = wasm;
    deep = await ObjectDetector.createFromOptions(files, { ...OBJECT_OPTIONS, baseOptions: { ...OBJECT_OPTIONS.baseOptions, modelAssetPath: OBJECT2_PATH },
      scoreThreshold: 0.25, categoryAllowlist: ["cell phone", "remote"] });
  } catch { deep = null; }
}

async function init() {
  // The bundler ships this worker as a classic script, where MediaPipe loads its classic WASM loader with importScripts.
  // A true module worker cannot use importScripts, so there the ES-module loader is imported and handed over instead.
  try {
    await create(await FilesetResolver.forVisionTasks("/vision"));
  } catch {
    face = objects = deep = null;
    const wasm = (await import(/* webpackIgnore: true */ /* turbopackIgnore: true */ `${location.origin}/vision/vision_wasm_module_internal.js`)).default;
    await create(await FilesetResolver.forVisionTasks("/vision", true), wasm);
  }
}

scope.onmessage = async (e: MessageEvent<In>) => {
  const m = e.data;
  try {
    if (m.type === "init") { await init(); scope.postMessage({ type: "ready" }); return; }
    if (!face || !objects) throw new Error("models not loaded");
    const t0 = performance.now();
    const fr = face.detectForVideo(m.bmp, m.ts);
    const obj = m.objects ? objects.detectForVideo(m.bmp, m.ts + 0.1) : null;
    const base = performance.now() - t0;
    const obj2 = m.objects && m.deep && deep ? deep.detectForVideo(m.bmp, m.ts + 0.2) : null;
    const f = faceSummary(fr);
    const w = 64, h = Math.max(1, Math.round((64 * m.bmp.height) / Math.max(1, m.bmp.width)));
    canvas = canvas || new OffscreenCanvas(w, h);
    canvas.width = w; canvas.height = h;
    const ctx = canvas.getContext("2d", { willReadFrequently: true })!;
    ctx.drawImage(m.bmp, 0, 0, w, h);
    m.bmp.close();
    const [brightness, faceBrightness] = luminance(ctx.getImageData(0, 0, w, h).data, w, h, f.box);
    const frame: Frame = { ...f, brightness, faceBrightness, ...objectSummary(obj, obj2), ms: base, deep: !!obj2 };
    scope.postMessage({ type: "frame", id: m.id, frame });
  } catch (err) {
    if (m.type === "frame") try { m.bmp.close(); } catch { /* already closed */ }
    scope.postMessage({ type: "error", id: m.type === "frame" ? m.id : -1, message: String(err) });
  }
};
