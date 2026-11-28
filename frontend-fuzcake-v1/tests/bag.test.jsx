// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
import React from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import BagPage from "../src/bag/BagPage";
import { PurchaseControls } from "../src/bag/BagControls";
import { currentAccount } from "../src/api/accounts";
import { readBag, setBagLine } from "../src/api/bag";
import { SessionFailure } from "../src/api/session";
import { bagSnapshot } from "./bag-fixture";
vi.mock("../src/api/accounts", () => ({ currentAccount: vi.fn() }));
vi.mock("../src/api/bag", async (original) => ({
  ...(await original()),
  readBag: vi.fn(),
  setBagLine: vi.fn(),
}));
const product = {
  id: "p1",
  name: "Wizard Cookie",
  availability: "IN_STOCK",
  variants: [
    { id: "v1", name: "Standard" },
    { id: "v2", name: "Foil" },
  ],
};
beforeEach(() => {
  vi.resetAllMocks();
  localStorage.clear();
  sessionStorage.clear();
  window.matchMedia = () => ({ matches: false });
  currentAccount.mockResolvedValue({
    id: "1",
    displayName: "Rebecca Knight",
    role: "CUSTOMER",
  });
  readBag.mockResolvedValue(bagSnapshot());
  setBagLine.mockResolvedValue(bagSnapshot(2));
});
afterEach(cleanup);
it("gates guests before any protected cart read or mutation", async () => {
  currentAccount.mockResolvedValue(null);
  render(<BagPage />);
  expect(
    await screen.findByRole("heading", {
      name: "Your bag, wherever you return.",
    }),
  ).toBeTruthy();
  expect(readBag).not.toHaveBeenCalled();
  expect(setBagLine).not.toHaveBeenCalled();
  expect(screen.queryByText(/Your bag is empty/)).toBeNull();
  expect(
    screen
      .getByRole("link", { name: "Create an account" })
      .getAttribute("href"),
  ).toBe("/register");
});
it("adds the chosen option as an absolute quantity and confirms the saved bag without optimistic money", async () => {
  readBag
    .mockResolvedValueOnce(bagSnapshot())
    .mockResolvedValue(bagSnapshot(3));
  render(<PurchaseControls product={product} />);
  const quantity = await screen.findByRole("textbox", { name: "Quantity" });
  fireEvent.change(quantity, { target: { value: "2" } });
  fireEvent.click(screen.getByRole("button", { name: "Add to bag" }));
  await screen.findByText("Your bag has been updated.");
  expect(setBagLine).toHaveBeenCalledExactlyOnceWith(
    expect.objectContaining({
      context: expect.objectContaining({ ownerScope: "a".repeat(64) }),
    }),
    "v1",
    3,
  );
  expect(
    screen.getByText("3 of this option already in your bag."),
  ).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Foil" }));
  expect(
    screen.getByRole("button", { name: "Foil" }).getAttribute("aria-pressed"),
  ).toBe("true");
  const twoOptions = bagSnapshot(3);
  twoOptions.cart.lines.push({
    ...twoOptions.cart.lines[0],
    variantId: "v2",
    name: "Foil",
    quantity: 1,
  });
  readBag.mockResolvedValue(twoOptions);
  fireEvent.click(screen.getByRole("button", { name: "Add to bag" }));
  await waitFor(() =>
    expect(setBagLine).toHaveBeenLastCalledWith(expect.anything(), "v2", 1),
  );
  await screen.findByText("1 of this option already in your bag.");
});
it("updates and removes saved lines, renders actual totals, and never shows numeric stock", async () => {
  readBag
    .mockResolvedValueOnce(bagSnapshot())
    .mockResolvedValueOnce(bagSnapshot(2))
    .mockResolvedValueOnce(bagSnapshot(null));
  render(<BagPage />);
  const input = await screen.findByRole("textbox", {
    name: "Quantity for Wizard Cookie",
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Increase quantity for wizard cookie" }),
  );
  fireEvent.click(
    screen.getByRole("button", { name: "Decrease quantity for wizard cookie" }),
  );
  expect(input.value).toBe("1");
  expect(screen.queryByText(/Currently saved:/)).toBeNull();
  expect(setBagLine).not.toHaveBeenCalled();
  expect(screen.getByRole("heading", { name: "Bag estimate" })).toBeTruthy();
  fireEvent.change(input, { target: { value: "2" } });
  fireEvent.click(screen.getByRole("button", { name: "Update quantity" }));
  await screen.findByText("Your bag has been updated.");
  expect(setBagLine).toHaveBeenLastCalledWith(expect.anything(), "v1", 2);
  fireEvent.click(screen.getByRole("button", { name: "Remove item" }));
  expect(
    await screen.findByRole("heading", {
      name: "Make room for your next favourite.",
    }),
  ).toBeTruthy();
  expect(setBagLine).toHaveBeenLastCalledWith(expect.anything(), "v1", 0);
  expect(localStorage.length).toBe(0);
  expect(sessionStorage.length).toBe(0);
});
it("blocks every further write after response loss and recovers only by a shopper-requested read", async () => {
  const uncertain = new SessionFailure("Lost response", 0, true);
  setBagLine.mockRejectedValueOnce(uncertain);
  readBag
    .mockResolvedValueOnce(bagSnapshot())
    .mockResolvedValueOnce(bagSnapshot(2));
  render(<BagPage />);
  fireEvent.change(
    await screen.findByRole("textbox", { name: "Quantity for Wizard Cookie" }),
    { target: { value: "2" } },
  );
  fireEvent.click(screen.getByRole("button", { name: "Update quantity" }));
  await screen.findByText(/Your change may already be saved/);
  expect(screen.getByRole("button", { name: "Remove item" }).disabled).toBe(
    true,
  );
  expect(setBagLine).toHaveBeenCalledTimes(1);
  expect(readBag).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByRole("button", { name: "Check my bag" }));
  await screen.findByText("2 in your bag");
  expect(readBag).toHaveBeenCalledTimes(2);
  expect(setBagLine).toHaveBeenCalledTimes(1);
});
it("keeps a confirmed write locked if its verification read fails", async () => {
  readBag
    .mockResolvedValueOnce(bagSnapshot())
    .mockRejectedValueOnce(new SessionFailure("Read unavailable"));
  render(<PurchaseControls product={product} />);
  fireEvent.click(await screen.findByRole("button", { name: "Add to bag" }));
  await screen.findByText(/Your change may already be saved/);
  expect(screen.getByRole("button", { name: "Add to bag" }).disabled).toBe(
    true,
  );
  expect(setBagLine).toHaveBeenCalledTimes(1);
});
it("discards old account contents and requires an explicit load when a write detects another owner", async () => {
  const error = new SessionFailure("Your account changed");
  error.accountChanged = true;
  setBagLine.mockRejectedValueOnce(error);
  render(<BagPage />);
  fireEvent.click(await screen.findByRole("button", { name: "Remove item" }));
  const load = await screen.findByRole("button", {
    name: "Load current account",
  });
  expect(screen.queryByText("Wizard Cookie")).toBeNull();
  const other = bagSnapshot(null, "b".repeat(64));
  other.context.displayName = "Alex Bennett";
  currentAccount.mockResolvedValue({ id: "2" });
  readBag.mockResolvedValue(other);
  fireEvent.click(load);
  await screen.findByText("Alex Bennett");
  expect(setBagLine).toHaveBeenCalledTimes(1);
});
it("focus checks identity without overwriting an unfinished quantity; a changed identity clears private content", async () => {
  render(<BagPage />);
  const input = await screen.findByRole("textbox", {
    name: "Quantity for Wizard Cookie",
  });
  fireEvent.change(input, { target: { value: "3" } });
  fireEvent(window, new Event("focus"));
  await waitFor(() => expect(currentAccount).toHaveBeenCalledTimes(2));
  expect(input.value).toBe("3");
  expect(readBag).toHaveBeenCalledTimes(1);
  currentAccount.mockResolvedValue({ id: "2" });
  fireEvent(window, new Event("focus"));
  await screen.findByRole("button", { name: "Load current account" });
  expect(screen.queryByText("Wizard Cookie")).toBeNull();
});
it("allows removal and reduction of blocked items while preventing an increase; pending orders disable all edits", async () => {
  const value = bagSnapshot(2);
  value.cart.lines[0].localPurchaseAllowed = false;
  readBag.mockResolvedValue(value);
  const view = render(<BagPage />);
  const input = await screen.findByRole("textbox", {
    name: "Quantity for Wizard Cookie",
  });
  fireEvent.change(input, { target: { value: "3" } });
  expect(screen.getByRole("button", { name: "Update quantity" }).disabled).toBe(
    true,
  );
  fireEvent.change(input, { target: { value: "1" } });
  expect(screen.getByRole("button", { name: "Update quantity" }).disabled).toBe(
    false,
  );
  expect(screen.getByRole("button", { name: "Remove item" }).disabled).toBe(
    false,
  );
  view.unmount();
  value.context.writesBlocked = true;
  render(<BagPage />);
  expect(
    (await screen.findByRole("button", { name: "Remove item" })).disabled,
  ).toBe(true);
  expect(screen.getByText(/An order is still being checked/)).toBeTruthy();
});
it("keeps read errors distinct from empty bags and does not mount order or payment actions", async () => {
  readBag.mockRejectedValueOnce(
    new SessionFailure("Please check again later."),
  );
  render(<BagPage />);
  await screen.findByRole("heading", { name: "Your bag couldn’t be loaded." });
  expect(screen.queryByText(/Your bag is empty/)).toBeNull();
  expect(
    screen.queryByRole("button", { name: /place order|pay|checkout/i }),
  ).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  await screen.findByText("Wizard Cookie");
});
