// Print console errors/warnings on a page as a given user. Usage: node console-check.mjs <path> <email> <password>
import { chromium } from "@playwright/test";
const [path, email, pw] = process.argv.slice(2);
const b = await chromium.launch({ channel: "chrome", args: ["--no-sandbox"] });
const p = await b.newPage({ viewport: { width: 1440, height: 900 } });
p.on("console", (m) => { if (["error", "warning"].includes(m.type())) console.log(m.type(), m.text().slice(0, 400)); });
p.on("pageerror", (e) => console.log("pageerror", e.message.slice(0, 400)));
p.on("response", (r) => { if (r.status() >= 400) console.log("http", r.status(), r.url().slice(0, 160)); });
if (email) { await p.goto("http://localhost:3000/login"); await p.fill("input[type=email]", email); await p.fill("input[type=password]", pw); await p.click("button[type=submit]"); await p.waitForURL((u) => !u.pathname.startsWith("/login")); }
await p.goto("http://localhost:3000" + path, { waitUntil: "networkidle" }); await p.waitForTimeout(3000);
await b.close();
