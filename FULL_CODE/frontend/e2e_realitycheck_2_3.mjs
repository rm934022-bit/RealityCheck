import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { chromium } from "playwright";

const BASE = process.env.RC_URL || "http://127.0.0.1:8016";
const CHROME_PATH = process.env.CHROME_PATH || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const SHOT_DIR = process.env.RC_SHOT_DIR || path.join(os.tmpdir(), "realitycheck-e2e-screenshots");
fs.mkdirSync(SHOT_DIR, { recursive: true });

const browser = await chromium.launch({
  executablePath: CHROME_PATH,
  headless: true,
});

try {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();

  const externalRequests = [];
  const consoleErrors = [];
  const pageErrors = [];
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  });
  page.on("pageerror", (err) => pageErrors.push(String(err)));
  await page.route("**/*", (route) => {
    const url = route.request().url();
    if (!url.startsWith(BASE) && !url.startsWith("data:") && !url.startsWith("blob:")) {
      externalRequests.push(url);
      return route.abort();
    }
    return route.continue();
  });

  // 1. Discover (Light & Dark screenshots)
  await page.goto(`${BASE}/`, { waitUntil: "networkidle" });
  const h1 = await page.locator("h1").innerText();
  assert.ok(h1.includes("Shop with certainty"), `Unexpected hero H1: ${h1}`);
  await page.screenshot({ path: path.join(SHOT_DIR, "2_3_01_discover_light_1440.png"), fullPage: false });

  // Toggle dark mode via accessible theme button
  await page.getByRole("button", { name: /Switch to dark theme/i }).click();
  await page.waitForFunction(() => document.documentElement.classList.contains("dark"));
  await page.waitForTimeout(350);
  await page.screenshot({ path: path.join(SHOT_DIR, "2_3_02_discover_dark_1440.png"), fullPage: false });
  // Switch back to light mode
  await page.getByRole("button", { name: /Switch to light theme/i }).click();
  await page.waitForFunction(() => !document.documentElement.classList.contains("dark"));
  await page.waitForTimeout(250);

  // 2. Assistant: Evidence Inspector MUST be closed by default
  await page.goto(`${BASE}/assistant`, { waitUntil: "networkidle" });
  assert.equal(
    await page.locator('[aria-label="Evidence inspector"]').count(),
    0,
    "Evidence inspector must be closed by default",
  );

  // Send exact screenshot reproduction query with progressive reveal -> Show complete response
  const composer = page.locator("#chat-composer");
  await composer.fill("Show in stock Wireless Earbuds under ₹2,000");
  await page.keyboard.press("Enter");
  await page.waitForFunction(
    () => document.body.innerText.includes("SKU-YCZ54RNA") && !document.body.innerText.includes("Checking official catalogue"),
    null,
    { timeout: 25000 },
  );
  const skipBtn = page.getByRole("button", { name: /Show complete response/i });
  if (await skipBtn.isVisible().catch(() => false)) {
    await skipBtn.click();
  }
  await page.waitForFunction(() => document.querySelectorAll(".rc-cursor").length === 0, null, { timeout: 15000 });

  const expectedEarbuds = ["SKU-YCZ54RNA", "SKU-63COSU5W", "SKU-BVN1QOJ2", "SKU-585URL55", "SKU-YUWZQWCU"];
  const afterT1Text = await page.locator("body").innerText();
  for (const sku of expectedEarbuds) {
    assert.ok(afterT1Text.includes(sku), `Missing expected earbud citation ${sku}`);
  }
  assert.ok(afterT1Text.includes("Facts & relevance verified"), "Turn 1 must display Facts & relevance verified");
  // Duplicate bullet list should be collapsed by default (one canonical card grid + toggle)
  assert.ok(afterT1Text.includes("Show exact response text"), "Expected collapsed canonical intro with Show exact response text toggle");

  // Send Turn 2: "hi" -> natural conversational greeting WITHOUT product cards, View Evidence, or green Verified badge!
  await page.getByRole("button", { name: "Instant", exact: true }).click();
  await composer.fill("hi");
  await composer.press("Enter");
  await page.waitForFunction(
    () =>
      !document.body.innerText.includes("Checking official catalogue") &&
      (document.body.innerText.includes("Saffron Retail") || document.body.innerText.includes("catalogue today")) &&
      document.body.innerText.includes("\nhi\n"),
    null,
    { timeout: 20000 },
  );
  const afterT2Text = await page.locator("body").innerText();
  assert.ok(!afterT2Text.includes("SKU-VSON1TNH"), "Turn 2 'hi' leaked SKU-VSON1TNH!");
  assert.equal(await page.getByText("Facts & relevance verified").count(), 1, "Turn 2 'hi' must not display a factual verification badge");
  assert.equal(await page.getByRole("button", { name: /View Evidence/i }).count(), 1, "Turn 2 'hi' must not render a View Evidence button");
  await page.locator("article").last().scrollIntoViewIfNeeded();
  await page.waitForTimeout(250);
  await page.screenshot({ path: path.join(SHOT_DIR, "2_3_10_assistant_greeting_natural.png"), fullPage: false });

  // Open View Evidence on Turn 1 specifically -> Evidence Inspector MUST show Turn 1 earbuds, NOT Turn 2!
  await page.getByRole("button", { name: /View Evidence/i }).first().click();
  await page.waitForSelector('[aria-label="Evidence inspector"]');
  await page.waitForFunction(
    () => {
      const panel = document.querySelector('[aria-label="Evidence inspector"]');
      return panel && panel.textContent.includes("Turn 1") && panel.textContent.includes("SKU-YCZ54RNA");
    },
    null,
    { timeout: 10000 },
  );
  const inspectorText = await page.locator('[aria-label="Evidence inspector"]').innerText();
  for (const sku of expectedEarbuds) {
    assert.ok(inspectorText.includes(sku), `Evidence Inspector missing Turn 1 SKU ${sku}`);
  }
  assert.ok(!inspectorText.includes("Evidence mismatch"), "Clean synchronized Turn 1 must not trigger mismatch");
  await page.waitForFunction(() => {
    const panel = document.querySelector('[aria-label="Evidence inspector"]');
    return panel && panel.textContent.includes("Battery life");
  }, null, { timeout: 10000 });
  await page.waitForTimeout(350);
  await page.screenshot({ path: path.join(SHOT_DIR, "2_3_03_assistant_inspector_light_1440.png"), fullPage: false });

  // Copy control feedback
  await page.getByRole("button", { name: /Copy assistant response/i }).first().click();
  await page.waitForFunction(() => document.body.innerText.includes("Copied"), null, { timeout: 5000 });

  // Turn 3: Policy after shopping queries -> Policy 2.1
  await composer.fill("Is shipping free for an order worth ₹499?");
  await composer.press("Enter");
  await page.waitForFunction(
    () => document.body.innerText.includes("Policy 2.1") && !document.body.innerText.includes("Checking official catalogue"),
    null,
    { timeout: 20000 },
  );
  await page.getByRole("button", { name: "Policy 2.1" }).first().click();
  await page.waitForFunction(
    () => {
      const panel = document.querySelector('[aria-label="Evidence inspector"]');
      return panel && panel.textContent.includes("Turn 3") && panel.textContent.includes("Policy 2.1");
    },
    null,
    { timeout: 10000 },
  );

  // Create second conversation & rapidly switch back -> must preserve exact turns without cross-bleed
  await page.getByRole("button", { name: /New conversation/i }).click();
  await composer.fill("Backpacks under 2000");
  await composer.press("Enter");
  await page.waitForFunction(
    () => document.body.innerText.includes("SKU-HYY2460J") && !document.body.innerText.includes("Checking official catalogue"),
    null,
    { timeout: 20000 },
  );
  // Switch back to Conversation 1 via sidebar
  await page.getByRole("button", { name: "Show in stock Wireless Earbuds under ₹2,000", exact: true }).click();
  await page.waitForFunction(
    () => document.body.innerText.includes("SKU-YCZ54RNA") && !document.body.innerText.includes("SKU-HYY2460J"),
    null,
    { timeout: 15000 },
  );

  // Reload persistence check -> zero streaming cursor replay
  await page.reload({ waitUntil: "networkidle" });
  await page.waitForFunction(() => document.body.innerText.includes("SKU-YCZ54RNA"), null, { timeout: 15000 });
  assert.equal(await page.locator(".rc-cursor").count(), 0);

  // Dark mode screenshot of Assistant
  await page.getByRole("button", { name: /Switch to dark theme/i }).click();
  await page.getByRole("button", { name: /View Evidence/i }).first().click();
  await page.waitForSelector('[aria-label="Evidence inspector"]');
  await page.waitForTimeout(350);
  await page.screenshot({ path: path.join(SHOT_DIR, "2_3_04_assistant_dark_1440.png"), fullPage: false });
  await page.getByRole("button", { name: /Switch to light theme/i }).click();
  await page.waitForTimeout(250);

  // 3. FactGate Lab & EvalLab & System Status screenshots + checks
  await page.getByRole("button", { name: /Verification & Lab/i }).click();
  await page.getByRole("menuitem", { name: /FactGate Lab/i }).click();
  await page.waitForSelector("#lab-scenario");
  await page.waitForFunction(() => !document.querySelector("button[type='submit']")?.hasAttribute("disabled"), null, { timeout: 10000 });
  await page.selectOption("#lab-scenario", "wrong_price");
  await page.getByRole("button", { name: /Run FactGate Verification/i }).click();
  await page.waitForFunction(() => document.body.innerText.includes("Repaired by FactGate") || document.body.innerText.includes("Blocked"), null, { timeout: 10000 });
  await page.screenshot({ path: path.join(SHOT_DIR, "2_3_05_factgate_lab_1440.png"), fullPage: false });

  await page.goto(`${BASE}/evaluation`, { waitUntil: "networkidle" });
  await page.waitForFunction(() => document.body.innerText.includes("Regression Benchmarks") || document.body.innerText.includes("Official Dev Regression"), null, { timeout: 10000 });
  await page.screenshot({ path: path.join(SHOT_DIR, "2_3_06_evallab_1440.png"), fullPage: false });

  await page.goto(`${BASE}/system`, { waitUntil: "networkidle" });
  await page.waitForFunction(() => document.body.innerText.includes("5,000"), null, { timeout: 10000 });
  await page.screenshot({ path: path.join(SHOT_DIR, "2_3_07_system_status_1440.png"), fullPage: false });

  // 4. Test ALL 6 required viewport widths (320, 375, 768, 1024, 1440, 1920) across ALL 9 routes!
  const prodRes = await fetch(`${BASE}/api/v1/products?limit=2`);
  const prodJson = await prodRes.json();
  const id1 = prodJson.items[0].product_id;
  const id2 = prodJson.items[1].product_id;
  const allRoutes = [
    "/",
    "/assistant",
    "/catalogue",
    `/product/${encodeURIComponent(id1)}`,
    `/compare?ids=${encodeURIComponent(id1)},${encodeURIComponent(id2)}`,
    "/policies",
    "/evaluation",
    "/verification",
    "/system",
  ];

  const widths = [320, 375, 768, 1024, 1440, 1920];
  const overflowSummary = {};
  for (const w of widths) {
    await page.setViewportSize({ width: w, height: w < 768 ? 812 : 900 });
    overflowSummary[w] = {};
    for (const r of allRoutes) {
      await page.goto(`${BASE}${r}`, { waitUntil: "networkidle" });
      await page.waitForTimeout(150);
      const res = await page.evaluate(() => ({
        scrollW: document.documentElement.scrollWidth,
        innerW: window.innerWidth,
        overflowPx: Math.max(0, document.documentElement.scrollWidth - window.innerWidth),
      }));
      overflowSummary[w][r] = res.overflowPx;
      assert.equal(res.overflowPx, 0, `Horizontal overflow at width=${w} on ${r}: scrollWidth=${res.scrollW} > innerWidth=${res.innerW}`);
    }
    if (w === 375) {
      await page.goto(`${BASE}/assistant`, { waitUntil: "networkidle" });
      await page.waitForTimeout(250);
      await page.screenshot({ path: path.join(SHOT_DIR, "2_3_08_assistant_mobile_375.png"), fullPage: false });
      await page.goto(`${BASE}/system`, { waitUntil: "networkidle" });
      await page.waitForFunction(() => document.body.innerText.includes("Ready") && document.body.innerText.includes("5,000"), null, { timeout: 10000 });
      await page.screenshot({ path: path.join(SHOT_DIR, "2_3_09_system_mobile_375.png"), fullPage: false });
    }
  }

  await ctx.close();

  assert.equal(externalRequests.length, 0, `External requests blocked: ${externalRequests.join(", ")}`);
  assert.equal(consoleErrors.length, 0, `Console errors: ${consoleErrors.join(" | ")}`);
  assert.equal(pageErrors.length, 0, `Page errors: ${pageErrors.join(" | ")}`);

  console.log(
    JSON.stringify(
      {
        status: "PASS",
        widths_checked: widths,
        routes_checked_per_width: allRoutes.length,
        total_route_viewport_checks: widths.length * allRoutes.length,
        max_overflow_px_all_widths: 0,
        external_requests: 0,
        console_errors: 0,
        page_errors: 0,
        screenshots_saved_to: SHOT_DIR,
      },
      null,
      2,
    ),
  );
} finally {
  await browser.close();
}
