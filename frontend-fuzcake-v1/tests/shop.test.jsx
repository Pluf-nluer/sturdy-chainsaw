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
vi.mock("../src/api/catalog", async (original) => ({
  ...(await original()),
  browseSettings: vi.fn(),
  categories: vi.fn(),
  products: vi.fn(),
  product: vi.fn(),
  stores: vi.fn(),
  store: vi.fn(),
  storeProducts: vi.fn(),
}));
const p = {
  id: "p1",
  name: "Wizard Cookie",
  slug: "wizard-cookie",
  description: "A collectible card.",
  category: { id: "c1", name: "Cards" },
  thumbnailUrl: null,
  thumbnailAlt: null,
  media: [],
  priceFrom: { amount: "563450", currency: "VND" },
  priceTo: null,
  availability: "LOW_STOCK",
  variants: [],
  store: {
    name: "Orchard Studio",
    slug: "orchard-studio",
    description: "A considered collection.",
    seller: { displayName: "Rebecca Knight" },
  },
};
beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
  window.history.replaceState(null, "", "/shop");
  api.browseSettings.mockResolvedValue({
    defaultPageSize: 2,
    maxPageSize: 3,
    searchMaxLength: 200,
  });
  api.categories.mockResolvedValue({
    rows: [{ id: "c1", name: "Cards" }],
    end: "cat1",
    hasNext: false,
  });
  api.products.mockResolvedValue({
    rows: [p],
    end: "page1",
    hasNext: true,
    total: 3,
  });
  api.stores.mockResolvedValue({
    rows: [],
    end: null,
    hasNext: false,
    total: null,
  });
  api.product.mockResolvedValue(p);
  window.matchMedia = () => ({ matches: false });
});
afterEach(cleanup);
it("shows public product data and only the stock status, not inventory quantities", async () => {
  render(<Shop />);
  expect(
    await screen.findByRole("heading", { name: "Wizard Cookie" }),
  ).toBeTruthy();
  expect(screen.getByText("Low stock")).toBeTruthy();
  expect(screen.queryByText(/quantity/i)).toBeNull();
  expect(api.products).toHaveBeenCalledWith(
    expect.objectContaining({ first: 2, after: null }),
  );
  expect(screen.getAllByRole("link", { name: "Orchard Studio" }).length).toBe(
    1,
  );
});
it("uses real cursors and clears pagination when changing search, category or sort", async () => {
  render(<Shop />);
  await screen.findByRole("heading", { name: "Wizard Cookie" });
  fireEvent.click(screen.getAllByRole("button", { name: "Next results" })[0]);
  await waitFor(() =>
    expect(api.products).toHaveBeenLastCalledWith(
      expect.objectContaining({ after: "page1" }),
    ),
  );
  fireEvent.change(screen.getByRole("textbox", { name: "Search products" }), {
    target: { value: "Cookie" },
  });
  fireEvent.submit(
    screen.getByRole("textbox", { name: "Search products" }).closest("form"),
  );
  await waitFor(() =>
    expect(api.products).toHaveBeenLastCalledWith(
      expect.objectContaining({ after: null, search: "Cookie" }),
    ),
  );
  fireEvent.click(screen.getByRole("button", { name: "Sort results" }));
  fireEvent.click(screen.getByRole("button", { name: "Name, Z to A" }));
  await waitFor(() =>
    expect(api.products).toHaveBeenLastCalledWith(
      expect.objectContaining({ after: null, order: "NAME_DESC" }),
    ),
  );
  fireEvent.click(screen.getByRole("button", { name: "Cards", exact: true }));
  await waitFor(() =>
    expect(api.products).toHaveBeenLastCalledWith(
      expect.objectContaining({ category: "c1", after: null }),
    ),
  );
});
it("keeps the search on empty results and distinguishes failure from an empty collection", async () => {
  api.products.mockResolvedValue({
    rows: [],
    end: null,
    hasNext: false,
    total: 0,
  });
  render(<Shop />);
  await screen.findByRole("heading", { name: "No matches yet." });
  fireEvent.change(screen.getByRole("textbox", { name: "Search products" }), {
    target: { value: "Missing card" },
  });
  fireEvent.submit(
    screen.getByRole("textbox", { name: "Search products" }).closest("form"),
  );
  await waitFor(() =>
    expect(api.products).toHaveBeenLastCalledWith(
      expect.objectContaining({ search: "Missing card" }),
    ),
  );
  expect(screen.getByRole("textbox", { name: "Search products" }).value).toBe(
    "Missing card",
  );
  api.products.mockRejectedValue(new Error("Collection unavailable"));
  fireEvent.click(screen.getByRole("button", { name: "Refresh", exact: true }));
  expect(await screen.findByRole("alert")).toBeTruthy();
  expect(screen.queryByRole("heading", { name: "No matches yet." })).toBeNull();
});
it("saves only an opted-in device search and permits deleting it", async () => {
  render(<Shop />);
  await screen.findByRole("heading", { name: "Wizard Cookie" });
  fireEvent.click(screen.getByRole("button", { name: "Search history" }));
  fireEvent.click(screen.getByRole("switch", { name: "Save future searches" }));
  fireEvent.change(screen.getByRole("textbox", { name: "Search products" }), {
    target: { value: "Wizard" },
  });
  fireEvent.submit(
    screen.getByRole("textbox", { name: "Search products" }).closest("form"),
  );
  await waitFor(() =>
    expect(
      JSON.parse(
        localStorage.getItem("fuzzy-pancake.device-search.v1.products"),
      ).entries[0].term,
    ).toBe("Wizard"),
  );
  fireEvent.click(screen.getByRole("button", { name: "Remove search Wizard" }));
  expect(
    JSON.parse(localStorage.getItem("fuzzy-pancake.device-search.v1.products"))
      .entries,
  ).toEqual([]);
});
it("does not fabricate a seller, price or availability when those are missing", async () => {
  api.product.mockResolvedValue({
    ...p,
    priceFrom: null,
    availability: null,
    store: null,
  });
  render(<Shop mode="product" id="p1" />);
  expect(
    await screen.findByText("Seller information is currently unavailable."),
  ).toBeTruthy();
  expect(screen.getByText("Price currently unavailable")).toBeTruthy();
  expect(screen.getByText(/Availability could not be confirmed/)).toBeTruthy();
  expect(screen.queryByText("Out of stock")).toBeNull();
});
it("shows a full unavailable page for a removed product and does not load protected data", async () => {
  api.product.mockResolvedValue(null);
  render(<Shop mode="product" id="missing" />);
  expect(
    await screen.findByRole("heading", {
      name: "This product is no longer available.",
    }),
  ).toBeTruthy();
  expect(api.stores).not.toHaveBeenCalled();
});
it("renders shipping and returns from the store and pages through its collection", async () => {
  api.store.mockResolvedValue({
    id: "1",
    name: "Orchard Studio",
    slug: "orchard-studio",
    sellerDisplayName: "Rebecca Knight",
    description: "Thoughtful collecting.",
    shippingPolicy: "Recipient pays shipping.",
    returnPolicy: "Contact us before returning.",
    country: "VN",
  });
  api.storeProducts.mockResolvedValue({
    rows: [p],
    end: "binding-cursor",
    hasNext: true,
  });
  render(<Shop mode="store" slug="orchard-studio" />);
  expect(
    await screen.findByRole("heading", { name: "Orchard Studio" }),
  ).toBeTruthy();
  expect(screen.getByText("Recipient pays shipping.")).toBeTruthy();
  await screen.findByRole("heading", { name: "Wizard Cookie" });
  fireEvent.click(screen.getAllByRole("button", { name: "Next results" })[0]);
  await waitFor(() =>
    expect(api.storeProducts).toHaveBeenLastCalledWith(
      "orchard-studio",
      "binding-cursor",
      2,
    ),
  );
});
it("does not label the old rows as the next page while its request is pending", async () => {
  let finish;
  api.products
    .mockResolvedValueOnce({
      rows: [p],
      end: "next-cursor",
      hasNext: true,
      total: 2,
    })
    .mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          finish = resolve;
        }),
    );
  render(<Shop />);
  await screen.findByRole("heading", { name: "Wizard Cookie" });
  fireEvent.click(screen.getAllByRole("button", { name: "Next results" })[0]);
  await waitFor(() => expect(finish).toBeTypeOf("function"));
  expect(screen.queryByRole("heading", { name: "Wizard Cookie" })).toBeNull();
  expect(screen.queryByText("Results page 2")).toBeNull();
  finish({
    rows: [{ ...p, id: "p2", name: "Marble Bread Cookie" }],
    end: "last",
    hasNext: false,
    total: 2,
  });
  expect(
    await screen.findByRole("heading", { name: "Marble Bread Cookie" }),
  ).toBeTruthy();
});
