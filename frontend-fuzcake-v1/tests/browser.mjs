// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
/** Real API browser checks; intercepted failures are limited to explicit negative-path checks. */
import { chromium } from "playwright";
import { readFileSync, mkdirSync, existsSync } from "node:fs";
import { resolve } from "node:path";
import assert from "node:assert/strict";
const base = process.env.BRAND_UI_URL || "http://127.0.0.1:5175/";
const executablePath =
  process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH ||
  (existsSync("/usr/bin/chromium") ? "/usr/bin/chromium" : undefined);
const browser = await chromium.launch({
  executablePath,
  headless: true,
  args: ["--no-sandbox"],
});
const catalog = JSON.parse(
  readFileSync(resolve("../fuzcake-data/catalog/brands.json"), "utf8"),
);
const screenshots = resolve(process.env.BRAND_UI_SCREENSHOTS || "../documents/references/brand-ui");
mkdirSync(screenshots, { recursive: true });
const failures = [],
  external = [];
try {
  const context = await browser.newContext({
      viewport: { width: 1440, height: 1100 },
    }),
    page = await context.newPage();
  page.on("pageerror", (error) => failures.push(error.message));
  page.on("request", (request) => {
    const u = new URL(request.url());
    if (u.protocol.startsWith("http") && u.origin !== new URL(base).origin)
      external.push(request.url());
  });
  await page.goto(base);
  await page.getByRole("button", { name: "About Treasurarity Bank" }).waitFor();
  await page.evaluate(() => document.fonts.ready);
  assert.equal(await page.getByRole("article").count(), 11);
  const typefaces = await page.locator(".brand-art").evaluateAll((els) =>
    els.map((el) => ({
      id: el.dataset.brand,
      font: getComputedStyle(el.querySelector(".brand-wordmark"))
        .fontFamily.split(",")[0]
        .replaceAll('"', "")
        .trim(),
    })),
  );
  for (const brand of catalog.brands) {
    assert.equal(
      typefaces.find((row) => row.id === brand.id).font,
      brand.display_font,
    );
    assert(
      await page.evaluate(
        (family) => document.fonts.check(`20px "${family}"`),
        brand.display_font,
      ),
    );
  }
  await page.locator(".material-icon").first().waitFor();
  assert.equal(await page.locator(".material-icon").count(), 11);
  await page.screenshot({
    path: resolve(screenshots, "DESKTOP.png"),
    fullPage: true,
    animations: "disabled",
  });
  const trigger = page.getByRole("button", { name: "About Treasurarity Bank" });
  await trigger.click();
  const dialog = page.getByRole("dialog", { name: "Treasurarity Bank" });
  await dialog.waitFor();
  assert(
    (await dialog.textContent()).includes(
      catalog.brands.find((b) => b.id === "treasurarity-bank").description,
    ),
  );
  for (const key of ["Tab", "Tab", "Shift+Tab", "Shift+Tab"]) {
    await page.keyboard.press(key);
    assert(await dialog.evaluate((el) => el.contains(document.activeElement)));
  }
  await page.screenshot({
    path: resolve(screenshots, "ABOUT.png"),
    animations: "disabled",
  });
  await page.keyboard.press("Escape");
  await dialog.waitFor({ state: "detached" });
  assert(await trigger.evaluate((el) => el === document.activeElement));
  await page.getByRole("button", { name: /Wallets/ }).click();
  assert.equal(await page.getByRole("article").count(), 5);
  await page.getByRole("button", { name: /Delivery/ }).click();
  assert.equal(await page.getByRole("article").count(), 3);
  await page.getByRole("button", { name: /Banking/ }).click();
  assert.equal(await page.getByRole("article").count(), 3);
  await page.getByRole("button", { name: /All identities/ }).click();
  await page.getByRole("searchbox").fill("well-stocked pantry");
  assert.equal(await page.getByRole("article").count(), 1);
  await page.getByRole("searchbox").fill("No matching brand here");
  await page.getByRole("heading", { name: "No brands found." }).waitFor();
  await page.getByRole("button", { name: "Show all identities" }).click();
  assert.equal(await page.getByRole("article").count(), 11);
  await page.getByRole("button", { name: "About this world" }).click();
  await page
    .getByRole("button", { name: "Design credits and licenses" })
    .click();
  await page.getByRole("button", { name: "Close details" }).focus();
  await page.keyboard.press("Shift+Tab");
  assert(
    await page
      .getByRole("link", { name: "Application source license" })
      .evaluate((el) => el === document.activeElement),
  );
  await page.keyboard.press("Tab");
  assert(
    await page
      .getByRole("button", { name: "Close details" })
      .evaluate((el) => el === document.activeElement),
  );
  const licenseLinks = page.getByRole("dialog").getByRole("link");
  for (const href of await licenseLinks.evaluateAll((els) =>
    els.map((el) => el.href),
  )) {
    const response = await context.request.get(href);
    assert.equal(response.status(), 200);
    assert(
      (await response.body()).equals(
        readFileSync(resolve("public", new URL(href).pathname.slice(1))),
      ),
      "License bytes differ from distributed notice",
    );
  }
  await page.keyboard.press("Escape");
  await page.getByRole("dialog").waitFor({ state: "detached" });
  for (const width of [320, 390, 768]) {
    await page.setViewportSize({ width, height: 844 });
    await page.evaluate(() => scrollTo(0, 0));
    assert(
      !(await page.evaluate(
        () => document.documentElement.scrollWidth > innerWidth,
      )),
      `Page overflow at ${width}`,
    );
    for (const brand of catalog.brands) {
      const text = page.locator(
        `.brand-art[data-brand="${brand.id}"] .brand-wordmark`,
      );
      assert(
        await text.evaluate((el) => el.scrollWidth <= el.clientWidth + 1),
        `Wordmark clipped: ${brand.id} at ${width}`,
      );
    }
    await page
      .getByRole("button", { name: "About UltraFazt Delivery" })
      .click();
    await page.getByRole("dialog").waitFor();
    assert(
      await page
        .getByRole("dialog")
        .evaluate((el) => el.scrollWidth <= el.clientWidth + 1),
      `Dialog overflow at ${width}`,
    );
    if (width === 390)
      await page.screenshot({
        path: resolve(screenshots, "MOBILE_ABOUT.png"),
        animations: "disabled",
      });
    await page.mouse.click(3, 3);
    await page.getByRole("dialog").waitFor({ state: "detached" });
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await page.evaluate(() => scrollTo(0, 0));
  await page.screenshot({
    path: resolve(screenshots, "MOBILE.png"),
    fullPage: true,
    animations: "disabled",
  });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.getByRole("button", { name: "About Limy" }).click();
  assert.equal(
    await page
      .getByRole("dialog")
      .evaluate((el) => getComputedStyle(el).animationName),
    "none",
  );
  await page.keyboard.press("Escape");
  await page.getByRole("dialog").waitFor({ state: "detached" });
  await page.evaluate(() => scrollTo(0, document.body.scrollHeight));
  await page.getByRole("button", { name: "Back to top" }).waitFor();
  await page.getByRole("button", { name: "Back to top" }).click();
  await page.waitForFunction(() => window.scrollY < 5);
  await page.emulateMedia({forcedColors: "active"});
  await page.getByRole("searchbox").focus();
  assert(await page.locator(".search-field").evaluate((el) => parseFloat(getComputedStyle(el).outlineWidth) >= 2));
  await page.emulateMedia({forcedColors: "none"});
  // Failures are simulated in the browser only; no backend or dataset is mutated.
  await page.route("**/api/fuzcake/brands/", (route) =>
    route.fulfill({
      status: 503,
      contentType: "text/plain",
      body: "private internal detail",
    }),
  );
  await page.getByRole("button", { name: "Refresh collection" }).click();
  await page.getByRole("alert").waitFor();
  assert(
    !(await page.getByRole("alert").textContent()).includes(
      "private internal detail",
    ),
  );
  await page.unroute("**/api/fuzcake/brands/");
  await page.getByRole("button", { name: "Try again" }).click();
  await page.getByText("11 identities", { exact: true }).waitFor();
  let releaseProfileChange;
  const profileChange = new Promise((resolve) => {
    releaseProfileChange = resolve;
  });
  await page.route("**/api/fuzcake/brands/", async (route) => {
    await profileChange;
    await route.fulfill({
      status: 404,
      contentType: "application/json",
      body: JSON.stringify({ message: "unavailable" }),
    });
  });
  await page.getByRole("button", { name: "Refresh collection" }).click();
  await page.getByRole("button", { name: "About Treasurarity Bank" }).click();
  await page.getByRole("dialog").waitFor();
  releaseProfileChange();
  await page.getByRole("dialog").waitFor({ state: "detached" });
  await page.getByRole("alert").waitFor();
  assert.equal(await page.getByRole("article").count(), 0);
  assert(
    await page
      .getByRole("searchbox")
      .evaluate((el) => el === document.activeElement),
  );
  await page.unroute("**/api/fuzcake/brands/");
  await page.getByRole("button", { name: "Try again" }).click();
  await page.getByText("11 identities", { exact: true }).waitFor();
  // Keep a request pending to exercise the real loading screen, then restore the real API.
  await page.route("**/api/fuzcake/brands/", async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 350));
    await route.continue();
  });
  await page.reload();
  await page.getByRole("status").waitFor();
  await page.getByRole("button", { name: "About Treasurarity Bank" }).waitFor();
  await page.unroute("**/api/fuzcake/brands/");
  assert.equal(
    await page.evaluate(() => localStorage.length + sessionStorage.length),
    0,
  );
  assert.deepEqual(failures, []);
  assert.deepEqual(external, []);
  console.log(
    "PASS: real API, 11 identities, local fonts and official icons, categories/search/retry/loading, dialog focus/Escape/backdrop, 320/390/768 layouts, reduced motion, local licenses and no browser storage",
  );
} finally {
  await browser.close();
}
