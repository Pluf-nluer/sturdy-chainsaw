// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
/** Owner-bound, revision-checked cart operations. Never retry a write automatically. */
import { sessionRequest, SessionFailure } from "./session";
export const bagFields = `ok context{ownerScope displayName maxQuantityPerLine maxLines writesBlocked}
  cart{updatedAt lines{variantId quantity name productId productName productSlug thumbnailUrl localPurchaseAllowed
    unitPrice{net{amount currency} gross{amount currency}} totalPrice{net{amount currency} gross{amount currency}}}
    subtotalPrice{net{amount currency} gross{amount currency}}
    shippingPrice{net{amount currency} gross{amount currency}}
    totalPrice{net{amount currency} gross{amount currency}}}
  errors{code field params} warnings{code}`;
const messages = {
  AUTH_REQUIRED: "Sign in to open your bag.",
  CONFLICT:
    "Your bag changed. Check its latest contents before applying your change.",
  STOCK_INSUFFICIENT:
    "There aren’t enough of this item available. Choose a smaller quantity or another option.",
  CART_QUANTITY_EXCEEDED:
    "Choose a quantity within the limit shown for your bag.",
  CART_LINE_LIMIT:
    "Your bag has reached its item limit. Remove an item before adding another.",
  CART_PRODUCT_UNAVAILABLE:
    "This product is currently unavailable. You can still remove it from your bag.",
  CART_ITEMS_UNAVAILABLE:
    "Some items can’t be purchased at the moment. Check the marked items before continuing.",
  CART_EXPIRED:
    "Your previous bag is no longer available. Choose items to start a new bag.",
  CART_RECREATED:
    "Your previous bag had expired. This item has been saved in a new bag.",
  CART_CHANNEL_MISMATCH:
    "This bag belongs to a different store location. Contact the marketplace for help.",
  CART_CHANNEL_UNAVAILABLE:
    "Ordering is temporarily unavailable. Please check again later.",
  ORDER_OUTCOME_UNKNOWN:
    "An order is still being checked. Your bag can’t be changed until its result is confirmed.",
  CART_REJECTED:
    "This change couldn’t be accepted. Check your bag and choose another quantity or item.",
  NOT_FOUND:
    "This item is no longer available. Return to the collection to find another.",
};
const definite = new Set([
  "AUTH_REQUIRED",
  "AUTH_FORBIDDEN",
  "CONFLICT",
  "STOCK_INSUFFICIENT",
  "CART_QUANTITY_EXCEEDED",
  "CART_LINE_LIMIT",
  "CART_PRODUCT_UNAVAILABLE",
  "CART_CHANNEL_MISMATCH",
  "CART_CHANNEL_UNAVAILABLE",
  "ORDER_OUTCOME_UNKNOWN",
  "CART_REJECTED",
  "NOT_FOUND",
  "VALIDATION_INVALID",
  "VALIDATION_REQUIRED",
  "PARAMETER_TYPE",
  "PARAMETER_UNKNOWN",
]);
const isText = (v) => typeof v === "string" && v.length > 0;
const isMoney = (v) =>
  v &&
  typeof v.amount === "string" &&
  /^(0|[1-9]\d*)(\.\d+)?$/.test(v.amount) &&
  typeof v.currency === "string" &&
  /^[A-Z]{3}$/.test(v.currency) &&
  Number.isFinite(Number(v.amount));
const dated = (v) =>
  typeof v === "string" &&
  /(?:Z|[+-]\d{2}:\d{2})$/.test(v) &&
  Number.isFinite(Date.parse(v));
function incomplete(write) {
  return new SessionFailure(
    write
      ? "We couldn’t confirm this change. Check your bag before changing it again."
      : "We couldn’t read your bag. Please try again.",
    0,
    write,
  );
}
function taxed(value, currency) {
  if (
    !value ||
    ![value.net, value.gross].every(isMoney) ||
    value.net.currency !== currency ||
    value.gross.currency !== currency
  )
    throw incomplete(false);
  return {
    net: { amount: value.net.amount, currency },
    gross: { amount: value.gross.amount, currency },
  };
}
export function validateBag(value) {
  const context = value?.context,
    cart = value?.cart;
  if (
    !context ||
    typeof context.ownerScope !== "string" ||
    !/^[0-9a-f]{64}$/.test(context.ownerScope) ||
    typeof context.displayName !== "string" ||
    ![context.maxQuantityPerLine, context.maxLines].every(
      (v) => Number.isSafeInteger(v) && v > 0,
    ) ||
    typeof context.writesBlocked !== "boolean" ||
    !(
      cart === null ||
      (cart && dated(cart.updatedAt) && Array.isArray(cart.lines))
    ) ||
    !Array.isArray(value.warnings)
  )
    throw incomplete(false);
  let projected = null;
  if (cart) {
    const currency = cart.totalPrice?.gross?.currency;
    const ids = new Set();
    const lines = cart.lines.map((line) => {
      if (
        !line ||
        ![
          line.variantId,
          line.productId,
          line.productName,
          line.productSlug,
        ].every(isText) ||
        typeof line.name !== "string" ||
        !Number.isSafeInteger(line.quantity) ||
        line.quantity < 1 ||
        ![null, true, false].includes(line.localPurchaseAllowed) ||
        ids.has(line.variantId)
      )
        throw incomplete(false);
      ids.add(line.variantId);
      return {
        variantId: line.variantId,
        quantity: line.quantity,
        name: line.name,
        productId: line.productId,
        productName: line.productName,
        productSlug: line.productSlug,
        thumbnailUrl:
          typeof line.thumbnailUrl === "string" ? line.thumbnailUrl : null,
        localPurchaseAllowed: line.localPurchaseAllowed,
        unitPrice: taxed(line.unitPrice, currency),
        totalPrice: taxed(line.totalPrice, currency),
      };
    });
    projected = {
      updatedAt: cart.updatedAt,
      lines,
      subtotalPrice: taxed(cart.subtotalPrice, currency),
      shippingPrice: taxed(cart.shippingPrice, currency),
      totalPrice: taxed(cart.totalPrice, currency),
    };
  }
  return {
    context: {
      ownerScope: context.ownerScope,
      displayName: context.displayName,
      maxQuantityPerLine: context.maxQuantityPerLine,
      maxLines: context.maxLines,
      writesBlocked: context.writesBlocked,
    },
    cart: projected,
    warnings: value.warnings.map(
      (w) =>
        messages[w?.code] ||
        "Check your bag’s latest contents before continuing.",
    ),
  };
}
async function request(query, variables, key, write) {
  let body;
  try {
    body = await sessionRequest("/graphql/", { query, variables });
  } catch (error) {
    if (!write) error.uncertain = false;
    throw error;
  }
  if (body.errors || !body.data) {
    const validation = new Set([
      "PARAMETER_UNKNOWN",
      "PARAMETER_TYPE",
      "VALIDATION_REQUIRED",
      "GRAPHQL_PARSE_FAILED",
      "GRAPHQL_VALIDATION_FAILED",
    ]);
    const error = incomplete(
      write &&
        !(
          Array.isArray(body.errors) &&
          body.errors.length &&
          body.errors.every((e) => validation.has(e.extensions?.code))
        ),
    );
    throw error;
  }
  const value = body.data[key];
  if (!value || typeof value.ok !== "boolean") throw incomplete(write);
  if (!value.ok) {
    const issue = value.errors?.[0],
      code = issue?.code;
    const error = new SessionFailure(
      messages[code] ||
        "We couldn’t confirm this change. Check your bag before continuing.",
      0,
      write && !definite.has(code),
    );
    error.code = code;
    error.accountChanged = issue?.params?.accountChanged === true;
    if (error.accountChanged)
      error.message =
        "Your account changed. Load your current account before updating your bag.";
    throw error;
  }
  try {
    return validateBag(value);
  } catch {
    throw incomplete(write);
  }
}
export const readBag = () =>
  request(
    "query ReadShoppingBag{myCart{" + bagFields + "}}",
    {},
    "myCart",
    false,
  );
export function setBagLine(snapshot, variantId, quantity) {
  if (
    !snapshot?.context?.ownerScope ||
    !isText(variantId) ||
    !Number.isSafeInteger(quantity) ||
    quantity < 0 ||
    quantity > snapshot.context.maxQuantityPerLine
  )
    throw new SessionFailure(
      "Choose a quantity within the limit shown for your bag.",
    );
  return request(
    "mutation SetShoppingBagLine($variant:ID!,$quantity:Int!,$owner:String!,$updated:DateTime){setCartLine(variantId:$variant,quantity:$quantity,expectedOwnerScope:$owner,expectedUpdatedAt:$updated){" +
      bagFields +
      "}}",
    {
      variant: variantId,
      quantity,
      owner: snapshot.context.ownerScope,
      updated: snapshot.cart?.updatedAt ?? null,
    },
    "setCartLine",
    true,
  );
}
export function bagMoney(value) {
  if (!isMoney(value)) return "Price unavailable";
  try {
    return new Intl.NumberFormat("en-GB", {
      style: "currency",
      currency: value.currency,
      maximumFractionDigits: value.currency === "VND" ? 0 : 2,
    }).format(value.amount);
  } catch {
    return value.amount + " " + value.currency;
  }
}
