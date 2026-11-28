// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
/** Export original namecard compositions, retaining third-party attribution separately. */
import { chromium } from "playwright";
import { readFileSync, writeFileSync, mkdirSync, existsSync } from "node:fs";
import { resolve } from "node:path";
import { createHash } from "node:crypto";
import { validateCatalog } from "../src/api/brands.js";
const root = resolve(".."),
  catalog = JSON.parse(
    readFileSync(resolve(root, "fuzcake-data/catalog/brands.json"), "utf8"),
  );
validateCatalog({
  brands: catalog.brands.map((brand) => ({
    ...brand,
    displayFont: brand.display_font,
  })),
});
const output = resolve(root, "fuzcake-data/assets/namecards");
mkdirSync(output, { recursive: true });
const digest = (data) => createHash("sha256").update(data).digest("hex");
const browser = await chromium.launch({
  headless: true,
  executablePath:
    process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH ||
    (existsSync("/usr/bin/chromium") ? "/usr/bin/chromium" : undefined),
  args: ["--no-sandbox"],
});
try {
  const page = await browser.newPage({
    viewport: { width: 1440, height: 1000 },
    deviceScaleFactor: 2,
  });
  await page.goto(process.env.BRAND_UI_URL || "http://127.0.0.1:5175/");
  await page.getByRole("button", { name: "About Treasurarity Bank" }).waitFor();
  await page.evaluate(() => document.fonts.ready);
  const entries = [];
  for (const brand of catalog.brands) {
    const selector = `.brand-art[data-brand="${brand.id}"]`;
    await page.locator(selector).evaluate((el) => {
      const copy = el.cloneNode(true);
      copy.id = "namecard-export";
      Object.assign(copy.style, {
        position: "fixed",
        top: "0",
        left: "0",
        width: "400px",
        height: "250px",
        aspectRatio: "auto",
        borderRadius: "0",
        transform: "scale(1.6)",
        transformOrigin: "top left",
        zIndex: "1000",
        margin: "0",
      });
      document.body.append(copy);
    });
    const file = resolve(output, brand.id + ".png");
    await page
      .locator("#namecard-export")
      .screenshot({ path: file, animations: "disabled" });
    await page.locator("#namecard-export").evaluate((el) => el.remove());
    entries.push({
      brand_id: brand.id,
      file: brand.id + ".png",
      width: 1280,
      height: 800,
      sha256: digest(readFileSync(file)),
      composition_owner: "rango-udi",
      composition_license: "CC-BY-4.0",
      font: brand.display_font,
      icon: brand.icon,
      third_party_notices: [
        "../fonts/manifest.json",
        "../icons/material-symbols/LICENSE.txt",
        "../icons/lucide/LICENSE.txt",
        "../../ATTRIBUTION.md",
        "../../LICENSE",
      ],
    });
  }
  const files = ["src/brands/BrandCard.jsx", "src/styles.css", "src/fonts.css"];
  writeFileSync(
    resolve(output, "manifest.json"),
    JSON.stringify(
      {
        schema_version: 1,
        collection: "Fuzcake Universe",
        renderer: {
          browser: browser.version(),
          platform: process.platform,
          architecture: process.arch,
          device_scale_factor: 2,
          logical_width: 640,
          logical_height: 400,
          source_directory: "frontend-fuzcake-v1",
          source_files: files.map((file) => ({
            file,
            sha256: digest(readFileSync(file)),
          })),
        },
        namecards: entries,
      },
      null,
      2,
    ) + "\n",
  );
  console.log(
    `Exported ${entries.length} namecards at 1280 × 800 with source hashes and attribution.`,
  );
} finally {
  await browser.close();
}
