// Copyright (C) 2026 cxtra contributors.
// SPDX-License-Identifier: AGPL-3.0-only
export function addressNames(address) {
  const [firstName = "", ...rest] = (address?.recipient || "").trim().split(/\s+/);
  return { firstName, lastName: rest.join(" ") };
}

// Fill only missing native checkout details, reading its new revision after each write.
export async function initializeCheckout(checkout, addresses, email, api) {
  let current = checkout;
  if (!current?.cart?.lines?.length) return current;
  if (!current.email && email) {
    await api.setEmail({email, expectedUpdatedAt: current.cart.updatedAt});
    current = (await api.getCheckout()).checkout;
  }
  const address = addresses.find(a => a.isDefault);
  if (!address) return current;
  for (const kind of ["BILLING", "SHIPPING"]) {
    if ((kind === "SHIPPING" && !current.shippingRequired) ||
        current[kind === "BILLING" ? "billingAddress" : "shippingAddress"]) continue;
    await api.setAddress({addressId: address.id, ...addressNames(address), kind,
      expectedUpdatedAt: current.cart.updatedAt});
    current = (await api.getCheckout()).checkout;
  }
  return current;
}
