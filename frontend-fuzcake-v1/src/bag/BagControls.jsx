// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
import React, { useId, useState } from "react";
import {
  ArrowRight,
  Check,
  LoaderCircle,
  Minus,
  Plus,
  RefreshCw,
  ShoppingBag,
} from "lucide-react";
import useBag from "./useBag";
import "./bag.css";

export function BagLink({ floating = false }) {
  return (
    <a
      href="/bag"
      className={floating ? "bag-floating" : "bag-nav-link"}
      aria-label="Open your bag"
    >
      <ShoppingBag size={20} aria-hidden="true" />
      {!floating && <span>Bag</span>}
    </a>
  );
}
export function Quantity({
  value,
  onChange,
  maximum,
  disabled = false,
  label = "Quantity",
  limitLabel,
}) {
  const id = useId(),
    number = Number(value),
    valid =
      /^\d+$/.test(String(value)) &&
      Number.isSafeInteger(number) &&
      number >= 1 &&
      number <= maximum;
  return (
    <div className="bag-quantity-field">
      <label htmlFor={id}>{label}</label>
      <div className="bag-quantity-control">
        <button
          type="button"
          aria-label={"Decrease " + label.toLowerCase()}
          disabled={disabled || !valid || number <= 1}
          onClick={() => onChange(String(number - 1))}
        >
          <Minus size={16} aria-hidden="true" />
        </button>
        <input
          id={id}
          autoComplete="off"
          inputMode="numeric"
          value={value}
          onChange={(event) => onChange(event.target.value)}
          disabled={disabled}
          aria-invalid={!valid}
          aria-describedby={id + "-limit"}
        />
        <button
          type="button"
          aria-label={"Increase " + label.toLowerCase()}
          disabled={disabled || !valid || number >= maximum}
          onClick={() => onChange(String(number + 1))}
        >
          <Plus size={16} aria-hidden="true" />
        </button>
      </div>
      <small id={id + "-limit"}>
        {limitLabel || `Bag limit: ${maximum} per option`}
      </small>
    </div>
  );
}
export function BagGate({ bag, compact = false }) {
  if (bag.phase === "ready") return null;
  if (bag.phase === "loading")
    return (
      <div className="bag-message" role="status">
        <LoaderCircle className="bag-spinning" size={18} aria-hidden="true" />
        Checking your bag…
      </div>
    );
  if (bag.phase === "guest")
    return (
      <section className={"bag-gate " + (compact ? "is-compact" : "")}>
        <ShoppingBag size={24} aria-hidden="true" />
        <h2>Your bag, wherever you return.</h2>
        <p>Sign in to save products to your account and manage your bag.</p>
        <a className="solid-button" href="/sign-in">
          Sign in <ArrowRight size={16} aria-hidden="true" />
        </a>
        <a className="text-link" href="/register">
          Create an account
        </a>
      </section>
    );
  return (
    <section className="bag-gate" role="alert">
      <h2>
        {bag.phase === "changed"
          ? "Let’s check your current account."
          : "Your bag couldn’t be loaded."}
      </h2>
      <p>{bag.error}</p>
      <button
        className="solid-button"
        type="button"
        onClick={() => bag.load(bag.phase === "changed")}
      >
        <RefreshCw size={16} aria-hidden="true" />
        {bag.phase === "changed" ? "Load current account" : "Try again"}
      </button>
    </section>
  );
}
export function BagFeedback({ bag }) {
  return (
    <div className="bag-feedback" aria-live="polite" aria-atomic="true">
      {bag.busy && (
        <p className="bag-message">
          <LoaderCircle className="bag-spinning" size={17} aria-hidden="true" />
          Saving your change…
        </p>
      )}
      {bag.error && (
        <p className="bag-error" role="alert">
          {bag.error}
        </p>
      )}
      {bag.notice && (
        <p className="bag-success">
          <Check size={17} aria-hidden="true" />
          {bag.notice}
        </p>
      )}
      {bag.snapshot?.context.writesBlocked && (
        <p className="bag-warning">
          An order is still being checked. Your bag can’t be changed until its
          result is confirmed. If this continues, contact the marketplace for
          help.
        </p>
      )}
      {(bag.review || bag.uncertain || bag.snapshot?.context.writesBlocked) && (
        <button
          type="button"
          className="text-link"
          disabled={bag.busy}
          onClick={() => bag.load()}
        >
          <RefreshCw size={16} aria-hidden="true" />
          Check my bag
        </button>
      )}
    </div>
  );
}
export function PurchaseControls({ product }) {
  const bag = useBag(),
    [variant, setVariant] = useState(product.variants[0]?.id || ""),
    [quantity, setQuantity] = useState("1"),
    [validation, setValidation] = useState("");
  const existing =
    bag.snapshot?.cart?.lines.find((line) => line.variantId === variant)
      ?.quantity || 0;
  const maximum = bag.snapshot?.context.maxQuantityPerLine || 1;
  const disabled =
    bag.busy ||
    bag.review ||
    bag.uncertain ||
    bag.snapshot?.context.writesBlocked;
  const available =
    product.availability !== "OUT_OF_STOCK" && product.variants.length > 0;
  const remaining = maximum - existing;
  const full =
    !existing &&
    (bag.snapshot?.cart?.lines.length || 0) >=
      (bag.snapshot?.context.maxLines || Infinity);
  const numeric = Number(quantity),
    valid =
      /^\d+$/.test(quantity) &&
      Number.isSafeInteger(numeric) &&
      numeric > 0 &&
      numeric <= remaining;
  async function submit(event) {
    event.preventDefault();
    setValidation("");
    if (disabled || !available || full) return;
    if (!valid) {
      setValidation("Choose a quantity within the remaining bag limit.");
      return;
    }
    await bag.change(variant, existing + numeric);
  }
  return (
    <section className="purchase-controls" aria-label="Add product to your bag">
      <BagGate bag={bag} compact />
      {bag.phase === "ready" && (
        <>
          <p className="purchase-account">
            Shopping as {bag.snapshot.context.displayName || "your account"}
          </p>
          {!available ? (
            <p className="bag-warning">
              This product is currently unavailable. Explore the collection for
              another item.
            </p>
          ) : (
            <form onSubmit={submit}>
              <fieldset className="bag-options" disabled={disabled}>
                <legend>Choose an option</legend>
                <div>
                  {product.variants.map((option) => (
                    <button
                      type="button"
                      key={option.id}
                      aria-pressed={variant === option.id}
                      className={variant === option.id ? "is-selected" : ""}
                      onClick={() => {
                        setVariant(option.id);
                        setQuantity("1");
                        setValidation("");
                      }}
                    >
                      <span>{option.name || product.name}</span>
                      {variant === option.id && (
                        <Check size={15} aria-hidden="true" />
                      )}
                    </button>
                  ))}
                </div>
              </fieldset>
              {existing > 0 && (
                <p className="bag-current-quantity">
                  {existing} of this option already in your bag.
                </p>
              )}
              {remaining > 0 && !full ? (
                <>
                  <Quantity
                    value={quantity}
                    onChange={setQuantity}
                    maximum={remaining}
                    limitLabel={`Bag allowance: up to ${remaining} more (${maximum} per option).`}
                    disabled={disabled}
                  />
                  {!valid && (
                    <p className="bag-error">
                      Enter a whole quantity between 1 and {remaining}.
                    </p>
                  )}
                  <button
                    className="solid-button purchase-add"
                    type="submit"
                    disabled={disabled || !valid}
                  >
                    <ShoppingBag size={18} aria-hidden="true" />
                    Add to bag
                  </button>
                </>
              ) : (
                <p className="bag-warning">
                  {full
                    ? "Your bag has reached its item limit. Remove an item before adding another."
                    : "This option has reached your bag’s quantity limit."}
                </p>
              )}
              {product.availability === null && (
                <p className="bag-small-note">
                  Availability will be checked when your bag is updated.
                </p>
              )}
              {validation && (
                <p className="bag-error" role="alert">
                  {validation}
                </p>
              )}
            </form>
          )}
          <BagFeedback bag={bag} />
          <a className="text-link" href="/bag">
            View your bag <ArrowRight size={16} aria-hidden="true" />
          </a>
          <p className="bag-small-note">
            Prices and availability are checked again when you place an order.
            Delivery charges may be payable separately to your carrier.
          </p>
        </>
      )}
    </section>
  );
}
