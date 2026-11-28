// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
/** Native Saleor/Django reads; only the labelled gallery-control and failure checks intercept requests. */
import { chromium } from "playwright";
import { existsSync, mkdirSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import assert from "node:assert/strict";
const base = process.env.CATALOG_UI_URL;
if (!base || !process.env.CATALOG_FIXTURE)
  throw new Error("Run the isolated native public catalog browser suite.");
const fixture = JSON.parse(readFileSync(process.env.CATALOG_FIXTURE, "utf8"));
const browser = await chromium.launch({
  executablePath:
    process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH ||
    (existsSync("/usr/bin/chromium") ? "/usr/bin/chromium" : undefined),
  headless: true,
  args: ["--no-sandbox"],
});
const shots = resolve(
  process.env.CATALOG_UI_SCREENSHOTS || "../documents/references/catalog-ui",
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
    if (r.method() === "POST" && r.url().includes("/graphql/")) {
      const q = r.postDataJSON()?.query;
      if (q?.trim().startsWith("mutation")) writes.push(q);
    }
  });
  await page.goto(base + "/shop");
  await page
    .getByRole("heading", { name: "Published products", exact: true })
    .waitFor();
  await page.locator(".shop-product-card").first().waitFor();
  assert.equal(await page.locator(".shop-product-card").count(), 2);
  await page.getByText("5 results", { exact: true }).waitFor();
  assert.equal(
    await page.evaluate(() =>
      localStorage.getItem("fuzzy-pancake.device-search.v1.products"),
    ),
    null,
  );
  await page.screenshot({
    path: resolve(shots, "PRODUCTS.png"),
    fullPage: true,
    maskColor: "#e7e9df",
    mask: [
      page.locator(".shop-product-photo img"),
      page.locator(".shop-gallery-main img"),
    ],
    animations: "disabled",
  });
  await page
    .getByRole("button", { name: "Next results", exact: true })
    .first()
    .click();
  await page.getByText("Results page 2", { exact: true }).first().waitFor();
  await page.locator(".shop-product-card").first().waitFor();
  assert.equal(await page.locator(".shop-product-card").count(), 2);
  await page
    .getByRole("button", { name: "Next results", exact: true })
    .first()
    .click();
  await page.getByText("Results page 3", { exact: true }).first().waitFor();
  await page.locator(".shop-product-card").first().waitFor();
  assert.equal(await page.locator(".shop-product-card").count(), 1);
  assert(
    await page
      .getByRole("button", { name: "Next results", exact: true })
      .first()
      .isDisabled(),
  );
  const search = page.getByRole("textbox", {
    name: "Search products",
    exact: true,
  });
  await search.fill("Wizard Cookie");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await page.getByText("1 result", { exact: true }).waitFor();
  await page
    .getByRole("heading", { name: "Wizard Cookie", exact: true })
    .waitFor();
  assert.equal(await page.locator(".shop-product-card").count(), 1);
  await page
    .getByRole("button", { name: "Search history", exact: true })
    .click();
  await page.getByRole("switch", { name: "Save future searches" }).click();
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await page
    .getByRole("button", { name: "Search history", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Remove search Wizard Cookie", exact: true })
    .waitFor();
  assert.equal(
    await page.evaluate(
      () =>
        JSON.parse(
          localStorage.getItem("fuzzy-pancake.device-search.v1.products"),
        ).entries[0].term,
    ),
    "Wizard Cookie",
  );
  await page.getByRole("button", { name: "Clear device history" }).click();
  assert.equal(
    await page.evaluate(
      () =>
        JSON.parse(
          localStorage.getItem("fuzzy-pancake.device-search.v1.products"),
        ).entries.length,
    ),
    0,
  );
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Clear all", exact: true }).click();
  await page.getByText("5 results", { exact: true }).waitFor();
  await page.getByRole("button", { name: "Sort results", exact: true }).click();
  await page.getByRole("button", { name: "Name, Z to A", exact: true }).click();
  const descending = fixture.products
    .filter((p) => p.published)
    .map((p) => p.name)
    .sort((a, b) => b.localeCompare(a));
  await page.waitForFunction(
    (name) =>
      document.querySelector(".shop-product-card h2")?.textContent === name,
    descending[0],
  );
  await page.getByRole("button", { name: "Cards", exact: true }).click();
  await page.getByText("3 results", { exact: true }).waitFor();
  await page.getByRole("button", { name: "Clear all", exact: true }).click();
  await search.fill("Wizard Cookie");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await page
    .getByRole("heading", { name: "Wizard Cookie", exact: true })
    .waitFor();
  await page.getByRole("link", { name: "Wizard Cookie", exact: true }).click();
  await page
    .getByRole("heading", { name: "Wizard Cookie", level: 1 })
    .waitFor();
  await page.getByText("In stock", { exact: true }).waitFor();
  await page.getByText("Rebecca Knight", { exact: true }).waitFor();
  if (fixture.hasSourceMedia) {
    const imageState = await page.evaluate(() => ({
      source: document
        .querySelector(".shop-gallery-main img")
        ?.getAttribute("src"),
      fallback: !!document.querySelector(
        ".shop-gallery-main .shop-image-fallback",
      ),
    }));
    assert(imageState.source || imageState.fallback);
    await page.waitForFunction(() => {
      const image = document.querySelector(".shop-gallery-main img");
      return image?.complete && image.naturalWidth > 0;
    });
    const nativeTrigger = page.getByRole("button", {
      name: "Open product gallery",
      exact: true,
    });
    await nativeTrigger.click();
    await page
      .getByRole("dialog", { name: "Photographs of Wizard Cookie" })
      .waitFor();
    await page.keyboard.press("Escape");
    await page.getByRole("dialog").waitFor({ state: "detached" });
    assert(await nativeTrigger.evaluate((el) => document.activeElement === el));
  } else
    assert(
      await page
        .getByRole("button", { name: "Open product gallery", exact: true })
        .isDisabled(),
    );
  await page.screenshot({
    path: resolve(shots, "PRODUCT.png"),
    fullPage: true,
    maskColor: "#e7e9df",
    mask: [
      page.locator(".shop-product-photo img"),
      page.locator(".shop-gallery-main img"),
    ],
    animations: "disabled",
  });
  await page.getByRole("link", { name: "Visit store", exact: true }).click();
  await page
    .getByRole("heading", { name: "Orchard Studio", level: 1 })
    .waitFor();
  await page.locator(".shop-product-card").first().waitFor();
  assert.equal(await page.locator(".shop-product-card").count(), 2);
  await page.getByText(/Choose a supported carrier/).waitFor();
  await page.screenshot({
    path: resolve(shots, "STORE.png"),
    fullPage: true,
    maskColor: "#e7e9df",
    mask: [
      page.locator(".shop-product-photo img"),
      page.locator(".shop-gallery-main img"),
    ],
    animations: "disabled",
  });
  await page
    .getByRole("link", { name: "Store directory", exact: true })
    .click();
  await page.locator(".shop-store-card").first().waitFor();
  assert.equal(await page.locator(".shop-store-card").count(), 2);
  assert.equal(
    await page
      .getByRole("heading", { name: "Quiet Studio", exact: true })
      .count(),
    0,
  );
  await page
    .getByRole("textbox", { name: "Search stores", exact: true })
    .fill("Tophat");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await page
    .getByRole("heading", { name: "Tophat Cards", exact: true })
    .waitFor();
  assert.equal(await page.locator(".shop-store-card").count(), 1);
  assert.equal(
    await page.evaluate(() =>
      localStorage.getItem("fuzzy-pancake.device-search.v1.stores"),
    ),
    null,
  );
  await page.goto(base + "/shop");
  await page.locator(".shop-product-card").first().waitFor();
  await page
    .getByRole("button", { name: "Hide navigation", exact: true })
    .click();
  for (const width of [320, 390, 768]) {
    await page.setViewportSize({ width, height: 900 });
    await page.waitForTimeout(250);
    const layout = await page.evaluate(() => ({
      width: innerWidth,
      scroll: document.documentElement.scrollWidth,
      overflow: [...document.querySelectorAll("body *")]
        .filter((el) => {
          const r = el.getBoundingClientRect();
          return r.width > 0 && r.right > innerWidth + 1;
        })
        .slice(0, 12)
        .map((el) => ({
          tag: el.tagName,
          style: typeof el.className === "string" ? el.className : "icon",
          right: el.getBoundingClientRect().right,
          width: el.getBoundingClientRect().width,
        })),
    }));
    assert(layout.scroll <= layout.width, JSON.stringify(layout));
  }
  await page.setViewportSize({ width: 390, height: 900 });
  await page.screenshot({
    path: resolve(shots, "MOBILE_PRODUCTS.png"),
    fullPage: true,
    maskColor: "#e7e9df",
    mask: [
      page.locator(".shop-product-photo img"),
      page.locator(".shop-gallery-main img"),
    ],
    animations: "disabled",
  });
  await page.route("**/graphql/", async (route) => {
    if (route.request().postDataJSON()?.query?.includes("query BrowseProducts"))
      await route.abort("failed");
    else await route.continue();
  });
  await page.getByRole("button", { name: "Refresh", exact: true }).click();
  await page
    .getByRole("alert")
    .filter({ hasText: /collection/ })
    .waitFor();
  await page.unroute("**/graphql/");
  await page.getByRole("button", { name: "Try again", exact: true }).click();
  await page.locator(".shop-product-card").first().waitFor();
  // Controlled media data exercises gallery controls only; the catalog/price/store
  // checks above use the real pinned Saleor service and no intercepted data.
  await page.route("**/graphql/", async (route) => {
    const data = route.request().postDataJSON();
    if (data.query?.includes("query ProductDetails")) {
      const response = await route.fetch(),
        body = await response.json();
      body.data.product.thumbnailUrl = null;
      body.data.product.media = [
        {
          id: "gallery-a",
          url: "/media/gallery-a.png",
          alt: "Gallery control fixture A",
        },
        {
          id: "gallery-b",
          url: "/media/gallery-b.png",
          alt: "Gallery control fixture B",
        },
      ];
      await route.fulfill({ response, json: body });
    } else await route.continue();
  });
  await page.route("**/saleor-media/gallery-*.png", (route) =>
    route.fulfill({
      status: 200,
      contentType: "image/png",
      body: Buffer.from(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
        "base64",
      ),
    }),
  );
  await page.goto(
    base + "/products/" + encodeURIComponent(fixture.products[0].id),
  );
  await page
    .getByRole("heading", { name: "Wizard Cookie", level: 1 })
    .waitFor();
  const trigger = page.getByRole("button", { name: "Open product gallery" });
  await trigger.click();
  const dialog = page.getByRole("dialog", {
    name: "Photographs of Wizard Cookie",
  });
  await dialog.waitFor();
  await page.getByRole("button", { name: "Next product image" }).click();
  await page.getByText("2 of 2", { exact: true }).waitFor();
  await page.keyboard.press("Escape");
  await dialog.waitFor({ state: "detached" });
  assert(await trigger.evaluate((el) => document.activeElement === el));
  assert.deepEqual(errors, []);
  assert.deepEqual(writes, []);
  await context.close();
  console.log(
    "PASS: pinned Saleor public catalog, real prices/stock statuses, cursor/category/search/sort, bound seller/store policies, hidden products/stores, opt-in device histories, responsive layouts, read failure/retry and controlled gallery focus/Escape.",
  );
} finally {
  await browser.close();
}
