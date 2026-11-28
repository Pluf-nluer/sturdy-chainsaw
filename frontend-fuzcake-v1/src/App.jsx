// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
import PolicyLinks from "./components/PolicyLinks";
import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpRight,
  Search,
  X,
  RefreshCw,
  Compass,
  CircleAlert,
  UserRound,
} from "lucide-react";
import { readBrands } from "./api/brands";
import BrandCard from "./brands/BrandCard";
import DetailsDialog from "./brands/DetailsDialog";
const groups = [
  { id: "all", name: "All identities" },
  { id: "bank", name: "Banking" },
  { id: "wallet", name: "Wallets" },
  { id: "delivery", name: "Delivery" },
];
const matches = (brand, group) =>
  group === "all" ||
  (group === "bank" ? brand.kind === "bank" : brand.kind.endsWith(group));
export default function App() {
  const [state, setState] = useState({
      status: "loading",
      brands: [],
      error: null,
    }),
    [revision, setRevision] = useState(0),
    [category, setCategory] = useState("all"),
    [query, setQuery] = useState(""),
    [dialog, setDialog] = useState(null),
    [materialReady, setMaterialReady] = useState(false),
    [showTop, setShowTop] = useState(false);
  const searchRef = useRef(null);
  useEffect(() => {
    const controller = new AbortController();
    setState((old) => ({
      ...old,
      status: old.brands.length ? "refreshing" : "loading",
      error: null,
    }));
    readBrands({ signal: controller.signal })
      .then((brands) => {
        if (!controller.signal.aborted)
          setState({ status: "ready", brands, error: null });
      })
      .catch((error) => {
        if (!controller.signal.aborted) {
          setState((old) => ({
            ...old,
            brands: error.status === 404 ? [] : old.brands,
            status: "error",
            error: error.message,
          }));
          if (error.status === 404)
            setDialog((old) => (old?.type === "brand" ? null : old));
        }
      });
    return () => controller.abort();
  }, [revision]);
  useEffect(() => {
    let active = true;
    document.fonts
      ?.load('20px "Material Symbols Rounded"', "info")
      .then((faces) => {
        if (active)
          setMaterialReady(
            faces.length > 0 && faces.every((face) => face.status === "loaded"),
          );
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);
  useEffect(() => {
    const onScroll = () => setShowTop(window.scrollY > 700);
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);
  const visible = useMemo(() => {
    const term = query.trim().toLocaleLowerCase("en");
    return state.brands.filter(
      (brand) =>
        matches(brand, category) &&
        (!term ||
          [brand.name, brand.specialty, brand.description].some((text) =>
            text.toLocaleLowerCase("en").includes(term),
          )),
    );
  }, [state.brands, category, query]);
  const reset = () => {
    setQuery("");
    setCategory("all");
    searchRef.current?.focus();
  };
  return (
    <>
      <a href="#main" className="skip-link">
        Skip to the collection
      </a>
      <header className="site-header">
        <a
          href="#main"
          className="site-wordmark"
          aria-label="Fuzcake Universe, brand collection"
        >
          <Compass size={25} strokeWidth={1.4} aria-hidden="true" />
          <span>
            fuzcake
            <span className="wordmark-divider" />
            universe
          </span>
        </a>
        <a href="/sign-in" className="collection-link account-nav-link">
          Account
          <UserRound size={17} aria-hidden="true" />
        </a>
        <a
          className="collection-link wallet-nav-link"
          href="/wallet"
          aria-label="Your wallet"
        >
          Your wallet
          <ArrowUpRight size={17} aria-hidden="true" />
        </a>
        <button
          className="collection-link"
          type="button"
          aria-label="About this world"
          onClick={(event) =>
            setDialog({ type: "collection", opener: event.currentTarget })
          }
        >
          About this world
          <ArrowUpRight size={17} aria-hidden="true" />
        </button>
      </header>
      <main id="main">
        <section className="intro" aria-labelledby="intro-title">
          <div>
            <p className="eyebrow">THE BRAND COLLECTION</p>
            <h1 id="intro-title">
              A little world of <em>distinct identities.</em>
            </h1>
          </div>
          <div className="intro-aside">
            <p>
              Meet the banks, wallets and delivery services of Fuzcake.
              Different names. Different personalities. A shared attention to
              the little things.
            </p>
            <a href="#collection" className="explore-link">
              Explore the collection
              <ArrowDown size={19} aria-hidden="true" />
            </a>
            <div className="intro-note">
              <span>
                {state.brands.length
                  ? String(state.brands.length).padStart(2, "0")
                  : " "}
              </span>
              <p>
                Original identities.
                <br />
                One shared universe.
              </p>
            </div>
          </div>
        </section>
        <section
          id="collection"
          className="collection-section"
          aria-labelledby="collection-title"
        >
          <div className="collection-heading">
            <div>
              <p className="eyebrow">
                FAMILIAR PURPOSES, ORIGINAL PERSONALITIES
              </p>
              <h2 id="collection-title">Find your kind of character.</h2>
            </div>
            <button
              className="icon-button refresh-button"
              aria-label="Refresh collection"
              onClick={() => setRevision((value) => value + 1)}
              disabled={
                state.status === "loading" || state.status === "refreshing"
              }
            >
              <RefreshCw
                size={20}
                aria-hidden="true"
                className={state.status === "refreshing" ? "is-spinning" : ""}
              />
            </button>
          </div>
          <div className="collection-tools">
            <div
              className="category-filters"
              role="group"
              aria-label="Filter brands by category"
            >
              {groups.map((group) => (
                <button
                  type="button"
                  key={group.id}
                  aria-pressed={category === group.id}
                  onClick={() => setCategory(group.id)}
                >
                  {group.name}
                  <span>
                    {state.brands.length
                      ? state.brands.filter((brand) => matches(brand, group.id))
                          .length
                      : ""}
                  </span>
                </button>
              ))}
            </div>
            <div className="search-field">
              <Search size={18} aria-hidden="true" />
              <label className="sr-only" htmlFor="brand-search">
                Search brands
              </label>
              <input
                id="brand-search"
                ref={searchRef}
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Search the collection"
                type="search"
                autoComplete="off"
                spellCheck="false"
              />
              {query && (
                <button
                  type="button"
                  aria-label="Clear search"
                  onClick={() => {
                    setQuery("");
                    searchRef.current?.focus();
                  }}
                >
                  <X size={17} aria-hidden="true" />
                </button>
              )}
            </div>
          </div>
          <div
            className="collection-feedback"
            aria-live="polite"
            aria-atomic="true"
          >
            {state.status === "refreshing"
              ? "Refreshing the collection…"
              : state.status === "ready"
                ? `${visible.length} ${visible.length === 1 ? "identity" : "identities"}${category !== "all" || query ? " found" : ""}`
                : null}
          </div>
          {state.status === "error" && (
            <div role="alert" className="state-panel error-panel">
              <CircleAlert size={25} aria-hidden="true" />
              <div>
                <h3>We couldn’t load the collection.</h3>
                <p>{state.error}</p>
              </div>
              <button
                className="text-link"
                onClick={() => setRevision((value) => value + 1)}
              >
                Try again
                <RefreshCw size={16} aria-hidden="true" />
              </button>
            </div>
          )}
          {state.status === "loading" && (
            <>
              <p role="status" className="loading-label">
                Loading the collection…
              </p>
              <div className="brand-grid" aria-hidden="true">
                {Array.from({ length: 6 }, (_, i) => (
                  <div className="skeleton-card" key={i} />
                ))}
              </div>
            </>
          )}
          {state.brands.length > 0 && (
            <div
              className="brand-grid"
              aria-busy={state.status === "refreshing"}
            >
              {visible.map((brand) => (
                <BrandCard
                  key={brand.id}
                  brand={brand}
                  materialReady={materialReady}
                  onAbout={(item, opener) =>
                    setDialog({ type: "brand", brand: item, opener })
                  }
                />
              ))}
            </div>
          )}
          {state.status === "ready" && !visible.length && (
            <div className="state-panel empty-panel">
              <Search size={28} aria-hidden="true" />
              <h3>No brands found.</h3>
              <p>Try a different name or explore the whole collection.</p>
              <button className="solid-button" onClick={reset}>
                Show all identities
              </button>
            </div>
          )}
        </section>
        <aside className="collection-disclaimer">
          <Compass size={23} strokeWidth={1.4} aria-hidden="true" />
          <p>
            A fictional world, thoughtfully made.
            <span>
              These identities are part of the Fuzcake experience. No real money
              is moved and no parcels are booked here.
            </span>
          </p>
          <button
            className="text-link"
            onClick={(event) =>
              setDialog({ type: "collection", opener: event.currentTarget })
            }
          >
            Meet the universe
            <ArrowUpRight size={17} aria-hidden="true" />
          </button>
        </aside>
      </main>
      <footer className="site-footer">
        <PolicyLinks />
        <p>
          Fuzcake Universe by{" "}
          <a
            href="https://github.com/rango-udi"
            target="_blank"
            rel="noreferrer"
          >
            rango-udi
          </a>
        </p>
        <button
          onClick={(event) =>
            setDialog({ type: "collection", opener: event.currentTarget })
          }
        >
          Credits & licenses
        </button>
        <span>Original collection · CC BY 4.0</span>
      </footer>
      {showTop && (
        <button
          className="back-to-top icon-button"
          aria-label="Back to top"
          onClick={() =>
            window.scrollTo({
              top: 0,
              behavior: window.matchMedia("(prefers-reduced-motion: reduce)")
                .matches
                ? "instant"
                : "smooth",
            })
          }
        >
          <ArrowUp size={21} aria-hidden="true" />
        </button>
      )}
      {dialog && (
        <DetailsDialog
          opener={dialog.opener}
          restoreFocusRef={searchRef}
          brand={dialog.type === "brand" ? dialog.brand : null}
          onClose={() => setDialog(null)}
        />
      )}
    </>
  );
}
