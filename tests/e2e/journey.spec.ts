import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

// Deterministic integration mode (AI_MODE=replay, visibly labelled) with the REAL isolated runner.
const env: Record<string, string> = Object.fromEntries(fs.readFileSync(path.resolve(__dirname, "../../services/api/.env"), "utf8").split("\n").filter((l) => l.includes("=")).map((l) => [l.slice(0, l.indexOf("=")), l.slice(l.indexOf("=") + 1)]));
const ADMIN = env.SEED_ADMIN_EMAIL || "admin@forgeiq.demo";
const SHOTS = process.env.E2E_SHOTS || path.resolve(__dirname, "../../docs/screenshots");
const shot = (page: Page, name: string) => page.screenshot({ path: path.join(SHOTS, `${name}.png`) });

async function login(page: Page, email: string, password: string) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
}
async function ask(page: Page, text: string) {
  await page.getByLabel("Request to the assistant").fill(text);
  await expect(page.getByText(/Sending uses 1 prompt/)).toBeVisible();
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByRole("button", { name: /Review diff/ }).last()).toBeVisible({ timeout: 60_000 });
}
async function applyLatest(page: Page) {
  await page.getByRole("button", { name: /Review diff/ }).last().click();
  await expect(page.getByRole("dialog", { name: "Review proposed code" })).toBeVisible();
  await page.getByRole("button", { name: "Apply as new revision" }).click();
  await expect(page.getByText(/Applied as revision/).last()).toBeVisible();
}

test("admin launch → candidate prompt/apply/run/refine (read-only BUILD) → manual DEBUG with the assistant off → submit → evaluator review → export", async ({ browser }) => {
  fs.mkdirSync(SHOTS, { recursive: true });
  const title = `E2E ${Date.now()}`;
  const email = `e2e-${Date.now()}@example.test`;

  // ---- administrator creates the assessment (one place: problem, time, scoring, prompts, proctoring) and invites
  const adminCtx = await browser.newContext();
  const admin = await adminCtx.newPage();
  await login(admin, ADMIN, env.SEED_ADMIN_PASSWORD);
  await expect(admin.getByRole("heading", { name: "Overview" })).toBeVisible();
  await expect(admin.getByText("Secure code runner")).toBeVisible({ timeout: 60_000 });
  await shot(admin, "01-admin-overview");
  await admin.goto("/admin/assessments");
  await admin.getByRole("button", { name: "New assessment" }).first().click();
  const picker = admin.getByLabel("Choose a problem");
  await expect(picker.locator("option", { hasText: "Payment Settlement Reconciliation" }).first()).toBeAttached();
  await picker.selectOption({ label: (await picker.locator("option").allInnerTexts()).find((v) => v.startsWith("Payment Settlement Reconciliation"))! });
  await admin.getByLabel("Assessment name").fill(title);
  await admin.locator("button[aria-pressed]", { hasText: /^40$/ }).click();
  await admin.getByLabel("Advisory token target (optional)").fill("2000");
  await admin.getByLabel("Enable proctoring").check();
  await shot(admin, "02-admin-new-assessment");
  await admin.getByRole("button", { name: "Create assessment" }).click();
  await expect(admin.getByText(title)).toBeVisible();
  await admin.locator("div.rounded-lg").filter({ hasText: title }).getByRole("link", { name: "Invite" }).click();
  await admin.getByLabel("Or paste candidates").fill(`E2E Candidate, ${email}`);
  await admin.getByRole("button", { name: /invitation link|Send 1 invitation/ }).click();
  const joinUrl = (await admin.getByTestId("join-url").first().innerText()).trim();
  expect(joinUrl).toContain("/login?join=");
  await shot(admin, "02b-invitations");

  // ---- candidate joins with the single-use link
  const candCtx = await browser.newContext();
  const page = await candCtx.newPage();
  page.on("pageerror", (e) => console.log("PAGEERROR", e.message.slice(0, 400)));
  await page.goto(new URL(joinUrl).pathname + new URL(joinUrl).search);
  await expect(page.getByText("You have been invited to an assessment")).toBeVisible();
  await expect(page.getByLabel("Password")).toHaveCount(0);   // invited candidates never see the sign-in form
  await page.getByRole("button", { name: "Join assessment" }).click();
  await expect(page.getByText("Score (100)")).toBeVisible();
  await expect(page.getByText(/scripted replay assistant/i).first()).toBeVisible();
  await shot(page, "03-preflight");
  await expect(page.getByRole("button", { name: "Start assessment" })).toBeDisabled();
  await expect(page.getByText("This assessment is monitored")).toBeVisible();
  await page.getByLabel(/I have read the rules/).check();
  await expect(page.getByRole("button", { name: "Start assessment" })).toBeDisabled();   // monitoring consent is required too
  await page.getByLabel(/I consent to this monitoring/).check();
  await page.getByRole("button", { name: "Start assessment" }).click();
  await expect(page.getByRole("timer")).toBeVisible();
  await expect(page.getByText("BUILD stage")).toBeVisible();

  // ---- BUILD rules: prompt count, read-only editor, typed prompts only
  await expect(page.getByTestId("prompt-count")).toHaveText(/Prompts 0 \/ 40/);
  await expect(page.getByText("Read-only — change code through the assistant")).toBeVisible();
  await page.getByLabel("Request to the assistant").dispatchEvent("paste");
  await expect(page.getByText(/Pasting and dropping text into the prompt box is switched off/)).toBeVisible();
  await expect(page.getByLabel("Request to the assistant")).toHaveValue("");

  // ---- prompt-driven generation, diff, apply, real execution
  await ask(page, "Write solve(payload) that sums settled events up to the cutoff and returns net_paise, count and transaction_ids.");
  await applyLatest(page);
  await page.getByRole("button", { name: "Run Tests", exact: true }).click();
  await expect(page.getByText("✗ fail").first()).toBeVisible({ timeout: 60_000 });
  await expect(page.getByText(/"count":3/).first()).toBeVisible();
  await shot(page, "04-workspace-failing-public-test");

  // ---- timer survives reload
  const before = await page.getByRole("timer").innerText();
  await page.reload();
  await expect(page.getByRole("timer")).toBeVisible();
  const after = await page.getByRole("timer").innerText();
  expect(parseInt(after.slice(0, 2), 10)).toBeLessThanOrEqual(parseInt(before.slice(0, 2), 10));
  await expect(page.getByText("✗ fail").first()).toBeVisible();

  // ---- evidence-linked refinement, context preview, hint, warning
  await page.getByLabel("Request to the assistant").fill("P1 fails: T1 is duplicated and counted twice. Count each transaction_id once and sort transaction_ids lexicographically; keep the cutoff rule unchanged. Verify against P1.");
  await page.getByRole("button", { name: "Show context" }).click();
  await expect(page.getByText("Context reduction", { exact: true })).toBeVisible();
  await shot(page, "05-context-preview");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByRole("button", { name: /Review diff/ }).last()).toBeVisible({ timeout: 60_000 });
  await applyLatest(page);
  await expect(page.getByTestId("prompt-count")).toHaveText(/Prompts 2 \/ 40/);
  await page.getByLabel("Request to the assistant").fill("Before submitting I would verify the exact cutoff boundary and that T10 sorts before T2; keep the dedup unchanged and re-check P1.");
  await page.getByRole("button", { name: "Save verification note (not sent)" }).click();
  await expect(page.getByText("Verification note — not sent")).toBeVisible();
  await expect(page.getByTestId("prompt-count")).toHaveText(/Prompts 2 \/ 40/);   // the note used no prompt
  await shot(page, "06-prompt-count-and-note");
  // ---- advisory Token Intelligence: past the target, still not blocked
  await page.getByRole("button", { name: /Show Token Intelligence/ }).click();
  await expect(page.getByTestId("token-intel")).toContainText("Advisory target");
  await expect(page.getByTestId("token-intel")).toContainText(/does not block/);
  await shot(page, "06b-token-intelligence");

  // ---- Submit BUILD: one explicit action; on success the platform freezes BUILD, injects a validated defect and opens DEBUG by itself
  await page.getByRole("button", { name: "Submit BUILD" }).click();
  await page.getByRole("dialog", { name: "Submit BUILD?" }).getByRole("button", { name: "Submit BUILD" }).click();
  await expect(page.getByText("DEBUG stage", { exact: true })).toBeVisible({ timeout: 120_000 });
  await expect(page.getByRole("button", { name: "Submit BUILD" })).toHaveCount(0);
  await expect(page.getByText(/Debug round — Your accepted code with one injected defect/)).toBeVisible();
  await page.getByRole("button", { name: "Run Tests", exact: true }).click();
  await expect(page.getByText("✗ fail").first()).toBeVisible({ timeout: 60_000 });
  await shot(page, "07-debug-round");
  // the assistant is off: no prompt box, no Send, no Apply — the candidate repairs the code by hand
  await expect(page.getByText(/The assistant is switched off in the DEBUG stage/)).toBeVisible();
  await expect(page.getByLabel("Request to the assistant")).toBeDisabled();
  await expect(page.getByRole("button", { name: "Send" })).toBeDisabled();
  await expect(page.getByText("Manual editing — assistant off")).toBeVisible();
  const rejected = await page.evaluate(async (sid) => {
    const csrf = (await (await fetch("/api/auth/me")).json()).csrf_token;
    const r = await fetch(`/api/sessions/${sid}/ai/requests`, { method: "POST", headers: { "content-type": "application/json", "x-csrf-token": csrf }, body: JSON.stringify({ text: "fix it for me", idempotency_key: crypto.randomUUID() }) });
    return r.status;
  }, page.url().split("/session/")[1].split(/[/?]/)[0]);
  expect(rejected).toBe(403);   // enforced by the server, not just hidden in the page
  const edited = await page.evaluate(() => {
    const model = (window as any).monaco.editor.getModels().find((m: any) => m.uri.path.endsWith("solution.py"));
    const src: string = model.getValue();
    if (!src.includes(">= cutoff")) return false;
    model.setValue(src.replace(">= cutoff", "> cutoff"));
    return true;
  });
  expect(edited).toBe(true);
  await expect(page.getByText(/Saved · rev/)).toBeVisible({ timeout: 15_000 });
  await page.getByRole("button", { name: "Run Tests", exact: true }).click();
  await expect(page.getByText("✓ pass")).toHaveCount(2, { timeout: 60_000 });
  await expect(page.getByText("✗ fail")).toHaveCount(0);
  await page.getByRole("navigation", { name: "Explorer" }).getByRole("button", { name: "public_tests.json" }).click();
  await expect(page.getByText("read-only")).toBeVisible();
  await page.getByRole("tab", { name: "solution.py" }).getByRole("button").first().click();
  await page.getByRole("tab", { name: "Revision history" }).click();
  await expect(page.getByText("Debug defect injected by platform").first()).toBeVisible();
  await expect(page.getByText("Manual debug edit").first()).toBeVisible();

  // ---- submit (irreversible, confirmed)
  await page.getByRole("button", { name: "Finish Assessment…" }).click();
  await page.getByLabel("What failed?").fill("D1: exact cutoff excluded");
  await page.getByRole("button", { name: "Finish and submit" }).click();
  await expect(page.getByText("/ 100")).toBeVisible({ timeout: 90_000 });
  await expect(page.getByText("30 / 30")).toBeVisible();
  await expect(page.getByText("20 / 20")).toBeVisible();
  await shot(page, "08-candidate-result");

  // ---- candidate isolation: cannot open staff pages
  await page.goto("/admin");
  await expect(page).toHaveURL(/\/login/);

  // ---- evaluator reviews evidence, adjusts with a reason, exports
  // ---- administrator results: scores, score sheet, then the evidence scorecard
  const ev = admin;
  await ev.goto("/admin/results");
  await ev.getByRole("button", { name: new RegExp(title) }).click();
  await expect(ev.getByRole("cell", { name: /E2E Candidate/ })).toBeVisible();
  const [sheet] = await Promise.all([ev.waitForEvent("download"), ev.getByRole("button", { name: /Download score sheet/ }).click()]);
  const sheetFile = path.join(SHOTS, "..", "sample-score-sheet.xlsx");
  await sheet.saveAs(sheetFile);
  expect(fs.readFileSync(sheetFile).subarray(0, 2).toString()).toBe("PK");
  await shot(ev, "09-results");
  await ev.getByRole("link", { name: "Scorecard" }).first().click();
  await expect(ev.getByText("REVIEW REQUIRED").first()).toBeVisible();
  // ---- Evidence Replay: the whole attempt in order, from stored records
  const replay = ev.getByRole("list", { name: "Evidence replay" });
  await expect(replay).toContainText("Assessment started");
  await expect(replay).toContainText("BUILD submission: 15 of 15 passed");
  await expect(replay).toContainText("Validated bug injected — DEBUG begins");
  await expect(replay).toContainText(/Manual DEBUG revision/);
  await expect(replay).toContainText("Verification note saved (not sent)");
  await shot(ev, "09a-evidence-replay");
  // ---- Context Optimisation Inspector
  await ev.getByRole("link", { name: "Open the Context Optimisation Inspector" }).click();
  await expect(ev.getByRole("heading", { name: "Request construction" })).toBeVisible();
  await expect(ev.getByText("Full-history baseline (not sent)")).toBeVisible();
  await expect(ev.getByText(/Cache option not sent/)).toBeVisible();
  await shot(ev, "09b-context-inspector");
  await ev.getByRole("link", { name: "Back to the scorecard" }).click();
  await expect(ev.getByText("REVIEW REQUIRED").first()).toBeVisible();
  await ev.getByRole("button", { name: /Constraints \/ edge cases/ }).click();
  await ev.getByRole("button", { name: /Initial build prompt/ }).click();
  await shot(ev, "09-evaluator-evidence");
  await ev.getByLabel("Adjust to").fill("8");
  await ev.getByLabel("Reason (required for an adjustment)").fill("Names duplicates, ordering and the cutoff rule across the two prompts.");
  await ev.getByRole("button", { name: "Confirm review" }).click();
  await expect(ev.getByText("REVIEWED").first()).toBeVisible();
  await expect(ev.getByText(/adjusted from/)).toBeVisible();

});

test("narrow screens keep mandatory controls reachable", async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 800 } });
  const page = await ctx.newPage();
  await login(page, ADMIN, env.SEED_ADMIN_PASSWORD);
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  await page.goto("/admin/results");
  await expect(page.getByRole("button", { name: /Download score sheet/ })).toBeVisible();
  await page.screenshot({ path: path.join(SHOTS, "12-mobile-results.png") });
});

test("dialog inputs accept continuous typing (regression: one-character bug)", async ({ browser }) => {
  const page = await (await browser.newContext()).newPage();
  await login(page, ADMIN, env.SEED_ADMIN_PASSWORD);
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  await page.goto("/admin/challenges");
  await page.getByRole("button", { name: "New challenge" }).click();
  const title = page.getByLabel("Title");
  await title.pressSequentially("Continuous typing works", { delay: 15 });
  await expect(title).toHaveValue("Continuous typing works");
  await expect(title).toBeFocused();
  const slug = page.getByLabel("Slug");
  await slug.pressSequentially("typing-check", { delay: 15 });
  await expect(slug).toHaveValue("typing-check");
});

test("administrator: AI & Cost page without credentials, and the cost calculator", async ({ browser }) => {
  const page = await (await browser.newContext()).newPage();
  await login(page, ADMIN, env.SEED_ADMIN_PASSWORD);
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  await page.goto("/admin/ai");
  await expect(page.getByRole("heading", { name: "AI connection" })).toBeVisible();
  await expect(page.getByText(/Demo mode: candidates get scripted/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Run one live answer" })).toBeDisabled();
  await shot(page, "13-ai-connection");
  await page.getByRole("tab", { name: "Cost calculator" }).click();
  await expect(page.getByTestId("sim-total")).toHaveText("₹18.06");
  for (const [label, value] of [["Average prompts per attempt", "50"], ["Average input tokens per prompt", "1000"], ["Average output tokens per prompt", "340"]]) await page.getByLabel(label).fill(value);
  await expect(page.getByText(/AI subtotal ₹1\.35 from 50,000 input and 17,000 output tokens/)).toBeVisible();
  await expect(page.getByText("matches")).toHaveCount(4);
  await shot(page, "14-cost-calculator");
});
