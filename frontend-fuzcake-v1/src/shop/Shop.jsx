// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
import React, {
  useEffect,
  useLayoutEffect,
  useId,
  useRef,
  useState,
} from "react";
import {
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  ArrowUpRight,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Clock3,
  ImageOff,
  LayoutGrid,
  Maximize2,
  PanelLeftClose,
  PanelLeftOpen,
  RefreshCw,
  Search,
  ShieldCheck,
  ShoppingBag,
  SlidersHorizontal,
  Store as StoreIcon,
  Trash2,
  X,
} from "lucide-react";
import * as api from "../api/catalog";
import { readHistory, saveHistory, rememberSearch } from "./history";
import PolicyLinks from "../components/PolicyLinks";
import { BagLink, PurchaseControls } from "../bag/BagControls";
import AdvancedFilters from "./AdvancedFilters";
import {
  initialSearch,
  emptyFilters,
  productOrders,
  storeOrders,
  stockChoices,
  countryName,
  validateFilters,
} from "./searchOptions";
import "./shop.css";
export const availability = {
  IN_STOCK: "In stock",
  LOW_STOCK: "Low stock",
  OUT_OF_STOCK: "Out of stock",
};
const query = new URLSearchParams(window.location.search);
export const productLink = (p, back = "/shop") =>
  `/products/${encodeURIComponent(p.id)}?back=${encodeURIComponent(back)}`;
function useRead(loader, deps, enabled = true) {
  const [revision, setRevision] = useState(0),
    [state, setState] = useState({ loading: true, data: null, error: "" });
  const scope = JSON.stringify([deps, revision, enabled]);
  useEffect(() => {
    let active = true;
    setState({ scope, loading: true, data: null, error: "" });
    if (!enabled)
      return () => {
        active = false;
      };
    loader()
      .then((data) => {
        if (active) setState({ scope, loading: false, data, error: "" });
      })
      .catch((error) => {
        if (active)
          setState({
            scope,
            loading: false,
            data: null,
            error:
              error.message ||
              "This collection is unavailable. Please try again.",
          });
      });
    return () => {
      active = false;
    };
  }, [scope]);
  // A new cursor/filter must never render the previous page as current, even
  // during the render before its effect starts. Old responses are also ignored.
  const current =
    state.scope === scope ? state : { loading: true, data: null, error: "" };
  return { ...current, retry: () => setRevision((v) => v + 1) };
}
function Picture({ url, alt, className = "", eager = false }) {
  const src = api.mediaUrl(url),
    [failed, setFailed] = useState(false);
  useEffect(() => setFailed(false), [src]);
  return src && !failed ? (
    <img
      className={className}
      src={src}
      alt={alt || "Product photograph"}
      loading={eager ? "eager" : "lazy"}
      referrerPolicy="no-referrer"
      onError={() => setFailed(true)}
    />
  ) : (
    <div className={"shop-image-fallback " + className}>
      <ImageOff size={32} aria-hidden="true" />
      <span>Image unavailable</span>
    </div>
  );
}
function Popover({ label, icon: Icon = SlidersHorizontal, children }) {
  const [open, setOpen] = useState(false),
    [visible, setVisible] = useState(false),
    [position, setPosition] = useState({
      left: 20,
      top: 100,
      width: 300,
      maxHeight: 400,
    });
  const ref = useRef(null),
    trigger = useRef(null),
    panel = useRef(null),
    timer = useRef(null),
    id = useId();
  function close() {
    setOpen(false);
    clearTimeout(timer.current);
    timer.current = setTimeout(
      () => setVisible(false),
      window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 170,
    );
  }
  useLayoutEffect(() => {
    if (!visible) return;
    const place = () => {
      const box = trigger.current.getBoundingClientRect(),
        width = Math.min(340, window.innerWidth - 40),
        desired = Math.min(
          580,
          (panel.current?.scrollHeight || 400) + 2,
          window.innerHeight - 40,
        );
      const below = window.innerHeight - box.bottom - 28;
      const above = box.top - 28;
      const down = below >= Math.min(desired, 280) || below >= above;
      const height = Math.max(0, Math.min(desired, down ? below : above));
      setPosition({
        left: Math.max(20, Math.min(box.left, window.innerWidth - width - 20)),
        top: Math.max(
          20,
          Math.min(
            down ? box.bottom + 8 : box.top - height - 8,
            window.innerHeight - height - 20,
          ),
        ),
        width,
        maxHeight: height,
      });
    };
    place();
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    const observer =
      typeof MutationObserver !== "undefined"
        ? new MutationObserver(place)
        : null;
    if (panel.current)
      observer?.observe(panel.current, {
        childList: true,
        subtree: true,
        characterData: true,
      });
    return () => {
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", place, true);
      observer?.disconnect();
    };
  }, [visible]);
  useEffect(() => {
    const outside = (e) => {
      if (open && !ref.current?.contains(e.target)) close();
    };
    const key = (e) => {
      if (e.key === "Escape" && open) {
        close();
        trigger.current?.focus();
      }
    };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("keydown", key);
    };
  }, [open]);
  useEffect(() => () => clearTimeout(timer.current), []);
  return (
    <div className="shop-popover" ref={ref}>
      <button
        type="button"
        ref={trigger}
        className="shop-tool"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => {
          if (open) close();
          else {
            clearTimeout(timer.current);
            setVisible(true);
            setOpen(true);
          }
        }}
      >
        <Icon size={17} aria-hidden="true" />
        {label}
        <ChevronDown size={15} aria-hidden="true" />
      </button>
      {visible && (
        <div
          ref={panel}
          style={{ position: "fixed", ...position }}
          className={"shop-popover-panel " + (open ? "is-open" : "")}
          id={id}
          aria-hidden={!open}
          inert={open ? undefined : ""}
        >
          {children(() => {
            close();
            trigger.current?.focus();
          }, open)}
        </div>
      )}
    </div>
  );
}
function ReadState({ state, children }) {
  if (state.loading)
    return (
      <div className="shop-loading" role="status">
        <span />
        Opening the collection…
      </div>
    );
  if (state.error)
    return (
      <section className="shop-state" role="alert">
        <h2>This collection needs another look.</h2>
        <p>{state.error}</p>
        <button className="solid-button" onClick={state.retry}>
          <RefreshCw size={17} aria-hidden="true" />
          Try again
        </button>
      </section>
    );
  return children(state.data);
}
function Pagination({ page, index, previous, next }) {
  return (
    <nav className="shop-pagination" aria-label="Results pages">
      <button className="shop-tool" onClick={previous} disabled={!index}>
        <ChevronLeft size={17} aria-hidden="true" />
        Previous results
      </button>
      <span>{index === 0 ? "First results" : `Results page ${index + 1}`}</span>
      <button className="shop-tool" onClick={next} disabled={!page?.hasNext}>
        Next results
        <ChevronRight size={17} aria-hidden="true" />
      </button>
    </nav>
  );
}
function ProductCards({ rows, back }) {
  return (
    <div className="shop-product-grid">
      {rows.map((p) => (
        <article className="shop-product-card" key={p.id}>
          <a href={productLink(p, back)} className="shop-product-photo">
            <Picture
              url={p.thumbnailUrl || p.media[0]?.url}
              alt={p.thumbnailAlt || p.name}
            />
            <ArrowUpRight
              size={20}
              className="shop-card-arrow"
              aria-hidden="true"
            />
          </a>
          <div className="shop-card-copy">
            <p className="shop-category">
              {p.category?.name || "The collection"}
            </p>
            <h2>
              <a href={productLink(p, back)}>{p.name}</a>
            </h2>
            <p className="shop-card-price">{api.priceLabel(p)}</p>
            {p.availability ? (
              <p className={"shop-stock " + p.availability.toLowerCase()}>
                {availability[p.availability]}
              </p>
            ) : (
              <p className="shop-stock-unknown">Availability not confirmed</p>
            )}
            {p.store && (
              <a
                className="shop-seller-link"
                href={"/stores/" + encodeURIComponent(p.store.slug)}
              >
                <StoreIcon size={14} aria-hidden="true" />
                {p.store.name}
              </a>
            )}
          </div>
        </article>
      ))}
    </div>
  );
}
function DeviceHistory({ kind, maximum, onSearch, version }) {
  const [data, setData] = useState(() => readHistory(kind));
  useEffect(() => {
    setData(readHistory(kind));
  }, [kind, version]);
  useEffect(() => {
    const update = () => setData(readHistory(kind));
    window.addEventListener("storage", update);
    return () => window.removeEventListener("storage", update);
  }, [kind]);
  const change = (value) => setData(saveHistory(kind, value));
  return (
    <Popover label="Search history" icon={Clock3}>
      {(close) => (
        <>
          <h3>Your device history</h3>
          <p>
            Saved only on this browser for {kind}. It is not synced to an
            account or used for activity tracking.
          </p>
          <button
            className="shop-history-switch"
            role="switch"
            aria-checked={data.enabled}
            onClick={() => change({ ...data, enabled: !data.enabled })}
          >
            <span className={data.enabled ? "is-on" : ""}>
              <Check size={13} aria-hidden="true" />
            </span>
            Save future searches
          </button>
          {!data.available && (
            <p role="status">
              Device storage is unavailable. Searches are not being saved.
            </p>
          )}
          {!data.entries.length && (
            <p>
              {data.enabled
                ? "No saved searches yet. Future searches will be saved on this device."
                : "No saved searches. Saving is off until you choose to turn it on."}
            </p>
          )}
          <div className="shop-history-list">
            {data.entries.map((e) => (
              <div key={e.term}>
                <button
                  disabled={e.term.length > maximum}
                  onClick={() => {
                    onSearch(e.term);
                    close();
                  }}
                >
                  <Search size={14} aria-hidden="true" />
                  {e.term}
                </button>
                <button
                  className="icon-button"
                  aria-label={"Remove search " + e.term}
                  onClick={() =>
                    change({
                      ...data,
                      entries: data.entries.filter(
                        (row) => row.term !== e.term,
                      ),
                    })
                  }
                >
                  <X size={14} aria-hidden="true" />
                </button>
              </div>
            ))}
          </div>
          {data.entries.length > 0 && (
            <button
              className="text-link"
              onClick={() => change({ ...data, entries: [] })}
            >
              <Trash2 size={15} aria-hidden="true" />
              Clear device history
            </button>
          )}
          <p>
            Up to 1,000 searches per list. Turning saving off keeps existing
            searches until you delete them. Browser suggestions are managed
            separately by your browser.
          </p>
        </>
      )}
    </Popover>
  );
}
export default function Shop({ mode = "products", id = null, slug = null }) {
  const directory = mode === "stores",
    detail = mode === "product" || mode === "store";
  const [initial] = useState(() => initialSearch(directory));
  const orders = directory ? storeOrders : productOrders;
  const [sidebar, setSidebar] = useState(
      () => !window.matchMedia("(max-width: 760px)").matches,
    ),
    [top, setTop] = useState(false),
    [search, setSearch] = useState(initial.search),
    [draft, setDraft] = useState(initial.search),
    [category, setCategory] = useState(initial.category),
    [order, setOrder] = useState(initial.order),
    [filters, setFilters] = useState(initial.filters),
    [cursors, setCursors] = useState([null]),
    [index, setIndex] = useState(0),
    [historyVersion, setHistoryVersion] = useState(0);
  const configuration = useRead(api.browseSettings, []),
    categoryState = useRead(() => api.categories(), []),
    [categoryPages, setCategoryPages] = useState(null),
    [categoryBusy, setCategoryBusy] = useState(false),
    [categoryError, setCategoryError] = useState("");
  const settings = configuration.data,
    after = cursors[index];
  const results = useRead(
    async () => {
      if (!settings) return null;
      if (mode === "product") return api.product(id);
      if (mode === "store") return api.store(slug);
      if (!orders.some(([key]) => key === order))
        throw new Error(
          "Choose a supported sort option or clear the search options in this link.",
        );
      const applied = validateFilters(filters, directory, settings);
      return directory
        ? api.stores({
            search,
            after,
            first: settings.defaultPageSize,
            seller: applied.seller,
            country: applied.country,
            order,
          })
        : api.products({
            search,
            category: category || null,
            order,
            after,
            first: settings.defaultPageSize,
            ...(applied.minimumPrice || applied.maximumPrice || applied.stock
              ? {
                  minimumPrice: applied.minimumPrice,
                  maximumPrice: applied.maximumPrice,
                  stock: applied.stock,
                }
              : {}),
          });
    },
    [mode, id, slug, search, category, order, filters, after, settings],
    !!settings,
  );
  useEffect(() => {
    const scroll = () => setTop(window.scrollY > 600);
    window.addEventListener("scroll", scroll, { passive: true });
    return () => window.removeEventListener("scroll", scroll);
  }, []);
  useEffect(() => {
    if (detail) return;
    const params = new URLSearchParams();
    if (search) params.set("q", search);
    if (category && !directory) params.set("category", category);
    if (order !== (directory ? "DIRECTORY" : "NAME_ASC"))
      params.set("order", order);
    for (const [key, value] of Object.entries(
      directory
        ? { seller: filters.seller, country: filters.country }
        : {
            min: filters.minimumPrice,
            max: filters.maximumPrice,
            stock: filters.stock,
          },
    ))
      if (value) params.set(key, value);
    window.history.replaceState(
      null,
      "",
      `${directory ? "/stores" : "/shop"}${params.size ? "?" + params : ""}`,
    );
  }, [search, category, order, filters, directory, detail]);
  const reset = () => {
    setIndex(0);
    setCursors([null]);
  };
  function searchFor(value) {
    const term = value.trim();
    if (!settings || term.length > settings.searchMaxLength) return;
    setDraft(term);
    setSearch(term);
    reset();
    rememberSearch(directory ? "stores" : "products", term);
    setHistoryVersion((v) => v + 1);
  }
  async function moreCategories() {
    if (categoryBusy) return;
    setCategoryBusy(true);
    setCategoryError("");
    try {
      const current = categoryPages || categoryState.data;
      const next = await api.categories(current.end);
      if (next.hasNext && next.end === current.end)
        throw new Error(
          "More categories could not be confirmed. Please try again.",
        );
      setCategoryPages({
        ...next,
        rows: [
          ...current.rows,
          ...next.rows.filter(
            (r) => !current.rows.some((old) => old.id === r.id),
          ),
        ],
      });
    } catch (error) {
      setCategoryError(error.message);
    } finally {
      setCategoryBusy(false);
    }
  }
  const currentCategories = categoryPages || categoryState.data;
  function next() {
    if (!results.data?.hasNext || !results.data.end || results.loading) return;
    setCursors((old) => [...old.slice(0, index + 1), results.data.end]);
    setIndex((v) => v + 1);
    document
      .getElementById("shop-results-heading")
      ?.focus({ preventScroll: true });
  }
  const back = window.location.pathname + window.location.search;
  const pagination = !detail && results.data && (
    <Pagination
      page={results.data}
      index={index}
      previous={() => setIndex((v) => Math.max(0, v - 1))}
      next={next}
    />
  );
  return (
    <div className="shop-app">
      <a className="skip-link" href="#shop-main">
        Skip to collection
      </a>
      <header className="site-header shop-header">
        <a className="site-wordmark" href="/shop">
          <ShoppingBag size={25} aria-hidden="true" />
          <span>
            fuzcake
            <span className="wordmark-divider" />
            the collection
          </span>
        </a>
        <nav aria-label="Main navigation">
          <a
            href="/shop"
            aria-current={!directory && mode !== "store" ? "page" : undefined}
          >
            Products
          </a>
          <a
            href="/stores"
            aria-current={directory || mode === "store" ? "page" : undefined}
          >
            Stores
          </a>
          <a
            href="/sign-in"
            className="shop-account-link"
            aria-label="Your account"
          >
            Your account
            <ArrowUpRight size={16} aria-hidden="true" />
          </a>
          <BagLink />
        </nav>
      </header>
      <div className={"shop-layout " + (sidebar && !detail ? "" : "is-wide")}>
        {!detail && (
          <>
            <button
              className="shop-sidebar-toggle shop-tool"
              aria-expanded={sidebar}
              aria-controls="shop-sidebar"
              onClick={() => setSidebar((v) => !v)}
            >
              {sidebar ? (
                <PanelLeftClose size={18} aria-hidden="true" />
              ) : (
                <PanelLeftOpen size={18} aria-hidden="true" />
              )}
              {sidebar ? "Hide navigation" : "Show navigation"}
            </button>
            <aside
              id="shop-sidebar"
              className={"shop-sidebar " + (sidebar ? "is-open" : "")}
              aria-hidden={!sidebar}
              inert={sidebar ? undefined : ""}
            >
              <p className="eyebrow">BROWSE YOUR WAY</p>
              <a href="/shop" className={!directory ? "is-active" : ""}>
                <LayoutGrid size={17} aria-hidden="true" />
                Products
              </a>
              <a href="/stores" className={directory ? "is-active" : ""}>
                <StoreIcon size={17} aria-hidden="true" />
                Stores
              </a>
              {!directory && (
                <section>
                  <h2>Categories</h2>
                  <button
                    className={!category ? "is-active" : ""}
                    aria-pressed={!category}
                    onClick={() => {
                      setCategory("");
                      reset();
                    }}
                  >
                    All categories
                  </button>
                  <ReadState state={categoryState}>
                    {() => (
                      <>
                        {currentCategories?.rows.map((c) => (
                          <button
                            key={c.id}
                            aria-pressed={category === c.id}
                            className={category === c.id ? "is-active" : ""}
                            onClick={() => {
                              setCategory(c.id);
                              reset();
                            }}
                          >
                            {c.name}
                          </button>
                        ))}
                        {currentCategories?.hasNext && (
                          <button
                            disabled={categoryBusy}
                            onClick={moreCategories}
                          >
                            {categoryBusy
                              ? "Opening categories…"
                              : "More categories"}
                            <ChevronDown size={15} aria-hidden="true" />
                          </button>
                        )}
                        {categoryError && <p role="alert">{categoryError}</p>}
                      </>
                    )}
                  </ReadState>
                  <p>
                    Top-level categories from the published catalog. Product
                    details can link to a more specific category.
                  </p>
                </section>
              )}
              <a href="/">
                About this world
                <ArrowUpRight size={15} aria-hidden="true" />
              </a>
              <a href="/policies">
                Policies
                <ArrowUpRight size={15} aria-hidden="true" />
              </a>
            </aside>
          </>
        )}
        <main id="shop-main" className="shop-main">
          <ReadState state={configuration}>
            {() =>
              detail ? (
                <ReadState state={results}>
                  {(record) =>
                    record ? (
                      mode === "product" ? (
                        <ProductDetail product={record} />
                      ) : (
                        <StoreDetail store={record} settings={settings} />
                      )
                    ) : (
                      <section className="shop-state">
                        <h1>
                          {mode === "product"
                            ? "This product is no longer available."
                            : "This store is not available."}
                        </h1>
                        <p>
                          It may have been removed or is not currently open to
                          visitors.
                        </p>
                        <a
                          className="solid-button"
                          href={mode === "product" ? "/shop" : "/stores"}
                        >
                          Back to the collection
                          <ArrowRight size={17} aria-hidden="true" />
                        </a>
                      </section>
                    )
                  }
                </ReadState>
              ) : (
                <>
                  <section className="shop-intro">
                    <p className="eyebrow">
                      {directory ? "INDEPENDENT STORES" : "THE OPEN COLLECTION"}
                    </p>
                    <h1>
                      {directory ? (
                        <>
                          Good finds.
                          <br />
                          <em>Thoughtful sellers.</em>
                        </>
                      ) : (
                        <>
                          Your next favourite.
                          <br />
                          <em>Waiting to be found.</em>
                        </>
                      )}
                    </h1>
                    <p>
                      {directory
                        ? "Meet the stores behind the collection. Explore their stories, policies and published products."
                        : "Browse published products, compare the details and get to know the people behind them."}
                    </p>
                  </section>
                  <section
                    className="shop-search-section"
                    aria-label={directory ? "Search stores" : "Search products"}
                  >
                    <form
                      className="shop-search"
                      autoComplete="off"
                      onSubmit={(e) => {
                        e.preventDefault();
                        searchFor(draft);
                      }}
                    >
                      <Search size={20} aria-hidden="true" />
                      <label className="sr-only" htmlFor="collection-search">
                        {directory ? "Search stores" : "Search products"}
                      </label>
                      <input
                        id="collection-search"
                        autoComplete="off"
                        spellCheck="false"
                        maxLength={settings.searchMaxLength}
                        value={draft}
                        onChange={(e) => setDraft(e.target.value)}
                        placeholder={
                          directory
                            ? "Find a store by name or description"
                            : "Search the collection"
                        }
                      />
                      <button className="solid-button" type="submit">
                        Search
                        <ArrowRight size={16} aria-hidden="true" />
                      </button>
                    </form>
                    <div className="shop-tools">
                      <DeviceHistory
                        kind={directory ? "stores" : "products"}
                        maximum={settings.searchMaxLength}
                        onSearch={searchFor}
                        version={historyVersion}
                      />
                      <Popover label="Advanced filters">
                        {(close, open) => (
                          <AdvancedFilters
                            directory={directory}
                            applied={filters}
                            settings={settings}
                            onApply={(value) => {
                              setFilters(value);
                              reset();
                            }}
                            onClose={close}
                            open={open}
                          />
                        )}
                      </Popover>
                      {
                        <Popover label="Sort results">
                          {(close) => (
                            <>
                              <h3>
                                {directory ? "Sort stores" : "Sort products"}
                              </h3>
                              {orders.map(([value, label]) => (
                                <button
                                  className="shop-sort-choice"
                                  key={value}
                                  aria-pressed={order === value}
                                  onClick={() => {
                                    setOrder(value);
                                    reset();
                                    close();
                                  }}
                                >
                                  {label}
                                  {order === value && (
                                    <Check size={16} aria-hidden="true" />
                                  )}
                                </button>
                              ))}
                            </>
                          )}
                        </Popover>
                      }
                      <button
                        className="shop-tool"
                        onClick={results.retry}
                        disabled={results.loading}
                      >
                        <RefreshCw size={16} aria-hidden="true" />
                        Refresh
                      </button>
                    </div>
                  </section>
                  {(search ||
                    category ||
                    order !== (directory ? "DIRECTORY" : "NAME_ASC") ||
                    Object.values(filters).some(Boolean)) && (
                    <div className="shop-active-filters">
                      {search && (
                        <button
                          onClick={() => {
                            setSearch("");
                            setDraft("");
                            reset();
                          }}
                        >
                          Search: {search}
                          <X size={14} aria-hidden="true" />
                        </button>
                      )}
                      {category && !directory && (
                        <button
                          onClick={() => {
                            setCategory("");
                            reset();
                          }}
                        >
                          Category:{" "}
                          {currentCategories?.rows.find(
                            (c) => c.id === category,
                          )?.name || "Selected category"}
                          <X size={14} aria-hidden="true" />
                        </button>
                      )}
                      {Object.entries(
                        directory
                          ? { seller: filters.seller, country: filters.country }
                          : {
                              minimumPrice: filters.minimumPrice,
                              maximumPrice: filters.maximumPrice,
                              stock: filters.stock,
                            },
                      )
                        .filter(([, value]) => value)
                        .map(([key, value]) => (
                          <button
                            key={key}
                            onClick={() => {
                              setFilters((old) => ({ ...old, [key]: "" }));
                              reset();
                            }}
                          >
                            {
                              {
                                seller: "Seller",
                                country: "Store location",
                                minimumPrice: "Minimum starting price",
                                maximumPrice: "Maximum starting price",
                                stock: "Stock",
                              }[key]
                            }
                            :{" "}
                            {key === "country"
                              ? countryName(value)
                              : key === "stock"
                                ? stockChoices.find(
                                    ([choice]) => choice === value,
                                  )?.[1] || value
                                : value}
                            <X size={14} aria-hidden="true" />
                          </button>
                        ))}
                      <button
                        className="text-link"
                        onClick={() => {
                          setSearch("");
                          setDraft("");
                          setCategory("");
                          setOrder(directory ? "DIRECTORY" : "NAME_ASC");
                          setFilters({ ...emptyFilters });
                          reset();
                        }}
                      >
                        Clear all
                      </button>
                    </div>
                  )}
                  <div className="shop-results-title">
                    <h2 id="shop-results-heading" tabIndex={-1}>
                      {directory ? "Store directory" : "Published products"}
                    </h2>
                    <span>
                      {Number.isInteger(results.data?.total)
                        ? `${results.data.total} ${results.data.total === 1 ? "result" : "results"}`
                        : directory
                          ? "Directory order"
                          : "Sorted by name"}
                    </span>
                  </div>
                  {pagination}
                  {results.error && index > 0 && (
                    <button type="button" className="shop-tool" onClick={reset}>
                      Start from first page
                    </button>
                  )}
                  <ReadState state={results}>
                    {(page) =>
                      !page?.rows.length ? (
                        <section className="shop-state">
                          <Search size={30} aria-hidden="true" />
                          <h2>No matches yet.</h2>
                          <p>
                            Your search and filters are kept. Try another phrase
                            or remove a filter.
                          </p>
                        </section>
                      ) : directory ? (
                        <div className="shop-store-grid">
                          {page.rows.map((s) => (
                            <a
                              key={s.id}
                              href={"/stores/" + encodeURIComponent(s.slug)}
                              className="shop-store-card"
                            >
                              <div className="shop-store-mark">
                                {s.logoUrl ? (
                                  <Picture
                                    url={s.logoUrl}
                                    alt={s.logoAlt || s.name}
                                  />
                                ) : (
                                  <StoreIcon size={32} aria-hidden="true" />
                                )}
                                <ArrowUpRight size={20} aria-hidden="true" />
                              </div>
                              <h2>{s.name}</h2>
                              <p className="shop-store-owner">
                                By {s.sellerDisplayName}
                              </p>
                              <p>
                                {s.description ||
                                  "Explore this store’s published collection."}
                              </p>
                              <span>
                                Visit store
                                <ArrowRight size={16} aria-hidden="true" />
                              </span>
                            </a>
                          ))}
                        </div>
                      ) : (
                        <ProductCards rows={page.rows} back={back} />
                      )
                    }
                  </ReadState>
                  {pagination}
                </>
              )
            }
          </ReadState>
        </main>
      </div>
      <footer className="site-footer shop-footer">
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
        <PolicyLinks />
        <a href="/">About this world</a>
      </footer>
      <BagLink floating />
      {top && (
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
          <ArrowUp size={20} aria-hidden="true" />
        </button>
      )}
    </div>
  );
}
function Gallery({ product }) {
  const originals = product.media.filter((photo) => api.mediaUrl(photo.url));
  const photos = (
    originals.length
      ? originals
      : product.thumbnailUrl
        ? [{ url: product.thumbnailUrl, alt: product.thumbnailAlt }]
        : []
  ).filter(
    (photo, i, all) =>
      api.mediaUrl(photo.url) &&
      all.findIndex((row) => row.url === photo.url) === i,
  );
  const [selected, setSelected] = useState(0),
    [open, setOpen] = useState(false),
    [closing, setClosing] = useState(false);
  const dialog = useRef(null),
    trigger = useRef(null),
    timer = useRef(null);
  useEffect(() => {
    if (!open) return;
    const old = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    dialog.current?.showModal();
    return () => {
      document.body.style.overflow = old;
      clearTimeout(timer.current);
    };
  }, [open]);
  function close() {
    if (closing) return;
    setClosing(true);
    const done = () => {
      dialog.current?.close();
      setOpen(false);
      setClosing(false);
      trigger.current?.focus();
    };
    timer.current = setTimeout(
      done,
      window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 160,
    );
  }
  const move = (delta) =>
    setSelected((v) => (v + delta + photos.length) % photos.length);
  return (
    <div className="shop-gallery">
      <button
        ref={trigger}
        className="shop-gallery-main"
        onClick={() => setOpen(true)}
        disabled={!photos.length}
        aria-label="Open product gallery"
      >
        <Picture
          url={photos[selected]?.url}
          alt={photos[selected]?.alt || product.name}
          eager
        />
        <Maximize2 size={19} aria-hidden="true" />
      </button>
      {photos.length > 1 && (
        <div className="shop-thumbnails" aria-label="Product photographs">
          {photos.map((photo, i) => (
            <button
              key={photo.url}
              aria-label={`Show product image ${i + 1}`}
              aria-pressed={selected === i}
              onClick={() => setSelected(i)}
            >
              <Picture url={photo.url} alt={photo.alt || product.name} />
            </button>
          ))}
        </div>
      )}
      {open && (
        <dialog
          ref={dialog}
          className={"shop-gallery-dialog " + (closing ? "is-closing" : "")}
          aria-label={"Photographs of " + product.name}
          onCancel={(e) => {
            e.preventDefault();
            close();
          }}
          onClick={(e) => {
            if (e.target === dialog.current) close();
          }}
          onKeyDown={(e) => {
            if (e.key === "ArrowLeft") move(-1);
            if (e.key === "ArrowRight") move(1);
            if (e.key === "Tab") {
              const buttons = [
                ...dialog.current.querySelectorAll("button:not(:disabled)"),
              ];
              if (e.shiftKey && document.activeElement === buttons[0]) {
                e.preventDefault();
                buttons.at(-1)?.focus();
              } else if (
                !e.shiftKey &&
                document.activeElement === buttons.at(-1)
              ) {
                e.preventDefault();
                buttons[0]?.focus();
              }
            }
          }}
        >
          <div className="shop-gallery-view">
            <button
              className="icon-button shop-gallery-close"
              aria-label="Close product gallery"
              onClick={close}
            >
              <X size={23} aria-hidden="true" />
            </button>
            <Picture
              url={photos[selected]?.url}
              alt={photos[selected]?.alt || product.name}
              eager
            />
            {photos.length > 1 && (
              <div className="shop-gallery-navigation">
                <button
                  className="icon-button"
                  aria-label="Previous product image"
                  onClick={() => move(-1)}
                >
                  <ChevronLeft size={22} aria-hidden="true" />
                </button>
                <span>
                  {selected + 1} of {photos.length}
                </span>
                <button
                  className="icon-button"
                  aria-label="Next product image"
                  onClick={() => move(1)}
                >
                  <ChevronRight size={22} aria-hidden="true" />
                </button>
              </div>
            )}
          </div>
        </dialog>
      )}
    </div>
  );
}
function ProductDetail({ product: p }) {
  const candidate = query.get("back") || "/shop",
    back =
      /^\/(shop|stores)(\?|\/|$)/.test(candidate) && !candidate.includes("\\")
        ? candidate
        : "/shop";
  return (
    <>
      <a className="text-link shop-back" href={back}>
        <ArrowLeft size={17} aria-hidden="true" />
        Back to the collection
      </a>
      <div className="shop-product-detail">
        <Gallery product={p} />
        <section className="shop-product-info">
          <p className="eyebrow">{p.category?.name || "PUBLISHED PRODUCT"}</p>
          <h1>{p.name}</h1>
          <p className="shop-detail-price">{api.priceLabel(p)}</p>
          {p.availability ? (
            <p className={"shop-stock " + p.availability.toLowerCase()}>
              {availability[p.availability]}
            </p>
          ) : (
            <p>
              Availability could not be confirmed. Check again before making a
              purchase.
            </p>
          )}
          <PurchaseControls key={p.id} product={p} />
          <div className="shop-detail-block">
            <h2>Sold by</h2>
            {p.store ? (
              <>
                <a
                  className="shop-detail-store"
                  href={"/stores/" + encodeURIComponent(p.store.slug)}
                >
                  <StoreIcon size={23} aria-hidden="true" />
                  <span>
                    {p.store.name}
                    <small>{p.store.seller.displayName}</small>
                  </span>
                  <ArrowUpRight size={19} aria-hidden="true" />
                </a>
                <p>{p.store.description}</p>
                <a
                  className="text-link"
                  href={"/stores/" + encodeURIComponent(p.store.slug)}
                >
                  Visit store
                  <ArrowRight size={17} aria-hidden="true" />
                </a>
              </>
            ) : (
              <p>Seller information is currently unavailable.</p>
            )}
          </div>
          {p.category && (
            <a
              className="text-link"
              href={"/shop?category=" + encodeURIComponent(p.category.id)}
            >
              Explore this category
              <ArrowRight size={17} aria-hidden="true" />
            </a>
          )}
        </section>
      </div>
      <section className="shop-description">
        <p className="eyebrow">THE DETAILS</p>
        <h2>Get to know this product.</h2>
        <p>
          {api.plainDescription(p.description) ||
            "The seller has not added a description yet."}
        </p>
      </section>
      <aside className="shop-reading-note">
        <ShieldCheck size={24} aria-hidden="true" />
        <p>
          Review the seller’s information and the published policies before
          committing to a purchase.
        </p>
        <a className="text-link" href="/policies/buying-selling">
          Buying and selling
          <ArrowUpRight size={17} aria-hidden="true" />
        </a>
      </aside>
    </>
  );
}
function StoreDetail({ store: s, settings }) {
  const [cursors, setCursors] = useState([null]),
    [index, setIndex] = useState(0);
  const page = useRead(
    () => api.storeProducts(s.slug, cursors[index], settings.defaultPageSize),
    [s.slug, index, cursors[index], settings.defaultPageSize],
  );
  const nav = page.data && (
    <Pagination
      page={page.data}
      index={index}
      previous={() => setIndex((v) => Math.max(0, v - 1))}
      next={() => {
        if (page.data?.hasNext) {
          setCursors((old) => [...old.slice(0, index + 1), page.data.end]);
          setIndex((v) => v + 1);
        }
      }}
    />
  );
  return (
    <>
      <a className="text-link shop-back" href="/stores">
        <ArrowLeft size={17} aria-hidden="true" />
        Store directory
      </a>
      <section className="shop-store-intro">
        <div className="shop-store-identity">
          {s.logoUrl ? (
            <Picture url={s.logoUrl} alt={s.logoAlt || s.name} />
          ) : (
            <StoreIcon size={40} aria-hidden="true" />
          )}
          <div>
            <p className="eyebrow">INDEPENDENT STORE</p>
            <h1>{s.name}</h1>
            <p>
              By {s.sellerDisplayName}
              {s.country ? " · " + s.country : ""}
            </p>
          </div>
        </div>
        <p className="shop-store-description">
          {s.description ||
            "Explore the published collection from this independent store."}
        </p>
      </section>
      <div className="shop-store-policies">
        <section>
          <h2>Shipping information</h2>
          <p>
            {s.shippingPolicy ||
              "The store has not published a shipping policy yet. Confirm delivery arrangements before purchasing."}
          </p>
        </section>
        <section>
          <h2>Returns and cancellations</h2>
          <p>
            {s.returnPolicy ||
              "The store has not added its return information yet. Read the platform policy and confirm the conditions before purchasing."}
          </p>
        </section>
      </div>
      <div className="shop-results-title">
        <h2>Published collection</h2>
        <span>Products currently visible to visitors</span>
      </div>
      {nav}
      <ReadState state={page}>
        {(data) =>
          data.rows.length ? (
            <ProductCards
              rows={data.rows}
              back={"/stores/" + encodeURIComponent(s.slug)}
            />
          ) : (
            <section className="shop-state">
              <h2>No published products on this page.</h2>
              <p>
                {data.hasNext
                  ? "Some products are no longer visible. Continue to the next results to explore more."
                  : "Check again later or explore another store."}
              </p>
            </section>
          )
        }
      </ReadState>
      {nav}
    </>
  );
}
