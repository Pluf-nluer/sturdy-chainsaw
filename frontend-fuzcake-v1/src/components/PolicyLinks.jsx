// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
import React from "react";
import "./policy-links.css";
export default function PolicyLinks() {
  return (
    <nav
      className="policy-footer-links"
      aria-label="Policies and account links"
    >
      <a href="/policies/terms">Terms</a>
      <a href="/policies/privacy">Privacy</a>
      <a href="/policies">All policies</a>
      <a href="/sign-in">Your account</a>
      <a href="/shop">Browse products</a>
      <a href="/bag">Your bag</a>
    </nav>
  );
}
