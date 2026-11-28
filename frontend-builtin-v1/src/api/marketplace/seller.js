// Copyright (C) 2026 cxtra contributors.
// SPDX-License-Identifier: AGPL-3.0-only
import { call } from "./request";
export const myShop = () => call("myStore");
export const inventory = (afterId) =>
  call("myManagedProducts", { first: 30, afterId });
export const saveProduct = (values) => call("saveManagedProduct", values);
export const syncProduct = (values) => call("syncManagedProduct", values);
export const productTypes = () => call("managementProductTypes");
export const sellerOrders = (beforeId, status, search) =>
  call("mySellerOrders", { first: 20, beforeId, status: status || undefined, search: search || undefined });
export const sellerOrderSummary = () => call("mySellerOrderSummary");
export const sellerOrderHistory = (id) => call("mySellerOrderHistory", {id});
export const sellerOrder = (id) => call("mySellerOrder", { id });
export const refreshSellerOrder = (id) =>
  call("refreshMySellerOrderRecord", { id });
export const advanceOrder = (values) =>
  call("recordMySellerOrderPreparation", values);
export const saveShop = (input) => call("saveMyStore", { input });
export const changeAvailability = (values) =>
  call("setMyStoreAvailability", values);
export const myApplication = () => call("mySellerApplication");
export const applyToSell = (values) =>
  call("submitSellerApplicationVersion", values);
