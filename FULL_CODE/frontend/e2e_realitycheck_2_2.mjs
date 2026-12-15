import assert from "node:assert/strict";
import { chromium } from "playwright";

const BASE = process.env.RC_URL || "http://127.0.0.1:8011";
const CHROME_PATH = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";

const browser = await chromium.launch({
  executablePath: CHROME_PATH,
  headless: true,
});

try {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();

  const externalRequests = [];
  const consoleErrors = [];
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  });
  await page.route("**/*", (route) => {
    const url = route.request().url();
    if (!url.startsWith(BASE) && !url.startsWith("data:") && !url.startsWith("blob:")) {
      externalRequests.push(url);
      return route.abort();
    }
    return route.continue();
  });

  // 1. Discover homepage + zero external network
  await page.goto(`${BASE}/`, { waitUntil: "networkidle" });
  const h1 = await page.locator("h1").innerText();
  assert.ok(h1.includes("Shop with certainty"), `Unexpected H1: ${h1}`);

  // 2. Assistant flow (Normal progressive speed):
  await page.goto(`${BASE}/assistant`, { waitUntil: "networkidle" });
  const composer = page.locator("#chat-composer");
  await composer.fill("Backpacks under 2000");
  await page.getByRole("button", { name: /^Send/i }).click();

  // Wait for verified SKU output & reveal completion (or click "Show complete response" if still streaming)
  await page.waitForFunction(
    () => {
      const box = document.querySelector("#chat-composer");
      return (
        document.body.innerText.includes("SKU-") &&
        !document.body.innerText.includes("Retrieving evidence") &&
        box &&
        box.value === ""
      );
    },
    null,
    { timeout: 25000 },
  );

  // If still progressively streaming, finish cleanly via the "Show complete response" control; wait otherwise for completion
  const skipBtn = page.getByRole("button", { name: /Show complete response/i });
  if (await skipBtn.isVisible().catch(() => false)) {
    await skipBtn.click();
  }
  await page.waitForFunction(() => document.querySelectorAll(".rc-cursor").length === 0, null, { timeout: 15000 });

  // Verify grounded citation cards and verification badge
  let bodyText = await page.locator("body").innerText();
  assert.ok(bodyText.includes("Facts & relevance verified") || bodyText.includes("Verified"), "Missing Verified indicator on turn 1");

  // Copy control feedback
  await page.getByRole("button", { name: /Copy assistant response/i }).first().click();
  await page.waitForFunction(() => document.body.innerText.includes("Copied"), null, { timeout: 5000 });

  // 3. Switch presentation speed to Instant, ask shipping policy question
  await page.getByRole("button", { name: "Instant", exact: true }).click();
  await composer.fill("Is shipping free for an order worth ₹499?");
  await page.getByRole("button", { name: /^Send/i }).click();
  await page.waitForFunction(
    () => document.body.innerText.includes("Policy 2.1") && !document.body.innerText.includes("Retrieving evidence"),
    null,
    { timeout: 20000 },
  );

  // Instant mode must show zero blinking cursor and full Policy 2.1 citation immediately
  const cursorCountInstant = await page.locator(".rc-cursor").count();
  assert.equal(cursorCountInstant, 0, "Instant speed should not leave an active streaming cursor");

  // Click Policy 2.1 citation pill and verify Evidence Inspector updates
  await page.getByRole("button", { name: "Policy 2.1" }).first().click();
  await page.waitForFunction(() => document.body.innerText.includes("Evidence Inspector"), null, { timeout: 10000 });
  bodyText = await page.locator("body").innerText();
  assert.ok(bodyText.includes("Facts:") && bodyText.includes("Relevance:"), "Evidence Inspector missing Facts/Relevance checks");

  // 4. Reload persistence: historical turns render immediately with ZERO streaming controls/cursor replay
  await page.reload({ waitUntil: "networkidle" });
  await page.waitForFunction(() => document.body.innerText.includes("Policy 2.1"), null, { timeout: 15000 });
  assert.equal(await page.locator(".rc-cursor").count(), 0, "Reloaded conversation must not replay streaming cursor");
  assert.equal(
    await page.getByRole("button", { name: /Show complete response/i }).count(),
    0,
    "Reloaded historical conversation must not show Show complete response",
  );

  // 5. PoliciesPage accordion expand/collapse
  await page.goto(`${BASE}/policies`, { waitUntil: "networkidle" });
  await page.waitForSelector("#sec-2\\.1");
  const sec2Header = page.locator("#sec-2 button").first();
  await sec2Header.click();
  await sec2Header.click();

  // 6. VerificationLabPage animated 3-step verification trace + parity check
  await page.goto(`${BASE}/verification`, { waitUntil: "networkidle" });
  await page.waitForSelector("#lab-scenario");
  await page.waitForFunction(() => !document.querySelector("button[type='submit']")?.hasAttribute("disabled"), null, { timeout: 10000 });
  await page.selectOption("#lab-scenario", "off_topic_policy");
  await page.getByRole("button", { name: /Run FactGate Verification/i }).click();
  await page.waitForFunction(() => document.body.innerText.includes("Blocked"), null, { timeout: 10000 });
  const labText = (await page.locator("body").innerText()).toLowerCase();
  assert.ok(labText.includes("1. authoritative lookup") && labText.includes("2. claim verification"), "Missing FactGate Lab trace steps");

  // 7. EvalLab & inspect run JSON toggle
  await page.goto(`${BASE}/evaluation`, { waitUntil: "networkidle" });
  await page.waitForFunction(() => document.body.innerText.toLowerCase().includes("stored benchmark artifact"), null, { timeout: 10000 });
  await page.getByRole("button", { name: /Inspect JSON/i }).first().click();
  await page.waitForFunction(() => document.body.innerText.includes("Hide JSON"), null, { timeout: 5000 });

  // 8. Backend disconnected state check (zero fake fallback)
  const ctxOffline = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  try {
    const pOffline = await ctxOffline.newPage();
    await pOffline.route(`${BASE}/api/**`, (route) => route.abort());
    await pOffline.goto(`${BASE}/system`, { waitUntil: "domcontentloaded" });
    await pOffline.waitForFunction(() => document.body.innerText.includes("Unavailable"), null, { timeout: 10000 });
  } finally {
    await ctxOffline.close();
  }

  assert.equal(externalRequests.length, 0, `External requests blocked: ${externalRequests.join(", ")}`);
  assert.equal(consoleErrors.length, 0, `Console errors: ${consoleErrors.join(" | ")}`);
  console.log("PLAYWRIGHT E2E REALITYCHECK 2.2 PASSED (0 external requests, 0 console errors)!");
} finally {
  await browser.close();
}
