// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
import PolicyLinks from "../components/PolicyLinks";
import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  Check,
  CheckCircle2,
  Circle,
  CircleAlert,
  CreditCard,
  Info,
  LogOut,
  Plus,
  RefreshCw,
  WalletCards,
  X,
} from "lucide-react";
import * as api from "../api/wallet";
import { BrandIcon } from "../brands/BrandCard";
import DetailsDialog from "../brands/DetailsDialog";
import "./wallet.css";
export const money = (value) =>
  new Intl.NumberFormat("en-GB", {
    style: "currency",
    currency: "VND",
    maximumFractionDigits: 0,
  }).format(BigInt(value));
const date = (value) =>
  new Intl.DateTimeFormat("en-GB", {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    timeZoneName: "short",
  }).format(new Date(value));
export default function WalletApp() {
  const [wallet, setWallet] = useState(null),
    [status, setStatus] = useState("loading"),
    [error, setError] = useState("");
  const [step, setStep] = useState("home"),
    [amount, setAmount] = useState(""),
    [source, setSource] = useState("");
  const [sources, setSources] = useState([]),
    [sourceGroup, setSourceGroup] = useState("bank-card"),
    [busy, setBusy] = useState(false);
  const [receipt, setReceipt] = useState(null),
    [unknown, setUnknown] = useState(null),
    [about, setAbout] = useState(null);
  const [identifier, setIdentifier] = useState(""),
    [password, setPassword] = useState("");
  const busyRef = useRef(false),
    epoch = useRef(0),
    heading = useRef(null),
    fallback = useRef(null);
  const clearPrivate = useCallback(() => {
    setWallet(null);
    setSources([]);
    setReceipt(null);
    setUnknown(null);
    setAmount("");
    setSource("");
    setStep("home");
    setAbout(null);
  }, []);
  const applyWallet = (value) => {
    const changed = wallet && value.ownerScope !== wallet.ownerScope;
    if (changed) {
      clearPrivate();
      setStep(value.pendingTopup ? "review" : "home");
      setError("Your account changed. Your current wallet is now open.");
    }
    setWallet(value);
    setStatus("ready");
    return !changed;
  };
  const load = useCallback(async () => {
    const current = ++epoch.current;
    try {
      const value = await api.readWallet();
      if (current !== epoch.current) return;
      setWallet(value);
      setStatus("ready");
      setError("");
      setStep(value.pendingTopup ? "review" : "home");
    } catch (failure) {
      if (current !== epoch.current) return;
      if ([401, 404].includes(failure.status)) {
        clearPrivate();
        setStatus(failure.status === 401 ? "guest" : "unavailable");
      } else setStatus("error");
      setError(failure.status === 401 ? "" : failure.message);
    }
  }, [clearPrivate]);
  useEffect(() => {
    load();
    return () => {
      ++epoch.current;
    };
  }, [load]);
  useEffect(() => {
    if (status !== "ready" || !wallet) return;
    let active = true;
    const checkAccount = async () => {
      if (busyRef.current || document.hidden) return;
      const generation = epoch.current;
      try {
        const current = await api.readWallet();
        if (!active || busyRef.current || generation !== epoch.current) return;
        if (current.ownerScope !== wallet.ownerScope) applyWallet(current);
      } catch (failure) {
        if (!active || busyRef.current || generation !== epoch.current) return;
        if ([401, 404].includes(failure.status)) {
          clearPrivate();
          setStatus(failure.status === 401 ? "guest" : "unavailable");
        }
      }
    };
    window.addEventListener("focus", checkAccount);
    document.addEventListener("visibilitychange", checkAccount);
    return () => {
      active = false;
      window.removeEventListener("focus", checkAccount);
      document.removeEventListener("visibilitychange", checkAccount);
    };
  }, [wallet?.ownerScope, status, clearPrivate]);
  useEffect(() => {
    heading.current?.focus({ preventScroll: true });
    window.scrollTo({ top: 0, behavior: "instant" });
  }, [step]);
  async function run(operation) {
    if (busyRef.current) return;
    ++epoch.current;
    busyRef.current = true;
    setBusy(true);
    setError("");
    try {
      await operation();
    } catch (failure) {
      setError(
        failure.message ||
          "We couldn’t complete this request. Please check your wallet.",
      );
      if (failure.status === 401) {
        ++epoch.current;
        clearPrivate();
        setPassword("");
        setStatus("guest");
      } else if (failure.walletChanged) {
        clearPrivate();
        await load();
        setError(failure.message);
      } else if (failure.status === 404 && wallet) {
        try {
          const current = await api.readWallet();
          if (current.ownerScope !== wallet.ownerScope) applyWallet(current);
        } catch (readFailure) {
          if ([401, 404].includes(readFailure.status)) {
            clearPrivate();
            setStatus(readFailure.status === 401 ? "guest" : "unavailable");
          }
        }
      }
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  }
  function accept(result) {
    if (!applyWallet(result.wallet)) return;
    setUnknown(null);
    if (result.topup.state === "COMPLETED") {
      setReceipt(result.topup);
      setStep("receipt");
    } else if (result.topup.state === "DRAFT") setStep("review");
    else {
      setStep("home");
      setReceipt(null);
    }
  }
  async function mutate(values, reference) {
    values = { ...values, walletScope: wallet.ownerScope };
    const intent = { values, reference: reference || values.clientReference };
    try {
      accept(await api.changeTopup(values, reference));
    } catch (failure) {
      if (failure.uncertain) {
        setUnknown(intent);
        setStep("unknown");
      } else if (failure.status === 409 && !failure.walletChanged) {
        setUnknown(intent);
        setStep("unknown");
      }
      throw failure;
    }
  }
  const amountValid =
    /^[1-9][0-9]{0,17}$/.test(amount) &&
    wallet &&
    BigInt(amount) <= BigInt(wallet.maxTopupAmount);
  const draft = wallet?.pendingTopup;
  const chosen = sources.find((s) => s.id === source);
  async function openSources() {
    if (!amountValid) {
      setError("Enter a whole VND amount within the limit shown below.");
      return;
    }
    const choices = await api.readSources(wallet.ownerScope);
    setSources(choices);
    setStep("source");
  }
  return (
    <div className="wallet-app">
      <a href="#wallet-main" className="skip-link">
        Skip to your wallet
      </a>
      <header className="site-header wallet-header">
        <a className="site-wordmark" href="/">
          <WalletCards aria-hidden="true" size={25} />
          <span>
            fuzcake
            <span className="wordmark-divider" />
            wallet
          </span>
        </a>
        <nav aria-label="Wallet navigation">
          <a href="/" className="collection-link">
            The collection
            <ArrowUpRight aria-hidden="true" size={17} />
          </a>
          {wallet && (
            <button
              className="collection-link"
              disabled={busy}
              onClick={() =>
                run(async () => {
                  await api.signOut();
                  ++epoch.current;
                  clearPrivate();
                  setStatus("guest");
                })
              }
            >
              <LogOut size={17} aria-hidden="true" />
              Sign out
            </button>
          )}
        </nav>
      </header>
      <main id="wallet-main" className="wallet-main">
        <div className="wallet-page-heading">
          <div>
            <p className="eyebrow">YOUR FUZCAKE CREDIT, AT A GLANCE</p>
            <h1 ref={heading} tabIndex={-1}>
              {status === "guest"
                ? "Your next little find starts here."
                : step === "amount"
                  ? "A little more possibility."
                  : step === "source"
                    ? "Choose your source."
                    : step === "review"
                      ? "One last look."
                      : step === "receipt"
                        ? "Credit, added."
                        : step === "unknown"
                          ? "Let’s check that request."
                          : "Room for your next find."}
            </h1>
          </div>
          {wallet && (
            <p className="wallet-owner">
              A wallet for
              <br />
              <strong>{wallet.holder}</strong>
            </p>
          )}
        </div>
        <aside className="wallet-simulation">
          <Info size={20} aria-hidden="true" />
          <p>
            <strong>Simulated credit. No real money moves.</strong> Top-ups add
            fuzcake credit only. No bank card or outside wallet is charged.
            Credit cannot be withdrawn as cash.
          </p>
        </aside>
        {error && (
          <div className="wallet-error" role="alert">
            <CircleAlert size={22} aria-hidden="true" />
            <p>{error}</p>
          </div>
        )}
        {status === "loading" && <p role="status">Opening your wallet…</p>}
        {status === "guest" && (
          <form
            className="wallet-signin wallet-panel"
            noValidate
            onSubmit={(event) => {
              event.preventDefault();
              run(async () => {
                await api.signIn(identifier, password);
                setPassword("");
                await load();
              });
            }}
          >
            <p className="eyebrow">WELCOME BACK</p>
            <h2>Sign in to your wallet.</h2>
            <p>Use your fuzcake account to view credit and top up.</p>
            <a className="text-link" href="/register">
              Create a Customer account
              <ArrowUpRight size={16} aria-hidden="true" />
            </a>
            <a className="text-link" href="/verify-email">
              Verify email
            </a>
            <a className="text-link" href="/forgot-password">
              Forgot password?
            </a>
            <label htmlFor="wallet-identity">Email or username</label>
            <input
              id="wallet-identity"
              autoComplete="username"
              value={identifier}
              onChange={(e) => setIdentifier(e.target.value)}
              required
              disabled={busy}
            />
            <label htmlFor="wallet-password">Password</label>
            <input
              id="wallet-password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              disabled={busy}
            />
            <button
              className="solid-button"
              disabled={busy || !identifier.trim() || !password}
            >
              Sign in
              <ArrowRight size={18} aria-hidden="true" />
            </button>
          </form>
        )}
        {["error", "unavailable"].includes(status) && (
          <section className="wallet-panel">
            <h2>
              {status === "unavailable"
                ? "This wallet isn’t available here."
                : "Your wallet needs another look."}
            </h2>
            <p>
              {status === "unavailable"
                ? "Fuzcake wallets are available to accounts in the Fuzcake experience."
                : "Refresh to check your current balance and any unfinished top-up."}
            </p>
            <button
              className="solid-button"
              onClick={() => run(load)}
              disabled={busy}
            >
              <RefreshCw size={18} aria-hidden="true" />
              Refresh wallet
            </button>
          </section>
        )}
        {wallet && status === "ready" && (
          <>
            <section
              className="wallet-summary"
              aria-label="Your credit balance"
            >
              <div className="wallet-balance-art">
                <div>
                  <WalletCards size={28} aria-hidden="true" />
                  <span>fuzcake Wallet</span>
                </div>
                <p>Available to spend</p>
                <strong>{money(wallet.availableBalance)}</strong>
                <span className="wallet-holder">{wallet.holder}</span>
              </div>
              <div className="wallet-balance-detail">
                <div>
                  <span>Reserved credit</span>
                  <strong>{money(wallet.heldBalance)}</strong>
                </div>
                <p>
                  Credit reserved for an ongoing purchase stays separate when
                  you top up.
                </p>
                <div>
                  <span>Total credit</span>
                  <strong>{money(wallet.balance)}</strong>
                </div>
                {step === "home" && (
                  <div className="wallet-actions">
                    <button
                      className="solid-button"
                      ref={fallback}
                      disabled={busy || !wallet.topupEnabled}
                      onClick={() => {
                        setError("");
                        setReceipt(null);
                        setStep(draft ? "review" : "amount");
                      }}
                    >
                      <Plus size={18} aria-hidden="true" />
                      {draft ? "Review unfinished top-up" : "Top up"}
                    </button>
                    <button
                      className="icon-button"
                      disabled={busy}
                      aria-label="Refresh wallet"
                      onClick={() => run(load)}
                    >
                      <RefreshCw size={20} aria-hidden="true" />
                    </button>
                  </div>
                )}
                {!wallet.topupEnabled && (
                  <p className="wallet-disabled">
                    Top-ups are currently unavailable. Your credit and history
                    remain visible.
                  </p>
                )}
              </div>
            </section>
            {step === "amount" && (
              <form
                noValidate
                className="wallet-panel wallet-form"
                onSubmit={(event) => {
                  event.preventDefault();
                  run(openSources);
                }}
              >
                <p className="eyebrow">STEP 1 OF 3</p>
                <h2>How much would you like to add?</h2>
                <label htmlFor="topup-amount">Top-up amount in VND</label>
                <div className="wallet-amount">
                  <span>VND</span>
                  <input
                    id="topup-amount"
                    value={amount}
                    onChange={(event) => setAmount(event.target.value)}
                    type="text"
                    inputMode="numeric"
                    autoComplete="off"
                    spellCheck="false"
                    maxLength={18}
                    aria-describedby="topup-limit"
                    disabled={busy}
                  />
                </div>
                <p id="topup-limit">
                  Whole VND only. Up to {money(wallet.maxTopupAmount)} per
                  top-up.
                </p>
                <div
                  className="wallet-presets"
                  role="group"
                  aria-label="Suggested top-up amounts"
                >
                  {["100000", "500000", "1000000"]
                    .filter((v) => BigInt(v) <= BigInt(wallet.maxTopupAmount))
                    .map((v) => (
                      <button
                        key={v}
                        type="button"
                        aria-pressed={amount === v}
                        onClick={() => setAmount(v)}
                      >
                        {money(v)}
                      </button>
                    ))}
                </div>
                <div className="wallet-actions">
                  <button
                    className="text-link"
                    type="button"
                    disabled={busy}
                    onClick={() => setStep("home")}
                  >
                    <ArrowLeft size={18} aria-hidden="true" />
                    Back to wallet
                  </button>
                  <button className="solid-button" disabled={busy}>
                    Choose source
                    <ArrowRight size={18} aria-hidden="true" />
                  </button>
                </div>
              </form>
            )}
            {step === "source" && (
              <section className="wallet-panel">
                <p className="eyebrow">STEP 2 OF 3</p>
                <div className="wallet-section-title">
                  <h2>A familiar way to top up.</h2>
                  <strong>{money(amount)}</strong>
                </div>
                <p>
                  These are fictional sources for your account. No real card
                  details are needed.
                </p>
                <div
                  className="wallet-source-tabs"
                  role="group"
                  aria-label="Source type"
                >
                  {[
                    ["bank-card", "Bank card"],
                    ["wallet", "Another wallet"],
                  ].map(([id, label]) => (
                    <button
                      key={id}
                      aria-pressed={sourceGroup === id}
                      onClick={() => setSourceGroup(id)}
                    >
                      {id === "bank-card" ? (
                        <CreditCard size={20} aria-hidden="true" />
                      ) : (
                        <WalletCards size={20} aria-hidden="true" />
                      )}
                      {label}
                    </button>
                  ))}
                </div>
                <div
                  className="wallet-sources"
                  role="group"
                  aria-label="Choose a top-up source"
                >
                  {sources
                    .filter((s) => s.kind === sourceGroup)
                    .map((s) => (
                      <article
                        key={s.id}
                        className={`wallet-source ${source === s.id ? "is-selected" : ""}`}
                      >
                        <button
                          type="button"
                          className="wallet-source-select"
                          aria-pressed={source === s.id}
                          aria-label={`Select ${s.name}, ending ${s.ending}`}
                          onClick={() => setSource(s.id)}
                          disabled={busy}
                        >
                          <div className={`brand-art brand-art--${s.brandId}`}>
                            <div className="brand-art__top">
                              <span>
                                {s.kind === "bank-card"
                                  ? "Bank card"
                                  : "Digital wallet"}
                              </span>
                              <BrandIcon brand={s.brand} size={28} />
                            </div>
                            <h3 className="brand-wordmark">{s.name}</h3>
                            <p className="wallet-card-holder">
                              {s.holder}
                              <span>Ending {s.ending}</span>
                            </p>
                          </div>
                          <span className="wallet-source-label">
                            {source === s.id ? (
                              <CheckCircle2 size={20} aria-hidden="true" />
                            ) : (
                              <Circle size={20} aria-hidden="true" />
                            )}
                            {source === s.id ? "Selected" : "Choose source"}
                          </span>
                        </button>
                        <button
                          className="wallet-source-info"
                          aria-label={`About ${s.name}`}
                          disabled={busy}
                          onClick={(event) =>
                            setAbout({
                              brand: s.brand,
                              opener: event.currentTarget,
                            })
                          }
                        >
                          <Info size={18} aria-hidden="true" />
                          <span>About this source</span>
                        </button>
                      </article>
                    ))}
                </div>
                {chosen && (
                  <p className="wallet-chosen" role="status">
                    Selected: {chosen.name}, ending {chosen.ending}
                  </p>
                )}
                <div className="wallet-actions">
                  <button
                    className="text-link"
                    disabled={busy}
                    onClick={() => setStep("amount")}
                  >
                    <ArrowLeft size={18} aria-hidden="true" />
                    Change amount
                  </button>
                  <button
                    className="solid-button"
                    disabled={busy || !chosen || !wallet.topupEnabled}
                    onClick={() =>
                      run(() =>
                        mutate({
                          clientReference: crypto.randomUUID(),
                          amount,
                          sourceId: source,
                        }),
                      )
                    }
                  >
                    Review top-up
                    <ArrowRight size={18} aria-hidden="true" />
                  </button>
                </div>
              </section>
            )}
            {step === "review" && draft && (
              <section className="wallet-panel wallet-review">
                <p className="eyebrow">STEP 3 OF 3</p>
                <h2>Ready when you are.</h2>
                <p>Review your top-up before adding credit.</p>
                <dl className="wallet-facts">
                  <div>
                    <dt>You’re adding</dt>
                    <dd>{money(draft.amount)}</dd>
                  </div>
                  <div>
                    <dt>From</dt>
                    <dd>
                      {draft.source.name}
                      <small>
                        {draft.source.holder}, ending {draft.source.ending}
                      </small>
                    </dd>
                  </div>
                  <div>
                    <dt>To</dt>
                    <dd>
                      fuzcake Wallet<small>{wallet.holder}</small>
                    </dd>
                  </div>
                  <div>
                    <dt>Expected available credit</dt>
                    <dd>
                      {money(
                        (
                          BigInt(wallet.availableBalance) + BigInt(draft.amount)
                        ).toString(),
                      )}
                    </dd>
                  </div>
                </dl>
                <p className="wallet-review-note">
                  This is a simulated top-up. Confirming adds credit to your
                  fuzcake Wallet without charging the selected source. Reserved
                  credit stays unchanged.
                </p>
                <div className="wallet-actions">
                  <button
                    className="text-link"
                    disabled={busy}
                    onClick={() =>
                      run(async () => {
                        await mutate({ action: "cancel" }, draft.reference);
                        setAmount(draft.amount);
                        setSource(draft.source.id);
                        setStep("amount");
                      })
                    }
                  >
                    <ArrowLeft size={18} aria-hidden="true" />
                    Change details
                  </button>
                  <button
                    className="text-link"
                    disabled={busy}
                    onClick={() =>
                      run(() => mutate({ action: "cancel" }, draft.reference))
                    }
                  >
                    <X size={18} aria-hidden="true" />
                    Cancel top-up
                  </button>
                  <button
                    className="solid-button"
                    disabled={busy || !wallet.topupEnabled}
                    onClick={() =>
                      run(() => mutate({ action: "confirm" }, draft.reference))
                    }
                  >
                    <Check size={18} aria-hidden="true" />
                    Confirm simulated top-up
                  </button>
                </div>
              </section>
            )}
            {step === "unknown" && unknown && (
              <section className="wallet-panel">
                <RefreshCw size={30} aria-hidden="true" />
                <h2>Check before continuing.</h2>
                <p>
                  The response may have been interrupted. We haven’t retried
                  your request. Checking its status will not add credit.
                </p>
                <p className="wallet-reference">Request {unknown.reference}</p>
                <div className="wallet-actions">
                  <button
                    className="solid-button"
                    disabled={busy}
                    onClick={() =>
                      run(async () =>
                        accept(await api.readTopup(unknown.reference)),
                      )
                    }
                  >
                    <RefreshCw size={18} aria-hidden="true" />
                    Check top-up status
                  </button>
                  {unknown.values.clientReference && (
                    <button
                      className="text-link"
                      disabled={busy}
                      onClick={() => run(() => mutate(unknown.values))}
                    >
                      Retry the same review request
                    </button>
                  )}
                </div>
              </section>
            )}
            {step === "receipt" && receipt && (
              <section className="wallet-panel wallet-receipt">
                <CheckCircle2 size={38} aria-hidden="true" />
                <p className="eyebrow">TOP-UP COMPLETE</p>
                <h2>{money(receipt.amount)} added.</h2>
                <p>Your fuzcake credit is ready. No real money was charged.</p>
                <dl className="wallet-facts">
                  <div>
                    <dt>Source</dt>
                    <dd>
                      {receipt.source.name}
                      <small>
                        {receipt.source.holder}, ending {receipt.source.ending}
                      </small>
                    </dd>
                  </div>
                  <div>
                    <dt>Wallet</dt>
                    <dd>fuzcake Wallet</dd>
                  </div>
                  <div>
                    <dt>Completed</dt>
                    <dd>
                      <time dateTime={receipt.completedAt}>
                        {date(receipt.completedAt)}
                      </time>
                    </dd>
                  </div>
                  <div>
                    <dt>Total credit after this top-up</dt>
                    <dd>{money(receipt.balanceAfter)}</dd>
                  </div>
                  <div>
                    <dt>Transaction reference</dt>
                    <dd className="wallet-reference">{receipt.reference}</dd>
                  </div>
                </dl>
                <button
                  className="solid-button"
                  onClick={() => {
                    setStep("home");
                    setReceipt(null);
                    setAmount("");
                    setSource("");
                  }}
                >
                  <ArrowLeft size={18} aria-hidden="true" />
                  Back to wallet
                </button>
              </section>
            )}
            {step === "home" && (
              <section className="wallet-panel wallet-history">
                <div className="wallet-section-title">
                  <div>
                    <p className="eyebrow">YOUR CREDIT JOURNEY</p>
                    <h2>Recent activity.</h2>
                  </div>
                  <span>VND</span>
                </div>
                <ol>
                  {wallet.transactions.map((t) => (
                    <li key={t.reference}>
                      <span className="wallet-entry-icon">
                        <Plus size={21} aria-hidden="true" />
                      </span>
                      <div>
                        <strong>
                          {t.kind === "TOPUP"
                            ? t.topup.source.name
                            : "Opening credit"}
                        </strong>
                        <time dateTime={t.createdAt}>{date(t.createdAt)}</time>
                        {t.topup && (
                          <button
                            className="text-link"
                            disabled={busy}
                            onClick={() =>
                              run(async () => {
                                const result = await api.readTopup(
                                  t.topup.reference,
                                );
                                if (!applyWallet(result.wallet)) return;
                                setReceipt(result.topup);
                                setStep("receipt");
                              })
                            }
                          >
                            View receipt
                            <ArrowUpRight size={15} aria-hidden="true" />
                          </button>
                        )}
                      </div>
                      <strong>{money(t.amount)}</strong>
                    </li>
                  ))}
                </ol>
                {!wallet.transactions.length && <p>No credit activity yet.</p>}
                {wallet.nextBefore && (
                  <button
                    className="text-link"
                    disabled={busy}
                    onClick={() =>
                      run(async () => {
                        const older = await api.readWallet(wallet.nextBefore);
                        if (older.ownerScope !== wallet.ownerScope) {
                          applyWallet(older);
                          return;
                        }
                        setWallet((current) => ({
                          ...older,
                          transactions: [
                            ...current.transactions,
                            ...older.transactions.filter(
                              (t) =>
                                !current.transactions.some(
                                  (v) => v.reference === t.reference,
                                ),
                            ),
                          ],
                        }));
                      })
                    }
                  >
                    Load older activity
                    <ArrowRight size={18} aria-hidden="true" />
                  </button>
                )}
              </section>
            )}
          </>
        )}
        {busy && (
          <p className="wallet-busy" role="status">
            Checking your wallet…
          </p>
        )}
      </main>
      <footer className="site-footer">
        <PolicyLinks />
        <p>
          Fuzcake Universe by{" "}
          <a
            href="https://github.com/rango-udi"
            rel="noreferrer"
            target="_blank"
          >
            rango-udi
          </a>
        </p>
        <span>Fictional identities · CC BY 4.0</span>
        <a href="/">
          Explore the brand collection
          <ArrowUpRight size={16} aria-hidden="true" />
        </a>
      </footer>
      {about && (
        <DetailsDialog
          brand={about.brand}
          opener={about.opener}
          restoreFocusRef={fallback}
          onClose={() => setAbout(null)}
        />
      )}
    </div>
  );
}
