// Real-time recording of a wheel-scroll through the landing page (Chrome screencast frames, encoded with ffmpeg).
// Usage: node record-landing.mjs <outdir>
import { chromium } from "@playwright/test";
import fs from "fs";
const out = process.argv[2]; fs.mkdirSync(out, { recursive: true });
const b = await chromium.launch({ channel: "chrome", args: ["--no-sandbox", "--autoplay-policy=no-user-gesture-required"] });
const p = await b.newPage({ viewport: { width: 1280, height: 720 } });
await p.goto("http://localhost:3000/", { waitUntil: "load" });
await p.waitForTimeout(2500);
const cdp = await p.context().newCDPSession(p);
const frames = [];
cdp.on("Page.screencastFrame", async (f) => { frames.push({ t: f.metadata.timestamp, data: f.data }); cdp.send("Page.screencastFrameAck", { sessionId: f.sessionId }).catch(() => {}); });
await cdp.send("Page.startScreencast", { format: "jpeg", quality: 82, maxWidth: 1280, maxHeight: 720, everyNthFrame: 1 });
await p.mouse.move(640, 360);
await p.waitForTimeout(2600);                                   // the hero decoding in
const stops = [1, 2.2, 3.9, 5.2, 6.6, 8, 9.3, 10.6];
let y = 0;
for (const s of stops) {
  const target = s * 720;
  while (y < target) { await p.mouse.wheel(0, 40); y += 40; await p.waitForTimeout(28); }
  await p.waitForTimeout(1500);
}
await cdp.send("Page.stopScreencast"); await b.close();
// write frames at a constant 30 fps, repeating each one for as long as it was on screen
const t0 = frames[0].t; let k = 0;
for (let i = 0; i < frames.length; i++) {
  const until = i + 1 < frames.length ? frames[i + 1].t - t0 : frames[i].t - t0 + 0.04;
  while (k / 30 < until) { fs.writeFileSync(`${out}/f_${String(k).padStart(5, "0")}.jpg`, Buffer.from(frames[i].data, "base64")); k++; }
}
console.log(frames.length, "screencast frames,", k, "output frames");
