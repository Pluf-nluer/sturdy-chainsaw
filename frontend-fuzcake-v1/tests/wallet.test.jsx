// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
import React from "react";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import WalletApp from "../src/wallet/WalletApp";
import * as api from "../src/api/wallet";
vi.mock("../src/api/wallet", () => ({
  readWallet: vi.fn(),
  readSources: vi.fn(),
  changeTopup: vi.fn(),
  readTopup: vi.fn(),
  signIn: vi.fn(),
  signOut: vi.fn(),
}));
const brands = JSON.parse(
  readFileSync(resolve("../fuzcake-data/catalog/brands.json"), "utf8"),
).brands.map((b) => ({ ...b, displayFont: b.display_font }));
const choices = brands
  .filter((b) => ["bank", "external-wallet"].includes(b.kind))
  .map((brand, index) => ({
    id: brand.id + "-source",
    kind: brand.kind === "bank" ? "bank-card" : "wallet",
    brandId: brand.id,
    brand,
    holder: "John Atkinson",
    ending: String(4821 + index),
    name: brand.name,
    simulated: true,
  }));
const wallet = {
  ownerScope: "a".repeat(64),
  holder: "John Atkinson",
  balance: "10000000",
  availableBalance: "8750000",
  heldBalance: "1250000",
  currency: "VND",
  testCredit: true,
  topupEnabled: true,
  maxTopupAmount: "50000000",
  pendingTopup: null,
  transactions: [],
  nextBefore: null,
};
const draft = {
  reference: "c8a682c0-669e-46e1-80f3-b2d3725feb51",
  state: "DRAFT",
  amount: "500000",
  currency: "VND",
  source: choices[0],
  simulated: true,
  createdAt: "2026-11-22T01:00:00Z",
  completedAt: null,
  balanceAfter: null,
};
const complete = {
  ...draft,
  state: "COMPLETED",
  balanceAfter: "10500000",
  completedAt: "2026-11-22T01:05:00Z",
};
const completedWallet = {
  ...wallet,
  balance: "10500000",
  availableBalance: "9250000",
  transactions: [
    {
      reference: "topup:" + draft.reference,
      amount: draft.amount,
    currency:"VND",
      createdAt: complete.completedAt,
      kind: "TOPUP",
      topup: complete,
    },
  ],
};
beforeEach(() => {
  window.scrollTo = vi.fn();
  vi.clearAllMocks();
  api.readWallet.mockResolvedValue(wallet);
  api.readSources.mockResolvedValue(choices);
});
afterEach(cleanup);
async function amountStep() {
  render(<WalletApp />);
  fireEvent.click(await screen.findByRole("button", { name: "Top up" }));
  fireEvent.change(screen.getByLabelText("Top-up amount in VND"), {
    target: { value: "500000" },
  });
}
async function sourceStep() {
  await amountStep();
  fireEvent.click(screen.getByRole("button", { name: "Choose source" }));
  await screen.findByRole("button", {
    name: "Select Treasurarity Bank, ending 4821",
  });
}
it("requires a meaningful whole amount and preserves it while switching source types", async () => {
  await amountStep();
  fireEvent.change(screen.getByLabelText("Top-up amount in VND"), {
    target: { value: "0" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Choose source" }));
  await screen.findByRole("alert");
  expect(api.readSources).not.toHaveBeenCalled();
  fireEvent.change(screen.getByLabelText("Top-up amount in VND"), {
    target: { value: "500000" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Choose source" }));
  await screen.findByRole("button", {
    name: "Select Treasurarity Bank, ending 4821",
  });
  fireEvent.click(screen.getByRole("button", { name: "Another wallet" }));
  expect(
    screen.getByRole("button", { name: /Select QuantumGem/ }),
  ).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Change amount" }));
  expect(screen.getByLabelText("Top-up amount in VND").value).toBe("500000");
  expect(api.changeTopup).not.toHaveBeenCalled();
});
it("persists a review before explicit confirmation and shows the server receipt", async () => {
  api.changeTopup
    .mockResolvedValueOnce({
      topup: draft,
      wallet: { ...wallet, pendingTopup: draft },
    })
    .mockResolvedValueOnce({ topup: complete, wallet: completedWallet });
  await sourceStep();
  fireEvent.click(
    screen.getByRole("button", {
      name: "Select Treasurarity Bank, ending 4821",
    }),
  );
  fireEvent.click(screen.getByRole("button", { name: "Review top-up" }));
  const confirm = await screen.findByRole("button", {
    name: "Confirm simulated top-up",
  });
  expect(api.changeTopup.mock.calls[0][0].amount).toBe("500000");
  expect(api.changeTopup).toHaveBeenCalledTimes(1);
  fireEvent.click(confirm);
  fireEvent.click(confirm);
  await screen.findByRole("heading", { name: /added\./, level: 2 });
  expect(api.changeTopup).toHaveBeenCalledTimes(2);
  expect(api.changeTopup.mock.calls[1]).toEqual([
    { action: "confirm", walletScope: wallet.ownerScope },
    draft.reference,
  ]);
  expect(screen.getByText(draft.reference)).toBeTruthy();
  expect(screen.getByText(/No real money was charged/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Back to wallet" }));
  expect(
    await screen.findByRole("button", { name: "View receipt" }),
  ).toBeTruthy();
});
it("recovers an existing draft on reload without submitting any confirmation", async () => {
  api.readWallet.mockResolvedValue({ ...wallet, pendingTopup: draft });
  render(<WalletApp />);
  await screen.findByRole("button", { name: "Confirm simulated top-up" });
  expect(api.changeTopup).not.toHaveBeenCalled();
  expect(api.readSources).not.toHaveBeenCalled();
});
it("checks an uncertain confirmation without retrying it or creating a new request", async () => {
  api.readWallet.mockResolvedValue({ ...wallet, pendingTopup: draft });
  api.changeTopup.mockRejectedValue(
    Object.assign(new Error("The response was interrupted."), {
      uncertain: true,
    }),
  );
  api.readTopup.mockResolvedValue({ topup: complete, wallet: completedWallet });
  render(<WalletApp />);
  fireEvent.click(
    await screen.findByRole("button", { name: "Confirm simulated top-up" }),
  );
  fireEvent.click(
    await screen.findByRole("button", { name: "Check top-up status" }),
  );
  await screen.findByRole("heading", { name: /added\./, level: 2 });
  expect(api.changeTopup).toHaveBeenCalledTimes(1);
  expect(api.readTopup).toHaveBeenCalledWith(draft.reference);
});
it("cancels the prepared request before returning to edit, keeping the amount", async () => {
  api.readWallet.mockResolvedValue({ ...wallet, pendingTopup: draft });
  api.changeTopup.mockResolvedValue({
    topup: { ...draft, state: "CANCELLED" },
    wallet,
  });
  render(<WalletApp />);
  fireEvent.click(
    await screen.findByRole("button", { name: "Change details" }),
  );
  expect((await screen.findByLabelText("Top-up amount in VND")).value).toBe(
    draft.amount,
  );
  expect(api.changeTopup).toHaveBeenCalledWith(
    { action: "cancel", walletScope: wallet.ownerScope },
    draft.reference,
  );
});
it("keeps review available for cancellation when deposits are disabled", async () => {
  api.readWallet.mockResolvedValue({
    ...wallet,
    topupEnabled: false,
    pendingTopup: draft,
  });
  render(<WalletApp />);
  const confirm = await screen.findByRole("button", {
    name: "Confirm simulated top-up",
  });
  expect(confirm.disabled).toBe(true);
  expect(screen.getByRole("button", { name: "Cancel top-up" }).disabled).toBe(
    false,
  );
});
it("clears private receipt and source state when the session expires", async () => {
  api.readWallet.mockResolvedValue({ ...wallet, pendingTopup: draft });
  api.changeTopup.mockRejectedValue(
    Object.assign(new Error("Sign in to continue."), { status: 401 }),
  );
  render(<WalletApp />);
  fireEvent.click(
    await screen.findByRole("button", { name: "Confirm simulated top-up" }),
  );
  await screen.findByRole("button", { name: "Sign in" });
  expect(screen.queryByText("Treasurarity Bank")).toBeNull();
  expect(screen.queryByLabelText("Your credit balance")).toBeNull();
});
it("shows the guest sign-in form without loading sources", async () => {
  api.readWallet.mockRejectedValue(
    Object.assign(new Error("Sign in"), { status: 401 }),
  );
  render(<WalletApp />);
  await screen.findByRole("button", { name: "Sign in" });
  expect(api.readSources).not.toHaveBeenCalled();
  expect(screen.getByLabelText("Password").type).toBe("password");
});

it("does not mix another account’s wallet into paginated history", async () => {
  const own = {
    ...wallet,
    nextBefore: 10,
    transactions: [
      {
        reference: "private-a",
        amount: "500000",
        currency:"VND",
        createdAt: complete.completedAt,
        kind: "TOPUP",
        topup: {
          ...complete,
          source: { ...complete.source, name: "Private first source" },
        },
      },
    ],
  };
  api.readWallet.mockResolvedValueOnce(own).mockResolvedValue({
    ...wallet,
    ownerScope: "b".repeat(64),
    holder: "Alex Bennett",
  });
  render(<WalletApp />);
  fireEvent.click(
    await screen.findByRole("button", { name: "Load older activity" }),
  );
  await screen.findByText("Alex Bennett", {selector:".wallet-owner strong"});
  expect(screen.queryByText("Private first source")).toBeNull();
  expect(screen.queryByText("John Atkinson")).toBeNull();
});
it("refreshes the account after rejecting a stale wallet-bound confirmation", async () => {
  api.readWallet
    .mockResolvedValueOnce({ ...wallet, pendingTopup: draft })
    .mockResolvedValue({
      ...wallet,
      ownerScope: "b".repeat(64),
      holder: "Alex Bennett",
    });
  api.changeTopup.mockRejectedValue(
    Object.assign(new Error("Your account changed."), {
      status: 409,
      walletChanged: true,
    }),
  );
  render(<WalletApp />);
  fireEvent.click(
    await screen.findByRole("button", { name: "Confirm simulated top-up" }),
  );
  await screen.findByText("Alex Bennett", {selector:".wallet-owner strong"});
  expect(screen.queryByText("Treasurarity Bank")).toBeNull();
  expect(
    screen.queryByRole("button", { name: "Check top-up status" }),
  ).toBeNull();
});
