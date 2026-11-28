// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
/** Run only through the isolated Django LiveServerTestCase, never against a seeded deployment. */
import { chromium } from "playwright";
import { existsSync, mkdirSync } from "node:fs";
import { resolve } from "node:path";
import assert from "node:assert/strict";
const base = process.env.WALLET_UI_URL;
if (!base || !process.env.WALLET_TEST_PASSWORD)
  throw new Error("Run the isolated Django wallet browser test.");
const browser = await chromium.launch({
  executablePath:
    process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH ||
    (existsSync("/usr/bin/chromium") ? "/usr/bin/chromium" : undefined),
  headless: true,
  args: ["--no-sandbox"],
});
const directory = resolve(process.env.WALLET_UI_SCREENSHOTS || "../documents/references/wallet-ui");
mkdirSync(directory, { recursive: true });
try {
  const context = await browser.newContext({
      viewport: { width: 1440, height: 1100 },
    }),
    page = await context.newPage();
  const errors = [],
    external = [],
    writes = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("request", (r) => {
    if (
      r.url().startsWith("http") &&
      new URL(r.url()).origin !== new URL(base).origin
    )
      external.push(r.url());
    if (r.method() === "POST" && r.url().includes("/wallet/topups/"))
      writes.push(r.postDataJSON());
  });
  await page.goto(base);
  await page
    .getByRole("heading", { name: "Sign in to your wallet." })
    .waitFor();
  await page.getByLabel("Email or username").fill("john.atkinson@fuzcake.set");
  await page
    .getByLabel("Password", { exact: true })
    .fill(process.env.WALLET_TEST_PASSWORD);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.getByRole("button", { name: "Top up", exact: true }).waitFor();
  await page.getByRole("button", { name: "Top up", exact: true }).click();
  await page.getByLabel("Top-up amount in VND").fill("2.5");
  await page.getByRole("button", { name: "Choose source" }).click();
  await page.getByRole("alert").waitFor();
  assert.equal(writes.length, 0);
  await page.getByLabel("Top-up amount in VND").fill("500000");
  await page.getByRole("button", { name: "Choose source" }).click();
  const first = page.getByRole("button", {
    name: "Select Treasurarity Bank, ending 4821",
  });
  await first.waitFor();
  assert.equal(await page.locator(".wallet-source").count(), 3);
  await page.getByRole("button", { name: "About Treasurarity Bank" }).click();
  const dialog = page.getByRole("dialog", { name: "Treasurarity Bank" });
  await dialog.waitFor();
  await page.keyboard.press("Tab");
  assert(await dialog.evaluate((el) => el.contains(document.activeElement)));
  await page.keyboard.press("Escape");
  await dialog.waitFor({ state: "detached" });
  await page.evaluate(() => document.fonts.ready);
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: "instant" }));
  await page.waitForTimeout(200);
  await page.screenshot({
    path: resolve(directory, "SOURCES.png"),
    fullPage: true,
    animations: "disabled",
  });
  await first.click();
  await page.getByRole("button", { name: "Review top-up" }).click();
  await page
    .getByRole("button", { name: "Confirm simulated top-up" })
    .waitFor();
  assert.equal(writes.length, 1);
  await page.reload();
  await page
    .getByRole("button", { name: "Confirm simulated top-up" })
    .waitFor();
  assert.equal(writes.length, 1);
  await page
    .getByRole("button", { name: "Cancel top-up", exact: true })
    .click();
  await page.getByRole("button", { name: "Top up", exact: true }).waitFor();
  assert.equal(writes.filter((w) => w.action === "confirm").length, 0);
  await page.getByRole("button", { name: "Top up", exact: true }).click();
  await page.getByLabel("Top-up amount in VND").fill("500000");
  await page.getByRole("button", { name: "Choose source" }).click();
  await page
    .getByRole("button", { name: "Another wallet", exact: true })
    .click();
  assert.equal(await page.locator(".wallet-source").count(), 4);
  await page.getByRole("button", { name: /Select OneCard/ }).click();
  await page.getByRole("button", { name: "Review top-up" }).click();
  await page
    .getByRole("button", { name: "Confirm simulated top-up" })
    .waitFor();
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: "instant" }));
  await page.waitForTimeout(200);
  await page.screenshot({
    path: resolve(directory, "REVIEW.png"),
    fullPage: true,
    animations: "disabled",
  });
  let interrupted = false;
  await page.route("**/api/fuzcake/wallet/topups/**", async (route) => {
    if (
      route.request().method() === "POST" &&
      route.request().postDataJSON()?.action === "confirm" &&
      !interrupted
    ) {
      interrupted = true;
      const response = await route.fetch();
      assert.equal(response.status(), 200);
      await route.abort("failed");
    } else await route.continue();
  });
  await page.getByRole("button", { name: "Confirm simulated top-up" }).click();
  await page.getByRole("button", { name: "Check top-up status" }).waitFor();
  assert.equal(writes.filter((w) => w.action === "confirm").length, 1);
  await page.getByRole("button", { name: "Check top-up status" }).click();
  await page.getByRole("heading", { name: /added\./, level: 2 }).waitFor();
  assert.equal(writes.filter((w) => w.action === "confirm").length, 1);
  assert(
    (await page.locator(".wallet-receipt").textContent()).includes("OneCard"),
  );
  await page
    .getByRole("button", { name: "Back to wallet", exact: true })
    .click();
  await page.getByRole("button", { name: "View receipt" }).waitFor();
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: "instant" }));
  await page.waitForTimeout(200);
  await page.screenshot({
    path: resolve(directory, "DESKTOP.png"),
    fullPage: true,
    animations: "disabled",
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.evaluate(() => document.fonts.ready);
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  );
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: "instant" }));
  await page.waitForTimeout(200);
  await page.screenshot({
    path: resolve(directory, "MOBILE.png"),
    fullPage: true,
    animations: "disabled",
  });
  await page.getByRole("button", { name: "View receipt" }).click();
  await page.getByRole("heading", { name: /added\./, level: 2 }).waitFor();
  await page
    .getByRole("button", { name: "Back to wallet", exact: true })
    .click();
  const otherPage = await context.newPage();
  await otherPage.goto(base);
  await otherPage.getByRole("button", { name: "Sign out" }).click();
  await otherPage
    .getByLabel("Email or username")
    .fill("alex.bennett@fuzcake.set");
  await otherPage
    .getByLabel("Password", { exact: true })
    .fill(process.env.WALLET_TEST_PASSWORD);
  await otherPage.getByRole("button", { name: "Sign in", exact: true }).click();
  await otherPage
    .getByRole("button", { name: "Top up", exact: true })
    .waitFor();
  await page.bringToFront();
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await page
    .locator(".wallet-owner strong")
    .filter({ hasText: "Alex Bennett" })
    .waitFor();
  assert(!(await page.locator("body").textContent()).includes("John Atkinson"));
  assert(
    !(await page.locator(".wallet-history").textContent()).includes("OneCard"),
  );
  await otherPage.close();
  await page.getByRole("button", { name: "Sign out" }).click();
  await page
    .getByRole("heading", { name: "Sign in to your wallet." })
    .waitFor();
  assert(!(await page.locator("body").textContent()).includes("John Atkinson"));
  assert.deepEqual(errors, []);
  assert.deepEqual(external, []);
  console.log(
    "PASS: real session/CSRF, source choices, review reload, terminal cancel, committed-response loss, read-only recovery, receipt/history, responsive layout, cross-tab account change and logout.",
  );
} finally {
  await browser.close();
}
