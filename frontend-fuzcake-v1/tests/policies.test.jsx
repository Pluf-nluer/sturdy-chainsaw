// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
import React from "react";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  render,
  screen,
  fireEvent,
  cleanup,
  waitFor,
} from "@testing-library/react";
import PolicyPage from "../src/policies/PolicyPage";
import AccountPage from "../src/accounts/AccountPage";
import * as policies from "../src/api/policies";
import * as accounts from "../src/api/accounts";
vi.mock("../src/api/policies", () => ({
  readPolicies: vi.fn(),
  readPolicy: vi.fn(),
  readAcceptance: vi.fn(),
}));
vi.mock("../src/api/accounts", () => ({
  createAccount: vi.fn(),
  currentAccount: vi.fn(),
  loginAccount: vi.fn(),
  logoutAccount: vi.fn(),
  registrationRules: vi.fn(),
}));
const documents = JSON.parse(
  readFileSync(resolve("../fuzcake-data/catalog/policies.json"), "utf8"),
).documents.map((d) => ({
  ...d,
  digest: "a".repeat(64),
  publishedAt: "2026-11-22T00:00:00Z",
  url: `/policies/${d.slug}/${d.version}`,
}));
const collection = {
  id: "d547f37a-6c13-4568-a6fd-1c5a2141ebd0",
  documents,
  platformName: "Fuzzy Pancake",
};
const user = {
  id: "9",
  displayName: "June Baker",
  role: "CUSTOMER",
  username: "june_baker",
};
const receipt = {
  publicationId: collection.id,
  acceptedAt: "2026-11-22T07:00:00Z",
  documents: documents.filter((d) => ["terms", "privacy"].includes(d.slug)),
};
const rules = {
  displayName: { minLength: 1, maxLength: 100 },
  username: { minLength: 3, maxLength: 30 },
  password: { minLength: 12, maxLength: 128 },
  usernameGuidance: "Use English letters, numbers or underscores.",
  registration: {
    emailEnabled: true,
    phoneEnabled: true,
    phoneRequired: false,
    emailVerificationRequired: false,
    phoneVerificationRequired: false,
  },
};
beforeEach(() => {
  vi.clearAllMocks();
  accounts.currentAccount.mockResolvedValue(null);
  accounts.registrationRules.mockResolvedValue(rules);
  policies.readPolicies.mockResolvedValue(collection);
  policies.readPolicy.mockResolvedValue(documents[0]);
  policies.readAcceptance.mockResolvedValue({
    account: user,
    acceptance: receipt,
  });
  window.scrollTo = vi.fn();
  window.matchMedia = () => ({ matches: false });
});
afterEach(cleanup);
async function fill() {
  render(<AccountPage mode="register" />);
  await screen.findByRole("button", { name: "Create Customer account" });
  fireEvent.change(screen.getByLabelText("Display name"), {
    target: { value: "June Baker" },
  });
  fireEvent.change(screen.getByLabelText("Username"), {
    target: { value: "june_baker" },
  });
  fireEvent.change(screen.getByLabelText("Email address"), {
    target: { value: "june.baker@fuzcake.set" },
  });
  fireEvent.change(screen.getByLabelText("Password", { exact: true }), {
    target: { value: "Registration-password-537!" },
  });
}
const consent = () => {
  for (const checkbox of screen.getAllByRole("checkbox"))
    fireEvent.click(checkbox);
};
it("shows all eight public policies with exact version links without account writes", async () => {
  render(<PolicyPage />);
  await screen.findByRole("heading", { name: /Clear words/ });
  const cards = document.querySelectorAll(".policy-library-card");
  expect(cards.length).toBe(8);
  for (const d of documents)
    expect([...cards].some((card) => card.getAttribute("href") === d.url)).toBe(
      true,
    );
  expect(accounts.createAccount).not.toHaveBeenCalled();
  expect(policies.readAcceptance).not.toHaveBeenCalled();
});
it("reads archived text even when the current library is unavailable", async () => {
  policies.readPolicies.mockRejectedValue(new Error("Unavailable"));
  render(<PolicyPage slug="terms" version={documents[0].version} />);
  await screen.findByRole("heading", { name: "Terms of service", level: 1 });
  expect(screen.getByText(documents[0].sections[0].paragraphs[0])).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Hide contents" }));
  expect(
    document.getElementById("policy-toc").getAttribute("aria-hidden"),
  ).toBe("true");
  fireEvent.click(screen.getByRole("button", { name: "Show contents" }));
  expect(
    document.getElementById("policy-toc").getAttribute("aria-hidden"),
  ).toBe("false");
});
it("distinguishes an earlier version and links to the current text", async () => {
  policies.readPolicy.mockResolvedValue({
    ...documents[0],
    version: "older-v1",
  });
  render(<PolicyPage slug="terms" version="older-v1" />);
  await screen.findByText("You’re reading an earlier published version.");
  expect(
    screen
      .getByRole("link", { name: "Read the current version" })
      .getAttribute("href"),
  ).toBe(documents[0].url);
});
it("does not silently substitute current text for a missing document", async () => {
  policies.readPolicy.mockRejectedValue(new Error("Not found"));
  render(<PolicyPage slug="terms" version="missing" />);
  await screen.findByRole("alert");
  expect(screen.queryByText(documents[0].sections[0].paragraphs[0])).toBeNull();
});
it("keeps both choices unchecked and rejects submission until they are explicit", async () => {
  await fill();
  expect(screen.getAllByRole("checkbox").every((c) => !c.checked)).toBe(true);
  fireEvent.click(
    screen.getByRole("button", { name: "Create Customer account" }),
  );
  await screen.findByRole("alert");
  expect(accounts.createAccount).not.toHaveBeenCalled();
  const link = screen.getByRole("link", {
    name: /Terms of service.*opens in a new tab/,
  });
  expect(link.target).toBe("_blank");
  expect(screen.getAllByRole("checkbox").every((c) => !c.checked)).toBe(true);
});
it("sends the publication read with the form and does not auto-login after registration", async () => {
  accounts.createAccount.mockResolvedValue(user);
  await fill();
  consent();
  fireEvent.click(
    screen.getByRole("button", { name: "Create Customer account" }),
  );
  await screen.findByRole("heading", { name: "Welcome, June Baker." });
  expect(accounts.createAccount.mock.calls[0][1]).toBe(collection.id);
  expect(accounts.createAccount.mock.calls[0][0].terms).toBe(true);
  expect(accounts.loginAccount).not.toHaveBeenCalled();
  expect(screen.queryByLabelText("Password", { exact: true })).toBeNull();
});
it("refreshes changed policies, preserves typed details and clears both choices", async () => {
  accounts.createAccount.mockRejectedValue(
    Object.assign(new Error("Changed"), { legalChanged: true }),
  );
  await fill();
  consent();
  const next = {
    ...collection,
    id: "f9612066-e845-4ca5-85d8-48956ce18aa6",
    documents: documents.map((d) => ({
      ...d,
      version: "new-v2",
      url: `/policies/${d.slug}/new-v2`,
    })),
  };
  policies.readPolicies.mockResolvedValue(next);
  fireEvent.click(
    screen.getByRole("button", { name: "Create Customer account" }),
  );
  await screen.findByText(/The policies have changed/);
  expect(screen.getByLabelText("Username").value).toBe("june_baker");
  expect(screen.getByLabelText("Password", { exact: true }).value).toBe(
    "Registration-password-537!",
  );
  expect(screen.getAllByRole("checkbox").every((c) => !c.checked)).toBe(true);
  expect(
    screen
      .getByRole("link", { name: /Terms of service.*opens/ })
      .getAttribute("href"),
  ).toBe("/policies/terms/new-v2");
  expect(accounts.createAccount).toHaveBeenCalledTimes(1);
});
it("offers a sign-in check after a lost registration response without sending another create", async () => {
  accounts.createAccount.mockRejectedValue(
    Object.assign(new Error("No confirmed result"), { uncertain: true }),
  );
  accounts.loginAccount.mockResolvedValue(user);
  await fill();
  consent();
  fireEvent.click(
    screen.getByRole("button", { name: "Create Customer account" }),
  );
  fireEvent.click(
    await screen.findByRole("button", { name: "Check by signing in" }),
  );
  await screen.findByRole("heading", { name: "Hello, June Baker." });
  expect(accounts.createAccount).toHaveBeenCalledTimes(1);
  expect(accounts.loginAccount).toHaveBeenCalledWith(
    "june_baker",
    "Registration-password-537!",
  );
});
it("keeps a legacy account distinct from one with a saved policy record", async () => {
  accounts.currentAccount.mockResolvedValue(user);
  policies.readAcceptance.mockResolvedValue({
    account: user,
    acceptance: null,
  });
  render(<AccountPage />);
  await screen.findByRole("heading", { name: "Hello, June Baker." });
  expect(screen.getByText(/no versioned registration acceptance/)).toBeTruthy();
  expect(screen.queryByRole("link", { name: /Version 2026/ })).toBeNull();
});
it("uses the exact private registration text across a different current collection", async () => {
  policies.readAcceptance.mockResolvedValue({
    account: user,
    acceptance: receipt,
  });
  render(<PolicyPage accepted slug="terms" />);
  await screen.findByRole("heading", { name: "Terms of service", level: 1 });
  expect(screen.getByText(/text recorded with your registration/)).toBeTruthy();
  expect(policies.readPolicies).not.toHaveBeenCalled();
});
it("gates personal policy history for guests without displaying another account’s text", async () => {
  policies.readAcceptance.mockRejectedValue(
    Object.assign(new Error("Sign in"), { status: 401 }),
  );
  render(<PolicyPage accepted slug="terms" />);
  await screen.findByRole("heading", {
    name: "Sign in to view your saved choices.",
  });
  expect(screen.queryByText(documents[0].sections[0].paragraphs[0])).toBeNull();
});
