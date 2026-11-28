import { ProductReviews } from "./ProductReviews";
// Copyright (C) 2026 cxtra contributors.
import { saveFavorite, isFavorite } from "../api/marketplace/services";
import { FollowButton, StoreNewsFeed } from "./Notifications";
import { ProductResults } from "./ProductPagination";
import MaterialIcon from "../MaterialIcon";
// SPDX-License-Identifier: AGPL-3.0-only
import React, { useEffect, useState } from "react";
import {
  Button,
  Input,
  Select,
  Breadcrumb,
  Tag,
  Radio,
  InputNumber,
  Empty,
} from "antd";

import * as api from "../api/marketplace/catalog";
import { getCart, setQuantity } from "../api/marketplace/cart";
import {
  useResource,
  Resource,
  ProductGrid,
  ProductImage,
  SectionTitle,
  Feedback,
  money,
  navigate,
} from "./shared";
export function Discover({ home }) {
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState("");
  const [order, setOrder] = useState("NAME_ASC");
  const [categoryId, setCategory] = useState();
  const [products, setProducts] = useState([]);
  const categoryResource = useResource(() => api.browseCategories());
  const categories = categoryResource.data?.edges?.map((e) => e.node) || [
    ...new Map(
      products
        .filter((p) => p.category)
        .map((p) => [p.category.id, p.category]),
    ).values(),
  ];
  return (
    <>
      {home && !search && (
        <section className="hero">
          <div className="hero-copy">
            <span className="eyebrow">
              <span className="live-dot" /> A MARKETPLACE FOR COLLECTORS
            </span>
            <h1>
              Your next
              <br />
              great <em>find.</em>
            </h1>
            <p>
              Discover trading cards, sealed treasures and the pieces your
              collection has been waiting for.
            </p>
            <a className="hero-cta" href="#/browse">
              Explore the marketplace <MaterialIcon name="search" />
            </a>
            <div className="hero-notes">
              <span>
                <MaterialIcon name="shopping_bag" /> Discover unique pieces
              </span>
              <span>
                <MaterialIcon name="storefront" /> Independent shops
              </span>
            </div>
          </div>
          <div className="hero-art">
            <div className="hero-orbit" />
            <span className="hero-stamp">
              FIND SOMETHING
              <br />
              <b>worth keeping.</b>
            </span>
            {products.length ? (
              products.slice(0, 3).map((p, i) => (
                <a
                  key={p.id}
                  className={`hero-card hero-card-${i}`}
                  href={`#/product/${encodeURIComponent(p.id)}`}
                >
                  <ProductImage product={p} />
                </a>
              ))
            ) : (
              <div className="hero-monogram">
                cX<span>THE COLLECTOR'S MARKET</span>
              </div>
            )}
            <div className="hero-caption">A new addition. A new story.</div>
          </div>
        </section>
      )}
      <section className="market-section">
        <SectionTitle
          eyebrow="CURATED BY CURIOSITY"
          title={
            search
              ? `Results for “${search}”`
              : home
                ? "Find your next favorite"
                : "Explore the marketplace"
          }
        >
          <Select
            aria-label="Sort products"
            value={order}
            onChange={(v) => {
              setOrder(v);
            }}
            options={[
              { value: "NAME_ASC", label: "Name: A to Z" },
              { value: "NAME_DESC", label: "Name: Z to A" },
            ]}
          />
        </SectionTitle>
        <form
          className="catalog-search"
          autoComplete="off"
          onSubmit={(e) => {
            e.preventDefault();
            setSearch(query.trim());
          }}
        >
          <Input
            autoComplete="off"
            aria-label="Search products"
            placeholder="Search collectibles in this collection…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            prefix={<MaterialIcon name="search" />}
          />
          <Button
            htmlType="submit"
            type="primary"
            icon={<MaterialIcon name="search" />}
          >
            Search
          </Button>
          {search && (
            <Button
              onClick={() => {
                setQuery("");
                setSearch("");
              }}
            >
              Clear
            </Button>
          )}
        </form>
        <div className="category-pills">
          <Button
            type={!categoryId ? "primary" : "default"}
            onClick={() => {
              setCategory();
            }}
          >
            All collectibles
          </Button>
          {categories.map((c) => (
            <Button
              key={c.id}
              type={categoryId === c.id ? "primary" : "default"}
              onClick={() => {
                setCategory(c.id);
              }}
            >
              {c.name}
            </Button>
          ))}
        </div>
        <ProductResults
          key={`${search}:${order}:${categoryId || "all"}`}
          filters={{ search, order, categoryId }}
          onProducts={setProducts}
        />
      </section>
      {home && (
        <section className="seller-banner">
          <div>
            <span className="eyebrow">FROM YOUR COLLECTION TO THEIRS</span>
            <h2>
              Good finds deserve
              <br />a new home.
            </h2>
            <p>Bring your collection to a community that gets it.</p>
          </div>
          <a href="#/shops" className="light-button">
            Meet the shops <MaterialIcon name="storefront" />
          </a>
        </section>
      )}
    </>
  );
}
export function ProductDetail({ id, user, requireLogin, cartChanged }) {
  const resource = useResource(() => api.getProduct(id), [id]);
  const [variant, setVariant] = useState();
  const [quantity, setQuantityValue] = useState(1);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState();
  const [success, setSuccess] = useState("");
  const [selectedImage, setImage] = useState();
  const [saved, setSaved] = useState(false),
    [favoriteReady, setFavoriteReady] = useState(false),
    [pulse, setPulse] = useState(false);
  useEffect(() => {
    let active = true;
    setSaved(false);
    setFavoriteReady(false);
    if (user)
      isFavorite(id)
        .then((value) => {
          if (active) {
            setSaved(value);
            setFavoriteReady(true);
          }
        })
        .catch((e) => active && setError(e));
    return () => {
      active = false;
    };
  }, [id, user?.id]);
  async function add(product) {
    if (!user) return requireLogin();
    setBusy(true);
    setError();
    setSuccess("");
    try {
      const selected = variant || product.variants?.[0]?.id;
      if (!selected) throw Error("This item has no purchasable variant.");
      const cart = await getCart();
      const existing =
        cart.cart?.lines.find((l) => l.variantId === selected)?.quantity || 0;
      const result = await setQuantity(selected, existing + quantity);
      cartChanged();
      setSuccess(
        result.warnings?.length
          ? result.warnings.map((w) => w.message || w.code).join(" · ")
          : "Added to your bag.",
      );
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Resource resource={resource} empty="This item is unavailable.">
      {(p) => (
        <section className="market-section">
          <Breadcrumb
            items={[
              { title: <a href="#/">Home</a> },
              { title: <a href="#/browse">Marketplace</a> },
              { title: p.category?.name || "Collectible" },
            ]}
          />
          <div className="product-detail">
            <div>
              <div className="detail-image">
                <ProductImage
                  key={selectedImage || p.id}
                  product={
                    selectedImage ? { ...p, thumbnailUrl: selectedImage } : p
                  }
                />
              </div>
              <div className="media-strip">
                {p.media?.map((m) => (
                  <button
                    key={m.id}
                    aria-label={m.alt || "View product image"}
                    onClick={() => setImage(m.url)}
                  >
                    <ProductImage
                      product={{ name: p.name, thumbnailUrl: m.url }}
                    />
                  </button>
                ))}
              </div>
            </div>
            <div className="detail-copy">
              <span className="eyebrow">
                {p.category?.name || "THE COLLECTION"}
              </span>
              <h1>{p.name}</h1>
              {p.availability && <Tag>{{IN_STOCK:"In stock",LOW_STOCK:"Low stock",OUT_OF_STOCK:"Out of stock"}[p.availability]}</Tag>}
              <div className="detail-price">
                {money(p.priceFrom)}
                {p.priceTo?.amount !== p.priceFrom?.amount &&
                  ` – ${money(p.priceTo)}`}
              </div>
              <p className="muted">
                Final variant price and availability are checked in your bag.
              </p>
              <label>Edition / variant</label>
              <Select
                aria-label="Choose a variant"
                style={{ width: "100%" }}
                value={variant || p.variants?.[0]?.id}
                onChange={setVariant}
                options={p.variants?.map((v) => ({
                  value: v.id,
                  label: v.name || v.sku || "Standard edition",
                }))}
              />
              <label>Quantity</label>
              <InputNumber
                autoComplete="off"
                aria-label="Quantity"
                min={1}
                max={99}
                value={quantity}
                onChange={(v) => setQuantityValue(v || 1)}
              />
              <Button
                className="add-to-bag"
                size="large"
                type="primary"
                loading={busy}
                disabled={!p.variants?.length}
                onClick={() => add(p)}
                icon={<MaterialIcon name="shopping_bag" />}
              >
                Add to bag
              </Button>
              <Button
                className={`feedback favorite-button ${saved ? "is-saved" : ""} ${pulse ? "is-pulsing" : ""}`}
                aria-pressed={saved}
                disabled={busy || (!!user && !favoriteReady)}
                onAnimationEnd={() => setPulse(false)}
                icon={<MaterialIcon name="favorite" />}
                onClick={async () => {
                  if (!user) return requireLogin();
                  setBusy(true);
                  setError();
                  try {
                    await saveFavorite(p.id, !saved);
                    setSaved(!saved);
                    setPulse(true);
                    setSuccess(
                      saved ? "Removed from favorites." : "Saved to favorites.",
                    );
                  } catch (e) {
                    setError(e);
                  } finally {
                    setBusy(false);
                  }
                }}
              >
                {saved ? "Saved to favorites" : "Save to favorites"}
              </Button>
              <FollowButton
                user={user}
                requireLogin={requireLogin}
                kind="PRODUCT"
                objectId={p.id}
                label="product updates"
              />
              <Feedback error={error} success={success} />
              {success && (
                <a href="#/cart">
                  Go to your bag <MaterialIcon name="shopping_bag" />
                </a>
              )}
              <div className="product-store" aria-label="Shop and seller">
                <MaterialIcon name="storefront" />
                {p.store ? <div>
                  <h3><a href={`#/shop/${encodeURIComponent(p.store.slug)}`}>{p.store.name}</a></h3>
                  <p>Sold by {p.store.seller.displayName}</p>
                  {p.store.description && <p className="muted">{p.store.description}</p>}
                  <a href={`#/shop/${encodeURIComponent(p.store.slug)}`}>Visit shop</a>
                </div> : <p>Seller information is currently unavailable.</p>}
              </div>
              <ProductReviews productId={p.id} />
              <div className="detail-description">
                <h3>About this item</h3>
                <p>{description(p.description)}</p>
              </div>
              <div className="detail-assurance">
                <MaterialIcon name="verified_user" />
                <div>
                  <b>Shop with clarity</b>
                  <p>
                    Review the item, shipping and payment details before placing
                    your order.
                  </p>
                </div>
              </div>
            </div>
          </div>
        </section>
      )}
    </Resource>
  );
}
function description(value) {
  if (!value)
    return "Contact the seller or review the product images for more details.";
  try {
    const parsed = JSON.parse(value);
    return (
      parsed.blocks
        ?.map((b) => b.data?.text?.replace(/<[^>]*>/g, ""))
        .filter(Boolean)
        .join("\n") || value
    );
  } catch {
    return value;
  }
}
export function Shops() {
  const [search, setSearch] = useState("");
  const [afterId, setAfter] = useState();
  const r = useResource(
    () => api.browseShops({ search, afterId }),
    [search, afterId],
  );
  return (
    <section className="market-section">
      <SectionTitle eyebrow="PEOPLE BEHIND THE FINDS" title="Independent shops">
        <Input.Search
          placeholder="Find a shop"
          onSearch={(v) => {
            setSearch(v);
            setAfter();
          }}
          allowClear
        />
      </SectionTitle>
      <Resource resource={r}>
        {(shops) => (
          <>
            <div className="shops-grid">
              {shops.map((s, i) => (
                <a href={`#/shop/${s.slug}`} key={s.id} className="shop-card">
                  <div className={`shop-cover shop-color-${i % 3}`}>
                    <MaterialIcon name="storefront" />
                  </div>
                  <div className="shop-card-copy">
                    <span className="shop-initial">{s.name?.slice(0, 1)}</span>
                    <h3>{s.name}</h3>
                    <p>{s.description || "Explore this shop’s collection."}</p>
                    <span>
                      {s.country || "Independent seller"} · Visit shop{" "}
                      <MaterialIcon name="search" />
                    </span>
                  </div>
                </a>
              ))}
            </div>
            {!shops.length && <Empty description="No shops found." />}
            <div className="pagination">
              {afterId && (
                <Button onClick={() => setAfter()}>First page</Button>
              )}
              {shops.length === 24 && (
                <Button onClick={() => setAfter(Number(shops.at(-1).id))}>
                  More shops
                </Button>
              )}
            </div>
          </>
        )}
      </Resource>
    </section>
  );
}
export function ShopDetail({ slug, user, requireLogin }) {
  const [after, setAfter] = useState();
  const shop = useResource(() => api.getShop(slug), [slug]);
  const products = useResource(
    () => api.getShopProducts(slug, after),
    [slug, after],
  );
  return (
    <>
      <Resource resource={shop}>
        {(s) => (
          <>
            <section className="shop-profile">
              <span className="shop-avatar">
                <MaterialIcon name="storefront" />
              </span>
              <div>
                <span className="eyebrow">INDEPENDENT SHOP · {s.country}</span>
                <h1>{s.name}</h1>
                <p>{s.description}</p>
                <FollowButton
                  user={user}
                  requireLogin={requireLogin}
                  kind="STORE"
                  objectId={s.id}
                  label="shop"
                />
                <div className="shop-policies">
                  <span>
                    Shipping: {s.shippingPolicy || "Review during checkout"}
                  </span>
                  <span>
                    Returns: {s.returnPolicy || "Contact seller for policy"}
                  </span>
                </div>
              </div>
            </section>
            <section className="market-section">
              <StoreNewsFeed storeId={s.id} />
            </section>
          </>
        )}
      </Resource>
      <section className="market-section">
        <SectionTitle title="The shop collection" />
        <Resource resource={products}>
          {(p) => (
            <>
              <ProductGrid products={p.products} />
              <div className="pagination">
                {after && (
                  <Button onClick={() => setAfter()}>First page</Button>
                )}
                {p.hasNextPage && (
                  <Button onClick={() => setAfter(p.endId)}>Next page</Button>
                )}
              </div>
            </>
          )}
        </Resource>
      </section>
    </>
  );
}
