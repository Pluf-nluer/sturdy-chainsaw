// Copyright (C) 2026 cxtra contributors.
// SPDX-License-Identifier: AGPL-3.0-only
import { call } from "./request";
export const browseProducts = (variables) =>
  call("products", { first: 24, ...variables });
export const getProduct = (id) => call("product", { id });
export const browseShops = (variables) =>
  call("stores", { first: 24, ...variables });
export const getShop = (slug) => call("store", { slug });
export const getShopProducts = (slug, afterId) =>
  call("storeProducts", { slug, first: 24, afterId });

export const browseCategories = () => call("categories", { first: 50 });
