// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
import { afterEach, expect, it, vi } from "vitest";
import { readBag, setBagLine, validateBag, bagMoney } from "../src/api/bag";
import { bagSnapshot } from "./bag-fixture";
const response = (value) => ({ ok: true, json: async () => value });
function fetchResponse(value) {
  const fetcher = vi
    .fn()
    .mockResolvedValueOnce(response({ csrfToken: "fresh-csrf" }))
    .mockResolvedValueOnce(response(value));
  vi.stubGlobal("fetch", fetcher);
  return fetcher;
}
afterEach(() => vi.unstubAllGlobals());
it("sends the displayed owner boundary, explicit empty revision and absolute quantity without a native capability", async () => {
  const fetcher = fetchResponse({
    data: { setCartLine: { ok: true, ...bagSnapshot(2) } },
  });
  expect(
    (await setBagLine(bagSnapshot(null), "v1", 2)).cart.lines[0].quantity,
  ).toBe(2);
  const sent = JSON.parse(fetcher.mock.calls[1][1].body);
  expect(sent.variables).toEqual({
    variant: "v1",
    quantity: 2,
    owner: "a".repeat(64),
    updated: null,
  });
  expect(sent.query).not.toMatch(
    /checkoutId|quantityAvailable|username|sku|token|userId|channel/i,
  );
  expect(fetcher.mock.calls[1][1].headers["X-CSRFToken"]).toBe("fresh-csrf");
});
it("uses the current saved revision on removal and retains unknown availability as unknown", async () => {
  const snapshot = bagSnapshot();
  snapshot.cart.lines[0].localPurchaseAllowed = null;
  const fetcher = fetchResponse({
    data: { setCartLine: { ok: true, ...snapshot } },
  });
  const value = await setBagLine(snapshot, "v1", 0);
  expect(value.cart.lines[0].localPurchaseAllowed).toBeNull();
  expect(JSON.parse(fetcher.mock.calls[1][1].body).variables.updated).toBe(
    snapshot.cart.updatedAt,
  );
});
it("rejects duplicate lines, missing totals, wrong currency, malformed revisions and unsafe quantities instead of inventing zeros", () => {
  const mutations = [
    (v) => v.cart.lines.push({ ...v.cart.lines[0] }),
    (v) => {
      v.cart.totalPrice = null;
    },
    (v) => {
      v.cart.lines[0].unitPrice.gross.currency = "USD";
    },
    (v) => {
      v.cart.updatedAt = "tomorrow";
    },
    (v) => {
      v.cart.lines[0].quantity = 1.5;
    },
    (v) => {
      delete v.cart.lines[0].localPurchaseAllowed;
    },
  ];
  for (const mutate of mutations) {
    const value = bagSnapshot();
    mutate(value);
    expect(() => validateBag(value)).toThrow();
  }
  const value = bagSnapshot();
  value.cart.lines[0].quantityAvailable = 150;
  value.cart.checkoutId = "private-capability";
  expect(JSON.stringify(validateBag(value))).not.toMatch(
    /quantityAvailable|private-capability/,
  );
  expect(bagMoney({ amount: "9007199254740993", currency: "VND" })).toContain(
    "9,007,199,254,740,993",
  );
  expect(bagMoney(null)).toBe("Price unavailable");
});
it("distinguishes native rejection and account change from an uncertain committed write without echoing provider text", async () => {
  fetchResponse({
    data: {
      setCartLine: {
        ok: false,
        errors: [
          { code: "STOCK_INSUFFICIENT", message: "Private warehouse failure" },
        ],
      },
    },
  });
  await expect(setBagLine(bagSnapshot(), "v1", 2)).rejects.toMatchObject({
    code: "STOCK_INSUFFICIENT",
    uncertain: false,
  });
  fetchResponse({
    data: {
      setCartLine: {
        ok: false,
        errors: [{ code: "CONFLICT", params: { accountChanged: true } }],
      },
    },
  });
  await expect(setBagLine(bagSnapshot(), "v1", 2)).rejects.toMatchObject({
    accountChanged: true,
    uncertain: false,
  });
  fetchResponse({
    data: {
      setCartLine: {
        ok: false,
        errors: [{ code: "UPSTREAM_NETWORK", message: "Private provider URL" }],
      },
    },
  });
  await expect(setBagLine(bagSnapshot(), "v1", 2)).rejects.toMatchObject({
    uncertain: true,
  });
});
it("keeps malformed success and network loss uncertain for writes; reads are never writes and no POST is retried", async () => {
  const fetcher = fetchResponse({
    data: { setCartLine: { ok: true, ...bagSnapshot(), context: null } },
  });
  await expect(setBagLine(bagSnapshot(), "v1", 2)).rejects.toMatchObject({
    uncertain: true,
  });
  expect(fetcher).toHaveBeenCalledTimes(2);
  const network = vi
    .fn()
    .mockResolvedValueOnce(response({ csrfToken: "c" }))
    .mockRejectedValueOnce(new TypeError("lost response"));
  vi.stubGlobal("fetch", network);
  await expect(readBag()).rejects.toMatchObject({ uncertain: false });
  expect(network).toHaveBeenCalledTimes(2);
});
it("reads a genuine empty cart separately from a guest and never selects an owner or channel", async () => {
  const fetcher = fetchResponse({
    data: { myCart: { ok: true, ...bagSnapshot(null) } },
  });
  expect((await readBag()).cart).toBeNull();
  expect(JSON.parse(fetcher.mock.calls[1][1].body).variables).toEqual({});
  fetchResponse({
    data: { myCart: { ok: false, errors: [{ code: "AUTH_REQUIRED" }] } },
  });
  await expect(readBag()).rejects.toMatchObject({
    code: "AUTH_REQUIRED",
    uncertain: false,
  });
});
