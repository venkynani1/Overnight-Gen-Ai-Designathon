"use client";
/* Government ID reading in the browser. The full ID image never leaves this device: we read the text (OCR, tesseract.js),
   pick the line that best matches the candidate's name, mask every number on the card (for Aadhaar the last 4 digits stay
   visible, as UIDAI requires for a stored copy), find the face on the card and decode the Aadhaar Secure QR if readable.
   Only the masked JPEG, the name line, the last 4 characters, the card-photo descriptor and the QR digits are sent. */
import type { FaceLandmarker as FL } from "@mediapipe/tasks-vision";
import { FACE_OPTIONS, withoutAmd, type Box } from "./vision-core";

export type IdType = "AADHAAR" | "PAN" | "PASSPORT" | "DL" | "VOTER";
export const ID_TYPES: { id: IdType; label: string; hint: string }[] = [
  { id: "AADHAAR", label: "Aadhaar", hint: "Front side with your photo. The QR code helps us verify it." },
  { id: "PAN", label: "PAN card", hint: "Front side with your photo and name." },
  { id: "PASSPORT", label: "Passport", hint: "The photo page." },
  { id: "DL", label: "Driving licence", hint: "Front side with your photo." },
  { id: "VOTER", label: "Voter ID (EPIC)", hint: "Front side with your photo." },
];

export type IdScan = {
  maskedImage: string;           // JPEG data URL with numbers blacked out
  nameOnId: string;
  nameScore: number;
  last4: string;
  qr: string | null;             // Aadhaar Secure QR digits
  qrNote: string | null;
  faceBox: Box | null;
  confidence: number;
};

// ------------------------------------------------------------------ name matching (mirrors the server's check)
const norm = (s: string) => s.normalize("NFKD").replace(/[^\x00-\x7f]/g, "").toLowerCase().replace(/[^a-z ]+/g, " ").split(/\s+/).filter(Boolean);
function ratio(a: string, b: string) {   // similarity of two strings (bigram Dice; close to difflib for names)
  if (a === b) return 1;
  if (a.length < 2 || b.length < 2) return 0;
  const g = (s: string) => { const m = new Map<string, number>(); for (let i = 0; i < s.length - 1; i++) m.set(s.slice(i, i + 2), (m.get(s.slice(i, i + 2)) || 0) + 1); return m; };
  const x = g(a), y = g(b); let hit = 0;
  x.forEach((n, k) => { hit += Math.min(n, y.get(k) || 0); });
  return (2 * hit) / (a.length + b.length - 2);
}
export function nameSimilarity(a: string, b: string) {
  const x = norm(a), y = norm(b);
  if (!x.length || !y.length) return 0;
  const cov = (s: string[], d: string[]) => s.filter((t) => d.some((u) => t === u || (t.length === 1 && u.startsWith(t)) || (u.length === 1 && t.startsWith(u)) || ratio(t, u) >= 0.8)).length / s.length;
  return Math.max(ratio([...x].sort().join(" "), [...y].sort().join(" ")), (cov(x, y) + cov(y, x)) / 2);
}

// ------------------------------------------------------------------ OCR
let ocrWorker: Promise<any> | null = null;
function getOcr() {
  if (!ocrWorker) {
    ocrWorker = (async () => {
      const { createWorker } = await import("tesseract.js");
      return createWorker("eng", 1, { workerPath: "/ocr/worker.min.js", corePath: "/ocr", langPath: "/ocr/lang", gzip: true, logger: () => {} });
    })();
    ocrWorker.catch(() => { ocrWorker = null; });
  }
  return ocrWorker;
}
export function preloadIdScan() { getOcr().catch(() => {}); }

type Word = { text: string; bbox: { x0: number; y0: number; x1: number; y1: number }; confidence: number };

function numberFor(type: IdType, words: Word[]): { last4: string; keep: Word | null } {
  const t = words.map((w) => w.text.replace(/[^0-9A-Za-z]/g, ""));
  const joined = t.join(" ");
  if (type === "AADHAAR") {
    for (let i = 0; i + 2 < t.length; i++) if (/^\d{4}$/.test(t[i]) && /^\d{4}$/.test(t[i + 1]) && /^\d{4}$/.test(t[i + 2])) return { last4: t[i + 2], keep: words[i + 2] };
    const m = joined.match(/(\d{4})\s?(\d{4})\s?(\d{4})/); return { last4: m ? m[3] : "", keep: null };
  }
  const re = type === "PAN" ? /^[A-Z]{5}\d{4}[A-Z]$/ : type === "PASSPORT" ? /^[A-Z]\d{7}$/ : type === "VOTER" ? /^[A-Z]{3}\d{7}$/ : /^[A-Z]{2}\d{2}\w{6,}$/;
  const hit = t.find((x) => re.test(x.toUpperCase())) || t.filter((x) => /\d/.test(x) && x.length >= 6).pop() || "";
  return { last4: hit.slice(-4).toUpperCase(), keep: null };
}

// ------------------------------------------------------------------ face on the card (still image)
let faceImg: Promise<FL> | null = null;
async function cardFace(canvas: HTMLCanvasElement): Promise<Box | null> {
  faceImg = faceImg || (async () => {
    const { FilesetResolver, FaceLandmarker } = await import("@mediapipe/tasks-vision");
    return withoutAmd(async () => FaceLandmarker.createFromOptions(await FilesetResolver.forVisionTasks("/vision"),
      { ...FACE_OPTIONS, runningMode: "IMAGE", outputFaceBlendshapes: false, outputFacialTransformationMatrixes: false, minFaceDetectionConfidence: 0.4 }));
  })();
  const fl = await faceImg;
  const r = fl.detect(canvas);
  const boxes = (r.faceLandmarks || []).map((pts) => {
    const xs = pts.map((p) => p.x), ys = pts.map((p) => p.y);
    const x = Math.min(...xs), y = Math.min(...ys);
    return { x, y, w: Math.max(...xs) - x, h: Math.max(...ys) - y };
  });
  if (!boxes.length) return null;
  return boxes.sort((a, b) => a.w * a.h - b.w * b.h)[0];   // the photo on the card is the smallest face in view
}

// ------------------------------------------------------------------ the scan
export async function scanId(source: HTMLCanvasElement, type: IdType, expectedNames: string[]): Promise<IdScan> {
  const w = source.width, h = source.height;
  const ocr = await getOcr();
  const { data } = await ocr.recognize(source, {}, { blocks: true, text: true });
  const words: Word[] = [];
  const lines: string[] = [];
  for (const b of data.blocks || []) for (const p of b.paragraphs || []) for (const l of p.lines || []) {
    lines.push(l.text.trim());
    for (const wd of l.words || []) words.push(wd);
  }
  // the name: the line most similar to the invited or typed name (names are never the longest or numeric lines)
  // OCR often glues noise to a line (a QR pattern read as "/ ee"), so score every run of 1-5 alphabetic words in each line
  let best = { line: "", score: 0 };
  const names = expectedNames.filter((n) => n.trim());
  for (const l of lines) {
    if (/\d{3}/.test(l)) continue;
    const toks = l.split(/\s+/).map((t) => t.replace(/^[^A-Za-z]+|[^A-Za-z.]+$/g, "")).filter((t) => /^[A-Za-z][A-Za-z.]*$/.test(t));
    for (let i = 0; i < toks.length; i++) for (let j = i + 1; j <= Math.min(toks.length, i + 5); j++) {
      const cand = toks.slice(i, j).join(" ");
      const s = Math.max(0, ...names.map((n) => nameSimilarity(cand, n)));
      if (s > best.score + 1e-9 || (Math.abs(s - best.score) < 1e-9 && cand.length < best.line.length)) best = { line: cand.slice(0, 120), score: s };
    }
  }
  const { last4, keep } = numberFor(type, words);
  // QR (Aadhaar): decode before masking
  let qr: string | null = null, qrNote: string | null = null;
  if (type === "AADHAAR") {
    const jsQR = (await import("jsqr")).default;
    const ctx = source.getContext("2d", { willReadFrequently: true })!;
    const code = jsQR(ctx.getImageData(0, 0, w, h).data, w, h, { inversionAttempts: "attemptBoth" });
    if (code && /^\d{100,}$/.test(code.data)) qr = code.data;
    else qrNote = code ? "This QR is the older Aadhaar format, which is not signed." : "The QR code could not be read. Hold the card closer or upload a sharper photo.";
  }
  const faceBox = await cardFace(source).catch(() => null);
  // masked copy: black out every word with 3 or more digits, except the last Aadhaar group
  const out = document.createElement("canvas");
  const scale = Math.min(1, 1100 / Math.max(w, h));
  out.width = Math.round(w * scale); out.height = Math.round(h * scale);
  const o = out.getContext("2d")!;
  o.drawImage(source, 0, 0, out.width, out.height);
  o.fillStyle = "#000";
  for (const wd of words) {
    if (wd === keep || (wd.text.replace(/\D/g, "").length < 3)) continue;
    const { x0, y0, x1, y1 } = wd.bbox;
    o.fillRect(x0 * scale - 2, y0 * scale - 2, (x1 - x0) * scale + 4, (y1 - y0) * scale + 4);
  }
  if (qr) {   // the QR carries the full details: blur it out of the stored copy too
    const jsQR = (await import("jsqr")).default;
    const ctx = source.getContext("2d", { willReadFrequently: true })!;
    const code = jsQR(ctx.getImageData(0, 0, w, h).data, w, h);
    if (code) {
      const xs = [code.location.topLeftCorner.x, code.location.topRightCorner.x, code.location.bottomLeftCorner.x, code.location.bottomRightCorner.x];
      const ys = [code.location.topLeftCorner.y, code.location.topRightCorner.y, code.location.bottomLeftCorner.y, code.location.bottomRightCorner.y];
      o.fillRect(Math.min(...xs) * scale - 6, Math.min(...ys) * scale - 6, (Math.max(...xs) - Math.min(...xs)) * scale + 12, (Math.max(...ys) - Math.min(...ys)) * scale + 12);
    }
  }
  return { maskedImage: out.toDataURL("image/jpeg", 0.8), nameOnId: best.line, nameScore: best.score, last4, qr, qrNote, faceBox, confidence: data.confidence || 0 };
}
