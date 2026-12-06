// Scroll through the landing page, saving a frame at each step (encode the frames with ffmpeg). Usage: node record-landing.mjs <outdir>
import { chromium } from "@playwright/test";
const out = process.argv[2];
const b = await chromium.launch({ channel: "chrome", args: ["--no-sandbox"] });
const p = await b.newPage({ viewport: { width: 1280, height: 800 } });
await p.goto("http://localhost:3000/", { waitUntil: "networkidle" });
let n = 0; const grab = () => p.screenshot({ path: `${out}/f_${String(n++).padStart(4, "0")}.jpg`, type: "jpeg", quality: 80 });
for (let i = 0; i < 28; i++) await grab();                       // the hero decoding in
const H = 800, end = 6.3 * H;
for (let y = 0; y <= end; y += 22) {
  await p.evaluate((y) => window.scrollTo(0, y), y); await grab();
  if (y > 0 && y % H < 22) for (let i = 0; i < 14; i++) await grab();   // hold on each scene
}
for (let i = 0; i < 16; i++) await grab();
await b.close(); console.log(n, "frames");
