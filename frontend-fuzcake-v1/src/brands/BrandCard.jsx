// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
import React from "react";
import {
  WalletCards,
  Landmark,
  CookingPot,
  Gem,
  CreditCard,
  Ribbon,
  Citrus,
  Truck,
  Zap,
  BadgeInfo,
  ArrowUpRight,
} from "lucide-react";
const icons = {
  "wallet-cards": WalletCards,
  landmark: Landmark,
  "cooking-pot": CookingPot,
  gem: Gem,
  "credit-card": CreditCard,
  ribbon: Ribbon,
  citrus: Citrus,
  truck: Truck,
  zap: Zap,
};
export const kindNames = {
  "platform-wallet": "Platform wallet",
  bank: "Banking",
  "external-wallet": "Digital wallet",
  "platform-delivery": "Platform delivery",
  "seller-delivery": "Independent delivery",
};
export function BrandIcon({ brand, size = 32 }) {
  const Icon = icons[brand.icon.name] || BadgeInfo;
  return <Icon size={size} strokeWidth={1.5} aria-hidden="true" />;
}
export function InfoIcon({ materialReady }) {
  return materialReady ? (
    <span className="material-icon" aria-hidden="true">
      info
    </span>
  ) : (
    <BadgeInfo size={19} strokeWidth={1.5} aria-hidden="true" />
  );
}
export default function BrandCard({ brand, onAbout, materialReady }) {
  return (
    <article
      className={`brand-card brand-card--${brand.id}`}
      aria-labelledby={`title-${brand.id}`}
    >
      <div className={`brand-art brand-art--${brand.id}`} data-brand={brand.id}>
        <div className="brand-art__top">
          <span className="brand-type">{kindNames[brand.kind]}</span>
          <BrandIcon brand={brand} />
        </div>
        <h3 className="brand-wordmark" id={`title-${brand.id}`}>
          {brand.name}
        </h3>
        <p className="brand-tagline">{brand.tagline}</p>
        <span className="brand-art__rule" aria-hidden="true" />
      </div>
      <div className="brand-card__caption">
        <p>{brand.specialty}</p>
        <button
          className="about-button"
          type="button"
          onClick={(event) => onAbout(brand, event.currentTarget)}
          aria-label={`About ${brand.name}`}
        >
          <InfoIcon materialReady={materialReady} />
          <span>About</span>
          <ArrowUpRight size={16} aria-hidden="true" />
        </button>
      </div>
    </article>
  );
}
