// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
/** Ephemeral cart state; all writes are explicit and all recovery is read-only. */
import { useEffect, useRef, useState } from "react";
import { currentAccount } from "../api/accounts";
import { readBag, setBagLine } from "../api/bag";
export default function useBag() {
  const [state, setState] = useState({
    phase: "loading",
    snapshot: null,
    error: "",
    notice: "",
    busy: false,
    uncertain: false,
    review: false,
  });
  const alive = useRef(false),
    generation = useRef(0),
    writing = useRef(false),
    owner = useRef(null),
    account = useRef(null),
    latest = useRef(state);
  latest.current = state;
  const update = (value) => {
    if (alive.current) setState((old) => ({ ...old, ...value }));
  };
  const changed = () =>
    update({
      phase: "changed",
      snapshot: null,
      error: "Your account changed. Load your current account to see its bag.",
      notice: "",
      busy: false,
      uncertain: false,
      review: true,
    });
  const guest = () => {
    owner.current = null;
    account.current = null;
    update({
      phase: "guest",
      snapshot: null,
      error: "",
      notice: "",
      busy: false,
      uncertain: false,
      review: false,
    });
  };
  async function load(acceptChange = false) {
    if (writing.current) return;
    const token = ++generation.current;
    update({ phase: "loading", error: "", notice: "", busy: false });
    try {
      const user = await currentAccount();
      if (!alive.current || token !== generation.current) return;
      if (!user) return guest();
      if (!acceptChange && account.current && account.current !== user.id)
        return changed();
      const snapshot = await readBag();
      if (!alive.current || token !== generation.current) return;
      if (
        !acceptChange &&
        owner.current &&
        owner.current !== snapshot.context.ownerScope
      )
        return changed();
      account.current = user.id;
      owner.current = snapshot.context.ownerScope;
      update({
        phase: "ready",
        snapshot,
        error: "",
        notice: "",
        busy: false,
        uncertain: false,
        review: false,
      });
    } catch (error) {
      if (!alive.current || token !== generation.current) return;
      if (error.code === "AUTH_REQUIRED") return guest();
      update({
        phase: "error",
        snapshot: null,
        error: error.message || "We couldn’t read your bag. Please try again.",
        busy: false,
      });
    }
  }
  useEffect(() => {
    alive.current = true;
    load();
    // Check identity without refreshing quantities or replacing unfinished forms.
    // A revision conflict explicitly asks the shopper to refresh the actual bag.
    async function checkIdentity() {
      if (
        document.hidden ||
        writing.current ||
        latest.current.phase !== "ready"
      )
        return;
      const token = generation.current;
      try {
        const user = await currentAccount();
        if (!alive.current || token !== generation.current || writing.current)
          return;
        if (!user) {
          ++generation.current;
          guest();
        } else if (account.current !== user.id) {
          ++generation.current;
          changed();
        }
      } catch {
        /* The server still validates owner and revision on every write. */
      }
    }
    window.addEventListener("focus", checkIdentity);
    document.addEventListener("visibilitychange", checkIdentity);
    return () => {
      alive.current = false;
      ++generation.current;
      window.removeEventListener("focus", checkIdentity);
      document.removeEventListener("visibilitychange", checkIdentity);
    };
  }, []);
  async function change(variantId, quantity) {
    const current = latest.current;
    if (
      writing.current ||
      current.phase !== "ready" ||
      current.uncertain ||
      current.review ||
      current.snapshot.context.writesBlocked
    )
      return false;
    writing.current = true;
    ++generation.current;
    update({ busy: true, error: "", notice: "" });
    const started = performance.now();
    let writeConfirmed = false;
    try {
      await setBagLine(current.snapshot, variantId, quantity);
      writeConfirmed = true;
      // Confirm the current cookie's owner after a write: another tab may have
      // changed the session while the previous request was already in flight.
      const snapshot = await readBag();
      if (!alive.current) return false;
      if (snapshot.context.ownerScope !== owner.current) {
        changed();
        return false;
      }
      if (
        quantity === 0 &&
        !window.matchMedia("(prefers-reduced-motion: reduce)").matches
      ) {
        // Keep a successful removal mounted long enough for its exit transition.
        // The request remains busy; no optimistic totals or second write.
        await new Promise((resolve) =>
          setTimeout(resolve, Math.max(0, 170 - (performance.now() - started))),
        );
        if (!alive.current) return false;
      }
      const actual =
        snapshot.cart?.lines.find((line) => line.variantId === variantId)
          ?.quantity || 0;
      update({
        snapshot,
        busy: false,
        uncertain: false,
        review: false,
        error: "",
        notice:
          actual === quantity
            ? quantity
              ? "Your bag has been updated."
              : "The item has been removed from your bag."
            : "Your bag changed again. Review its latest contents before continuing.",
      });
      return actual === quantity;
    } catch (error) {
      if (!alive.current) return false;
      if (error.accountChanged) {
        changed();
        return false;
      }
      if (error.code === "AUTH_REQUIRED") {
        guest();
        return false;
      }
      const uncertain = writeConfirmed || error.uncertain === true;
      update({
        busy: false,
        uncertain,
        review:
          uncertain ||
          ["CONFLICT", "ORDER_OUTCOME_UNKNOWN"].includes(error.code),
        error: uncertain
          ? "Your change may already be saved. Check your bag before making another change. This request has not been repeated."
          : error.message ||
            "This change couldn’t be accepted. Check your bag and try again.",
      });
      return false;
    } finally {
      writing.current = false;
    }
  }
  return { ...state, load, change };
}
