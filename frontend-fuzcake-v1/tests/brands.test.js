// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
import { describe, it, expect, vi } from "vitest";
import { readBrands, validateCatalog, BrandReadError } from "../src/api/brands";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
const source = JSON.parse(
  readFileSync(
    resolve(process.cwd(), "../fuzcake-data/catalog/brands.json"),
    "utf8",
  ),
);
export const brands = source.brands.map((brand) => ({
  ...brand,
  displayFont: brand.display_font,
}));
describe("public brand transport", () => {
  it("reads the complete public projection without writes or persisted credentials", async () => {
    const controller = new AbortController();
    const fetcher = vi.fn(async () => ({
      ok: true,
      json: async () => ({ brands }),
    }));
    expect(await readBrands({ signal: controller.signal, fetcher })).toEqual(
      brands,
    );
    expect(fetcher).toHaveBeenCalledWith("/api/fuzcake/brands/", {
      signal: controller.signal,
      credentials: "same-origin",
      cache: "no-store",
      headers: { Accept: "application/json" },
    });
  });
  it("uses understandable errors instead of server text or non-JSON failure content", async () => {
    for (const status of [404, 500, 503]) {
      const json = vi.fn(() => {
        throw Error("private upstream stack");
      });
      await expect(
        readBrands({ fetcher: async () => ({ ok: false, status, json }) }),
      ).rejects.toMatchObject({ status });
      expect(json).not.toHaveBeenCalled();
    }
    await expect(
      readBrands({
        fetcher: async () => ({
          ok: true,
          json: async () => {
            throw Error("bad JSON");
          },
        }),
      }),
    ).rejects.toThrow("The collection could not be loaded.");
  });
  it("keeps an aborted request distinct from an unavailable connection", async () => {
    const aborted = new DOMException("Aborted", "AbortError");
    await expect(
      readBrands({
        fetcher: async () => {
          throw aborted;
        },
      }),
    ).rejects.toBe(aborted);
    await expect(
      readBrands({
        fetcher: async () => {
          throw Error("network details");
        },
      }),
    ).rejects.toThrow("Check your connection");
  });
  it("rejects invalid or duplicate identities rather than rendering partial brand data", () => {
    for (const invalid of [
      null,
      {},
      { brands: [] },
      { brands: [brands[0], brands[0]] },
      { brands: [{ ...brands[0], fictional: false }] },
      {
        brands: [
          {
            ...brands[0],
            palette: { primary: "url(private)", surface: "#FFFFFF" },
          },
        ],
      },
      { brands: [{ ...brands[0], description: "" }] },
    ])
      expect(() => validateCatalog(invalid)).toThrow(BrandReadError);
  });
});
