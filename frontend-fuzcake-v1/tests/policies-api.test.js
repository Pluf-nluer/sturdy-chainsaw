// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, expect, it, vi } from "vitest";
import { createAccount } from "../src/api/accounts";
import { validateDocument, readAcceptance } from "../src/api/policies";
import { sessionRequest } from "../src/api/session";
const response = (value, ok = true, status = 200) => ({
  ok,
  status,
  json: async () => value,
});
const values = {
  username: "june_baker",
  displayName: "June Baker",
  password: "Registration-password-537!",
  email: "june.baker@fuzcake.set",
  phone: "",
  terms: true,
  privacy: true,
};
const publication = "d547f37a-6c13-4568-a6fd-1c5a2141ebd0";
afterEach(() => vi.unstubAllGlobals());
it("binds registration to the supplied collection and never sends an account role", async () => {
  const fetcher = vi
    .fn()
    .mockResolvedValueOnce(response({ csrfToken: "csrf-check" }))
    .mockResolvedValueOnce(
      response({
        data: {
          register: {
            ok: true,
            user: { id: "9", displayName: "June Baker", role: "CUSTOMER" },
            errors: [],
          },
        },
      }),
    );
  vi.stubGlobal("fetch", fetcher);
  await createAccount({ ...values, role: "ADMIN" }, publication);
  const sent = JSON.parse(fetcher.mock.calls[1][1].body);
  expect(sent.variables.publication).toBe(publication);
  expect(sent.variables.terms).toBe(true);
  expect(sent.variables.role).toBeUndefined();
  expect(fetcher).toHaveBeenCalledTimes(2);
});
it("preserves the stale-policy issue as a request to renew the explicit choices", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValueOnce(response({ csrfToken: "csrf-check" }))
      .mockResolvedValueOnce(
        response({
          data: {
            register: {
              ok: false,
              errors: [
                {
                  code: "CONFLICT",
                  field: "legalPublicationId",
                  message: "Policies changed.",
                  params: { legalChanged: true },
                },
              ],
            },
          },
        }),
      ),
  );
  await expect(createAccount(values, publication)).rejects.toMatchObject({
    legalChanged: true,
    field: "legalPublicationId",
  });
});
it("treats an execution error after a registration POST as unconfirmed and never retries", async () => {
  const fetcher = vi
    .fn()
    .mockResolvedValueOnce(response({ csrfToken: "csrf-check" }))
    .mockResolvedValueOnce(
      response({
        data: { register: null },
        errors: [
          {
            message: "Unable to return the result.",
            extensions: { code: "SERVER_ERROR" },
          },
        ],
      }),
    );
  vi.stubGlobal("fetch", fetcher);
  await expect(createAccount(values, publication)).rejects.toMatchObject({
    uncertain: true,
  });
  expect(fetcher).toHaveBeenCalledTimes(2);
});
it("distinguishes a pre-execution schema failure from an uncertain registration", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValueOnce(response({ csrfToken: "csrf-check" }))
      .mockResolvedValueOnce(
        response({
          errors: [
            {
              message: "Missing argument.",
              extensions: { code: "VALIDATION_REQUIRED" },
            },
          ],
        }),
      ),
  );
  await expect(createAccount(values, publication)).rejects.toMatchObject({
    uncertain: false,
  });
});
it("shares concurrent CSRF initialization but fetches again for the next independent write", async () => {
  let release;
  const pending = new Promise((resolve) => (release = resolve));
  const fetcher = vi.fn((path) =>
    path === "/auth/csrf/" ? pending : Promise.resolve(response({ ok: true })),
  );
  vi.stubGlobal("fetch", fetcher);
  const first = sessionRequest("/graphql/", { query: "{me{id}}" }),
    second = sessionRequest("/graphql/", { query: "{publicConfig{version}}" });
  expect(fetcher).toHaveBeenCalledTimes(1);
  release(response({ csrfToken: "shared-token" }));
  await Promise.all([first, second]);
  expect(fetcher.mock.calls.filter(([p]) => p === "/auth/csrf/")).toHaveLength(
    1,
  );
  expect(
    fetcher.mock.calls
      .filter(([p]) => p === "/graphql/")
      .every(([, o]) => o.headers["X-CSRFToken"] === "shared-token"),
  ).toBe(true);
  await sessionRequest("/graphql/", { query: "mutation{logout{ok}}" });
  expect(fetcher.mock.calls.filter(([p]) => p === "/auth/csrf/")).toHaveLength(
    2,
  );
});
it("rejects malformed policy sections without exposing a JavaScript exception", () => {
  const doc = JSON.parse(
    readFileSync(resolve("../fuzcake-data/catalog/policies.json"), "utf8"),
  ).documents[0];
  expect(() =>
    validateDocument({ ...doc, digest: "a".repeat(64), sections: [null] }),
  ).toThrow("We couldn’t read this policy.");
});
it("does not replace an unreadable private receipt with the newest policies", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValue(
        response({
          account: { id: "9", displayName: "June Baker", role: "CUSTOMER" },
          acceptance: { acceptedAt: null },
        }),
      ),
  );
  await expect(readAcceptance()).rejects.toThrow("saved policy choices");
});
