// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
/** Isolated Django + SMTP runner. Mailbox codes travel only through private stdin. */
import { chromium } from "playwright";
import { existsSync, mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { createInterface } from "node:readline";
import assert from "node:assert/strict";
const base = process.env.ACCESS_UI_URL;
if (!base)
  throw new Error("Run the isolated Django account-access browser suite.");
const input = createInterface({ input: process.stdin });
const code = (marker) =>
  new Promise((done) => {
    input.once("line", done);
    process.stdout.write(marker + "\n");
  });
const browser = await chromium.launch({
  executablePath:
    process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH ||
    (existsSync("/usr/bin/chromium") ? "/usr/bin/chromium" : undefined),
  headless: true,
  args: ["--no-sandbox"],
});
const directory = resolve(
  process.env.ACCESS_UI_SCREENSHOTS ||
    "../documents/references/account-access-ui",
);
mkdirSync(directory, { recursive: true });
const original = "Access-original-password-537!",
  changed = "Access-changed-password-537!",
  final = "Access-final-password-537!";
try {
  const context = await browser.newContext({
      viewport: { width: 1440, height: 1100 },
    }),
    page = await context.newPage(),
    errors = [],
    external = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("request", (r) => {
    if (
      r.url().startsWith("http") &&
      new URL(r.url()).origin !== new URL(base).origin
    )
      external.push(r.url());
  });
  const me = async (ctx = context) => {
    const csrf = await (await ctx.request.get(base + "/auth/csrf/")).json();
    return (
      await (
        await ctx.request.post(base + "/graphql/", {
          data: { query: "{me{id}}" },
          headers: { "X-CSRFToken": csrf.csrfToken },
        })
      ).json()
    ).data.me;
  };
  async function signIn(password) {
    await page.goto(base + "/sign-in");
    await page
      .getByLabel("Email, phone or username", { exact: true })
      .fill("avery_stone");
    await page.getByLabel("Password", { exact: true }).fill(password);
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
  }
  await page.goto(base + "/register");
  await page.getByLabel("Display name", { exact: true }).fill("Avery Stone");
  await page.getByLabel("Username", { exact: true }).fill("avery_stone");
  await page
    .getByLabel("Email address", { exact: true })
    .fill("avery.stone@fuzcake.set");
  await page.getByLabel("Password", { exact: true }).fill(original);
  await page.getByRole("checkbox", { name: /I agree to the Terms/ }).check();
  await page.getByRole("checkbox", { name: /I agree to the Privacy/ }).check();
  await page.getByRole("button", { name: "Create Customer account" }).click();
  await page.getByRole("heading", { name: "Welcome, Avery Stone." }).waitFor();
  assert.equal(await me(), null);
  await signIn(original);
  await page
    .getByRole("alert")
    .filter({ hasText: /Verify the contact/ })
    .waitFor();
  assert.equal(await me(), null);
  await page.goto(base + "/verify-email");
  await page
    .getByLabel("Email, phone number or username", { exact: true })
    .fill("avery_stone");
  await page.getByLabel("Account password", { exact: true }).fill(original);
  await page.screenshot({
    path: resolve(directory, "VERIFY_EMAIL.png"),
    fullPage: true,
    animations: "disabled",
  });
  await page.getByRole("button", { name: "Send verification code" }).click();
  await page
    .getByRole("status")
    .filter({ hasText: /Your request was accepted/ })
    .waitFor();
  const verification = await code("READ_VERIFICATION_CODE");
  await page
    .getByLabel("Confirmation code", { exact: true })
    .fill("incorrect-code");
  await page.getByRole("button", { name: "Verify email", exact: true }).click();
  await page.getByRole("alert").waitFor();
  await page
    .getByLabel("Confirmation code", { exact: true })
    .fill(verification);
  await page.getByRole("button", { name: "Verify email", exact: true }).click();
  await page
    .getByRole("heading", { name: "Your email is verified." })
    .waitFor();
  assert.equal(await me(), null);
  await signIn(original);
  await page.getByRole("heading", { name: "Hello, Avery Stone." }).waitFor();
  assert(await me());
  const second = await browser.newContext();
  const csrf = await (await second.request.get(base + "/auth/csrf/")).json();
  assert(
    (
      await (
        await second.request.post(base + "/graphql/", {
          data: {
            query:
              'mutation($p:String!){login(identifier:"avery_stone",password:$p){ok}}',
            variables: { p: original },
          },
          headers: { "X-CSRFToken": csrf.csrfToken },
        })
      ).json()
    ).data.login.ok,
  );
  await page.goto(base + "/account/security");
  await page.getByLabel("Current password", { exact: true }).fill(original);
  await page.getByLabel("New password", { exact: true }).fill(changed);
  await page.getByLabel("Confirm new password", { exact: true }).fill(changed);
  await page.screenshot({
    path: resolve(directory, "CHANGE_PASSWORD.png"),
    fullPage: true,
    animations: "disabled",
  });
  await page
    .getByRole("button", { name: "Change password", exact: true })
    .click();
  await page
    .getByRole("heading", { name: "Your password has changed." })
    .waitFor();
  assert(await me());
  assert.equal(await me(second), null);
  await second.close();
  await page.goto(base + "/forgot-password");
  await page
    .getByLabel("Registered email address", { exact: true })
    .fill("avery.stone@fuzcake.set");
  await page
    .getByRole("button", { name: "Request reset code", exact: true })
    .click();
  await page.getByRole("heading", { name: "Check your email." }).waitFor();
  const reset = await code("READ_RESET_CODE");
  await page.goto(base + "/reset-password");
  await page
    .getByRole("button", { name: "Reset password", exact: true })
    .waitFor();
  for (const width of [320, 390, 768]) {
    await page.setViewportSize({ width, height: 900 });
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
  }
  await page.setViewportSize({ width: 390, height: 900 });
  assert(
    await page
      .locator(".security-field input")
      .evaluateAll((inputs) =>
        inputs.every(
          (input) =>
            // The entering panel may have a fractional translation; offsetHeight
            // checks the actual control size without floating-point subtraction.
            input.offsetHeight >= 48 &&
            parseFloat(getComputedStyle(input).borderRadius) >= 8,
        ),
      ),
  );
  await page.screenshot({
    path: resolve(directory, "MOBILE_RESET.png"),
    fullPage: true,
    animations: "disabled",
  });
  await page.setViewportSize({ width: 1440, height: 1100 });
  await page.getByLabel("Confirmation code", { exact: true }).fill(reset);
  await page.getByLabel("New password", { exact: true }).fill(final);
  await page
    .getByLabel("Confirm new password", { exact: true })
    .fill("Different-password-537!");
  await page
    .getByRole("button", { name: "Reset password", exact: true })
    .click();
  await page.getByText("Enter the same new password in both fields.").waitFor();
  await page.getByLabel("Confirm new password", { exact: true }).fill(final);
  let resetWrites = 0;
  await page.route("**/graphql/", async (route) => {
    const data = route.request().postDataJSON();
    if (data.query?.includes("mutation RecoverAccount")) {
      resetWrites++;
      await route.fetch();
      await route.abort("failed");
    } else await route.continue();
  });
  await page
    .getByRole("button", { name: "Reset password", exact: true })
    .click();
  await page
    .getByRole("heading", { name: "Check your account before trying again." })
    .waitFor();
  assert.equal(resetWrites, 1);
  assert.equal(await me(), null);
  await page.screenshot({
    path: resolve(directory, "RESET_RECOVERY.png"),
    fullPage: true,
    animations: "disabled",
  });
  await page.unroute("**/graphql/");
  await signIn(final);
  await page.getByRole("heading", { name: "Hello, Avery Stone." }).waitFor();
  assert(await me());
  assert.deepEqual(errors, []);
  assert.deepEqual(external, []);
  await context.close();
  console.log(
    "PASS: SMTP email, verification-required signup, wrong proof, no auto-login, password change/session revocation, reset/repeated-password validation, committed-response loss/recovery and 320/390/768 layouts.",
  );
} finally {
  input.close();
  await browser.close();
}
