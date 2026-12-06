// Visit every route as each role at desktop and phone sizes: screenshots, console errors, horizontal overflow.
// Local review tool (not part of the test suite). Usage: node route-tour.mjs <outdir> [desktop|mobile|both]
import { chromium } from "@playwright/test";
import fs from "fs";
const env = Object.fromEntries(fs.readFileSync("../../services/api/.env", "utf8").split("\n").filter((l) => l.includes("=")).map((l) => [l.slice(0, l.indexOf("=")), l.slice(l.indexOf("=") + 1)]));
const base = "http://localhost:3000", out = process.argv[2] || "/tmp/tour", which = process.argv[3] || "both";
fs.mkdirSync(out, { recursive: true });
const ROLES = {
  public: { routes: ["/", "/login", "/forgot-password"] },
  admin: { email: env.SEED_ADMIN_EMAIL, pw: env.SEED_ADMIN_PASSWORD, routes: ["/admin", "/admin/assessments", "/admin/builder", "/admin/invitations", "/admin/results", "/admin/ai", "/admin/billing", "/admin/challenges", "@challenge", "@review", "@reviewsession", "/account"] },
  super: { email: "HexaIQsuper@hexaware.com", pw: "Superadmin@123", routes: ["/super", "/super/companies", "@company", "/super/invoices"] },
  candidate: { email: env.SEED_CANDIDATE_EMAIL, pw: env.SEED_CANDIDATE_PASSWORD, routes: ["/candidate", "@cresult"] },
};
const sizes = which === "both" ? [["d", 1440, 900], ["m", 390, 844]] : which === "mobile" ? [["m", 390, 844]] : [["d", 1440, 900]];
const b = await chromium.launch({ channel: "chrome", args: ["--no-sandbox"] });
const problems = [];
for (const [sz, w, h] of sizes) for (const [role, cfg] of Object.entries(ROLES)) {
  const ctx = await b.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: sz === "m" ? 2 : 1 });
  const p = await ctx.newPage();
  let cur = "";
  p.on("console", (m) => { if (m.type() === "error" && !/favicon|Failed to load resource/.test(m.text())) problems.push(`${sz} ${cur} console: ${m.text().slice(0, 160)}`); });
  p.on("pageerror", (e) => problems.push(`${sz} ${cur} pageerror: ${e.message.slice(0, 160)}`));
  if (cfg.email) {
    await p.goto(base + "/login"); await p.fill("input[type=email]", cfg.email); await p.fill("input[type=password]", cfg.pw); await p.click("button[type=submit]");
    await p.waitForURL((u) => !u.pathname.startsWith("/login"), { timeout: 20000 }).catch(() => problems.push(`${role} login failed`));
  }
  const j = (path) => p.evaluate(async (path) => (await fetch(path)).json(), path);
  for (let r of cfg.routes) {
    try {
      if (r === "@challenge") { const c = await j("/api/challenges"); r = `/admin/challenges/${c[0].versions[0].id}`; }
      if (r === "@review") { const a = (await j("/api/assessments")).find((x) => x.sessions > 0); r = `/review/${a.id}`; }
      if (r === "@reviewsession") { const a = (await j("/api/assessments")).filter((x) => x.sessions > 0); let sid = null; for (const x of a) { const d = await j(`/api/assessments/${x.id}`).catch(() => ({})); const s = (d.rows || []).find((y) => y.total !== null); if (s) { sid = s.session_id; break; } } if (!sid) continue; r = `/review/session/${sid}`; }
      if (r === "@company") { const c = await j("/api/super/companies"); const list = c.companies || c; if (!list?.length) continue; r = `/super/companies/${list[0].id}`; }
      if (r === "@cresult") { const s = (await j("/api/my/sessions")).find((x) => !["READY", "ACTIVE"].includes(x.status)); if (!s) continue; r = `/session/${s.id}/result`; }
    } catch (e) { problems.push(`${role} could not resolve ${r}: ${e.message.slice(0, 80)}`); continue; }
    cur = r;
    await p.goto(base + r, { waitUntil: "networkidle" }).catch(() => {});
    await p.waitForTimeout(r === "/" ? 3500 : 1200);
    const over = await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    if (over > 2) problems.push(`${sz} ${r} overflows horizontally by ${over}px`);
    const name = `${sz}-${role}-${r.replace(/[^a-z0-9]+/gi, "_").replace(/^_|_$/g, "") || "home"}`.slice(0, 80);
    await p.screenshot({ path: `${out}/${name}.png`, fullPage: sz === "d" && r !== "/" });
    console.log("ok", name);
  }
  await ctx.close();
}
await b.close();
fs.writeFileSync(`${out}/problems.txt`, problems.join("\n"));
console.log(`\n${problems.length} problems`); problems.slice(0, 40).forEach((x) => console.log(" -", x));
