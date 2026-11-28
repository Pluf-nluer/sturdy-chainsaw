// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
/** Explicitly opted-in disposable Saleor writes; never run against a deployment. */
import { chromium } from "playwright";
import { existsSync, mkdirSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import assert from "node:assert/strict";
const base = process.env.BAG_UI_URL,
  password = process.env.BAG_CHECK_PASSWORD;
if (!base || !password || !process.env.CATALOG_FIXTURE)
  throw new Error("Run the isolated Django shopping-bag browser suite.");
const fixture = JSON.parse(readFileSync(process.env.CATALOG_FIXTURE, "utf8"));
const first = fixture.products[0],
  limited = fixture.products[1],
  soldOut = fixture.products[2];
const browser = await chromium.launch({
  executablePath:
    process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH ||
    (existsSync("/usr/bin/chromium") ? "/usr/bin/chromium" : undefined),
  headless: true,
  args: ["--no-sandbox"],
});
const directory = resolve(
  process.env.BAG_UI_SCREENSHOTS || "../documents/references/bag-ui",
);
mkdirSync(directory, { recursive: true });
try {
  const context = await browser.newContext({
    viewport: { width: 1440, height: 1100 },
  });
  const page = await context.newPage(),
    errors = [],
    writes = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("request", (request) => {
    if (request.url().endsWith("/graphql/")) {
      const body = request.postDataJSON();
      if (body?.query?.startsWith("mutation SetShoppingBagLine"))
        writes.push(body.variables);
    }
  });
  async function graph(query, variables = {}) {
    const csrf = await (await context.request.get(base + "/auth/csrf/")).json();
    const response = await context.request.post(base + "/graphql/", {
      data: { query, variables },
      headers: { "X-CSRFToken": csrf.csrfToken },
    });
    assert.equal(response.status(), 200);
    const body = await response.json();
    assert.equal(body.errors, undefined);
    return body.data;
  }
  const fields =
    "ok context{ownerScope displayName writesBlocked} cart{updatedAt lines{variantId quantity productName} totalPrice{gross{amount currency}}} errors{code}";
  async function bag() {
    const value = (await graph("{myCart{" + fields + "}}")).myCart;
    assert.equal(value.ok, true);
    return value;
  }
  async function signIn(target = page, identifier = "rebecca_knight") {
    await target.goto(base + "/sign-in");
    await target
      .getByLabel("Email, phone or username", { exact: true })
      .fill(identifier);
    await target.getByLabel("Password", { exact: true }).fill(password);
    await target.getByRole("button", { name: "Sign in", exact: true }).click();
    await target
      .getByRole("heading", {
        name:
          identifier === "rebecca_knight"
            ? "Hello, Rebecca Knight."
            : "Hello, Alex Bennett.",
      })
      .waitFor();
  }
  async function product(item) {
    await page.goto(base + "/products/" + encodeURIComponent(item.id));
    await page.getByRole("heading", { name: item.name, exact: true }).waitFor();
  }
  async function noOverflow(width) {
    await page.setViewportSize({ width, height: 1100 });
    await page.waitForTimeout(250);
    assert.equal(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth + 1,
      ),
      true,
      "The bag layout must fit the viewport.",
    );
  }
  await page.goto(base + "/bag");
  await page
    .getByRole("heading", { name: "Your bag, wherever you return." })
    .waitFor();
  assert.equal(writes.length, 0);
  await signIn();
  await product(first);
  await page.getByRole("button", { name: "Standard", exact: true }).focus();
  await page.keyboard.press("Enter");
  await page.keyboard.press("Tab");
  assert.equal(
    await page
      .getByRole("textbox", { name: "Quantity", exact: true })
      .evaluate((element) => element === document.activeElement),
    true,
  );
  await page.getByRole("textbox", { name: "Quantity", exact: true }).fill("2");
  await page.getByRole("button", { name: "Add to bag", exact: true }).click();
  await page.getByText("Your bag has been updated.").waitFor();
  assert.equal((await bag()).cart.lines[0].quantity, 2);
  assert.equal(writes.length, 1);
  assert.equal(writes[0].updated, null);
  await page.getByRole("link", { name: "View your bag", exact: true }).click();
  await page.getByRole("heading", { name: "Your bag.", exact: true }).waitFor();
  const line = page.getByRole("article", { name: first.name });
  await line
    .getByRole("textbox", { name: "Quantity for " + first.name })
    .fill("3");
  await line
    .getByRole("textbox", { name: "Quantity for " + first.name })
    .press("Enter");
  await page.getByText("Your bag has been updated.").waitFor();
  assert.equal((await bag()).cart.lines[0].quantity, 3);
  await page.reload();
  await page.getByText("3 in your bag").waitFor();
  assert.equal(writes.length, 2);
  await line
    .getByRole("button", {
      name: "Increase quantity for " + first.name.toLowerCase(),
    })
    .focus();
  await page.keyboard.press("Enter");
  assert.equal(await line.getByRole("textbox").inputValue(), "4");
  await line
    .getByRole("button", {
      name: "Decrease quantity for " + first.name.toLowerCase(),
    })
    .focus();
  await page.keyboard.press("Enter");
  assert.equal(await line.getByRole("textbox").inputValue(), "3");
  assert.equal(writes.length, 2);
  await page.emulateMedia({ reducedMotion: "reduce" });
  assert.deepEqual(
    await line.evaluate((element) => ({
      animation: getComputedStyle(element).animationName,
      transition: getComputedStyle(element).transitionDuration,
    })),
    { animation: "none", transition: "0s" },
  );
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.screenshot({
    path: resolve(directory, "BAG.png"),
    fullPage: true,
    animations: "disabled",
    mask: [page.locator(".bag-line-photo img")],
    maskColor: "#e9ece1",
  });
  for (const width of [320, 390, 768]) await noOverflow(width);
  await page.setViewportSize({ width: 390, height: 1000 });
  await page.screenshot({
    path: resolve(directory, "MOBILE_BAG.png"),
    fullPage: true,
    animations: "disabled",
    mask: [page.locator(".bag-line-photo img")],
    maskColor: "#e9ece1",
  });
  await page.setViewportSize({ width: 1440, height: 1100 });
  await product(limited);
  await page.getByRole("textbox", { name: "Quantity", exact: true }).fill("5");
  await page.getByRole("button", { name: "Add to bag" }).click();
  await page
    .getByRole("alert")
    .filter({ hasText: "There aren’t enough of this item available" })
    .waitFor();
  assert.equal((await bag()).cart.lines.length, 1);
  await page.getByRole("textbox", { name: "Quantity", exact: true }).fill("1");
  await page.getByRole("button", { name: "Add to bag" }).click();
  await page.getByText("Your bag has been updated.").waitFor();
  assert.equal((await bag()).cart.lines.length, 2);
  await page.goto(base + "/bag");
  await page
    .getByRole("article", { name: limited.name })
    .getByRole("button", { name: "Remove item" })
    .click();
  await page
    .getByRole("article", { name: limited.name })
    .waitFor({ state: "detached" });
  assert.equal((await bag()).cart.lines.length, 1);
  await product(soldOut);
  await page
    .getByText(
      "This product is currently unavailable. Explore the collection for another item.",
    )
    .waitFor();
  assert.equal(
    await page.getByRole("button", { name: "Add to bag" }).count(),
    0,
  );
  await page.goto(base + "/bag");
  await page.getByText("3 in your bag").waitFor();
  // Simulate a second tab changing the same owner's bag using a native-backed API.
  const before = await bag();
  const changed = await graph(
    "mutation($owner:String!,$updated:DateTime!,$variant:ID!){setCartLine(variantId:$variant,quantity:2,expectedOwnerScope:$owner,expectedUpdatedAt:$updated){" +
      fields +
      "}}",
    {
      owner: before.context.ownerScope,
      updated: before.cart.updatedAt,
      variant: first.variantId,
    },
  );
  assert.equal(changed.setCartLine.ok, true);
  await page
    .getByRole("textbox", { name: "Quantity for " + first.name })
    .fill("4");
  await page.getByRole("button", { name: "Update quantity" }).click();
  await page
    .getByText(
      "Your bag changed. Check its latest contents before applying your change.",
    )
    .waitFor();
  assert.equal((await bag()).cart.lines[0].quantity, 2);
  assert.equal(
    await page.getByRole("button", { name: "Remove item" }).isDisabled(),
    true,
  );
  await page.getByRole("button", { name: "Check my bag", exact: true }).click();
  await page.getByText("2 in your bag").waitFor();
  const beforeLoss = writes.length;
  let interrupted = false;
  await page.route("**/graphql/", async (route) => {
    const body = route.request().postDataJSON();
    if (
      !interrupted &&
      body?.query?.startsWith("mutation SetShoppingBagLine")
    ) {
      interrupted = true;
      const response = await route.fetch();
      const result = await response.json();
      assert.equal(result.data.setCartLine.ok, true);
      await route.abort("failed");
    } else await route.continue();
  });
  await page
    .getByRole("textbox", { name: "Quantity for " + first.name })
    .fill("4");
  await page.getByRole("button", { name: "Update quantity" }).click();
  await page.getByText(/Your change may already be saved/).waitFor();
  assert.equal(writes.length, beforeLoss + 1);
  assert.equal(
    await page.getByRole("button", { name: "Remove item" }).isDisabled(),
    true,
  );
  await page.screenshot({
    path: resolve(directory, "RECOVERY.png"),
    fullPage: true,
    animations: "disabled",
    mask: [page.locator(".bag-line-photo img")],
    maskColor: "#e9ece1",
  });
  await page.getByRole("button", { name: "Check my bag", exact: true }).click();
  await page.getByText("4 in your bag").waitFor();
  assert.equal(writes.length, beforeLoss + 1);
  assert.equal((await bag()).cart.lines[0].quantity, 4);
  await page.unroute("**/graphql/");
  assert.equal(
    await page.evaluate(() => localStorage.length + sessionStorage.length),
    0,
  );
  const second = await context.newPage();
  await graph("mutation{logout{ok}}");
  await signIn(second, "alex_bennett");
  // Do not focus the old tab: exercise the backend boundary rather than its
  // additional focus-time identity check.
  await page.evaluate(() =>
    [...document.querySelectorAll("button")]
      .find((button) => button.textContent.includes("Remove item"))
      .click(),
  );
  await page.getByRole("button", { name: "Load current account" }).waitFor();
  assert.equal(
    await page.getByRole("article", { name: first.name }).count(),
    0,
  );
  assert.equal((await bag()).cart, null);
  await page.getByRole("button", { name: "Load current account" }).click();
  await page
    .locator(".bag-owner")
    .filter({ hasText: "Alex Bennett" })
    .waitFor();
  await page
    .getByRole("heading", { name: "Make room for your next favourite." })
    .waitFor();
  await second.close();
  await graph("mutation{logout{ok}}");
  await signIn();
  await page.goto(base + "/bag");
  await page.getByText("4 in your bag").waitFor();
  await page.getByRole("button", { name: "Remove item" }).click();
  await page
    .getByRole("heading", { name: "Make room for your next favourite." })
    .waitFor();
  assert.equal((await bag()).cart.lines.length, 0);
  assert.equal(errors.length, 0, errors.join("\n"));
  console.log(
    "PASS: actual Saleor cart create/update/remove, saved reload, exact totals, stock rejection, sold-out gate, stale revision, committed-response loss with read-only recovery, account switch rejection, no browser storage and 320/390/768 layouts. No order/payment was created.",
  );
} finally {
  await browser.close();
}
