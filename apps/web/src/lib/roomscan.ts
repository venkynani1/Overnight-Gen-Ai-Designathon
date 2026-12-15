"use client";
/* Room scan on the phone: the same object detector the laptop monitoring uses, run once per photo. It counts
   people, phones, screens and books, so the candidate can retake a photo before it is sent. */
import type { ObjectDetector as OD } from "@mediapipe/tasks-vision";
import { OBJECT_OPTIONS } from "./vision-core";

let det: Promise<OD> | null = null;
function detector(): Promise<OD> {
  if (!det) {
    det = (async () => {
      const { FilesetResolver, ObjectDetector } = await import("@mediapipe/tasks-vision");
      const files = await FilesetResolver.forVisionTasks("/vision");
      return ObjectDetector.createFromOptions(files, { ...OBJECT_OPTIONS, runningMode: "IMAGE", scoreThreshold: 0.3, maxResults: 12,
        categoryAllowlist: ["person", "cell phone", "remote", "laptop", "tv", "book", "keyboard", "mouse"] });
    })();
    det.catch(() => { det = null; });
  }
  return det;
}
export function preloadRoomScan() { detector().catch(() => {}); }

export type RoomCounts = { people: number; phones: number; screens: number; books: number; found: string[] };

/** Counts in one photo. Thresholds are a little stricter than live monitoring: a still photo is sharp and close. */
export async function countRoom(c: HTMLCanvasElement): Promise<RoomCounts | null> {
  try {
    const d = await detector();
    const r = d.detect(c).detections;
    const n = (x: (typeof r)[number]) => x.categories[0]?.categoryName || "", s = (x: (typeof r)[number]) => x.categories[0]?.score ?? 0;
    const people = r.filter((x) => n(x) === "person" && s(x) >= 0.45).length;
    const phones = r.filter((x) => (n(x) === "cell phone" && s(x) >= 0.35) || (n(x) === "remote" && s(x) >= 0.5)).length;
    const screens = r.filter((x) => (n(x) === "laptop" || n(x) === "tv") && s(x) >= 0.4).length;
    const books = r.filter((x) => n(x) === "book" && s(x) >= 0.45).length;
    return { people, phones, screens, books, found: r.filter((x) => s(x) >= 0.35).map((x) => `${n(x)} ${Math.round(s(x) * 100)}%`) };
  } catch { return null; }
}

/** A photo from a video element or a file, scaled to at most `max` pixels on the long side. */
export function toCanvas(src: HTMLVideoElement | HTMLImageElement, max = 1280): HTMLCanvasElement {
  const w = src instanceof HTMLVideoElement ? src.videoWidth : src.naturalWidth, h = src instanceof HTMLVideoElement ? src.videoHeight : src.naturalHeight;
  const k = Math.min(1, max / Math.max(w, h));
  const c = document.createElement("canvas");
  c.width = Math.round(w * k); c.height = Math.round(h * k);
  c.getContext("2d")!.drawImage(src, 0, 0, c.width, c.height);
  return c;
}
