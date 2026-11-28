// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
import React from "react";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, beforeEach, describe, it, expect, vi } from "vitest";
import {
  render,
  screen,
  fireEvent,
  waitFor,
  cleanup,
  act,
} from "@testing-library/react";
import App from "../src/App";
import { readBrands } from "../src/api/brands";
vi.mock("../src/api/brands", () => ({ readBrands: vi.fn() }));
const brands = JSON.parse(
  readFileSync(
    resolve(process.cwd(), "../fuzcake-data/catalog/brands.json"),
    "utf8",
  ),
).brands.map((brand) => ({ ...brand, displayFont: brand.display_font }));
beforeEach(() => {
  readBrands.mockReset().mockResolvedValue(brands);
  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    value: () => ({ matches: false }),
  });
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function () {
    this.open = false;
  };
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});
const loaded = () =>
  screen.findByRole("button", { name: "About Treasurarity Bank" });
describe("brand collection interactions", () => {
  it("filters all identities by category and searches their actual descriptions", async () => {
    render(<App />);
    await loaded();
    expect(screen.getAllByRole("article").length).toBe(11);
    fireEvent.click(screen.getByRole("button", { name: /Wallets/ }));
    expect(screen.getAllByRole("article").length).toBe(5);
    fireEvent.click(screen.getByRole("button", { name: /Delivery/ }));
    expect(screen.getAllByRole("article").length).toBe(3);
    fireEvent.click(screen.getByRole("button", { name: /All identities/ }));
    fireEvent.change(screen.getByRole("searchbox"), {
      target: { value: "well-stocked pantry" },
    });
    expect(screen.getAllByRole("article").length).toBe(1);
    expect(
      screen.getByRole("button", { name: "About United Pantry Bank" }),
    ).toBeTruthy();
  });
  it("explains empty results and restores the full collection without keeping search history", async () => {
    render(<App />);
    await loaded();
    fireEvent.change(screen.getByRole("searchbox"), {
      target: { value: "no matching identity" },
    });
    expect(screen.getByText("No brands found.")).toBeTruthy();
    fireEvent.click(
      screen.getByRole("button", { name: "Show all identities" }),
    );
    expect(screen.getAllByRole("article").length).toBe(11);
    expect(screen.getByRole("searchbox").value).toBe("");
    expect(document.activeElement).toBe(screen.getByRole("searchbox"));
  });
  it("opens the full brand introduction as text and restores the triggering focus after closing", async () => {
    render(<App />);
    const button = await loaded();
    button.focus();
    fireEvent.click(button);
    const dialog = screen.getByRole("dialog", { name: "Treasurarity Bank" });
    expect(dialog.textContent).toContain(
      brands.find((b) => b.id === "treasurarity-bank").description,
    );
    expect(document.body.style.overflow).toBe("hidden");
    vi.useFakeTimers();
    fireEvent.click(screen.getByRole("button", { name: "Close details" }));
    expect(screen.getByRole("dialog")).toBeTruthy();
    act(() => vi.advanceTimersByTime(200));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(button);
    expect(document.body.style.overflow).toBe("");
  });
  it("makes license details expandable and preserves their explicit accessibility state", async () => {
    render(<App />);
    await loaded();
    fireEvent.click(screen.getByRole("button", { name: "About this world" }));
    const button = screen.getByRole("button", {
      name: "Design credits and licenses",
    });
    expect(button.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(button);
    expect(button.getAttribute("aria-expanded")).toBe("true");
    expect(
      screen
        .getByRole("link", { name: "Cormorant Garamond" })
        .getAttribute("href"),
    ).toContain("/licenses/fonts/cormorantgaramond/");
  });
  it("retains search and existing cards during refresh and ignores a disposed request", async () => {
    let finish;
    render(<App />);
    await loaded();
    fireEvent.change(screen.getByRole("searchbox"), {
      target: { value: "Treasurarity" },
    });
    readBrands.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          finish = resolve;
        }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Refresh collection" }));
    expect(screen.getAllByRole("article").length).toBe(1);
    expect(screen.getByRole("searchbox").value).toBe("Treasurarity");
    expect(screen.getByText("Refreshing the collection…")).toBeTruthy();
    await act(async () => finish(brands));
    expect(screen.getByRole("searchbox").value).toBe("Treasurarity");
    const signal = readBrands.mock.calls.at(-1)[0].signal;
    cleanup();
    expect(signal.aborted).toBe(true);
  });
  it("removes stale identities when the backend disables the collection", async () => {
    render(<App />);
    await loaded();
    readBrands.mockRejectedValueOnce(
      Object.assign(
        new Error("The Fuzcake collection is not available here."),
        { status: 404 },
      ),
    );
    fireEvent.click(screen.getByRole("button", { name: "Refresh collection" }));
    await screen.findByRole("alert");
    expect(screen.queryAllByRole("article").length).toBe(0);
  });
  it("closes a stale brand dialog when a pending refresh disables the collection", async () => {
    let reject;
    render(<App />);
    await loaded();
    readBrands.mockImplementationOnce(
      () =>
        new Promise((resolve, rejectRequest) => {
          reject = rejectRequest;
        }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Refresh collection" }));
    fireEvent.click(
      screen.getByRole("button", { name: "About Treasurarity Bank" }),
    );
    expect(screen.getByRole("dialog")).toBeTruthy();
    await act(async () =>
      reject(
        Object.assign(
          new Error("The Fuzcake collection is not available here."),
          { status: 404 },
        ),
      ),
    );
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.queryAllByRole("article").length).toBe(0);
    expect(document.activeElement).toBe(screen.getByRole("searchbox"));
    expect(document.body.style.overflow).toBe("");
  });
  it("shows a retryable failure and recovers using the API without a fixture fallback", async () => {
    readBrands.mockRejectedValueOnce(
      new Error("The collection is temporarily unavailable. Please try again."),
    );
    render(<App />);
    await screen.findByRole("alert");
    expect(screen.queryAllByRole("article").length).toBe(0);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await loaded();
    expect(screen.getAllByRole("article").length).toBe(11);
  });
});
