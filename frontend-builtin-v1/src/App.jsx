// Copyright (C) 2026 cxtra contributors.
import { PanelLeftClose, PanelLeftOpen, ArrowUp, Store, ShoppingBag, ShieldCheck } from "lucide-react";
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
import { AdminOrders } from "./marketplace/AdminOrders";
import { platformConfiguration } from "./api/platform";
import Wallet from "./marketplace/Wallet";
import Community from "./marketplace/Community";
import Home from "./marketplace/Home";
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
  const [user, setUser] = useState(null);
  const [checking, setChecking] = useState(true);
  const [authOpen, setAuthOpen] = useState(false);
  const [fuzcakeEnabled, setFuzcakeEnabled] = useState(false);
  const [authMode, setAuthMode] = useState("login");
  const [platformName, setPlatformName] = useState(import.meta.env.VITE_PLATFORM_NAME || "Fuzzy Pancake");
  useEffect(()=>{document.title=platformName;},[platformName]);
  function openAuth(mode="login") {setAuthMode(mode);setAuthOpen(true);}
  useEffect(()=>{let active=true;platformConfiguration().then(value=>{if(active){setFuzcakeEnabled(value.fuzcakeEnabled===true);if(value.name&&!import.meta.env.VITE_PLATFORM_NAME)setPlatformName(value.name);}}).catch(()=>{});return()=>{active=false;};},[]);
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
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const seller = ["SELLER", "ADMIN"].includes(user?.role);
  const admin = user?.role === "ADMIN";
  const protectedRoute =
    [
      "/notifications",
      "/auction-previews",
      "/cart",
      "/checkout",
      "/orders",
      "/account",
      "/wallet",
      "/seller",
      "/admin",
      "/warehouse",
      "/favorites",
      "/support",
      "/operations",
    ].some((p) => route === p) ||
    route.startsWith("/auction-preview/") ||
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
                    "Welcome back.",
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
  else if (route === "/buying") page = <Community {...props} />;
  else if (route === "/favorites") page = <Favorites />;
  else if (route === "/support") page = <Support />;
  else if (route === "/cart") page = <Cart {...props} />;
  else if (route === "/checkout") page = <Checkout key={user.id} {...props} />;
  else if (route === "/orders") page = <Orders />;
  else if (route.startsWith("/order/"))
    page = <OrderDetail key={route} id={decodeURIComponent(route.slice(7))} />;
  else if (route === "/wallet") page = <Wallet />;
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
  else if (route === "/admin/orders") page = admin ? <AdminOrders /> : <SignInGate requireLogin={() => setAuthOpen(true)} title="Administration access required" />;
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
  else if (route === "/") page = <Home />;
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
  const workspace = route.startsWith("/admin") || route === "/operations" ? "admin" : route.startsWith("/seller") ? "seller" : "customer";
  const brand = platformName;
  const customerLinks = [["/", "Discover", "explore"], ["/browse", "Shop", "shopping_bag"], ["/shops", "Stores", "storefront"], ["/auctions", "Auctions", "gavel"], ["/grading", "Grading", "workspace_premium"], ["/buying", "Community", "forum"]];
  const sellerLinks = [["/seller/orders", "Orders", "receipt_long"], ["/seller", "Products & store", "storefront"], ["/seller/auctions", "Auctions", "gavel"], ["/seller/auction-plans", "Auction plans", "event"]];
  const adminLinks = [["/admin", "Administration", "admin_panel_settings"], ["/admin/orders", "Platform orders", "receipt_long"], ["/operations", "Service operations", "manage_accounts"]];
  const links = workspace === "seller" && seller ? sellerLinks : workspace === "admin" && admin ? adminLinks : customerLinks;
  return (
    <ConfigProvider theme={{ token: {colorPrimary: "#263b62", colorText: "#192539", borderRadius: 12, controlHeight: 42, fontFamily: "Inter, ui-sans-serif, system-ui, sans-serif", motionDurationFast: "0.16s", motionDurationMid: "0.22s", motionDurationSlow: "0.28s"} }}>
      <div className={"marketplace-shell workspace-" + workspace}>
        <a className="skip-link" href="#main-content">Skip to content</a>
        <header className="market-header">
          <a className="market-logo" href="#/">{brand}<span>FIND SOMETHING WORTH KEEPING</span></a>
          <div className="header-actions">
            {user && <NotificationBell key={user.id} />}
            <a className="header-bag" href="#/cart" aria-label="Shopping bag"><ShoppingBag size={20} /><Badge count={cartCount} size="small" /></a>
            {user ? <Dropdown menu={{items: menu, onClick: ({key}) => key === "logout" ? logout() : navigate("/" + key)}}><Button type="text" icon={<MaterialIcon name="person" />}>{user.displayName || user.username}</Button></Dropdown>
            : <><Button type="text" onClick={() => openAuth()}>Sign in</Button><Button type="primary" onClick={() => openAuth("register")}>Create account</Button></>}
          </div>
        </header>
        <nav className="market-nav" aria-label={workspace === "customer" ? "Marketplace" : "Workspace navigation"}>
          {links.map(([url,label,icon]) => <a key={url} href={"#"+url} className={route === url ? "active" : ""} aria-current={route === url ? "page" : undefined}><MaterialIcon name={icon} />{label}</a>)}
        </nav>
        <div className={"workspace-layout" + (sidebarOpen ? "" : " sidebar-collapsed")}>
          <aside className="workspace-sidebar" aria-label="Quick access">
            <Button className="sidebar-toggle" type="text" aria-expanded={sidebarOpen} aria-label={sidebarOpen ? "Hide sidebar" : "Show sidebar"} onClick={() => setSidebarOpen(v => !v)} icon={sidebarOpen ? <PanelLeftClose size={19} /> : <PanelLeftOpen size={19} />} />
            {sidebarOpen && <><p className="sidebar-heading">{workspace === "customer" ? "YOUR MARKETPLACE" : "YOUR WORKSPACE"}</p>{links.map(([url,label,icon]) => <a key={url} href={"#"+url} aria-current={route === url ? "page" : undefined}><MaterialIcon name={icon} />{label}</a>)}
            {user && <div className="sidebar-personal"><p className="sidebar-heading">PERSONAL</p>{[["/orders","My orders"],["/favorites","Saved products"],["/notifications","Notifications"],["/account","My account"],...(fuzcakeEnabled?[["/wallet","Fuzcake wallet"]]:[]),["/warehouse","My storage"],["/support","Support"]].map(([url,label])=><a key={url} href={"#"+url}>{label}</a>)}</div>}
            <div className="sidebar-note">Thoughtfully selected.<br/>Independently sold.</div></>}
          </aside>
          <main className="market-main" id="main-content" tabIndex={-1}>
            <div className="workspace-heading"><span>{workspace === "customer" ? "THE MARKETPLACE" : workspace === "seller" ? "SELLER WORKSPACE" : "PLATFORM ADMINISTRATION"}</span><p>{workspace === "customer" ? "Discover your next favourite." : workspace === "seller" ? "Your store. Your next step." : "A clear view of what needs attention."}</p></div>
            {error && <Feedback error={error} />}{page}
          </main>
          {seller && <aside className="workspace-switcher" aria-label="Switch workspace"><span>WORKSPACE</span>{[["customer", "/", "Customer", ShoppingBag], ["seller", "/seller/orders", "Seller", Store], ...(admin ? [["admin", "/admin", "Admin", ShieldCheck]] : [])].map(([key,url,label,Icon]) => <a key={key} href={"#"+url} aria-current={workspace === key ? "page" : undefined}><Icon size={20} /><span>{label}</span></a>)}</aside>}
        </div>
        <a className="floating-bag" href="#/cart" aria-label="Open shopping bag"><ShoppingBag size={22}/><span>Bag</span><Badge count={cartCount} size="small"/></a>
        <Button className="back-top" aria-label="Back to top" icon={<ArrowUp size={19}/>} onClick={() => window.scrollTo({top:0, behavior:window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth"})}/>
        <footer className="market-footer"><div><b>{brand}</b><p>A marketplace built around people and the things they love.</p></div><div><a href="#/shops">Explore stores</a><a href="#/grading">Grading services</a><a href="#/support">Help & support</a></div><div><small>Copyright © 2026 rango-udi.<br/>AGPL-3.0-only. Third-party notices retained.</small></div></footer>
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
          initialMode={authMode}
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
