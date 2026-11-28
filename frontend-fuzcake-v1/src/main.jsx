// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
import React from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import Shop from "./shop/Shop";
import BagPage from "./bag/BagPage";
import WalletApp from "./wallet/WalletApp";
import AccountPage from "./accounts/AccountPage";
import PolicyPage from "./policies/PolicyPage";
import SecurityPage from "./accounts/SecurityPage";
import "./fonts.css";
import "./styles.css";
const decodeSegment = (value) => {
  try {
    return decodeURIComponent(value);
  } catch {
    return value;
  }
};
const path = window.location.pathname.replace(/\/+$/, ""),
  parts = path.split("/").filter(Boolean);
let view = <App />;
if (path === "/bag") view = <BagPage />;
else if (path === "/shop") view = <Shop />;
else if (parts[0] === "products" && parts.length === 2)
  view = <Shop mode="product" id={decodeSegment(parts[1])} />;
else if (path === "/stores") view = <Shop mode="stores" />;
else if (parts[0] === "stores" && parts.length === 2)
  view = <Shop mode="store" slug={decodeSegment(parts[1])} />;
else if (path === "/wallet") view = <WalletApp />;
else if (
  [
    "/verify-email",
    "/forgot-password",
    "/reset-password",
    "/account/security",
  ].includes(path)
)
  view = (
    <SecurityPage
      mode={
        {
          "/verify-email": "verify",
          "/forgot-password": "recover",
          "/reset-password": "reset",
          "/account/security": "change",
        }[path]
      }
    />
  );
else if (path === "/register" || path === "/sign-in")
  view = <AccountPage mode={path === "/register" ? "register" : "sign-in"} />;
else if (parts[0] === "policies")
  view = <PolicyPage slug={parts[1]} version={parts[2]} />;
else if (parts[0] === "account" && parts[1] === "policies")
  view = <PolicyPage accepted slug={parts[2]} />;
createRoot(document.getElementById("root")).render(
  <React.StrictMode>{view}</React.StrictMode>,
);
