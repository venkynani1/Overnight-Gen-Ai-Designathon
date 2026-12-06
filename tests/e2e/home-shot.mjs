import { chromium } from "@playwright/test";
const out = process.argv[2] || "/tmp";
const b = await chromium.launch({ channel: "chrome", args: ["--no-sandbox"] });
for (const [n, w, h] of [["d", 1440, 900], ["m", 390, 844]]) {
  const p = await b.newPage({ viewport: { width: w, height: h }, deviceScaleFactor: n === "m" ? 2 : 1 });
  p.on("pageerror", (e) => console.log("PAGEERROR", e.message.slice(0, 200)));
  p.on("console", (m) => { if (m.type() === "error") console.log("CONSOLE", m.text().slice(0, 200)); });
  await p.goto("http://localhost:3000/", { waitUntil: "networkidle" }); await p.waitForTimeout(4500);
  await p.screenshot({ path: `${out}/home-${n}-hero.png` });
  const H = await p.evaluate(() => document.body.scrollHeight);
  for (let y = 0; y < H; y += h * 0.8) { await p.evaluate((y) => window.scrollTo(0, y), y); await p.waitForTimeout(350); }
  await p.waitForTimeout(2500); await p.evaluate(() => window.scrollTo(0, 0)); await p.waitForTimeout(600);
  await p.screenshot({ path: `${out}/home-${n}-full.png`, fullPage: true });
  console.log(n, "overflow", await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth));
}
await b.close();
