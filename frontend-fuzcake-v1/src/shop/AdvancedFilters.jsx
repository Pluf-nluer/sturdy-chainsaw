// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
import React, { useEffect, useState } from "react";
import { Check, LoaderCircle, RefreshCw } from "lucide-react";
import * as api from "../api/catalog";
import {
  countryName,
  emptyFilters,
  stockChoices,
  validateFilters,
} from "./searchOptions";
import "./advanced-search.css";
export default function AdvancedFilters({
  directory,
  applied,
  settings,
  onApply,
  onClose,
  open = true,
}) {
  const [draft, setDraft] = useState(applied),
    [error, setError] = useState(""),
    [revision, setRevision] = useState(0),
    [options, setOptions] = useState({ busy: true, value: null, error: "" }),
    [locationSearch, setLocationSearch] = useState("");
  useEffect(() => {
    if (open) {
      setDraft(applied);
      setError("");
    }
  }, [open]);
  useEffect(() => {
    let active = true;
    setOptions({ busy: true, value: null, error: "" });
    (directory ? api.storeCountries() : api.catalogCurrency())
      .then((value) => {
        if (active) setOptions({ busy: false, value, error: "" });
      })
      .catch(() => {
        if (active)
          setOptions({
            busy: false,
            value: null,
            error: directory
              ? "Store locations couldn’t be loaded."
              : "Price options couldn’t be loaded.",
          });
      });
    return () => {
      active = false;
    };
  }, [directory, revision]);
  const priceReady =
    typeof options.value === "string" && /^[A-Z]{3}$/.test(options.value);
  function apply(event) {
    event.preventDefault();
    setError("");
    try {
      const value = validateFilters(draft, directory, settings);
      if (
        !directory &&
        (value.minimumPrice || value.maximumPrice) &&
        !priceReady
      )
        throw new Error(
          "Confirm the collection’s currency before applying a price, or clear the price fields.",
        );
      onApply(value);
      onClose();
    } catch (failure) {
      setError(failure.message);
    }
  }
  const change = (key, value) => setDraft((old) => ({ ...old, [key]: value }));
  return (
    <form className="advanced-search-form" onSubmit={apply} autoComplete="off">
      <h3>{directory ? "Refine stores" : "Refine products"}</h3>
      {directory ? (
        <>
          <label htmlFor="filter-seller">Seller display name</label>
          <input
            id="filter-seller"
            autoComplete="off"
            maxLength={settings.searchMaxLength}
            value={draft.seller}
            onChange={(e) => change("seller", e.target.value)}
            placeholder="For example, Rebecca Knight"
          />
          <fieldset>
            <legend>Store location</legend>
            <p className="advanced-help">
              The location on a store’s profile does not describe where it
              delivers.
            </p>
            {options.value?.length > 6 && (
              <>
                <label htmlFor="filter-locations">
                  Find a country or region
                </label>
                <input
                  id="filter-locations"
                  autoComplete="off"
                  value={locationSearch}
                  onChange={(e) => setLocationSearch(e.target.value)}
                />
              </>
            )}
            <div className="advanced-choices">
              <button
                type="button"
                aria-pressed={!draft.country}
                onClick={() => change("country", "")}
              >
                Any location
                {!draft.country && <Check size={15} aria-hidden="true" />}
              </button>
              {(options.value || [])
                .filter(
                  (code) =>
                    countryName(code)
                      .toLowerCase()
                      .includes(locationSearch.toLowerCase()) ||
                    code.toLowerCase().includes(locationSearch.toLowerCase()),
                )
                .map((code) => (
                  <button
                    key={code}
                    type="button"
                    aria-pressed={draft.country === code}
                    onClick={() => change("country", code)}
                  >
                    {countryName(code)}
                    {draft.country === code && (
                      <Check size={15} aria-hidden="true" />
                    )}
                  </button>
                ))}
            </div>
            {!options.busy && !options.error && !options.value?.length && (
              <p className="advanced-help">
                No public store locations have been provided yet. You can still
                search by name.
              </p>
            )}
          </fieldset>
        </>
      ) : (
        <>
          <fieldset>
            <legend>
              Starting catalog price{priceReady ? ` (${options.value})` : ""}
            </legend>
            <p className="advanced-help">
              Uses the lowest listed option price after discounts. Tax
              calculation may change the price shown or payable.
            </p>
            <label htmlFor="filter-minimum">Minimum starting price</label>
            <input
              id="filter-minimum"
              autoComplete="off"
              inputMode="decimal"
              value={draft.minimumPrice}
              disabled={!priceReady}
              onChange={(e) => change("minimumPrice", e.target.value)}
              placeholder="No minimum"
            />
            <label htmlFor="filter-maximum">Maximum starting price</label>
            <input
              id="filter-maximum"
              autoComplete="off"
              inputMode="decimal"
              value={draft.maximumPrice}
              disabled={!priceReady}
              onChange={(e) => change("maximumPrice", e.target.value)}
              placeholder="No maximum"
            />
            {(draft.minimumPrice || draft.maximumPrice) && (
              <button
                className="text-link"
                type="button"
                onClick={() =>
                  setDraft((old) => ({
                    ...old,
                    minimumPrice: "",
                    maximumPrice: "",
                  }))
                }
              >
                Clear price range
              </button>
            )}
            {!options.busy && !options.error && !priceReady && (
              <p className="advanced-help">
                Price filters are unavailable until this collection provides a
                published price. Other filters remain available.
              </p>
            )}
          </fieldset>
          <fieldset>
            <legend>Availability</legend>
            <p className="advanced-help">
              Uses the catalog’s warehouse availability. Adding to your bag
              checks the chosen option again.
            </p>
            <div className="advanced-choices">
              {stockChoices.map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  aria-pressed={draft.stock === key}
                  onClick={() => change("stock", key)}
                >
                  {label}
                  {draft.stock === key && (
                    <Check size={15} aria-hidden="true" />
                  )}
                </button>
              ))}
            </div>
          </fieldset>
        </>
      )}
      {options.busy && (
        <p className="advanced-help" role="status">
          <LoaderCircle size={16} aria-hidden="true" />
          Loading filter options…
        </p>
      )}
      {options.error && (
        <div role="alert">
          <p className="advanced-error">{options.error}</p>
          <button
            type="button"
            className="text-link"
            onClick={() => setRevision((v) => v + 1)}
          >
            <RefreshCw size={15} aria-hidden="true" />
            Retry filter options
          </button>
        </div>
      )}
      {error && (
        <p className="advanced-error" role="alert">
          {error}
        </p>
      )}
      <div className="advanced-actions">
        <button
          type="button"
          className="shop-tool"
          onClick={() => {
            setDraft({ ...emptyFilters });
            setError("");
          }}
        >
          Reset fields
        </button>
        <button className="solid-button" type="submit">
          Apply filters
        </button>
      </div>
      <p className="advanced-help">
        Changes apply when you select Apply filters. Results return to the first
        page.
      </p>
    </form>
  );
}
