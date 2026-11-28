// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
/** Session-only transport. No credentials or top-up inputs are stored in the browser. */
import { validateCatalog } from "./brands";
import {
  SessionFailure as WalletFailure,
  sessionRequest as request,
} from "./session";
export { SessionFailure as WalletFailure } from "./session";
const base = "/api/fuzcake/wallet/";
const amount = (v) => typeof v === "string" && /^(0|[1-9][0-9]{0,17})$/.test(v);
const topup = (v) =>
  v &&
  typeof v.reference === "string" &&
  /^[0-9a-f-]{36}$/.test(v.reference) &&
  ["DRAFT", "COMPLETED", "CANCELLED"].includes(v.state) &&
  amount(v.amount) &&
  v.currency === "VND" &&
  v.simulated === true &&
  v.source &&
  ["name", "holder", "ending", "id"].every(
    (k) => typeof v.source[k] === "string",
  ) &&
  (v.state !== "COMPLETED" ||
    (amount(v.balanceAfter) &&
      typeof v.completedAt === "string" &&
      Number.isFinite(Date.parse(v.completedAt))));
function wallet(v) {
  if (
    !v ||
    ![v.balance, v.availableBalance, v.heldBalance, v.maxTopupAmount].every(
      amount,
    ) ||
    v.currency !== "VND" ||
    v.testCredit !== true ||
    typeof v.topupEnabled !== "boolean" ||
    typeof v.holder !== "string" ||
    typeof v.ownerScope !== "string" ||
    !/^[0-9a-f]{64}$/.test(v.ownerScope) ||
    !Array.isArray(v.transactions) ||
    (v.pendingTopup !== null && !topup(v.pendingTopup)) ||
    !v.transactions.every(
      (t) =>
        typeof t.reference === "string" &&
        amount(t.amount) &&
        t.currency === "VND" &&
        typeof t.createdAt === "string" &&
        (t.topup === null || topup(t.topup)),
    )
  )
    throw new WalletFailure(
      "We couldn’t read your wallet. Please refresh before continuing.",
    );
  if (
    BigInt(v.availableBalance) + BigInt(v.heldBalance) !== BigInt(v.balance) ||
    !(
      v.nextBefore === null ||
      (Number.isSafeInteger(v.nextBefore) && v.nextBefore > 0)
    )
  )
    throw new WalletFailure(
      "We couldn’t read your balance. Please refresh before continuing.",
    );
  return v;
}
export const readWallet = async (before) =>
  wallet(
    await request(
      base + (before ? `?before=${encodeURIComponent(before)}` : ""),
    ),
  );
export async function readSources(expectedScope) {
  const result = await request(base + "sources/");
  if (
    typeof expectedScope !== "string" ||
    result.ownerScope !== expectedScope
  ) {
    const failure = new WalletFailure(
      "Your account changed. Refresh your wallet before continuing.",
      409,
    );
    failure.walletChanged = true;
    throw failure;
  }
  if (
    !Array.isArray(result.items) ||
    !result.items.length ||
    !result.items.every(
      (s) =>
        s &&
        typeof s.id === "string" &&
        typeof s.holder === "string" &&
        typeof s.ending === "string" &&
        ["bank-card", "wallet"].includes(s.kind) &&
        s.simulated === true &&
        s.brand?.id === s.brandId,
    )
  )
    throw new WalletFailure(
      "Top-up sources are unavailable. Please try again later.",
    );
  try {
    validateCatalog({
      brands: [
        ...new Map(result.items.map((s) => [s.brand.id, s.brand])).values(),
      ],
    });
  } catch {
    throw new WalletFailure(
      "Top-up sources are unavailable. Please try again later.",
    );
  }
  return result.items;
}
export async function changeTopup(values, reference) {
  const result = await request(
    base + "topups/" + (reference ? `${encodeURIComponent(reference)}/` : ""),
    values,
  );
  if (!topup(result.topup))
    throw new WalletFailure(
      "We couldn’t read the result. Check this request before continuing.",
      0,
      true,
    );
  try {
    return { topup: result.topup, wallet: wallet(result.wallet) };
  } catch {
    throw new WalletFailure(
      "We couldn’t read the result. Check this request before continuing.",
      0,
      true,
    );
  }
}
export async function readTopup(reference) {
  const result = await request(
    base + `topups/${encodeURIComponent(reference)}/`,
  );
  if (!topup(result.topup))
    throw new WalletFailure(
      "We couldn’t read the request. Please check again.",
    );
  return { topup: result.topup, wallet: wallet(result.wallet) };
}
async function identity(query, variables = {}) {
  const body = await request("/graphql/", { query, variables });
  if (body.errors || !body.data)
    throw new WalletFailure(
      "We couldn’t check your account. Please try again.",
    );
  return body.data;
}
export async function signIn(identifier, password) {
  const data = await identity(
    "mutation WalletLogin($identifier:String!,$password:String!){login(identifier:$identifier,password:$password){ok errors{code message}}}",
    { identifier, password },
  );
  if (!data.login?.ok)
    throw new WalletFailure(
      data.login?.errors?.[0]?.message ||
        "Check your sign-in details and try again.",
    );
}
export const signOut = () => identity("mutation WalletLogout{logout{ok}}");
