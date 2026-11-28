// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
import React, { useEffect, useRef, useState } from "react";
import { X, ArrowUpRight, ChevronDown } from "lucide-react";
import { BrandIcon, kindNames } from "./BrandCard";
const fonts = [
  ["Bodoni Moda", "bodonimoda"],
  ["Cormorant Garamond", "cormorantgaramond"],
  ["Fraunces", "fraunces"],
  ["Unbounded", "unbounded"],
  ["Oxanium", "oxanium"],
  ["Chivo", "chivo"],
  ["Prata", "prata"],
  ["Syne", "syne"],
  ["Bricolage Grotesque", "bricolagegrotesque"],
  ["Archivo Black", "archivoblack"],
];
export default function DetailsDialog({
  brand,
  onClose,
  restoreFocusRef,
  opener,
}) {
  const ref = useRef(null),
    closeTimer = useRef(null),
    [closing, setClosing] = useState(false),
    [credits, setCredits] = useState(false);
  useEffect(() => {
    const trigger = opener || document.activeElement,
      previousOverflow = document.body.style.overflow;
    const dialog = ref.current;
    document.body.style.overflow = "hidden";
    dialog.showModal();
    return () => {
      clearTimeout(closeTimer.current);
      dialog.close();
      document.body.style.overflow = previousOverflow;
      if (trigger?.isConnected) trigger.focus({ preventScroll: true });
      else restoreFocusRef?.current?.focus({ preventScroll: true });
    };
  }, []);
  const dismiss = () => {
    if (closing) return;
    setClosing(true);
    closeTimer.current = setTimeout(
      onClose,
      window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 180,
    );
  };
  const keepFocus = (event) => {
    if (event.key !== "Tab") return;
    const nodes = [
      ...ref.current.querySelectorAll(
        'button:not([disabled]),a[href],input:not([disabled]),[tabindex]:not([tabindex="-1"])',
      ),
    ].filter(
      (node) => !node.closest("[inert]") && node.getClientRects().length,
    );
    const first = nodes[0],
      last = nodes.at(-1);
    if (!first) {
      event.preventDefault();
      return;
    }
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  };
  return (
    <dialog
      ref={ref}
      onKeyDown={keepFocus}
      className={`details-dialog${closing ? " is-closing" : ""}`}
      aria-labelledby="details-title"
      aria-describedby="details-description"
      onCancel={(event) => {
        event.preventDefault();
        dismiss();
      }}
      onClick={(event) => {
        if (event.target === ref.current) dismiss();
      }}
    >
      <div className="dialog-panel">
        <div className="dialog-top">
          <span className="eyebrow">
            {brand ? kindNames[brand.kind] : "THE COLLECTION"}
          </span>
          <button
            className="icon-button"
            autoFocus
            type="button"
            onClick={dismiss}
            aria-label="Close details"
          >
            <X size={22} aria-hidden="true" />
          </button>
        </div>
        {brand ? (
          <>
            <div className={`dialog-mark brand-art--${brand.id}`}>
              <BrandIcon brand={brand} size={42} />
              <h2 id="details-title" className="brand-wordmark">
                {brand.name}
              </h2>
            </div>
            <p className="dialog-specialty">{brand.specialty}</p>
            <p id="details-description" className="dialog-description">
              {brand.description}
            </p>
            <div className="dialog-tagline">
              <span className="eyebrow">IN THEIR OWN WORDS</span>
              <p>{brand.tagline}</p>
            </div>
            <p className="context-note">
              Part of the fictional Fuzcake Universe. This introduction does not
              set payment terms, delivery prices or arrival times.
            </p>
          </>
        ) : (
          <>
            <h2 id="details-title" className="collection-title">
              A world with character.
            </h2>
            <p id="details-description" className="dialog-description">
              Fuzcake Universe is a collection of fictional people, places and
              brands created by rango-udi. Every identity has its own story,
              character and visual language.
            </p>
            <p className="dialog-description">
              These banks, wallets and delivery services help bring the Fuzcake
              experience to life. No real money is moved and no parcels are
              booked through this collection.
            </p>
            <a
              className="text-link"
              href="/licenses/FUZCAKE_DATA.txt"
              target="_blank"
              rel="noreferrer"
            >
              Collection license and attribution{" "}
              <ArrowUpRight size={16} aria-hidden="true" />
            </a>
            <div className="credits-section">
              <button
                className="disclosure-button"
                onClick={() => setCredits((value) => !value)}
                aria-expanded={credits}
                aria-controls="credit-content"
              >
                Design credits and licenses
                <ChevronDown
                  size={20}
                  aria-hidden="true"
                  style={{ transform: credits ? "rotate(180deg)" : undefined }}
                />
              </button>
              <div
                className={`disclosure-content${credits ? " is-open" : ""}`}
                id="credit-content"
                inert={credits ? undefined : ""}
              >
                <div>
                  <p>
                    Official Google Material Symbols and Lucide icons retain
                    their original licenses. Each locally bundled typeface
                    retains its SIL Open Font License.
                  </p>
                  <div className="credit-links">
                    <a
                      href="/licenses/LUCIDE_ISC.txt"
                      target="_blank"
                      rel="noreferrer"
                    >
                      Lucide
                    </a>
                    <a
                      href="/licenses/MATERIAL_SYMBOLS_APACHE_2_0.txt"
                      target="_blank"
                      rel="noreferrer"
                    >
                      Google Material Symbols
                    </a>
                    {fonts.map(([name, slug]) => (
                      <a
                        key={slug}
                        href={`/licenses/fonts/${slug}/OFL.txt`}
                        target="_blank"
                        rel="noreferrer"
                      >
                        {name}
                      </a>
                    ))}
                    <a
                      href="/licenses/AGPL-3.0-only.txt"
                      target="_blank"
                      rel="noreferrer"
                    >
                      Application source license
                    </a>
                  </div>
                </div>
              </div>
            </div>
          </>
        )}
      </div>
    </dialog>
  );
}
