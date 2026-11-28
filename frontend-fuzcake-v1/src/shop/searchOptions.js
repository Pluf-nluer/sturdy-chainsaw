// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
/** Explicit search criteria; amounts remain decimal strings throughout. */
export const productOrders = [
  ["NAME_ASC", "Name, A to Z"],
  ["NAME_DESC", "Name, Z to A"],
  ["PRICE_ASC", "Starting price, low to high"],
  ["PRICE_DESC", "Starting price, high to low"],
  ["RECENTLY_PUBLISHED", "Recently published"],
];
export const storeOrders = [
  ["DIRECTORY", "Directory order"],
  ["NAME_ASC", "Store name, A to Z"],
  ["NAME_DESC", "Store name, Z to A"],
  ["NEWEST", "Newest stores"],
];
export const stockChoices = [
  ["", "Any stock status"],
  ["IN_STOCK", "In stock"],
  ["OUT_OF_STOCK", "Out of stock"],
];
export const emptyFilters = {
  minimumPrice: "",
  maximumPrice: "",
  stock: "",
  seller: "",
  country: "",
};
export function initialSearch(directory) {
  const params = new URLSearchParams(window.location.search);
  return {
    search: params.get("q") || "",
    category: params.get("category") || "",
    order: params.get("order") || (directory ? "DIRECTORY" : "NAME_ASC"),
    filters: {
      ...emptyFilters,
      minimumPrice: params.get("min") || "",
      maximumPrice: params.get("max") || "",
      stock: params.get("stock") || "",
      seller: params.get("seller") || "",
      country: (params.get("country") || "").toUpperCase(),
    },
  };
}
export function normalizedPrice(value, settings) {
  const source = value.trim();
  if (!source) return "";
  if (!/^\d+(\.\d+)?$/.test(source))
    throw new Error("Enter a price using digits and a decimal point.");
  const [whole, fraction = ""] = source.split("."),
    integer = whole.replace(/^0+(?=\d)/, "");
  const digits = settings.priceDigits ?? 18,
    decimals = settings.priceDecimals ?? 6;
  if (integer.length > digits - decimals || fraction.length > decimals)
    throw new Error(
      `Use up to ${digits - decimals} digits before the decimal point and ${decimals} after it.`,
    );
  return integer + (fraction ? "." + fraction : "");
}
export function validateFilters(filters, directory, settings) {
  if (directory) {
    if (
      filters.seller.trim().length > settings.searchMaxLength ||
      (filters.country && !/^[A-Z]{2}$/.test(filters.country))
    )
      throw new Error(
        "Check the seller name and store location in this search.",
      );
    return {
      ...emptyFilters,
      seller: filters.seller.trim(),
      country: filters.country,
    };
  }
  const minimumPrice = normalizedPrice(filters.minimumPrice, settings),
    maximumPrice = normalizedPrice(filters.maximumPrice, settings);
  const units = (v) => {
    const [a, b = ""] = v.split(".");
    return BigInt(a + b.padEnd(settings.priceDecimals ?? 6, "0"));
  };
  if (minimumPrice && maximumPrice && units(minimumPrice) > units(maximumPrice))
    throw new Error("The maximum price must be at least the minimum price.");
  if (!stockChoices.some(([key]) => key === filters.stock))
    throw new Error("Choose a supported stock option.");
  return { ...emptyFilters, minimumPrice, maximumPrice, stock: filters.stock };
}
export function countryName(code) {
  try {
    return (
      new Intl.DisplayNames(["en-GB"], { type: "region" }).of(code) || code
    );
  } catch {
    return code;
  }
}
