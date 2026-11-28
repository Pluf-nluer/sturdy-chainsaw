// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
/** The Python LiveServer test publishes the next collection; no HTTP test backdoor exists. */
import { chromium } from "playwright";
import { existsSync, mkdirSync } from "node:fs";
import { resolve } from "node:path";
import assert from "node:assert/strict";
const base = process.env.POLICY_UI_URL,
  password = process.env.POLICY_TEST_PASSWORD;
if (!base || !password)
  throw new Error("Run the isolated Django policy browser test.");
const browser = await chromium.launch({
  executablePath:
    process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH ||
    (existsSync("/usr/bin/chromium") ? "/usr/bin/chromium" : undefined),
  headless: true,
  args: ["--no-sandbox"],
});
const shots = resolve(process.env.POLICY_UI_SCREENSHOTS || "../documents/references/policy-ui");
mkdirSync(shots, { recursive: true });
try {
  const context = await browser.newContext({
      viewport: { width: 1440, height: 1100 },
      timezoneId: "Asia/Bangkok",
    }),
    page = await context.newPage();
  const failures = [],
    outside = [];
  let registrations = 0;
  page.on("pageerror", (error) => failures.push(error.message));
  page.on("request", (request) => {
    if (
      request.url().startsWith("http") &&
      new URL(request.url()).origin !== new URL(base).origin
    )
      outside.push(request.url());
    if (
      request.method() === "POST" &&
      request.url().endsWith("/graphql/") &&
      request.postDataJSON()?.query?.includes("mutation CreateCustomer")
    )
      registrations++;
  });
  await page.goto(base + "/policies");
  await page.getByRole("heading", { name: /Clear words/ }).waitFor();
  assert.equal(await page.locator(".policy-library-card").count(), 8);
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({
    path: resolve(shots, "LIBRARY.png"),
    fullPage: true,
    animations: "disabled",
  });
  const first = page.locator('.policy-library-card[href*="/terms/"]');
  await first.click();
  await page
    .getByRole("heading", { name: "Terms of service", level: 1 })
    .waitFor();
  const originalText = await page.locator(".policy-article").innerText();
  await page.getByRole("button", { name: "Hide contents" }).click();
  await page.waitForTimeout(220);
  assert.equal(
    await page.locator("#policy-toc").getAttribute("aria-hidden"),
    "true",
  );
  await page.keyboard.press("Tab");
  assert(
    !(await page
      .locator("#policy-toc")
      .evaluate((el) => el.contains(document.activeElement))),
  );
  await page.getByRole("button", { name: "Show contents" }).click();
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: "instant" }));
  await page.waitForTimeout(220);
  await page.screenshot({
    path: resolve(shots, "TERMS.png"),
    fullPage: true,
    animations: "disabled",
  });
  await page.setViewportSize({ width: 390, height: 844 });
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  await page.screenshot({
    path: resolve(shots, "MOBILE_TERMS.png"),
    fullPage: true,
    animations: "disabled",
  });
  await page.setViewportSize({ width: 1440, height: 1100 });
  await page.goto(base + "/register");
  const create = page.getByRole("button", { name: "Create Customer account" });
  await create.waitFor();
  const checks = page.getByRole("checkbox");
  assert.equal(await checks.count(), 2);
  assert(!(await checks.nth(0).isChecked()));
  assert(!(await checks.nth(1).isChecked()));
  await page.getByLabel("Display name", { exact: true }).fill("June Baker");
  await page.getByLabel("Username", { exact: true }).fill("june_baker");
  await page
    .getByLabel("Email address", { exact: true })
    .fill("june.baker@fuzcake.set");
  await page.getByLabel("Password", { exact: true }).fill(password);
  const popupPromise = page.waitForEvent("popup");
  await page
    .getByRole("link", { name: /Terms of service.*opens in a new tab/ })
    .click();
  const popup = await popupPromise;
  await popup
    .getByRole("heading", { name: "Terms of service", level: 1 })
    .waitFor();
  await popup.close();
  assert(!(await checks.nth(0).isChecked()));
  assert.equal(
    await page.getByLabel("Username", { exact: true }).inputValue(),
    "june_baker",
  );
  await checks.nth(0).check();
  await checks.nth(1).check();
  console.log("ACTIVATE_NEXT_POLICY");
  let changed = false;
  for (let i = 0; i < 80; i++) {
    await page.waitForTimeout(100);
    const value = await page.evaluate(
      async () =>
        await (
          await fetch("/api/legal/policies/", { cache: "no-store" })
        ).json(),
    );
    if (
      value.documents?.some(
        (d) => d.slug === "terms" && d.version === "2026.11.22-v2",
      )
    ) {
      changed = true;
      break;
    }
  }
  assert(changed, "The isolated operator did not publish the next version.");
  await create.click();
  await page
    .getByText(/The policies have changed. Your other details are kept/)
    .waitFor();
  assert.equal(registrations, 1);
  assert(!(await checks.nth(0).isChecked()));
  assert(!(await checks.nth(1).isChecked()));
  assert.equal(
    await page.getByLabel("Password", { exact: true }).inputValue(),
    password,
  );
  assert(
    (
      await page
        .getByRole("link", { name: /Terms of service.*opens/ })
        .getAttribute("href")
    ).endsWith("v2"),
  );
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: "instant" }));
  await page.waitForTimeout(200);
  await page.screenshot({
    path: resolve(shots, "REGISTRATION.png"),
    fullPage: true,
    animations: "disabled",
  });
  await checks.nth(0).check();
  await checks.nth(1).check();
  await create.click();
  await page.getByRole("heading", { name: "Welcome, June Baker." }).waitFor();
  assert.equal(registrations, 2);
  assert.equal(
    (await context.request.get(base + "/api/legal/acceptance/")).status(),
    401,
  );
  await page.getByRole("link", { name: "Go to sign in" }).click();
  await page
    .getByLabel("Email, phone or username", { exact: true })
    .fill("june_baker");
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.getByRole("heading", { name: "Hello, June Baker." }).waitFor();
  await page.getByRole("link", { name: /Terms of service.*Version/ }).click();
  await page
    .getByRole("heading", { name: "Terms of service", level: 1 })
    .waitFor();
  assert(
    (await page.locator(".policy-article").innerText()).includes(
      "This edition explains",
    ),
  );
  await page.screenshot({
    path: resolve(shots, "ACCEPTED_TERMS.png"),
    fullPage: true,
    animations: "disabled",
  });
  await page.goto(base + "/policies/terms/2026.11.22-v1");
  await page
    .getByText("You’re reading an earlier published version.")
    .waitFor();
  assert.equal(await page.locator(".policy-article").innerText(), originalText);
  for (const width of [320, 390, 768]) {
    await page.setViewportSize({ width, height: 900 });
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
  }
  await page.goto(base + "/sign-in");
  await page.getByRole("heading", { name: "Hello, June Baker." }).waitFor();
  await page.getByRole("button", { name: "Sign out" }).click();
  await page.getByRole("button", { name: "Sign in", exact: true }).waitFor();
  assert(
    !(await page.locator("body").innerText()).includes("Hello, June Baker."),
  );
  assert.deepEqual(failures, []);
  assert.deepEqual(outside, []);
  console.log(
    "PASS: eight public policies, exact archives, inert contents, real CSRF registration, unchecked choices, stale rejection/re-choice, no auto-login, saved text, responsive layout and sign-out.",
  );
} finally {
  await browser.close();
}
