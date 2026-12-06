import { chromium } from "@playwright/test";
import fs from "fs";
const env = Object.fromEntries(fs.readFileSync("../../services/api/.env", "utf8").split("\n").filter((l) => l.includes("=")).map((l) => [l.slice(0, l.indexOf("=")), l.slice(l.indexOf("=") + 1)]));
const out = process.argv[2];
const b = await chromium.launch({ channel: "chrome", args: ["--no-sandbox"] });
const p = await b.newPage({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
p.on("pageerror", (e) => console.log("PAGEERROR", e.message.slice(0, 200)));
await p.goto("http://localhost:3000/login"); await p.fill("input[type=email]", env.SEED_CANDIDATE_EMAIL); await p.fill("input[type=password]", env.SEED_CANDIDATE_PASSWORD); await p.click("button[type=submit]");
await p.waitForURL(/candidate/);
const s = (await p.evaluate(async () => (await fetch("/api/my/sessions")).json())).find((x) => ["READY", "ACTIVE"].includes(x.status));
await p.goto(`http://localhost:3000/session/${s.id}/preflight`); await p.waitForTimeout(2500);
if (s.status === "READY") { await p.screenshot({ path: `${out}/mws-0-onboarding.png` }); await p.getByLabel(/I have read the assessment rules/).check(); await p.getByRole("button", { name: "Start assessment" }).click(); }
await p.waitForURL(/\/session\/[^/]+$/); await p.waitForTimeout(3500);
await p.screenshot({ path: `${out}/mws-1-code.png` });
for (const [t, n] of [["Problem", 2], ["Assistant", 3]]) { await p.getByRole("tab", { name: new RegExp("^" + t) }).click(); await p.waitForTimeout(800); await p.screenshot({ path: `${out}/mws-${n}.png` }); }
console.log("overflow", await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth));
await b.close();
