// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
import { afterEach, expect, it, vi } from "vitest";
import {
  products,
  stores,
  catalogCurrency,
  storeCountries,
  browseSettings,
} from "../src/api/catalog";
const response = (value) => ({ ok: true, json: async () => value });
function transport(value) {
  const fetcher = vi
    .fn()
    .mockResolvedValueOnce(response({ csrfToken: "fresh-csrf" }))
    .mockResolvedValueOnce(response(value));
  vi.stubGlobal("fetch", fetcher);
  return fetcher;
}
afterEach(() => vi.unstubAllGlobals());
it("keeps Decimal search inputs as strings and uses a fixed server-side channel", async () => {
  const fetcher = transport({
    data: {
      products: {
        edges: [],
        hasNextPage: false,
        endCursor: null,
        totalCount: 0,
      },
    },
  });
  await products({
    minimumPrice: "0",
    maximumPrice: "9007199254740993.01",
    stock: "IN_STOCK",
    order: "PRICE_ASC",
  });
  const sent = JSON.parse(fetcher.mock.calls[1][1].body);
  expect(sent.variables.minimum).toBe("0");
  expect(sent.variables.maximum).toBe("9007199254740993.01");
  expect(sent.variables.stock).toBe("IN_STOCK");
  expect(sent.query).not.toMatch(
    /channel|token|quantityAvailable|username|email/i,
  );
});
it("keeps directory cursor strings and full-scope counts instead of numeric offsets or page length", async () => {
  const fetcher = transport({
    data: {
      storeDirectory: {
        stores: [],
        hasNextPage: true,
        endCursor: "signed-next",
        totalCount: 9,
      },
    },
  });
  const page = await stores({
    country: "VN",
    seller: "Rebecca",
    order: "NAME_DESC",
    after: "signed-previous",
  });
  expect(page).toMatchObject({
    end: "signed-next",
    hasNext: true,
    total: 9,
    rows: [],
  });
  const sent = JSON.parse(fetcher.mock.calls[1][1].body);
  expect(sent.variables).toMatchObject({
    country: "VN",
    seller: "Rebecca",
    order: "NAME_DESC",
    after: "signed-previous",
  });
  expect(sent.query).toContain("includeTotal:true");
  expect(sent.query).not.toContain("afterId");
});
it("never assumes VND or a location when public options are absent or malformed", async () => {
  transport({ data: { catalogSearchCurrency: null } });
  expect(await catalogCurrency()).toBeNull();
  transport({ data: { catalogSearchCurrency: "123" } });
  await expect(catalogCurrency()).rejects.toThrow("Price options");
  transport({ data: { storeCountries: ["VN", "US", "VN"] } });
  expect(await storeCountries()).toEqual(["VN", "US"]);
  transport({ data: { storeCountries: ["VN", null] } });
  await expect(storeCountries()).rejects.toThrow("Store locations");
});
it("reads precision from the published bounds and rejects an inconsistent setting", async () => {
  const settings = {
    defaultPageSize: 2,
    maxPageSize: 3,
    searchMaxLength: 200,
    priceDigits: 18,
    priceDecimals: 6,
  };
  transport({ data: { publicConfig: { catalogBrowsing: settings } } });
  expect(await browseSettings()).toEqual(settings);
  transport({
    data: {
      publicConfig: {
        catalogBrowsing: { ...settings, priceDigits: 2, priceDecimals: 6 },
      },
    },
  });
  await expect(browseSettings()).rejects.toThrow("Browsing options");
});
