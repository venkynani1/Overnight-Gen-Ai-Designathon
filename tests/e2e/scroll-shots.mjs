// Screenshot the landing page at each scroll stop (one viewport each). Usage: node scroll-shots.mjs <outdir> [width height]
import { chromium } from "@playwright/test";
const out = process.argv[2], W = +(process.argv[3] || 1440), H = +(process.argv[4] || 900);
const b = await chromium.launch({ channel: "chrome", args: ["--no-sandbox", "--use-gl=swiftshader", "--enable-unsafe-swiftshader"] });
const p = await b.newPage({ viewport: { width: W, height: H } });
p.on("pageerror", (e) => console.log("PAGEERROR", e.message.slice(0, 200)));
p.on("console", (m) => { if (m.type() === "error" && !/401/.test(m.text())) console.log("CONSOLE", m.text().slice(0, 200)); });
await p.goto("http://localhost:3000/", { waitUntil: "load" }); await p.waitForTimeout(4000);
const stops = (process.env.STOPS || "0,0.5,1,2,2.5,3,4,5,5.6,6.6,7.6,8.6,9.6").split(",").map(Number);
for (const s of stops) {
  await p.evaluate((y) => window.scrollTo(0, y), Math.round(s * H)); await p.waitForTimeout(+(process.env.WAIT || 1900));
  await p.screenshot({ path: `${out}/s-${String(s).replace(".", "_")}.png` });
}
console.log("overflow", await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), "height", await p.evaluate(() => document.body.scrollHeight / innerHeight));
await b.close();
