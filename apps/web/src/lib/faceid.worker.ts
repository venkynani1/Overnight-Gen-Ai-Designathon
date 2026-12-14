/* Face descriptor (128 numbers) for identity continuity, computed off the main thread. The page sends one ImageBitmap
   plus the face box and head roll from the proctoring model; the face is cropped, levelled and sized to 150x150, then
   described by face-api's ResNet-34 recognition network (MIT). Only the descriptor leaves this worker. */
import * as faceapi from "@vladmandic/face-api";

type In = { id: number; bmp: ImageBitmap; box: { x: number; y: number; w: number; h: number }; roll: number | null };

let ready: Promise<string> | null = null;
const S = 150;

async function init() {
  // face-api expects a browser window; a worker has the same building blocks under other names
  faceapi.env.setEnv({
    Canvas: OffscreenCanvas as any, CanvasRenderingContext2D: OffscreenCanvasRenderingContext2D as any, Image: class {} as any, ImageData,
    Video: class {} as any, createCanvasElement: () => new OffscreenCanvas(1, 1) as any,
    createImageElement: () => { throw new Error("no images in a worker"); }, createVideoElement: () => { throw new Error("no video in a worker"); },
    fetch: (input: RequestInfo, init?: RequestInit) => fetch(input, init), readFile: () => { throw new Error("no files in a worker"); },
  } as any);
  const tf = faceapi.tf as any;
  try { await tf.setBackend("webgl"); await tf.ready(); } catch { await tf.setBackend("cpu"); await tf.ready(); }
  await faceapi.nets.faceRecognitionNet.loadFromUri("/vision");
  return tf.getBackend() as string;
}

self.onmessage = async (e: MessageEvent<In>) => {
  const { id, bmp, box, roll } = e.data;
  try {
    ready = ready || init();
    const backend = await ready;
    const c = new OffscreenCanvas(S, S), ctx = c.getContext("2d")!;
    const side = Math.max(box.w * bmp.width, box.h * bmp.height) * 1.1;
    const cx = (box.x + box.w / 2) * bmp.width, cy = (box.y + box.h / 2) * bmp.height;
    ctx.translate(S / 2, S / 2); ctx.rotate((-(roll || 0) * Math.PI) / 180); ctx.scale(S / side, S / side);
    ctx.drawImage(bmp, -cx, -cy);
    bmp.close();
    const t0 = performance.now();
    const input = (faceapi.tf as any).browser.fromPixels(ctx.getImageData(0, 0, S, S));
    const d = (await faceapi.nets.faceRecognitionNet.computeFaceDescriptor(input)) as Float32Array;
    input.dispose();
    (self as any).postMessage({ id, ok: true, backend, ms: performance.now() - t0, vec: Array.from(d) });
  } catch (err) {
    try { bmp.close(); } catch { /* closed */ }
    ready = null;
    (self as any).postMessage({ id, ok: false, message: String(err) });
  }
};
