// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, expect, it, vi } from "vitest";
import {
  changeTopup,
  readWallet,
  readSources,
  signIn,
} from "../src/api/wallet";
afterEach(() => vi.unstubAllGlobals());
const response = (value, ok = true, status = 200) => ({
  ok,
  status,
  json: async () => value,
});
it("fetches a fresh CSRF token and never retries a lost top-up response", async () => {
  const fetcher = vi
    .fn()
    .mockResolvedValueOnce(response({ csrfToken: "csrf-value" }))
    .mockRejectedValueOnce(new Error("Disconnected"));
  vi.stubGlobal("fetch", fetcher);
  await expect(
    changeTopup({ action: "confirm" }, "known-request"),
  ).rejects.toMatchObject({ uncertain: true });
  expect(fetcher).toHaveBeenCalledTimes(2);
  const [path, options] = fetcher.mock.calls[1];
  expect(path).toContain("known-request");
  expect(options.headers["X-CSRFToken"]).toBe("csrf-value");
  expect(options.credentials).toBe("same-origin");
});
it("does not send a mutation if CSRF initialization fails", async () => {
  const fetcher = vi.fn().mockRejectedValue(new Error("Disconnected"));
  vi.stubGlobal("fetch", fetcher);
  await expect(
    changeTopup({ action: "confirm" }, "known-request"),
  ).rejects.toMatchObject({ uncertain: false });
  expect(fetcher).toHaveBeenCalledTimes(1);
});
it("treats an unreadable success payload as uncertain rather than successful", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValueOnce(response({ csrfToken: "csrf-value" }))
      .mockResolvedValueOnce(response({ topup: { state: "COMPLETED" } })),
  );
  await expect(
    changeTopup({ action: "confirm" }, "known-request"),
  ).rejects.toMatchObject({ uncertain: true });
});
it("does not replace an unavailable or malformed balance with zero", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(response({ balance: null })),
  );
  await expect(readWallet()).rejects.toThrow("read your wallet");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response(null, false, 503)));
  await expect(readWallet()).rejects.toThrow(
    "We couldn’t complete this request.",
  );
});
it("maps sign-in errors without storing credentials or retrying", async () => {
  const fetcher = vi
    .fn()
    .mockResolvedValueOnce(response({ csrfToken: "csrf-value" }))
    .mockResolvedValueOnce(
      response({
        data: {
          login: {
            ok: false,
            errors: [
              { code: "AUTH_REQUIRED", message: "Check your sign-in details." },
            ],
          },
        },
      }),
    );
  vi.stubGlobal("fetch", fetcher);
  await expect(
    signIn("john.atkinson@fuzcake.set", "not-a-secret-fixture"),
  ).rejects.toThrow("Check your sign-in details.");
  expect(fetcher).toHaveBeenCalledTimes(2);
});
it("explains an expired sign-in check without exposing CSRF terminology", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValueOnce(response({ csrfToken: "csrf-value" }))
      .mockResolvedValueOnce(
        response(
          {
            error: { code: "CSRF_FAILED", message: "Refresh the CSRF token." },
          },
          false,
          403,
        ),
      ),
  );
  await expect(
    changeTopup({ action: "confirm" }, "known-request"),
  ).rejects.toMatchObject({
    message: expect.stringContaining("sign-in check has expired"),
    uncertain: false,
  });
});

it("allows distinct fictional sources from the same brand without confusing their identities", async () => {
  const record = JSON.parse(
    readFileSync(resolve("../fuzcake-data/catalog/brands.json"), "utf8"),
  ).brands.find((b) => b.id === "treasurarity-bank");
  const brand = { ...record, displayFont: record.display_font };
  const items = ["first-card", "second-card"].map((id, index) => ({
    id,
    brandId: brand.id,
    brand,
    name: brand.name,
    holder: "John Atkinson",
    ending: String(4821 + index),
    kind: "bank-card",
    simulated: true,
  }));
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(response({ items, ownerScope: "a".repeat(64) })),
  );
  expect((await readSources("a".repeat(64))).map((s) => s.id)).toEqual([
    "first-card",
    "second-card",
  ]);
});

it("rejects sources loaded after another account signed in", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValue(response({ ownerScope: "b".repeat(64), items: [] })),
  );
  await expect(readSources("a".repeat(64))).rejects.toMatchObject({
    walletChanged: true,
    status: 409,
  });
});
