// Copyright (C) 2026 cxtra contributors.
// SPDX-License-Identifier: AGPL-3.0-only
import { call } from "./request";
export const currentUser = () => call("me");
export const signIn = (values) => call("login", values);
export const signOut = () => call("logout");
export const register = (values) => call("register", values);
export const listAddresses = () => call("addresses", { first: 30 });
export const saveAddress = (values) => call("saveAddress", values);
