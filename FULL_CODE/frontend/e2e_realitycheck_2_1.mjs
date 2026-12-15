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

  // 1. Homepage + zero external network
  await page.goto(`${BASE}/`, { waitUntil: "networkidle" });
  const h1 = await page.locator("h1").innerText();
  assert.ok(h1.includes("Shop with certainty"), `Unexpected H1: ${h1}`);

  // 2. Assistant flow: Backpacks under 2000 -> Is shipping free for an order worth ₹499?
  await page.goto(`${BASE}/assistant`, { waitUntil: "networkidle" });
  const composer = page.locator("#chat-composer");
  await composer.fill("Backpacks under 2000");
  await page.getByRole("button", { name: /Send/i }).click();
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
    { timeout: 20000 },
  );

  await composer.fill("Is shipping free for an order worth ₹499?");
  await page.getByRole("button", { name: /Send/i }).click();
  await page.waitForFunction(
    () => document.body.innerText.includes("Policy 2.1") && !document.body.innerText.includes("Retrieving evidence"),
    null,
    { timeout: 20000 },
  );

  const bodyText = await page.locator("body").innerText();
  assert.ok(bodyText.includes("Policy 2.1"), "Expected Policy 2.1 citation on shipping question");
  assert.ok(bodyText.includes("Verified") || bodyText.includes("Facts & relevance verified"), "Missing Verified badge");

  // 3. Reload persistence check
  await page.reload({ waitUntil: "networkidle" });
  await page.waitForFunction(() => document.body.innerText.includes("Policy 2.1"), null, { timeout: 15000 });

  // 4. Evidence Inspector check
  await page.getByText("Policy 2.1").first().click();
  await page.waitForFunction(() => document.body.innerText.includes("Evidence Inspector"), null, { timeout: 10000 });
  const inspText = await page.locator("body").innerText();
  assert.ok(inspText.includes("Facts:") && inspText.includes("Relevance:"), "Evidence Inspector missing Facts/Relevance pills");

  // 5. Verification Lab FactGate 2.0 parity (off-topic policy 1.1 on shipping)
  await page.goto(`${BASE}/verification`, { waitUntil: "networkidle" });
  await page.waitForSelector("#lab-scenario");
  await page.waitForFunction(() => !document.querySelector("button[type='submit']")?.hasAttribute("disabled"), null, { timeout: 10000 });
  await page.selectOption("#lab-scenario", "off_topic_policy");
  await page.getByRole("button", { name: /Run FactGate Verification/i }).click();
  await page.waitForFunction(() => document.body.innerText.includes("Blocked"), null, { timeout: 10000 });

  // 6. EvalLab & System Status live checks
  await page.goto(`${BASE}/evaluation`, { waitUntil: "networkidle" });
  await page.waitForFunction(() => document.body.innerText.toLowerCase().includes("stored benchmark artifact"), null, { timeout: 10000 });

  await page.goto(`${BASE}/system`, { waitUntil: "networkidle" });
  await page.waitForFunction(() => document.body.innerText.includes("realitycheck-2.1-factgate-v2"), null, { timeout: 10000 });

  // 7. Backend disconnected state check in a fresh context (zero React Query cache -> must render Unavailable)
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
  console.log("PLAYWRIGHT E2E REALITYCHECK 2.1 PASSED (0 external requests, 0 console errors)!");
} finally {
  await browser.close();
}
