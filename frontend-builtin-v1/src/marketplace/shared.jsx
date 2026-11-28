import { ImageOff } from "lucide-react";
// Copyright (C) 2026 cxtra contributors.
import MaterialIcon from "../MaterialIcon";
// SPDX-License-Identifier: AGPL-3.0-only
import React, { useEffect, useState, useRef, useCallback } from "react";
import { Alert, Button, Empty, Spin, Tag } from "antd";
export function useResource(loader, deps = [], options = {}) {
  const [state, set] = useState({ loading: true, data: null, error: null });
  const [version, reload] = useState(0);
  const previousDeps = useRef(deps);
  useEffect(() => {
    let active = true;
    const changed =
      deps.length !== previousDeps.current.length ||
      deps.some((d, i) => d !== previousDeps.current[i]);
    previousDeps.current = deps;
    set((previous) => ({
      loading: true,
      data: changed && !options.keepPrevious ? null : previous.data,
      error: null,
    }));
    Promise.resolve()
      .then(loader)
      .then(
        (data) => active && set({ loading: false, data, error: null }),
        (error) =>
          active && set((previous) => ({ ...previous, loading: false, error })),
      );
    return () => {
      active = false;
    };
  }, [...deps, version]);
  return {
    ...state,
    update: useCallback(
      (data) => set({ data, loading: false, error: null }),
      [],
    ),
    reload: useCallback(() => reload((v) => v + 1), []),
  };
}
export const navigate = (path) => {
  window.location.hash = path;
  window.scrollTo?.(0, 0);
};
export const money = (value) =>
  value?.amount != null
    ? new Intl.NumberFormat("en-US", {
        style: "currency",
        currency: value.currency || "VND",
        maximumFractionDigits: value.currency === "VND" ? 0 : 2,
      }).format(Number(value.amount))
    : "Price unavailable";
export const statusText = (value) =>
  (value || "Unknown")
    .toLowerCase()
    .replaceAll("_", " ")
    .replace(/^./, (s) => s.toUpperCase());
export const date = (value) =>
  value ? new Date(value).toLocaleDateString("en-GB") : "—";
export function imageUrl(value) {
  if (!value) return null;
  try {
    const url = new URL(value, window.location.origin);
    if (
      !["http:", "https:"].includes(url.protocol) ||
      url.username ||
      url.password
    )
      return null;
    // Relative Saleor paths otherwise resolve to the frontend (or the Django API).
    const local =
      !/^https?:\/\//i.test(value) ||
      ["localhost", "127.0.0.1", "saleor", "0.0.0.0"].includes(url.hostname);
    if (local && url.pathname.startsWith("/media/"))
      return "/saleor-media/" + url.pathname.slice(7) + url.search;
    if (local && url.pathname.startsWith("/thumbnail/"))
      return "/saleor-thumbnail/" + url.pathname.slice(11) + url.search;
    return ["http:", "https:"].includes(url.protocol) ? url.href : null;
  } catch {
    return null;
  }
}
export function ProductImage({ product, className = "" }) {
  const [broken, setBroken] = useState(false);
  const candidates = [
    ...new Set(
      [product?.thumbnailUrl, ...(product?.media || []).map((m) => m.url)]
        .map(imageUrl)
        .filter(Boolean),
    ),
  ];
  const [attempt, setAttempt] = useState(0);
  const signature = candidates.join("|");
  useEffect(() => {
    setAttempt(0);
    setBroken(false);
  }, [signature]);
  const src = candidates[attempt];
  return src && !broken ? (
    <img
      className={className}
      src={src}
      alt={product.thumbnailAlt || product.name || "Product"}
      loading="lazy"
      onError={() => {
        if (attempt + 1 < candidates.length) setAttempt(attempt + 1);
        else setBroken(true);
      }}
    />
  ) : (
    <div className={`image-placeholder ${className}`}>
      <ImageOff size={32} strokeWidth={1.3} aria-hidden="true" />
      <small>Image unavailable</small>
    </div>
  );
}
export function Feedback({ error, success }) {
  return (
    <>
      {error && (
        <Alert
          className="feedback"
          type="error"
          showIcon
          message={error.message || String(error)}
        />
      )}
      {success && (
        <Alert className="feedback" type="success" showIcon message={success} />
      )}
    </>
  );
}
export function Resource({ resource, children, empty = "Nothing here yet." }) {
  if (resource.loading && !resource.data)
    return (
      <div className="loading">
        <Spin size="large" />
      </div>
    );
  if (resource.error && !resource.data)
    return (
      <>
        <Feedback error={resource.error} />
        <Button onClick={resource.reload}>Try again</Button>
      </>
    );
  if (!resource.data) return <Empty description={empty} />;
  return (
    <div className="resource-content" aria-busy={resource.loading}>
      {resource.error && <Feedback error={resource.error} />}
      {children(resource.data)}
    </div>
  );
}
export function Status({ value }) {
  return (
    <Tag
      color={
        ["HANDED_OVER", "CREATED", "ACTIVE", "PUBLISHED"].includes(value)
          ? "green"
          : "default"
      }
    >
      {value === "IMPORTING" ? "Preparing product" : statusText(value)}
    </Tag>
  );
}
export function ProductCard({ product }) {
  return (
    <a
      className="product-card"
      href={`#/product/${encodeURIComponent(product.id)}`}
    >
      <div className="product-image">
        <ProductImage product={product} />
        <span className="product-category">
          {product.category?.name || "Collectible"}
        </span>
        <span className="product-arrow">
          <MaterialIcon name="visibility" />
        </span>
      </div>
      <div className="product-card-body">
        <small>{product.category?.name || "THE COLLECTION"}</small>
        <h3>{product.name}</h3>
        <strong>{money(product.priceFrom)}</strong>
        {product.availability && <span className="stock-status">{{IN_STOCK:"In stock",LOW_STOCK:"Low stock",OUT_OF_STOCK:"Out of stock"}[product.availability]}</span>}
        <span className="product-link">
          View item <MaterialIcon name="visibility" />
        </span>
      </div>
    </a>
  );
}
export function ProductGrid({ products }) {
  return products?.length ? (
    <div className="product-grid">
      {products.map((p) => (
        <ProductCard key={p.id} product={p} />
      ))}
    </div>
  ) : (
    <Empty description="No items match this selection." />
  );
}
export function SectionTitle({ eyebrow, title, children }) {
  return (
    <div className="section-title">
      <div>
        {eyebrow && <span className="eyebrow">{eyebrow}</span>}
        <h2>{title}</h2>
      </div>
      {children}
    </div>
  );
}

export function SignInGate({
  requireLogin,
  checking = false,
  title = "Sign in to continue.",
  description = "Sign in to continue.",
  icon = "person",
}) {
  return (
    <div className="sign-in-gate">
      <MaterialIcon name={icon} />
      <h1>{title}</h1>
      <p>{checking ? "Checking your session…" : description}</p>
      <Button
        type="primary"
        size="large"
        disabled={checking}
        onClick={requireLogin}
      >
        Sign in to continue
      </Button>
    </div>
  );
}
