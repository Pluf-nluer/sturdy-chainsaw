// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
/** Read the public brand projection without storing sessions, inputs or source data. */
export class BrandReadError extends Error {
  constructor(message, status = 0) {
    super(message);
    this.name = "BrandReadError";
    this.status = status;
  }
}
const kinds = new Set([
  "platform-wallet",
  "bank",
  "external-wallet",
  "platform-delivery",
  "seller-delivery",
]);
const required = [
  "id",
  "name",
  "description",
  "specialty",
  "tagline",
  "displayFont",
];
export function validateCatalog(value) {
  if (!value || !Array.isArray(value.brands) || !value.brands.length)
    throw new BrandReadError(
      "The collection could not be loaded. Please try again.",
    );
  const ids = new Set();
  for (const brand of value.brands) {
    if (
      !brand ||
      required.some(
        (key) => typeof brand[key] !== "string" || !brand[key].trim(),
      ) ||
      !kinds.has(brand.kind) ||
      brand.fictional !== true ||
      !/^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$/.test(brand.id) ||
      ids.has(brand.id) ||
      !brand.icon ||
      typeof brand.icon.name !== "string" ||
      typeof brand.icon.library !== "string" ||
      !brand.palette ||
      !["primary", "surface"].every((key) =>
        /^#[0-9a-f]{6}$/i.test(brand.palette[key]),
      )
    )
      throw new BrandReadError(
        "The collection could not be loaded. Please try again.",
      );
    ids.add(brand.id);
  }
  return value.brands;
}
export async function readBrands({ signal, fetcher = globalThis.fetch } = {}) {
  let response;
  try {
    response = await fetcher("/api/fuzcake/brands/", {
      signal,
      credentials: "same-origin",
      cache: "no-store",
      headers: { Accept: "application/json" },
    });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new BrandReadError(
      "We could not reach the collection. Check your connection and try again.",
    );
  }
  if (!response.ok)
    throw new BrandReadError(
      response.status === 404
        ? "The Fuzcake collection is not available here."
        : "The collection is temporarily unavailable. Please try again.",
      response.status,
    );
  let data;
  try {
    data = await response.json();
  } catch {
    throw new BrandReadError(
      "The collection could not be loaded. Please try again.",
    );
  }
  return validateCatalog(data);
}
