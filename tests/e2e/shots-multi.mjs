// Local walkthrough for review screenshots (not part of the test suite).
import { chromium } from "@playwright/test";
import fs from "fs";
const env = Object.fromEntries(fs.readFileSync("../../services/api/.env", "utf8").split("\n").filter((l) => l.includes("=")).map((l) => [l.slice(0, l.indexOf("=")), l.slice(l.indexOf("=") + 1)]));
const base = "http://localhost:3000", out = process.argv[2] || "/tmp/shots";
fs.mkdirSync(out, { recursive: true }); fs.mkdirSync(out + "/gif", { recursive: true });
const b = await chromium.launch({ channel: "chrome", args: ["--no-sandbox"] });
const shot = async (p, name, full = false) => { await p.waitForTimeout(400); await p.screenshot({ path: `${out}/${name}.png`, fullPage: full }); console.log("shot", name); };
const log = (p) => { p.on("pageerror", (e) => console.log("PAGEERROR", e.message.slice(0, 300))); p.on("console", (m) => { if (m.type() === "error") console.log("CONSOLE", m.text().slice(0, 300)); }); };

// ---------- admin: AI builder
const a = await b.newPage({ viewport: { width: 1440, height: 900 } }); log(a);
await a.goto(base + "/login"); await a.fill("input[type=email]", env.SEED_ADMIN_EMAIL); await a.fill("input[type=password]", env.SEED_ADMIN_PASSWORD); await a.click("button[type=submit]");
await a.waitForURL(/\/admin/); await a.goto(base + "/admin/builder");
const say = async (t) => { await a.fill("textarea", t); await a.keyboard.press("Enter"); await a.waitForTimeout(300); await a.getByText("Thinking…").waitFor({ state: "detached" }); };
await say("Create an assessment with 2 problems and a debug round at the end");
await shot(a, "01-builder-asks");
await say("medium, 2 public and 3 hidden tests, 80 minutes");
await say("yes");
await a.getByRole("button", { name: "Approve and create assessment" }).waitFor();
await a.waitForFunction(() => document.querySelectorAll("button").length && ![...document.querySelectorAll("button")].find((x) => x.textContent?.includes("Approve and create"))?.hasAttribute("disabled"), null, { timeout: 120000 });
await shot(a, "02-builder-drafts");
await a.getByRole("button", { name: "Approve and create assessment" }).click();
await a.getByText("Assessment created").waitFor({ timeout: 120000 });
await shot(a, "03-builder-created");
const aid = new URL(await a.getByRole("link", { name: "Invite candidates" }).getAttribute("href"), base).searchParams.get("a");
const inv = await a.evaluate(async (aid) => (await fetch(`/api/assessments/${aid}/candidates`, { method: "POST", headers: { "content-type": "application/json", "X-CSRF-Token": (await (await fetch("/api/auth/me")).json()).csrf_token }, credentials: "include",
  body: JSON.stringify({ candidates: [{ email: `multi.${Date.now()}@example.com`, name: "Asha Rao" }] }) })).json(), aid);
console.log(JSON.stringify(inv).slice(0, 300));
await a.goto(base + "/admin/assessments"); await shot(a, "04-admin-assessments");

// ---------- candidate
const ctx = await b.newContext({ viewport: { width: 1440, height: 900 } });
const c = await ctx.newPage(); log(c);
await c.goto(inv.sessions[0].join_url.replace(/^https?:\/\/[^/]+/, base));
await c.getByRole("button", { name: /Join/ }).click();
await c.waitForURL(/preflight/); await c.getByText("How it works").waitFor();
await shot(c, "05-onboarding", true);
await c.getByLabel(/I have read the assessment rules/).check();
await c.getByRole("button", { name: "Start assessment" }).click();
await c.waitForURL(/\/session\/[^/]+$/); await c.getByText("Assessment assistant").or(c.getByLabel("Assistant")).first().waitFor();
await c.waitForTimeout(2500);
await shot(c, "06-workspace-start");
await c.getByRole("button", { name: "Run Tests" }).click({ force: true });   // aria-disabled: still clickable, explains why
await shot(c, "07-run-tests-before-prompt");

// GIF frames: type a prompt, the code lands in the editor
let frame = 0; const grab = async () => c.screenshot({ path: `${out}/gif/${String(frame++).padStart(3, "0")}.png` });
const prompt = async (text, record = false) => {
  await c.locator("#prompt").click();
  if (record) { for (const chunk of text.match(/.{1,9}/gs)) { await c.locator("#prompt").pressSequentially(chunk, { delay: 4 }); await grab(); } }
  else await c.locator("#prompt").fill(text);
  await c.getByRole("button", { name: "Send" }).click();
  for (let i = 0; i < 40; i++) { if (record) await grab(); await c.waitForTimeout(250); if (await c.getByText(/Code updated in the editor/).count()) break; }
  if (record) for (let i = 0; i < 24; i++) { await grab(); await c.waitForTimeout(150); }
};
await prompt("Write solve(payload) for the stock ledger. Follow all the rules: start from opening, apply movements with seq at or before as_of_seq, apply each id once, OUT subtracts qty, list negative SKUs sorted.", true);
await shot(c, "08-code-applied");
await c.getByRole("button", { name: "Run Tests" }).click(); await c.waitForTimeout(4000);
await shot(c, "09-tests-run");
// paste is blocked in the prompt box
await c.locator("#prompt").focus(); await c.evaluate(() => { const e = new ClipboardEvent("paste", { bubbles: true, cancelable: true, clipboardData: new DataTransfer() }); document.querySelector("#prompt").dispatchEvent(e); });
await shot(c, "10-paste-blocked");
await c.getByRole("button", { name: "Submit BUILD" }).click(); await c.getByRole("dialog").getByRole("button", { name: "Submit BUILD" }).click();
await c.getByText("This problem's BUILD passed and is frozen").waitFor({ timeout: 60000 });
await shot(c, "11-problem1-frozen");
await c.getByRole("navigation", { name: "Problems" }).getByRole("button").nth(1).click();
await c.waitForURL((u) => !u.pathname.endsWith(inv.sessions[0].session_id)); await c.waitForTimeout(2500);
await prompt("Write solve(payload). Follow all the rules: sum amount_paise of SETTLED events settled at or before cutoff_s, count each transaction_id once, return net_paise, count and transaction_ids sorted.");
await c.getByRole("button", { name: "Submit BUILD" }).click(); await c.getByRole("dialog").getByRole("button", { name: "Submit BUILD" }).click();
await c.waitForTimeout(6000);
await shot(c, "12-problem2-after-submit");
await c.getByRole("button", { name: "Start debug round…" }).click();
await shot(c, "13-debug-round-dialog");
await c.getByRole("dialog").getByRole("button", { name: "Start debug round" }).click();
await c.getByText("Debug round —").first().waitFor({ timeout: 240000 });
await c.waitForTimeout(2000);
await shot(c, "14-debug-round");
await c.getByRole("button", { name: /^Finish/ }).click();
await shot(c, "15-finish-dialog");
await c.getByRole("button", { name: "Finish and submit" }).click();
await c.waitForURL(/result/); await c.getByText(/Average of/).waitFor();
await c.waitForTimeout(8000);
await shot(c, "16-result");
await b.close();
