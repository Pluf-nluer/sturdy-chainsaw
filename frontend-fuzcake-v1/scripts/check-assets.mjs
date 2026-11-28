// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
/** Verify every bundled font, notice and exported composition against its source record. */
import { readFileSync, statSync } from "node:fs";
import { resolve } from "node:path";
import { createHash } from "node:crypto";
import assert from "node:assert/strict";
const root = resolve(".."),
  data = resolve(root, "fuzcake-data"),
  publicRoot = resolve("public/licenses");
const json = (path) => JSON.parse(readFileSync(path, "utf8"));
const sha = (path) =>
  createHash("sha256").update(readFileSync(path)).digest("hex");
const manifest = json(resolve(data, "assets/fonts/manifest.json"));
for (const font of manifest.fonts) {
  const directory = resolve(data, "assets/fonts", font.directory),
    file = resolve(directory, font.file);
  assert.equal(sha(file), font.sha256, `${font.family}: source bytes changed`);
  assert.equal(statSync(file).size, font.bytes);
  assert.equal(sha(resolve(directory, font.license_file)), font.license_sha256);
  assert.equal(
    sha(resolve(publicRoot, "fonts", font.directory, "OFL.txt")),
    font.license_sha256,
  );
  assert(
    readFileSync(resolve(directory, font.license_file), "utf8").includes(
      "SIL OPEN FONT LICENSE",
    ),
  );
}
const material = resolve(data, "assets/icons/material-symbols"),
  lucide = resolve(data, "assets/icons/lucide");
assert.equal(
  sha(resolve(material, "material-symbols-rounded.ttf")),
  json(resolve(material, "source.json")).sha256,
);
assert.equal(
  sha(resolve(material, "LICENSE.txt")),
  sha(resolve(publicRoot, "MATERIAL_SYMBOLS_APACHE_2_0.txt")),
);
assert.equal(
  sha(resolve(lucide, "LICENSE.txt")),
  sha(resolve(publicRoot, "LUCIDE_ISC.txt")),
);
assert.equal(
  sha(resolve(data, "LICENSE")),
  sha(resolve(publicRoot, "FUZCAKE_DATA.txt")),
);
const images = json(resolve(data, "assets/namecards/manifest.json")),
  catalog = json(resolve(data, "catalog/brands.json"));
assert.deepEqual(
  new Set(images.namecards.map((card) => card.brand_id)),
  new Set(catalog.brands.map((brand) => brand.id)),
);
for (const file of images.renderer.source_files)
  assert.equal(
    sha(resolve(file.file)),
    file.sha256,
    `Rerender namecards after changing ${file.file}`,
  );
for (const card of images.namecards) {
  const file = resolve(data, "assets/namecards", card.file),
    bytes = readFileSync(file);
  assert.equal(sha(file), card.sha256);
  assert.equal(bytes.subarray(1, 4).toString(), "PNG");
  assert.equal(bytes.readUInt32BE(16), card.width);
  assert.equal(bytes.readUInt32BE(20), card.height);
  assert.equal(
    card.font,
    catalog.brands.find((brand) => brand.id === card.brand_id).display_font,
  );
  for (const notice of card.third_party_notices)
    assert(
      statSync(resolve(data, "assets/namecards", notice)).isFile(),
      `Missing namecard notice: ${notice}`,
    );
}
assert.equal(manifest.fonts.length, 10);
assert.equal(images.namecards.length, 11);
console.log(
  "PASS: 10 unchanged fonts and OFL/public notices, official icon sources, 11 PNG dimensions/hashes/source records and self-contained data attribution",
);
