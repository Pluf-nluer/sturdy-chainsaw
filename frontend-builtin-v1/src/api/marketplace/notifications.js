// Copyright (C) 2026 cxtra contributors. SPDX-License-Identifier: AGPL-3.0-only
import { call } from "./request";
export const summary = () => call("myNotificationSummary");
export const inbox = (values) => call("myNotifications", values);
export const subscriptions = (values) =>
  call("myNotificationSubscriptions", values);
export const followed = (kind, objectId) =>
  call("isNotificationFollowed", { kind, objectId });
export const follow = (kind, objectId, followed) =>
  call("setNotificationSubscription", { kind, objectId, followed });
export const markRead = (id, read = true) =>
  call("markNotificationRead", { id, read });
export const markAll = (upToId, category) =>
  call("markNotificationsRead", { upToId, category });
export const preference = (category, enabled) =>
  call("setNotificationPreference", { category, enabled });
export const news = (values) => call("storeNews", values);
export const publishNews = (values) => call("publishMyStoreNews", values);
export const withdrawNews = (id) => call("withdrawMyStoreNews", { id });
export const changed = () =>
  window.dispatchEvent(new Event("cxtra:notifications-changed"));
