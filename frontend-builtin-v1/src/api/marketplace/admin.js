// Copyright (C) 2026 cxtra contributors.
// SPDX-License-Identifier: AGPL-3.0-only
import { call } from "./request";
export const listStores = (afterId) =>
  call("adminStores", { first: 30, afterId });
export const moderateStore = (values) =>
  call("setStoreModerationStatus", values);
export const listAccounts = (beforeId) =>
  call("adminAccounts", { first: 25, afterId: beforeId });
export const sellerQueue = (beforeId) =>
  call("sellerApplicationQueue", { beforeId });
export const cancellationQueue = (beforeId) =>
  call("adminOrderCancellations", { beforeId });
export const applicationDetails = (id) =>
  call("sellerApplicationForReview", { id });
export const reviewApplication = (values) =>
  call("reviewSellerApplicationVersion", values);

export const listPlatformOrders = variables => call("adminPlatformOrders", variables);
export const platformOrderSummary = () => call("adminPlatformOrderSummary");
export const platformOrder = id => call("adminPlatformOrder", {id});
export const refreshPlatformOrder = id => call("adminRefreshPlatformOrder", {id});
export const reviewCancellation = values => call("adminReviewOrderCancellation", values);
