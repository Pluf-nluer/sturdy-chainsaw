// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  catalogRead,
  products,
  product,
  stores,
  validateProduct,
  plainDescription,
  mediaUrl,
  priceLabel,
} from "../src/api/catalog";
import { readHistory, rememberSearch, saveHistory } from "../src/shop/history";
const p = {
  id: "p1",
  name: "Wizard Cookie",
  slug: "wizard-cookie",
  description: "A card",
  category: null,
  thumbnailUrl: null,
  thumbnailAlt: null,
  media: [],
  priceFrom: { amount: "563450", currency: "VND" },
  priceTo: null,
  availability: null,
  variants: [],
  store: null,
};
const response = (value) => ({ ok: true, json: async () => value });
beforeEach(() => {
  localStorage.clear();
});
afterEach(() => vi.unstubAllGlobals());
it("uses fixed public catalog fields and server pagination bounds without role or stock quantities", async () => {
  const fetcher = vi
    .fn()
    .mockResolvedValueOnce(response({ csrfToken: "csrf-token" }))
    .mockResolvedValueOnce(
      response({
        data: {
          products: {
            edges: [{ cursor: "a", node: p }],
            endCursor: "a",
            hasNextPage: false,
            totalCount: 1,
          },
        },
      }),
    );
  vi.stubGlobal("fetch", fetcher);
  const page = await products({
    first: 2,
    search: "Wizard",
    category: "c1",
    after: "public-cursor",
    order: "NAME_DESC",
  });
  expect(page.rows[0].availability).toBeNull();
  const body = JSON.parse(fetcher.mock.calls[1][1].body);
  expect(body.variables).toEqual({
    first: 2,
    search: "Wizard",
    category: "c1",
    after: "public-cursor",
    order: "NAME_DESC",
  });
  expect(body.query).not.toMatch(
    /quantityAvailable|sku|username|email|authorization/i,
  );
});
it("keeps absent products distinct from transport failure", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValueOnce(response({ csrfToken: "c" }))
      .mockResolvedValueOnce(response({ data: { product: null } })),
  );
  expect(await product("p1")).toBeNull();
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValueOnce(response({ csrfToken: "c" }))
      .mockResolvedValueOnce(
        response({
          errors: [{ extensions: { code: "UPSTREAM_NETWORK" } }],
          data: { product: null },
        }),
      ),
  );
  await expect(product("p1")).rejects.toThrow("collection");
});
it("rejects malformed money/page results and projects only allowlisted product fields", async () => {
  expect(() =>
    validateProduct({ ...p, priceFrom: { amount: "NaN", currency: "VND" } }),
  ).toThrow();
  expect(() =>
    validateProduct({ ...p, priceFrom: { amount: "1", currency: "invalid" } }),
  ).toThrow();
  expect(
    validateProduct({
      ...p,
      quantityAvailable: 123,
      privateContact: "private",
    }),
  ).not.toHaveProperty("quantityAvailable");
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValueOnce(response({ csrfToken: "c" }))
      .mockResolvedValueOnce(
        response({
          data: { products: { edges: [], hasNextPage: true, endCursor: null } },
        }),
      ),
  );
  await expect(products()).rejects.toThrow("next results");
});
it("never interprets unknown prices as zero or changes unknown stock into sold out", () => {
  expect(priceLabel({ ...p, priceFrom: null })).toBe(
    "Price currently unavailable",
  );
  expect(validateProduct(p).availability).toBeNull();
  expect(priceLabel({ ...p, priceTo: { amount: "10", currency: "USD" } })).toBe(
    "Price currently unavailable",
  );
});
it("does not execute rich text and rejects credential, script and unexpected cleartext image URLs", () => {
  expect(
    plainDescription(
      JSON.stringify({
        blocks: [{ data: { text: "<b>Wizard</b> &lt;Discard 1 card&gt;" } }],
      }),
    ),
  ).toBe("Wizard <Discard 1 card>");
  expect(plainDescription("<script>alert(1)</script>")).toBe("alert(1)");
  expect(mediaUrl("javascript:alert(1)")).toBeNull();
  expect(mediaUrl("https://user:secret@images.test/card.jpg")).toBeNull();
  expect(mediaUrl("//images.test/card.jpg")).toBeNull();
  expect(mediaUrl("http://remote.test/card.jpg")).toBeNull();
  expect(mediaUrl("http://saleor:8000/media/card.webp")).toBe(
    "/saleor-media/card.webp",
  );
});
it("does not save device history before an explicit choice or mix product/store histories", () => {
  expect(readHistory("products").enabled).toBe(false);
  rememberSearch("products", "Wizard");
  expect(localStorage.length).toBe(0);
  saveHistory("products", { enabled: true, entries: [] });
  rememberSearch("products", "Wizard");
  expect(readHistory("products").entries[0].term).toBe("Wizard");
  expect(readHistory("stores").entries).toEqual([]);
  const current = readHistory("products");
  saveHistory("products", { ...current, enabled: false });
  rememberSearch("products", "Knight");
  expect(readHistory("products").entries.map((e) => e.term)).toEqual([
    "Wizard",
  ]);
});
it("caps history, supports deletion and refuses broken or unavailable storage", () => {
  const entries = Array.from({ length: 1000 }, (_, i) => ({
    term: "Card " + i,
    usedAt: new Date().toISOString(),
  }));
  saveHistory("products", { enabled: true, entries });
  rememberSearch("products", "Latest card");
  expect(readHistory("products").entries).toHaveLength(1000);
  expect(readHistory("products").entries[0].term).toBe("Latest card");
  saveHistory("products", { enabled: true, entries: [] });
  expect(readHistory("products").entries).toEqual([]);
  localStorage.setItem("fuzzy-pancake.device-search.v1.products", "not-json");
  expect(readHistory("products").available).toBe(false);
});
it("formats large decimal price strings without rounding through a binary number", () => {
  const label = priceLabel({
    ...p,
    priceFrom: { amount: "9007199254740993", currency: "VND" },
  });
  expect(label).toContain("9,007,199,254,740,993");
});
