import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { chromium } from "playwright";

const BASE = process.env.RC_URL || "http://127.0.0.1:8018";
const ADMIN_USER = process.env.RC_ADMIN_USER || "admin";
const ADMIN_PASS = process.env.RC_ADMIN_PASS;
if (!ADMIN_PASS) {
  throw new Error("RC_ADMIN_PASS env var must be set for Playwright E2E admin workflow.");
}

const CHROME_PATH = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const SHOT_DIR =
  process.env.RC_SHOT_DIR ||
  "/Users/rajamani/.gemini/antigravity/brain/531089ba-0d17-444c-bc9f-ab68127ccda6/screenshots";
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

  // 1. Open Assistant -> switch to Sandbox Mode -> query original SKU-JRA5EIMA price (₹549)
  await page.goto(`${BASE}/assistant`, { waitUntil: "networkidle" });
  const modeBtn = page.getByRole("button", { name: /Toggle catalogue mode/i });
  await modeBtn.click();
  await page.waitForFunction(
    () => document.querySelector('[aria-label="Toggle catalogue mode between Official and Sandbox"]')?.textContent?.includes("Sandbox"),
    null,
    { timeout: 10000 },
  );

  await page.getByRole("button", { name: "Instant", exact: true }).click();
  const composer = page.locator("#chat-composer");
  await composer.fill("What is the price of SKU-JRA5EIMA?");
  await page.keyboard.press("Enter");
  await page.waitForFunction(
    () =>
      !document.body.innerText.includes("Checking official catalogue") &&
      document.body.innerText.includes("549") &&
      document.body.innerText.includes("Facts & relevance verified"),
    null,
    { timeout: 25000 },
  );
  await page.screenshot({ path: path.join(SHOT_DIR, "2_4_01_assistant_before_edit_1440.png"), fullPage: false });

  // 2. Open /admin -> login via form (never hardcoded in JS) -> inspect Dashboard stats & chart
  await page.goto(`${BASE}/admin`, { waitUntil: "networkidle" });
  await page.waitForSelector("#admin-username");
  assert.equal(await page.locator("#admin-password").inputValue(), "", "Password field must start blank");
  await page.locator("#admin-username").fill(ADMIN_USER);
  await page.locator("#admin-password").fill(ADMIN_PASS);
  await page.getByRole("button", { name: /Sign in to Sandbox Admin/i }).click();
  await page.waitForFunction(
    () => document.body.innerText.includes("Sandbox Catalogue Overview") && document.body.innerText.includes("5,000"),
    null,
    { timeout: 15000 },
  );
  await page.waitForTimeout(350);
  await page.screenshot({ path: path.join(SHOT_DIR, "2_4_02_admin_dashboard_light_1440.png"), fullPage: false });

  // 3. Edit SKU-JRA5EIMA price from 549 -> 799 (plus verify Dark Mode on Admin Catalogue)
  await page.goto(`${BASE}/admin/catalogue`, { waitUntil: "networkidle" });
  await page.getByRole("button", { name: /Switch to dark theme/i }).click();
  await page.waitForFunction(() => document.documentElement.classList.contains("dark"));
  await page.locator('[aria-label="Search sandbox products"]').fill("SKU-JRA5EIMA");
  await page.waitForFunction(() => document.body.innerText.includes("SKU-JRA5EIMA") && document.body.innerText.includes("549"), null, { timeout: 15000 });
  await page.waitForTimeout(250);
  await page.screenshot({ path: path.join(SHOT_DIR, "2_4_03_admin_catalogue_dark_1440.png"), fullPage: false });
  await page.getByRole("button", { name: /Switch to light theme/i }).click();
  await page.waitForFunction(() => !document.documentElement.classList.contains("dark"));

  await page.locator(`a[href*="/admin/products/SKU-JRA5EIMA/edit"]`).click();
  await page.waitForSelector("#prod-price");
  await page.locator("#prod-price").fill("799");
  await page.getByRole("button", { name: /Save Changes & Sync Indexes/i }).click();
  await page.waitForFunction(
    () => document.body.innerText.includes("Sandbox Catalogue Management"),
    null,
    { timeout: 25000 },
  );
  await page.locator('[aria-label="Search sandbox products"]').fill("SKU-JRA5EIMA");
  await page.waitForFunction(
    () => document.body.innerText.includes("SKU-JRA5EIMA") && document.body.innerText.includes("799"),
    null,
    { timeout: 15000 },
  );

  // 4 & 5. Query SKU-JRA5EIMA in a NEW Sandbox conversation -> confirm ₹799 & Evidence Inspector!
  await page.getByRole("button", { name: /Test in Sandbox Assistant/i }).click();
  await page.waitForSelector("#chat-composer");
  await page.getByRole("button", { name: "Instant", exact: true }).click();
  await page.locator("#chat-composer").fill("What is the price of SKU-JRA5EIMA?");
  await page.keyboard.press("Enter");
  await page.waitForFunction(
    () =>
      !document.body.innerText.includes("Checking official catalogue") &&
      document.body.innerText.includes("799") &&
      document.body.innerText.includes("Facts & relevance verified"),
    null,
    { timeout: 25000 },
  );
  await page.getByRole("button", { name: /View Evidence/i }).first().click();
  await page.waitForFunction(
    () => {
      const panel = document.querySelector('[aria-label="Evidence inspector"]');
      return panel && panel.textContent.includes("SKU-JRA5EIMA") && panel.textContent.includes("799");
    },
    null,
    { timeout: 10000 },
  );
  await page.waitForTimeout(250);
  await page.screenshot({ path: path.join(SHOT_DIR, "2_4_04_assistant_after_price_update_inspector.png"), fullPage: false });

  // 6. Mark SKU-JRA5EIMA out_of_stock in /admin/inventory & verify exclusion from in-stock search
  await page.goto(`${BASE}/admin/inventory`, { waitUntil: "networkidle" });
  await page.locator('[aria-label="Filter inventory products"]').fill("SKU-JRA5EIMA");
  await page.waitForSelector('[aria-label="Stock status for SKU-JRA5EIMA"]');
  await page.selectOption('[aria-label="Stock status for SKU-JRA5EIMA"]', "out_of_stock");
  await page.waitForFunction(
    () => document.body.innerText.includes("SKU-JRA5EIMA -> Out of stock"),
    null,
    { timeout: 20000 },
  );
  await page.screenshot({ path: path.join(SHOT_DIR, "2_4_05_admin_inventory_1440.png"), fullPage: false });

  await page.getByRole("button", { name: /Test in Sandbox Assistant/i }).click();
  await page.waitForSelector("#chat-composer");
  await page.getByRole("button", { name: "Instant", exact: true }).click();
  await page.locator("#chat-composer").fill("Show in stock Boltek Bluetooth Speakers");
  await page.keyboard.press("Enter");
  await page.waitForFunction(
    () =>
      !document.body.innerText.includes("Checking official catalogue") &&
      (document.querySelector('[aria-label="Shopping assistant chat"]')?.textContent ?? "").includes("Boltek"),
    null,
    { timeout: 25000 },
  );
  const availBody = await page.locator('[aria-label="Shopping assistant chat"]').innerText();
  assert.ok(!availBody.includes("SKU-JRA5EIMA"), "Out-of-stock SKU-JRA5EIMA leaked into in-stock recommendations!");

  // 7. Add a brand new synthetic sandbox product in /admin/products/new
  await page.goto(`${BASE}/admin/products/new`, { waitUntil: "networkidle" });
  await page.waitForSelector("#prod-category");
  await page.locator("#prod-brand").fill("AstraPulse");
  await page.locator("#prod-title").fill("AstraPulse QuantumFlex Yoga Mat Extra Cushion - Teal");
  await page.selectOption("#prod-category", "Sports & Fitness");
  await page.selectOption("#prod-subcat", "Yoga Mats");
  await page.locator("#prod-price").fill("1299");
  await page.locator("#prod-mrp").fill("1999");
  await page.selectOption("#prod-stock", "in_stock");
  await page.locator("#prod-desc").fill("High-density dual-layer non-slip studio yoga mat created via Admin.");
  await page.selectOption('[aria-label="Add typed attribute"]', "thickness_mm");
  await page.getByRole("button", { name: /Add Field/i }).click();
  await page.locator('[aria-label="thickness_mm"]').fill("8");
  await page.screenshot({ path: path.join(SHOT_DIR, "2_4_06_admin_new_product_1440.png"), fullPage: false });
  await page.getByRole("button", { name: /Create Product & Sync Indexes/i }).click();
  await page.waitForFunction(
    () => document.body.innerText.includes("Sandbox Catalogue Management"),
    null,
    { timeout: 25000 },
  );

  // Locate newly generated SKU-SBX* in /admin/catalogue
  await page.locator('[aria-label="Search sandbox products"]').fill("QuantumFlex");
  await page.waitForFunction(
    () => (document.querySelector("table")?.textContent ?? "").includes("SKU-SBX"),
    null,
    { timeout: 15000 },
  );
  const skuMatch = (await page.locator("table").innerText()).match(/SKU-SBX[A-Z0-9]+/);
  assert.ok(skuMatch, "Expected newly created SKU-SBX* ID in catalogue table");
  const newSku = skuMatch[0];

  // 8. Query assistant for the newly created sandbox product -> returns SKU-SBX* & ₹1,299!
  await page.getByRole("button", { name: /Test in Sandbox Assistant/i }).click();
  await page.waitForSelector("#chat-composer");
  await page.getByRole("button", { name: "Instant", exact: true }).click();
  await page.locator("#chat-composer").fill("What is the price of QuantumFlex Yoga Mat?");
  await page.keyboard.press("Enter");
  await page.waitForFunction(
    (sku) =>
      !document.body.innerText.includes("Checking official catalogue") &&
      document.body.innerText.includes(sku) &&
      document.body.innerText.includes("1,299"),
    newSku,
    { timeout: 25000 },
  );

  // 9. Remove new sandbox product in /admin/catalogue -> confirm in modal -> verify assistant stops recommending it
  await page.goto(`${BASE}/admin/catalogue`, { waitUntil: "networkidle" });
  await page.locator('[aria-label="Search sandbox products"]').fill(newSku);
  await page.waitForSelector(`[aria-label="Archive ${newSku}"]`);
  await page.locator(`[aria-label="Archive ${newSku}"]`).click();
  await page.waitForSelector('[role="dialog"]');
  await page.getByRole("button", { name: /Remove from Sandbox/i }).click();
  await page.waitForFunction(
    () => !document.querySelector('[role="dialog"]') && document.body.innerText.includes("No sandbox products match"),
    null,
    { timeout: 20000 },
  );

  await page.getByRole("button", { name: /Test in Sandbox Assistant/i }).click();
  await page.waitForSelector("#chat-composer");
  await page.getByRole("button", { name: "Instant", exact: true }).click();
  await page.locator("#chat-composer").fill(`What is the price of ${newSku}?`);
  await page.keyboard.press("Enter");
  await page.waitForFunction(
    () => !document.body.innerText.includes("Checking official catalogue") && document.body.innerText.includes("does not exist"),
    null,
    { timeout: 25000 },
  );

  // 10. Audit History view & screenshot
  await page.goto(`${BASE}/admin/audit`, { waitUntil: "networkidle" });
  await page.waitForFunction(
    () => document.body.innerText.includes("CREATE") && document.body.innerText.includes("DELETE"),
    null,
    { timeout: 15000 },
  );
  await page.screenshot({ path: path.join(SHOT_DIR, "2_4_07_admin_audit_1440.png"), fullPage: false });

  // 11. Reset Sandbox to Official 5,000-product baseline
  await page.goto(`${BASE}/admin/settings`, { waitUntil: "networkidle" });
  await page.getByRole("button", { name: /Reset Sandbox to Official Baseline/i }).click();
  await page.waitForSelector('[role="dialog"]');
  await page.locator('[role="dialog"] input[type="checkbox"]').check();
  await page.getByRole("button", { name: /Reset Sandbox Now/i }).click();
  await page.waitForFunction(
    () => !document.querySelector('[role="dialog"]') && document.body.innerText.includes("5,000 SKUs"),
    null,
    { timeout: 25000 },
  );

  // 12. Switch back to Official mode cleanly & check responsive desktop/mobile widths across ALL Admin routes (0 overflow!)
  const adminRoutes = [
    "/admin",
    "/admin/catalogue",
    "/admin/products/new",
    "/admin/products/SKU-JRA5EIMA/edit",
    "/admin/inventory",
    "/admin/audit",
    "/admin/settings",
  ];
  for (const w of [375, 1440]) {
    await page.setViewportSize({ width: w, height: w < 768 ? 812 : 900 });
    for (const r of adminRoutes) {
      await page.goto(`${BASE}${r}`, { waitUntil: "networkidle" });
      await page.waitForTimeout(150);
      const ov = await page.evaluate(() => Math.max(0, document.documentElement.scrollWidth - window.innerWidth));
      assert.equal(ov, 0, `Horizontal overflow at width=${w} on ${r}: ${ov}px`);
    }
    if (w === 375) {
      await page.goto(`${BASE}/admin`, { waitUntil: "networkidle" });
      await page.waitForTimeout(250);
      await page.screenshot({ path: path.join(SHOT_DIR, "2_4_08_admin_mobile_375.png"), fullPage: false });
    }
  }

  // Leave UI cleanly back in Official mode
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByRole("button", { name: /Toggle catalogue mode/i }).click();

  await ctx.close();

  assert.equal(externalRequests.length, 0, `External requests blocked: ${externalRequests.join(", ")}`);
  assert.equal(consoleErrors.length, 0, `Console errors: ${consoleErrors.join(" | ")}`);
  assert.equal(pageErrors.length, 0, `Page errors: ${pageErrors.join(" | ")}`);

  console.log(
    JSON.stringify(
      {
        status: "PASS",
        created_and_removed_sku: newSku,
        admin_routes_checked: adminRoutes.length,
        widths_checked: [375, 1440],
        max_overflow_px: 0,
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
