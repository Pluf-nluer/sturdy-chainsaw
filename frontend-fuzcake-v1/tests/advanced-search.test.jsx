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
import Shop from "../src/shop/Shop";
import * as api from "../src/api/catalog";
import { emptyFilters, validateFilters } from "../src/shop/searchOptions";
vi.mock("../src/api/catalog", async (original) => ({
  ...(await original()),
  browseSettings: vi.fn(),
  categories: vi.fn(),
  products: vi.fn(),
  stores: vi.fn(),
  catalogCurrency: vi.fn(),
  storeCountries: vi.fn(),
}));
const settings = {
  defaultPageSize: 2,
  maxPageSize: 3,
  searchMaxLength: 200,
  priceDigits: 18,
  priceDecimals: 6,
};
const product = {
  id: "p1",
  name: "Wizard Cookie",
  slug: "wizard-cookie",
  category: null,
  media: [],
  priceFrom: { amount: "100", currency: "VND" },
  priceTo: null,
  availability: "IN_STOCK",
  variants: [],
  store: null,
};
const page = { rows: [product], end: "native-cursor", hasNext: true, total: 5 };
beforeEach(() => {
  vi.resetAllMocks();
  localStorage.clear();
  window.history.replaceState(null, "", "/shop");
  window.matchMedia = () => ({ matches: false });
  api.browseSettings.mockResolvedValue(settings);
  api.categories.mockResolvedValue({ rows: [], end: null, hasNext: false });
  api.products.mockResolvedValue(page);
  api.catalogCurrency.mockResolvedValue("VND");
  api.storeCountries.mockResolvedValue(["US", "VN"]);
  api.stores.mockResolvedValue({
    rows: [
      {
        id: "1",
        name: "Orchard Studio",
        slug: "orchard",
        description: "A careful collection.",
        sellerDisplayName: "Rebecca Knight",
        country: "VN",
      },
    ],
    end: "signed-directory-cursor",
    hasNext: true,
    total: 3,
  });
});
afterEach(cleanup);
async function openFilters() {
  fireEvent.click(
    await screen.findByRole("button", { name: "Advanced filters" }),
  );
}
it("applies combined product filters explicitly, resets cursors and keeps the criteria in links", async () => {
  render(<Shop />);
  await screen.findByText("Wizard Cookie");
  fireEvent.click(screen.getAllByRole("button", { name: "Next results" })[0]);
  await waitFor(() =>
    expect(api.products).toHaveBeenLastCalledWith(
      expect.objectContaining({ after: "native-cursor" }),
    ),
  );
  await openFilters();
  const input = await screen.findByLabelText("Minimum starting price");
  await waitFor(() => expect(input.disabled).toBe(false));
  const calls = api.products.mock.calls.length;
  fireEvent.change(input, { target: { value: "100" } });
  fireEvent.change(screen.getByLabelText("Maximum starting price"), {
    target: { value: "200" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "In stock", exact: true }),
  );
  expect(api.products).toHaveBeenCalledTimes(calls);
  fireEvent.click(screen.getByRole("button", { name: "Apply filters" }));
  await waitFor(() =>
    expect(api.products).toHaveBeenLastCalledWith(
      expect.objectContaining({
        minimumPrice: "100",
        maximumPrice: "200",
        stock: "IN_STOCK",
        after: null,
      }),
    ),
  );
  expect(new URLSearchParams(window.location.search).get("min")).toBe("100");
  const link = screen
    .getByRole("link", { name: "Wizard Cookie" })
    .getAttribute("href");
  expect(
    new URLSearchParams(new URL(link, "http://localhost").search).get("back"),
  ).toContain("stock=IN_STOCK");
  expect(localStorage.length).toBe(0);
});
it("rejects reversed or unsupported price input without replacing current results", async () => {
  render(<Shop />);
  await screen.findByText("Wizard Cookie");
  await openFilters();
  await waitFor(() =>
    expect(screen.getByLabelText("Minimum starting price").disabled).toBe(
      false,
    ),
  );
  fireEvent.change(screen.getByLabelText("Minimum starting price"), {
    target: { value: "200" },
  });
  fireEvent.change(screen.getByLabelText("Maximum starting price"), {
    target: { value: "100" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Apply filters" }));
  expect(
    await screen.findByText(
      "The maximum price must be at least the minimum price.",
    ),
  ).toBeTruthy();
  expect(api.products).toHaveBeenCalledTimes(1);
  expect(screen.getByText("Wizard Cookie")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Reset fields" }));
  expect(screen.getByLabelText("Minimum starting price").value).toBe("");
  expect(api.products).toHaveBeenCalledTimes(1);
});
it("filters stores by public seller and location with real totals and sortable keysets", async () => {
  window.history.replaceState(null, "", "/stores");
  render(<Shop mode="stores" />);
  await screen.findByRole("heading", { name: "Orchard Studio" });
  await openFilters();
  fireEvent.change(screen.getByLabelText("Seller display name"), {
    target: { value: "Rebecca" },
  });
  fireEvent.click(
    await screen.findByRole("button", { name: "Vietnam", exact: true }),
  );
  fireEvent.click(screen.getByRole("button", { name: "Apply filters" }));
  await waitFor(() =>
    expect(api.stores).toHaveBeenLastCalledWith(
      expect.objectContaining({
        seller: "Rebecca",
        country: "VN",
        after: null,
        order: "DIRECTORY",
      }),
    ),
  );
  expect(screen.getByText("3 results")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Sort results" }));
  fireEvent.click(screen.getByRole("button", { name: "Store name, Z to A" }));
  await waitFor(() =>
    expect(api.stores).toHaveBeenLastCalledWith(
      expect.objectContaining({ order: "NAME_DESC", country: "VN" }),
    ),
  );
});
it("restores URL filters without broadening invalid criteria silently", async () => {
  window.history.replaceState(
    null,
    "",
    "/shop?q=Wizard&min=10&max=20&stock=IN_STOCK&order=PRICE_ASC",
  );
  const view = render(<Shop />);
  await screen.findByText("Wizard Cookie");
  expect(api.products).toHaveBeenCalledWith(
    expect.objectContaining({
      search: "Wizard",
      minimumPrice: "10",
      maximumPrice: "20",
      stock: "IN_STOCK",
      order: "PRICE_ASC",
    }),
  );
  view.unmount();
  api.products.mockClear();
  window.history.replaceState(null, "", "/shop?min=wrong");
  render(<Shop />);
  await screen.findByText("Enter a price using digits and a decimal point.");
  expect(api.products).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Clear all" }));
  await screen.findByText("Wizard Cookie");
});
it("can restart a failed later page while keeping the applied search", async () => {
  api.products
    .mockResolvedValueOnce(page)
    .mockRejectedValueOnce(new Error("These results need a fresh start."))
    .mockResolvedValue(page);
  window.history.replaceState(null, "", "/shop?q=Wizard");
  render(<Shop />);
  await screen.findByText("Wizard Cookie");
  fireEvent.click(screen.getAllByRole("button", { name: "Next results" })[0]);
  fireEvent.click(
    await screen.findByRole("button", { name: "Start from first page" }),
  );
  await screen.findByText("Wizard Cookie");
  expect(api.products).toHaveBeenLastCalledWith(
    expect.objectContaining({ search: "Wizard", after: null }),
  );
});
it("keeps other filters usable without assuming a currency and retries only option reads", async () => {
  api.catalogCurrency
    .mockRejectedValueOnce(new Error("Private upstream error"))
    .mockResolvedValue(null);
  render(<Shop />);
  await screen.findByText("Wizard Cookie");
  await openFilters();
  fireEvent.click(
    await screen.findByRole("button", { name: "Retry filter options" }),
  );
  await screen.findByText(/Price filters are unavailable until/);
  expect(screen.getByLabelText("Minimum starting price").disabled).toBe(true);
  fireEvent.click(
    screen.getByRole("button", { name: "Out of stock", exact: true }),
  );
  fireEvent.click(screen.getByRole("button", { name: "Apply filters" }));
  await waitFor(() =>
    expect(api.products).toHaveBeenLastCalledWith(
      expect.objectContaining({ stock: "OUT_OF_STOCK" }),
    ),
  );
  expect(screen.queryByText("Private upstream error")).toBeNull();
});
it("compares prices exactly and enforces published precision without binary floating-point", () => {
  const large = { ...settings, priceDigits: 24 };
  expect(
    validateFilters(
      {
        ...emptyFilters,
        minimumPrice: "9007199254740993",
        maximumPrice: "9007199254740994",
      },
      false,
      large,
    ).minimumPrice,
  ).toBe("9007199254740993");
  expect(() =>
    validateFilters(
      {
        ...emptyFilters,
        minimumPrice: "9007199254740994",
        maximumPrice: "9007199254740993",
      },
      false,
      large,
    ),
  ).toThrow("maximum price");
  for (const minimumPrice of ["1e3", "-1", "0.0000001", "1,000"])
    expect(() =>
      validateFilters({ ...emptyFilters, minimumPrice }, false, settings),
    ).toThrow();
});
