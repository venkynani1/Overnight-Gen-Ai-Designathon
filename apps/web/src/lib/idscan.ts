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
  card?: HTMLCanvasElement;      // the card area the face box refers to (stays on this device)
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
  // The card photo is small next to the card, and the face detector works on a small input, so besides the whole card
  // it also looks at zoomed crops of the left side (Aadhaar, PAN, DL, voter ID) and the right side (some passports).
  const regions = [{ x: 0, y: 0, w: 1, h: 1 }, { x: 0, y: 0.1, w: 0.42, h: 0.85 }, { x: 0, y: 0, w: 0.55, h: 1 }, { x: 0.55, y: 0.05, w: 0.45, h: 0.9 }];
  for (const g of regions) {
    const c = document.createElement("canvas");
    const sw = canvas.width * g.w, sh = canvas.height * g.h;
    c.width = 640; c.height = Math.round((640 * sh) / sw);
    c.getContext("2d")!.drawImage(canvas, canvas.width * g.x, canvas.height * g.y, sw, sh, 0, 0, c.width, c.height);
    const r = fl.detect(c);
    const boxes = (r.faceLandmarks || []).map((pts) => {
      const xs = pts.map((p) => p.x), ys = pts.map((p) => p.y);
      const x = Math.min(...xs), y = Math.min(...ys);
      // back to whole-card coordinates (0..1)
      return { x: g.x + x * g.w, y: g.y + y * g.h, w: (Math.max(...xs) - x) * g.w, h: (Math.max(...ys) - y) * g.h };
    });
    if (boxes.length) return boxes.sort((a, b) => b.w * b.h - a.w * a.h)[0];   // the card's own photo is its largest face
  }
  return null;
}

// ------------------------------------------------------------------ image preparation
/** The card-shaped guide drawn over the camera view: 84% of the frame width, ID-1 card proportions (85.6 x 54 mm). */
export const CARD_RATIO = 1.586, GUIDE_WIDTH = 0.84;
export function guideBox(w: number, h: number, k = GUIDE_WIDTH) {
  let gw = w * k, gh = gw / CARD_RATIO;
  if (gh > h * 0.92) { gh = h * 0.92; gw = gh * CARD_RATIO; }
  return { x: Math.round((w - gw) / 2), y: Math.round((h - gh) / 2), w: Math.round(gw), h: Math.round(gh) };
}

function crop(src: HTMLCanvasElement, r: { x: number; y: number; w: number; h: number }, width: number): HTMLCanvasElement {
  const c = document.createElement("canvas");
  c.width = width; c.height = Math.round((width * r.h) / r.w);
  const ctx = c.getContext("2d", { willReadFrequently: true })!;
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(src, r.x, r.y, r.w, r.h, 0, 0, c.width, c.height);
  return c;
}

/** Bradley adaptive threshold: ink is a pixel darker than its neighbourhood by 15%. It removes the printed guilloche
    patterns, holograms and uneven light that make OCR read a card photo as noise (tested on real PAN and Aadhaar photos:
    from nothing read to number and name read). */
function binarise(c: HTMLCanvasElement): HTMLCanvasElement {
  const w = c.width, h = c.height;
  const img = c.getContext("2d", { willReadFrequently: true })!.getImageData(0, 0, w, h), d = img.data;
  const g = new Float32Array(w * h);
  for (let i = 0, p = 0; p < g.length; i += 4, p++) g[p] = 0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2];
  const I = new Float64Array((w + 1) * (h + 1));
  for (let y = 0; y < h; y++) { let row = 0; for (let x = 0; x < w; x++) { row += g[y * w + x]; I[(y + 1) * (w + 1) + x + 1] = I[y * (w + 1) + x + 1] + row; } }
  const r = Math.max(8, Math.round(w / 48));
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const x0 = Math.max(0, x - r), y0 = Math.max(0, y - r), x1 = Math.min(w - 1, x + r), y1 = Math.min(h - 1, y + r);
    const n = (x1 - x0 + 1) * (y1 - y0 + 1);
    const sum = I[(y1 + 1) * (w + 1) + x1 + 1] - I[y0 * (w + 1) + x1 + 1] - I[(y1 + 1) * (w + 1) + x0] + I[y0 * (w + 1) + x0];
    const v = g[y * w + x] * n < sum * 0.85 ? 0 : 255, i = (y * w + x) * 4;
    d[i] = d[i + 1] = d[i + 2] = v; d[i + 3] = 255;
  }
  const out = document.createElement("canvas");
  out.width = w; out.height = h;
  out.getContext("2d")!.putImageData(img, 0, 0);
  return out;
}

// ------------------------------------------------------------------ QR (ZXing, served from this site)
let zx: Promise<typeof import("zxing-wasm/reader")> | null = null;
function zxing() {
  zx = zx || (async () => {
    const mod = await import("zxing-wasm/reader");
    mod.prepareZXingModule({ overrides: { locateFile: (path: string, prefix: string) => (path.endsWith(".wasm") ? "/zxing/zxing_reader.wasm" : prefix + path) } });
    return mod;
  })();
  zx.catch(() => { zx = null; });
  return zx;
}
export type QrHit = { text: string; box: { x: number; y: number; w: number; h: number } };
/** Reads a QR code from a photo. ZXing reads the dense Aadhaar Secure QR (about 3,000 digits) at any photo size where
    jsQR mostly fails; jsQR stays as the fallback if the WebAssembly reader cannot load. */
export async function readQr(src: HTMLCanvasElement): Promise<QrHit | null> {
  const k = Math.min(1, 2000 / Math.max(src.width, src.height));
  const c = k < 1 ? crop(src, { x: 0, y: 0, w: src.width, h: src.height }, Math.round(src.width * k)) : src;
  const ctx = c.getContext("2d", { willReadFrequently: true })!;
  const img = ctx.getImageData(0, 0, c.width, c.height);
  try {
    const { readBarcodes } = await zxing();
    const res = await readBarcodes(img, { formats: ["QRCode"], tryHarder: true, maxNumberOfSymbols: 1 });
    const hit = res.find((r) => r.isValid && r.text);
    if (hit) {
      const p = hit.position, xs = [p.topLeft.x, p.topRight.x, p.bottomLeft.x, p.bottomRight.x], ys = [p.topLeft.y, p.topRight.y, p.bottomLeft.y, p.bottomRight.y];
      return { text: hit.text, box: { x: Math.min(...xs) / k, y: Math.min(...ys) / k, w: (Math.max(...xs) - Math.min(...xs)) / k, h: (Math.max(...ys) - Math.min(...ys)) / k } };
    }
  } catch { /* fall back to jsQR */ }
  const jsQR = (await import("jsqr")).default;
  const code = jsQR(img.data, c.width, c.height, { inversionAttempts: "attemptBoth" });
  if (!code) return null;
  const L = code.location, xs = [L.topLeftCorner.x, L.topRightCorner.x, L.bottomLeftCorner.x, L.bottomRightCorner.x], ys = [L.topLeftCorner.y, L.topRightCorner.y, L.bottomLeftCorner.y, L.bottomRightCorner.y];
  return { text: code.data, box: { x: Math.min(...xs) / k, y: Math.min(...ys) / k, w: (Math.max(...xs) - Math.min(...xs)) / k, h: (Math.max(...ys) - Math.min(...ys)) / k } };
}
export const isSecureQr = (t: string) => /^\d{100,}$/.test(t);

// ------------------------------------------------------------------ the scan
/** `fromGuide`: the photo came from the camera with the card inside the on-screen guide, so the guide area is the card.
    An uploaded photo is tried with the same centred card area first (how people hold a card), then the whole photo. */
export async function scanId(source: HTMLCanvasElement, type: IdType, expectedNames: string[], fromGuide = false, onStep?: (s: string) => void): Promise<IdScan> {
  const w = source.width, h = source.height;
  const names = expectedNames.filter((n) => n.trim());
  onStep?.("Looking for the QR code…");
  const qrHit = await readQr(source).catch(() => null);
  const ocr = await getOcr();
  const areas = fromGuide ? [guideBox(w, h)] : [guideBox(w, h), { x: 0, y: 0, w, h }];
  let best = { line: "", score: 0 }, last4 = "", keepBox: Word["bbox"] | null = null, conf = 0;
  let card: HTMLCanvasElement | null = null, maskWords: Word[] = [], cardArea = areas[0];
  const nameOk = () => !names.length || best.score >= 0.8;
  search:
  for (const area of areas) {
    const colour = crop(source, area, 2000);
    const bw = binarise(colour);
    const words: Word[] = [];
    let localBest = { line: "", score: 0 }, localLast4 = "", localKeep: Word | null = null;
    // several page-layout modes: card layouts confuse any single one; stop as soon as the number and the name are read
    for (const psm of ["6", "11", "3"]) {
      onStep?.("Reading the card…");
      await ocr.setParameters({ tessedit_pageseg_mode: psm });
      const { data } = await ocr.recognize(bw, {}, { blocks: true, text: true });
      const lines: string[] = [], passWords: Word[] = [];
      for (const b of data.blocks || []) for (const p of b.paragraphs || []) for (const l of p.lines || []) {
        lines.push(l.text.trim());
        for (const wd of l.words || []) passWords.push(wd);
      }
      words.push(...passWords);
      conf = Math.max(conf, data.confidence || 0);
      // the name: score every run of 1-5 alphabetic words of every line against the invited or typed name
      for (const l of lines) {
        if (/\d{3}/.test(l)) continue;
        const toks = l.split(/\s+/).map((t) => t.replace(/^[^A-Za-z]+|[^A-Za-z.]+$/g, "")).filter((t) => /^[A-Za-z][A-Za-z.]*$/.test(t));
        for (let i = 0; i < toks.length; i++) for (let j = i + 1; j <= Math.min(toks.length, i + 5); j++) {
          const cand = toks.slice(i, j).join(" ");
          const sc = Math.max(0, ...names.map((n) => nameSimilarity(cand, n)));
          if (sc > localBest.score + 1e-9 || (Math.abs(sc - localBest.score) < 1e-9 && cand.length < localBest.line.length)) localBest = { line: cand.slice(0, 120), score: sc };
        }
      }
      if (!localLast4) { const n = numberFor(type, passWords); if (n.last4) { localLast4 = n.last4; localKeep = n.keep; } }
      if (localLast4 && (!names.length || localBest.score >= 0.8)) break;
    }
    const better = (localBest.score > best.score) || (!last4 && localLast4);
    if (better || !card) { card = colour; maskWords = words; cardArea = area; best = localBest.score >= best.score ? localBest : best; if (localLast4) { last4 = localLast4; keepBox = localKeep?.bbox || null; } }
    if (last4 && nameOk()) break search;
  }
  // QR (Aadhaar): the Secure QR digits; on other cards the QR is not used
  let qr: string | null = null, qrNote: string | null = null;
  if (type === "AADHAAR") {
    if (qrHit && isSecureQr(qrHit.text)) qr = qrHit.text;
    else qrNote = qrHit ? "This QR is the older Aadhaar format, which is not signed." : "No QR code in this photo. Newer cards have it on the back: you can scan the back as well.";
  }
  onStep?.("Checking the photo on the card…");
  const faceBox = card ? await cardFace(card).catch(() => null) : null;
  // stored copy: the card area only, every word with 3 or more digits blacked out (Aadhaar keeps its last 4), QR covered
  const c = card!;
  const out = document.createElement("canvas");
  const scale = 1100 / c.width;
  out.width = 1100; out.height = Math.round(c.height * scale);
  const o = out.getContext("2d")!;
  o.drawImage(c, 0, 0, out.width, out.height);
  o.fillStyle = "#000";
  for (const wd of maskWords) {
    if ((keepBox && wd.bbox.x0 === keepBox.x0 && wd.bbox.y0 === keepBox.y0) || wd.text.replace(/\D/g, "").length < 3) continue;
    const { x0, y0, x1, y1 } = wd.bbox;
    o.fillRect(x0 * scale - 2, y0 * scale - 2, (x1 - x0) * scale + 4, (y1 - y0) * scale + 4);
  }
  if (qrHit) {   // the QR carries the full details: cover it in the stored copy (source coordinates -> card coordinates)
    const k = (2000 / cardArea.w) * scale;
    o.fillRect((qrHit.box.x - cardArea.x) * k - 8, (qrHit.box.y - cardArea.y) * k - 8, qrHit.box.w * k + 16, qrHit.box.h * k + 16);
  }
  // the face box is in card coordinates; callers that embed the face use the same card canvas
  return { maskedImage: out.toDataURL("image/jpeg", 0.8), nameOnId: best.line, nameScore: best.score, last4, qr, qrNote, faceBox, confidence: conf, card: c };
}
