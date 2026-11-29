import { chromium } from "@playwright/test";
import fs from "fs";
const env = Object.fromEntries(fs.readFileSync("../../services/api/.env", "utf8").split("\n").filter((l) => l.includes("=")).map((l) => [l.slice(0, l.indexOf("=")), l.slice(l.indexOf("=") + 1)]));
const base = process.argv[2] || "http://localhost:3000";
const email = process.argv[3] || env.SEED_ADMIN_EMAIL, pw = process.argv[4] || env.SEED_ADMIN_PASSWORD;
const b = await chromium.launch({ channel: "chrome", args: ["--no-sandbox"] });
const p = await b.newPage({ viewport: { width: 1440, height: 900 } });
p.on("pageerror", (e) => console.log("PAGEERROR", e.message.slice(0, 200)));
await p.goto(base + "/login"); await p.fill("input[type=email]", email); await p.fill("input[type=password]", pw); await p.click("button[type=submit]");
await p.waitForURL(/\/admin/); await p.getByTestId("auto-demo").click();
const t0 = Date.now(); let last = "", n = 0;
while (Date.now() - t0 < 12 * 60_000) {
  const box = p.getByRole("dialog", { name: "Guided demo" });
  const txt = (await box.innerText().catch(() => "")).replace(/\s+/g, " ").slice(0, 140);
  if (txt !== last) { console.log(`${((Date.now() - t0) / 1000).toFixed(0)}s ${txt}`); last = txt; await p.screenshot({ path: `/tmp/demo-shots/${String(++n).padStart(2, "0")}.png` }); }
  if (/That's HexaIQ|The demo paused/.test(txt)) break;
  await p.waitForTimeout(700);
}
await b.close();
