// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
export const money = (amount = "563450") => ({ amount, currency: "VND" });
export const taxed = (amount) => ({ net: money(amount), gross: money(amount) });
export function bagSnapshot(quantity = 1, scope = "a".repeat(64)) {
  return {
    context: {
      ownerScope: scope,
      displayName: "Rebecca Knight",
      maxQuantityPerLine: 5,
      maxLines: 3,
      writesBlocked: false,
    },
    cart:
      quantity === null
        ? null
        : {
            updatedAt: "2026-11-22T10:00:00Z",
            lines: [
              {
                variantId: "v1",
                quantity,
                name: "Standard",
                productId: "p1",
                productName: "Wizard Cookie",
                productSlug: "wizard-cookie",
                thumbnailUrl: null,
                localPurchaseAllowed: true,
                unitPrice: taxed("563450"),
                totalPrice: taxed(String(563450 * quantity)),
              },
            ],
            subtotalPrice: taxed(String(563450 * quantity)),
            shippingPrice: taxed("0"),
            totalPrice: taxed(String(563450 * quantity)),
          },
    warnings: [],
  };
}
