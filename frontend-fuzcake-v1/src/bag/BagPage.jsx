// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
import React, { useEffect, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  ImageOff,
  RefreshCw,
  ShoppingBag,
  Trash2,
} from "lucide-react";
import { bagMoney } from "../api/bag";
import { mediaUrl } from "../api/catalog";
import { productLink } from "../shop/Shop";
import PolicyLinks from "../components/PolicyLinks";
import { BagFeedback, BagGate, Quantity } from "./BagControls";
import useBag from "./useBag";
import "../shop/shop.css";
import "./bag.css";

function BagLine({ line, bag }) {
  const [quantity, setQuantity] = useState(String(line.quantity)),
    [dirty, setDirty] = useState(false),
    [failedImage, setFailedImage] = useState(false),
    [removing, setRemoving] = useState(false);
  useEffect(() => {
    if (!dirty) setQuantity(String(line.quantity));
  }, [line.quantity, dirty]);
  const disabled =
    bag.busy ||
    bag.review ||
    bag.uncertain ||
    bag.snapshot.context.writesBlocked;
  const number = Number(quantity),
    maximum = bag.snapshot.context.maxQuantityPerLine;
  const valid =
    /^\d+$/.test(quantity) &&
    Number.isSafeInteger(number) &&
    number >= 1 &&
    number <= maximum;
  const increased = number > line.quantity;
  const blocked = line.localPurchaseAllowed === false;
  const src = mediaUrl(line.thumbnailUrl);
  async function submit(event) {
    event.preventDefault();
    if (
      !disabled &&
      valid &&
      !(blocked && increased) &&
      number !== line.quantity
    ) {
      if (await bag.change(line.variantId, number)) setDirty(false);
    }
  }
  return (
    <article
      className={
        "bag-line " +
        (blocked ? "is-unavailable " : "") +
        (removing ? "is-removing" : "")
      }
      aria-label={line.productName}
    >
      <a
        className="bag-line-photo"
        href={productLink({ id: line.productId }, "/shop")}
      >
        {src && !failedImage ? (
          <img
            src={src}
            alt={line.productName}
            referrerPolicy="no-referrer"
            onError={() => setFailedImage(true)}
          />
        ) : (
          <ImageOff size={28} aria-hidden="true" />
        )}
      </a>
      <div className="bag-line-body">
        <a
          className="bag-line-title"
          href={productLink({ id: line.productId }, "/shop")}
        >
          {line.productName}
        </a>
        <p>{line.name || "Selected option"}</p>
        <p className="bag-line-unit">{bagMoney(line.unitPrice.gross)} each</p>
        {blocked && (
          <p className="bag-warning">
            This item can’t be purchased right now. You can reduce its quantity
            or remove it.
          </p>
        )}
        {line.localPurchaseAllowed === null && (
          <p className="bag-small-note">
            The seller’s availability has not been confirmed.
          </p>
        )}
        <form className="bag-line-form" onSubmit={submit}>
          <Quantity
            label={"Quantity for " + line.productName}
            value={quantity}
            onChange={(value) => {
              setDirty(true);
              setQuantity(value);
            }}
            maximum={maximum}
            disabled={disabled}
          />
          <button
            className="shop-tool"
            type="submit"
            disabled={
              disabled ||
              !valid ||
              number === line.quantity ||
              (blocked && increased)
            }
          >
            Update quantity
          </button>
        </form>
        {dirty && number !== line.quantity && (
          <p className="bag-small-note">
            Currently saved: {line.quantity}. Apply your change with Update
            quantity.
          </p>
        )}
        {!valid && (
          <p className="bag-error">
            Enter a whole quantity between 1 and {maximum}.
          </p>
        )}
        <button
          type="button"
          className="text-link bag-remove"
          disabled={disabled}
          onClick={async () => {
            setRemoving(true);
            if (!(await bag.change(line.variantId, 0))) setRemoving(false);
          }}
        >
          <Trash2 size={15} aria-hidden="true" />
          Remove item
        </button>
      </div>
      <p className="bag-line-total">
        {bagMoney(line.totalPrice.gross)}
        <small>{line.quantity} in your bag</small>
      </p>
    </article>
  );
}
export default function BagPage() {
  const bag = useBag(),
    cart = bag.snapshot?.cart,
    lines = cart?.lines || [];
  const totalItems = lines.reduce((sum, line) => sum + line.quantity, 0);
  return (
    <div className="shop-app bag-app">
      <a className="skip-link" href="#bag-main">
        Skip to your bag
      </a>
      <header className="site-header shop-header">
        <a className="site-wordmark" href="/shop">
          <ShoppingBag size={22} aria-hidden="true" />
          fuzcake
        </a>
        <nav aria-label="Main navigation">
          <a href="/shop">Products</a>
          <a href="/stores">Stores</a>
          <a href="/bag" aria-current="page">
            Bag
          </a>
        </nav>
      </header>
      <main id="bag-main" className="bag-main">
        <a href="/shop" className="text-link">
          <ArrowLeft size={16} aria-hidden="true" />
          Continue browsing
        </a>
        <div className="bag-title">
          <div>
            <p className="eyebrow">KEPT FOR YOU</p>
            <h1>Your bag.</h1>
          </div>
          {bag.phase === "ready" && (
            <button
              type="button"
              className="shop-tool"
              disabled={bag.busy}
              onClick={() => bag.load()}
            >
              <RefreshCw size={16} aria-hidden="true" />
              Refresh bag
            </button>
          )}
        </div>
        <BagGate bag={bag} />
        {bag.phase === "ready" && (
          <>
            <p className="bag-owner">
              {bag.snapshot.context.displayName || "Your account"}
              <span>
                {lines.length} {lines.length === 1 ? "option" : "options"},{" "}
                {totalItems} {totalItems === 1 ? "item" : "items"}
              </span>
            </p>
            <BagFeedback bag={bag} />
            {bag.snapshot.warnings.map((warning) => (
              <p key={warning} className="bag-warning">
                {warning}
              </p>
            ))}
            {lines.length === 0 ? (
              <section className="bag-empty">
                <ShoppingBag size={38} aria-hidden="true" />
                <h2>Make room for your next favourite.</h2>
                <p>
                  Your bag is empty. Explore the collection and save the
                  products you’d like to bring home.
                </p>
                <a className="solid-button" href="/shop">
                  Explore products <ArrowRight size={17} aria-hidden="true" />
                </a>
              </section>
            ) : (
              <div className="bag-content">
                <section className="bag-lines" aria-label="Items in your bag">
                  {lines.map((line) => (
                    <BagLine
                      key={bag.snapshot.context.ownerScope + line.variantId}
                      line={line}
                      bag={bag}
                    />
                  ))}
                </section>
                <aside className="bag-summary" aria-label="Bag estimate">
                  <p className="eyebrow">AT A GLANCE</p>
                  <h2>Bag estimate</h2>
                  <dl>
                    <div>
                      <dt>Items</dt>
                      <dd>{bagMoney(cart.subtotalPrice.gross)}</dd>
                    </div>
                    <div>
                      <dt>Delivery in this estimate</dt>
                      <dd>{bagMoney(cart.shippingPrice.gross)}</dd>
                    </div>
                    <div className="bag-summary-total">
                      <dt>Estimated total</dt>
                      <dd>{bagMoney(cart.totalPrice.gross)}</dd>
                    </div>
                  </dl>
                  <p>
                    Items in your bag are not reserved. Prices and availability
                    can change before you place an order.
                  </p>
                  <p>
                    Carrier charges may be payable separately on delivery. A
                    zero delivery estimate does not mean your carrier delivers
                    for free.
                  </p>
                  <a className="text-link" href="/shop">
                    Continue shopping{" "}
                    <ArrowRight size={17} aria-hidden="true" />
                  </a>
                </aside>
              </div>
            )}
          </>
        )}
      </main>
      <footer className="site-footer shop-footer">
        <span>
          Fuzcake Universe by{" "}
          <a href="https://github.com/rango-udi" rel="noreferrer">
            rango-udi
          </a>
        </span>
        <PolicyLinks />
        <a href="/">About this world</a>
      </footer>
    </div>
  );
}
