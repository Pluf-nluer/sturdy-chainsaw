// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
/** Native public search and actual store database; only a labelled failure is intercepted. */
import { chromium } from "playwright";
import { existsSync, mkdirSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import assert from "node:assert/strict";
const base = process.env.SEARCH_UI_URL;
if (!base || !process.env.CATALOG_FIXTURE)
  throw new Error("Run the isolated Django advanced-search browser suite.");
const products = JSON.parse(
  readFileSync(process.env.CATALOG_FIXTURE, "utf8"),
).products.filter((p) => p.published);
const browser = await chromium.launch({
  executablePath:
    process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH ||
    (existsSync("/usr/bin/chromium") ? "/usr/bin/chromium" : undefined),
  headless: true,
  args: ["--no-sandbox"],
});
const shots = resolve(
  process.env.SEARCH_UI_SCREENSHOTS || "../documents/references/search-ui",
);
mkdirSync(shots, { recursive: true });
try {
  const context = await browser.newContext({
      viewport: { width: 1440, height: 1100 },
    }),
    page = await context.newPage(),
    errors = [],
    writes = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("request", (r) => {
    if (
      r.url().includes("/graphql/") &&
      r.postDataJSON()?.query?.trim().startsWith("mutation")
    )
      writes.push(r.postDataJSON().query);
  });
  const count = async (n) =>
    page
      .getByText(`${n} ${n === 1 ? "result" : "results"}`, { exact: true })
      .waitFor();
  const open = async () => {
    await page
      .getByRole("button", { name: "Advanced filters", exact: true })
      .click();
  };
  const apply = async () => {
    await page
      .getByRole("button", { name: "Apply filters", exact: true })
      .click();
    await page.waitForTimeout(200);
  };
  const capture = async (name) =>
    page.screenshot({
      path: resolve(shots, name),
      fullPage: true,
      animations: "disabled",
      mask: [page.locator(".shop-product-photo img")],
      maskColor: "#e7e9df",
    });
  await page.goto(base + "/shop");
  await count(5);
  await open();
  const minimum = page.getByLabel("Minimum starting price", { exact: true }),
    maximum = page.getByLabel("Maximum starting price", { exact: true });
  await minimum.fill("200");
  await maximum.fill("100");
  await maximum.press("Enter");
  await page
    .getByText("The maximum price must be at least the minimum price.", {
      exact: true,
    })
    .waitFor();
  await count(5);
  await minimum.fill(products[0].amount);
  await maximum.fill(products[0].amount);
  await apply();
  await count(1);
  await page
    .getByRole("heading", { name: products[0].name, exact: true })
    .waitFor();
  assert.equal(new URL(page.url()).searchParams.get("min"), products[0].amount);
  await capture("PRODUCT_RESULTS.png");
  const filtered = page.url();
  await page.getByRole("link", { name: products[0].name, exact: true }).click();
  await page
    .getByRole("heading", { name: products[0].name, exact: true })
    .waitFor();
  await page
    .getByRole("link", { name: "Back to the collection", exact: true })
    .click();
  await count(1);
  assert.equal(page.url(), filtered);
  await page.getByRole("button", { name: "Clear all", exact: true }).click();
  await count(5);
  await open();
  await page.getByRole("button", { name: "Out of stock", exact: true }).click();
  await apply();
  await count(1);
  await page
    .getByRole("heading", { name: products[2].name, exact: true })
    .waitFor();
  await page.getByRole("button", { name: "Clear all", exact: true }).click();
  await count(5);
  await page.getByRole("button", { name: "Sort results", exact: true }).click();
  await page
    .getByRole("button", { name: "Starting price, high to low", exact: true })
    .click();
  await page.waitForTimeout(200);
  const sorted = [...products].sort(
    (a, b) => Number(b.amount) - Number(a.amount),
  );
  await page
    .locator(".shop-product-card")
    .first()
    .getByRole("heading", { name: sorted[0].name, exact: true })
    .waitFor();
  await page
    .getByRole("button", { name: "Next results", exact: true })
    .first()
    .click();
  await page
    .locator(".shop-product-card")
    .first()
    .getByRole("heading", { name: sorted[2].name, exact: true })
    .waitFor();
  await open();
  await minimum.fill(products[0].amount);
  await maximum.fill(products[0].amount);
  await apply();
  await count(1);
  assert.equal(
    await page
      .getByRole("button", { name: "Previous results", exact: true })
      .first()
      .isDisabled(),
    true,
  );
  for (const width of [320, 390, 768]) {
    await page.setViewportSize({ width, height: 1100 });
    await page.waitForTimeout(220);
    await open();
    await minimum.waitFor();
    const panel = await page
      .locator(".shop-popover-panel.is-open")
      .boundingBox();
    assert(panel.x >= 0 && panel.x + panel.width <= width);
    assert(panel.y >= 0 && panel.y + panel.height <= 1101);
    assert.equal(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth + 1,
      ),
      true,
    );
    if (width === 390) await capture("MOBILE_FILTERS.png");
    await page.keyboard.press("Escape");
    assert.equal(
      await page
        .getByRole("button", { name: "Advanced filters", exact: true })
        .evaluate((e) => e === document.activeElement),
      true,
    );
    await page.waitForTimeout(200);
  }
  await page.emulateMedia({ reducedMotion: "reduce" });
  await open();
  assert.equal(
    await page
      .locator(".advanced-search-form")
      .evaluate((element) => getComputedStyle(element).animationName),
    "none",
  );
  assert.equal(
    await page
      .locator(".shop-popover-panel.is-open")
      .evaluate((element) => getComputedStyle(element).transitionDuration),
    "0s",
  );
  await page.keyboard.press("Escape");
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.setViewportSize({ width: 1440, height: 1100 });
  await page.goto(base + "/stores");
  await count(3);
  await open();
  assert.equal(
    await page.getByRole("button", { name: "Japan", exact: true }).count(),
    0,
  );
  await page.getByLabel("Seller display name", { exact: true }).fill("Rebecca");
  await page.getByRole("button", { name: "Vietnam", exact: true }).click();
  await apply();
  await count(1);
  await page
    .getByRole("heading", { name: "Orchard Studio", exact: true })
    .waitFor();
  await capture("STORE_RESULTS.png");
  await page.reload();
  await count(1);
  assert.equal(new URL(page.url()).searchParams.get("seller"), "Rebecca");
  await page.getByRole("button", { name: "Clear all", exact: true }).click();
  await count(3);
  await page.getByRole("button", { name: "Sort results", exact: true }).click();
  await page
    .getByRole("button", { name: "Store name, A to Z", exact: true })
    .click();
  await page.waitForTimeout(200);
  const seen = await page
    .locator(".shop-store-card")
    .evaluateAll((rows) => rows.map((row) => row.getAttribute("href")));
  await page
    .getByRole("button", { name: "Next results", exact: true })
    .first()
    .click();
  await page.getByText("Results page 2", { exact: true }).first().waitFor();
  await page.locator(".shop-store-card").first().waitFor();
  seen.push(
    ...(await page
      .locator(".shop-store-card")
      .evaluateAll((rows) => rows.map((row) => row.getAttribute("href")))),
  );
  assert.equal(new Set(seen).size, 3);
  await count(3);
  await page.goto(base + "/shop?min=not-a-price");
  await page
    .getByText("Enter a price using digits and a decimal point.", {
      exact: true,
    })
    .waitFor();
  assert.equal(await page.locator(".shop-product-card").count(), 0);
  await page.getByRole("button", { name: "Clear all", exact: true }).click();
  await count(5);
  // Controlled read failure: no replacement dataset and no hidden POST retry.
  let failed = false;
  await page.route("**/graphql/", async (route) => {
    if (
      !failed &&
      route.request().postDataJSON()?.query?.startsWith("query BrowseProducts")
    ) {
      failed = true;
      await route.abort("failed");
    } else await route.continue();
  });
  await page
    .getByRole("button", { name: "Next results", exact: true })
    .first()
    .click();
  await page
    .getByRole("button", { name: "Start from first page", exact: true })
    .waitFor();
  await page
    .getByRole("button", { name: "Start from first page", exact: true })
    .click();
  await count(5);
  assert.equal(
    await page
      .getByRole("button", { name: "Previous results", exact: true })
      .first()
      .isDisabled(),
    true,
  );
  assert.equal(writes.length, 0);
  assert.equal(errors.length, 0, errors.join("\n"));
  assert.equal(
    await page.evaluate(() => localStorage.length + sessionStorage.length),
    0,
  );
  console.log(
    "PASS: native Decimal price bounds, stock and price sorting, combined public store filters/counts, stable name pagination, URL/back/reload, invalid-link rejection, explicit read recovery, 320/390/768 filter panels and Escape/focus. No mutation, activity or browser storage writes.",
  );
} finally {
  await browser.close();
}
