// Copyright (C) 2026 cxtra contributors.
import MaterialIcon from "./MaterialIcon";
// SPDX-License-Identifier: AGPL-3.0-only
import React, { useEffect, useState } from "react";
import { Badge, Button, ConfigProvider, Dropdown, Input, Modal } from "antd";

import {
  Discover,
  ProductDetail,
  Shops,
  ShopDetail,
} from "./marketplace/Catalog";
import { Cart, Checkout } from "./marketplace/Cart";
import { Account, AuthModal } from "./marketplace/Account";
import { Orders, OrderDetail } from "./marketplace/Orders";
import { Seller, SellerApplication } from "./marketplace/Seller";
import Admin from "./marketplace/Admin";
import Operations from "./marketplace/Operations";
import NotificationCenter, {
  NotificationBell,
} from "./marketplace/Notifications";
import AuctionStudio from "./marketplace/AuctionStudio";
import {
  Auctions,
  AuctionDetail,
  SellerAuctions,
} from "./marketplace/Auctions";
import {
  Grading,
  GradingDetail,
  Warehouse,
  Auctions as PreviewAuctions,
  AuctionDetail as PreviewAuctionDetail,
  Buying,
  Favorites,
  Support,
} from "./marketplace/Services";
import * as auth from "./api/marketplace/account";
import { getCart } from "./api/marketplace/cart";
import { Feedback, navigate, SignInGate } from "./marketplace/shared";
function getRoute() {
  return (window.location.hash.slice(1) || "/").split("?")[0];
}
export default function App() {
  const [route, setRoute] = useState(getRoute);
  const [platformName, setPlatformName] = useState(
    import.meta.env.VITE_PLATFORM_NAME || "Fuzzy Pancake",
  );
  useEffect(() => {
    if (import.meta.env.VITE_PLATFORM_NAME) return;
    const controller = new AbortController();
    fetch("/api/platform/", {
      credentials: "same-origin",
      cache: "no-store",
      signal: controller.signal,
    })
      .then((response) => (response.ok ? response.json() : null))
      .then((platform) => {
        if (typeof platform?.name === "string" && platform.name.trim()) {
          setPlatformName(platform.name);
        }
      })
      .catch(() => {});
    return () => controller.abort();
  }, []);
  useEffect(() => {
    document.title = platformName;
  }, [platformName]);
  const [user, setUser] = useState(null);
  const [checking, setChecking] = useState(true);
  const [authOpen, setAuthOpen] = useState(false);
  const [gateOpen, setGateOpen] = useState(false);

  const [cartCount, setCartCount] = useState(0);
  const [error, setError] = useState();
  useEffect(() => {
    const change = () => {
      setRoute(getRoute());
      setError();
    };
    window.addEventListener("hashchange", change);
    return () => window.removeEventListener("hashchange", change);
  }, []);
  useEffect(() => {
    let active = true;
    auth
      .currentUser()
      .then((u) => active && setUser(u))
      .catch(() => {})
      .finally(() => active && setChecking(false));
    return () => {
      active = false;
    };
  }, []);
  async function cartChanged() {
    if (!user) return;
    try {
      const c = await getCart();
      setCartCount(c.cart?.lines.reduce((n, l) => n + l.quantity, 0) || 0);
    } catch {
      setCartCount(0);
    }
  }
  useEffect(() => {
    setCartCount(0);
    if (user) cartChanged();
  }, [user?.id]);
  const seller = ["SELLER", "ADMIN"].includes(user?.role);
  const admin = user?.role === "ADMIN";
  const protectedRoute =
    [
      "/buying",
      "/notifications",
      "/auctions",
      "/auction-previews",
      "/cart",
      "/checkout",
      "/orders",
      "/account",
      "/seller",
      "/admin",
      "/warehouse",
      "/favorites",
      "/support",
      "/operations",
    ].some((p) => route === p) ||
    route.startsWith("/auction/") ||
    route.startsWith("/auction-preview/") ||
    route.startsWith("/buying/") ||
    route.startsWith("/order/") ||
    route.startsWith("/grading/") ||
    route.startsWith("/seller/");
  let page;
  const props = { user, requireLogin: () => setGateOpen(true), cartChanged };
  const gateCopy =
    route === "/warehouse"
      ? [
          "Your collection starts here.",
          "Sign in to manage your stored collection.",
          "inventory_2",
        ]
      : route.startsWith("/buying")
        ? ["Find the piece you are looking for.", "Sign in to browse customer requests and manage your proposals.", "campaign"]
      : route.startsWith("/auction")
        ? [
            "Your next winning bid starts here.",
            "Sign in to explore auctions, follow sessions and manage your bids.",
            "gavel",
          ]
        : route === "/cart" || route === "/checkout"
          ? [
              "Your next find is waiting.",
              "Sign in to manage your bag and checkout.",
              "shopping_bag",
            ]
          : route.startsWith("/order")
            ? [
                "Keep track of your finds.",
                "Sign in to view your orders and delivery updates.",
                "local_shipping",
              ]
            : route === "/notifications"
              ? [
                  "Stay up to date.",
                  "Sign in to read your private notifications.",
                  "notifications",
                ]
              : route.startsWith("/seller")
                ? [
                    "Bring your collection to the marketplace.",
                    "Sign in to open or manage your shop.",
                    "storefront",
                  ]
                : [
                    "Welcome.",
                    "Sign in to manage your account and collection.",
                    "person",
                  ];
  if (protectedRoute && !user)
    page = (
      <SignInGate
        requireLogin={() => setAuthOpen(true)}
        checking={checking}
        title={gateCopy[0]}
        description={gateCopy[1]}
        icon={gateCopy[2]}
      />
    );
  else if (route === "/notifications")
    page = <NotificationCenter user={user} />;
  else if (route === "/grading") page = <Grading {...props} />;
  else if (route.startsWith("/grading/"))
    page = (
      <GradingDetail key={route} id={decodeURIComponent(route.slice(9))} />
    );
  else if (route === "/warehouse") page = <Warehouse />;
  else if (route === "/auctions") page = <Auctions {...props} />;
  else if (route.startsWith("/auction/"))
    page = (
      <AuctionDetail
        key={route}
        id={decodeURIComponent(route.slice(9))}
        {...props}
      />
    );
  else if (route === "/buying") page = <Buying {...props} />;
  else if (route === "/favorites") page = <Favorites />;
  else if (route === "/support") page = <Support />;
  else if (route === "/cart") page = <Cart {...props} />;
  else if (route === "/checkout") page = <Checkout key={user.id} {...props} />;
  else if (route === "/orders") page = <Orders />;
  else if (route.startsWith("/order/"))
    page = <OrderDetail key={route} id={decodeURIComponent(route.slice(7))} />;
  else if (route === "/account") page = <Account key={user.id} user={user} />;
  else if (route === "/seller/auctions")
    page = seller ? <SellerAuctions user={user} /> : <SellerApplication />;
  else if (route === "/seller/auction-plans")
    page = seller ? <AuctionStudio /> : <SellerApplication />;
  else if (route === "/auction-previews") page = <PreviewAuctions {...props} />;
  else if (route.startsWith("/auction-preview/"))
    page = (
      <PreviewAuctionDetail
        id={decodeURIComponent(route.slice(17))}
        {...props}
      />
    );
  else if (route === "/seller" || route === "/seller/orders")
    page = seller ? (
      <Seller key={user.id} />
    ) : (
      <SellerApplication key={user.id} />
    );
  else if (route === "/operations")
    page = admin ? (
      <Operations />
    ) : (
      <div className="sign-in-gate">
        <h1>Administration access required</h1>
      </div>
    );
  else if (route === "/admin")
    page = admin ? (
      <Admin key={user.id} />
    ) : (
      <div className="sign-in-gate">
        <h1>Administration access required</h1>
        <a href="#/">Back to marketplace</a>
      </div>
    );
  else if (route === "/shops") page = <Shops />;
  else if (route.startsWith("/shop/"))
    page = (
      <ShopDetail
        key={route}
        slug={decodeURIComponent(route.slice(6))}
        {...props}
      />
    );
  else if (route.startsWith("/product/"))
    page = (
      <ProductDetail
        key={route}
        id={decodeURIComponent(route.slice(9))}
        {...props}
      />
    );
  else
    page = (
      <Discover key={route === "/" ? "home" : "browse"} home={route === "/"} />
    );
  async function logout() {
    try {
      await auth.signOut();
      setUser(null);
      setCartCount(0);
      navigate("/");
    } catch (e) {
      setError(e);
    }
  }
  const menu = [
    {
      key: "account",
      label: "My account",
      icon: <MaterialIcon name="person" />,
    },
    {
      key: "orders",
      label: "My orders",
      icon: <MaterialIcon name="receipt_long" />,
    },
    {
      key: "notifications",
      label: "Notifications",
      icon: <MaterialIcon name="notifications" />,
    },
    {
      key: "favorites",
      label: "Favorites",
      icon: <MaterialIcon name="favorite" />,
    },
    {
      key: "grading",
      label: "Grading",
      icon: <MaterialIcon name="workspace_premium" />,
    },
    {
      key: "warehouse",
      label: "Storage",
      icon: <MaterialIcon name="inventory_2" />,
    },
    {
      key: "support",
      label: "Support",
      icon: <MaterialIcon name="support_agent" />,
    },
    {
      key: "seller",
      label: seller ? "Seller studio" : "Start selling",
      icon: <MaterialIcon name="storefront" />,
    },
    ...(admin
      ? [
          {
            key: "admin",
            label: "Administration",
            icon: <MaterialIcon name="admin_panel_settings" />,
          },
          {
            key: "operations",
            label: "Service operations",
            icon: <MaterialIcon name="manage_accounts" />,
          },
        ]
      : []),
    { type: "divider" },
    {
      key: "logout",
      label: "Sign out",
      danger: true,
      icon: <MaterialIcon name="logout" />,
    },
  ];
  return (
    <ConfigProvider
      theme={{
        token: {
          colorPrimary: "#254e40",
          colorText: "#25392f",
          motionDurationFast: "0.16s",
          motionDurationMid: "0.22s",
          motionDurationSlow: "0.28s",
          borderRadius: 8,
          fontFamily: "Inter, ui-sans-serif, system-ui, sans-serif",
          controlHeight: 40,
        },
      }}
    >
      <div className="marketplace-shell">
        <div className="announcement">
          <span>A place for the things you love.</span>
          <a href="#/shops">
            Discover independent shops <MaterialIcon name="storefront" />
          </a>
        </div>
        <header className="market-header">
          <a className="market-logo" href="#/">
            {platformName}<span>THE COLLECTOR'S MARKET</span>
          </a>
          <div className="header-actions">
            {user && <NotificationBell key={user.id} />}
            {user ? (
              <Dropdown
                menu={{
                  items: menu,
                  onClick: ({ key }) =>
                    key === "logout" ? logout() : navigate("/" + key),
                }}
              >
                <Button type="text" icon={<MaterialIcon name="person" />}>
                  {user.displayName || user.username}
                </Button>
              </Dropdown>
            ) : (
              <Button
                type="text"
                icon={<MaterialIcon name="person" />}
                onClick={() => setAuthOpen(true)}
              >
                Sign in
              </Button>
            )}
          </div>
        </header>
        <nav className="market-nav" aria-label="Marketplace">
          <a
            className={route === "/" ? "active" : ""}
            aria-current={route === "/" ? "page" : undefined}
            href="#/"
          >
            Discover
          </a>
          <a
            className={
              route === "/browse" || route.startsWith("/product/")
                ? "active"
                : ""
            }
            aria-current={
              route === "/browse" || route.startsWith("/product/")
                ? "page"
                : undefined
            }
            href="#/browse"
          >
            All collectibles
          </a>
          <a
            className={route.startsWith("/shop") ? "active" : ""}
            aria-current={route.startsWith("/shop") ? "page" : undefined}
            href="#/shops"
          >
            Independent shops
          </a>
          <a
            className={route.startsWith("/grading") ? "active" : ""}
            aria-current={route.startsWith("/grading") ? "page" : undefined}
            href="#/grading"
          >
            Grading
          </a>
          <a
            className={route.startsWith("/warehouse") ? "active" : ""}
            aria-current={route.startsWith("/warehouse") ? "page" : undefined}
            href="#/warehouse"
          >
            Storage
          </a>
          <a
            className={route.startsWith("/auction") ? "active" : ""}
            aria-current={route.startsWith("/auction") ? "page" : undefined}
            href="#/auctions"
          >
            Auctions
          </a>
          <a
            className={route.startsWith("/buying") ? "active" : ""}
            aria-current={route.startsWith("/buying") ? "page" : undefined}
            href="#/buying"
          >
            Buying requests
          </a>
          <span />
          <a
            className={
              route === "/cart" || route === "/checkout"
                ? "bag-button active"
                : "bag-button"
            }
            href="#/cart"
            aria-label="Shopping bag"
          >
            <Badge count={cartCount} size="small" color="#254e40">
              <MaterialIcon name="shopping_bag" />
            </Badge>
            <span>Bag</span>
          </a>
        </nav>
        <main
          className="page-transition"
          key={`${user?.id || "guest"}:${route}`}
        >
          <Feedback error={error} />
          {page}
        </main>
        {(route === "/" ||
          route === "/browse" ||
          route.startsWith("/product/")) && (
          <a
            href="#/cart"
            className="floating-bag"
            aria-label={`Open bag (${cartCount} items)`}
          >
            <Badge count={cartCount} color="#a43955">
              <MaterialIcon name="shopping_bag" />
            </Badge>
          </a>
        )}
        <footer className="market-footer">
          <div>
            <a className="market-logo" href="#/">
              {platformName}<span>THE COLLECTOR'S MARKET</span>
            </a>
            <p>
              For the find. For the story.
              <br />
              For the collector in you.
            </p>
          </div>
          <div>
            <b>Explore</b>
            <a href="#/browse">Marketplace</a>
            <a href="#/shops">Independent shops</a>
          </div>
          <div>
            <b>Your account</b>
            <a href="#/account">Your account</a>
            <a href="#/orders">Orders & support</a>
            <a
              className={route.startsWith("/seller") ? "active" : ""}
              aria-current={route.startsWith("/seller") ? "page" : undefined}
              href="#/seller"
            >
              Seller studio
            </a>
          </div>
          <div className="footer-note">
            <span>BUILT AROUND YOUR PASSION</span>
            <p>Discover. Collect. Pass it on.</p>
            <small>
              Copyright © 2026 project contributors. Licensed under
              AGPL-3.0-only.
              <br />
              Sample catalog imagery is illustrative. Payment and delivery
              follow the platform’s published process.
            </small>
          </div>
        </footer>
        <Modal
          open={gateOpen}
          footer={null}
          onCancel={() => setGateOpen(false)}
          width={800}
        >
          <SignInGate
            requireLogin={() => {
              setGateOpen(false);
              setAuthOpen(true);
            }}
          />
        </Modal>
        <AuthModal
          open={authOpen}
          close={() => setAuthOpen(false)}
          signedIn={(u) => {
            setUser(u);
            setChecking(false);
          }}
        />
      </div>
    </ConfigProvider>
  );
}
