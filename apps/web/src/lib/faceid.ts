"use client";
/* Identity continuity in the browser: a 128-number face descriptor at enrolment and at each re-check. Comparison happens on
   the server, which keeps the enrolled descriptor sealed; the browser never sees it again. */
import type { Frame } from "./vision-core";

export type FaceId = {
  describe: (video: HTMLVideoElement, f: Frame) => Promise<number[] | null>;
  describeImage: (image: CanvasImageSource, box: { x: number; y: number; w: number; h: number }) => Promise<number[] | null>;
  close: () => void;
};

let shared: Worker | null = null;

export function createFaceId(): FaceId {
  if (typeof Worker === "undefined" || typeof OffscreenCanvas === "undefined") return { describe: async () => null, describeImage: async () => null, close: () => {} };
  const worker = shared || (shared = new Worker(new URL("./faceid.worker.ts", import.meta.url), { type: "module" }));
  const pending = new Map<number, (v: number[] | null) => void>();
  let seq = 0;
  worker.onmessage = (e) => { const m = e.data; pending.get(m.id)?.(m.ok ? m.vec : null); pending.delete(m.id); };
  return {
    async describe(video, f) {
      if (!f.box || f.faces !== 1 || !video.videoWidth) return null;
      const bmp = await createImageBitmap(video);
      const id = ++seq;
      return new Promise((resolve) => {
        const t = setTimeout(() => { pending.delete(id); resolve(null); }, 60000);   // first call compiles the model (~10 s on weak GPUs)
        pending.set(id, (v) => { clearTimeout(t); resolve(v); });
        worker.postMessage({ id, bmp, box: f.box, roll: f.roll }, [bmp]);
      });
    },
    async describeImage(image, box) {   // a still, e.g. the photo on an ID card
      const bmp = await createImageBitmap(image as ImageBitmapSource);
      const id = ++seq;
      return new Promise((resolve) => {
        const t = setTimeout(() => { pending.delete(id); resolve(null); }, 60000);
        pending.set(id, (v) => { clearTimeout(t); resolve(v); });
        worker.postMessage({ id, bmp, box, roll: 0 }, [bmp]);
      });
    },
    close() { pending.forEach((r) => r(null)); pending.clear(); },
  };
}

export type Liveness = { required: string[]; passed: string[] };
