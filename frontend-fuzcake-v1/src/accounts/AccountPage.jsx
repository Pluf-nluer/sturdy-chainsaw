// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  Check,
  CheckCircle2,
  CircleAlert,
  Compass,
  Eye,
  EyeOff,
  LogOut,
  RefreshCw,
  ShieldCheck,
  UserRound,
} from "lucide-react";
import {
  createAccount,
  currentAccount,
  loginAccount,
  logoutAccount,
  registrationRules,
} from "../api/accounts";
import { readAcceptance, readPolicies } from "../api/policies";
import PolicyLinks from "../components/PolicyLinks";
import "./accounts.css";
const empty = {
  username: "",
  displayName: "",
  email: "",
  phone: "",
  password: "",
  terms: false,
  privacy: false,
};
export default function AccountPage({ mode = "sign-in" }) {
  const registering = mode === "register";
  const [phase, setPhase] = useState("loading"),
    [values, setValues] = useState(empty),
    [identifier, setIdentifier] = useState("");
  const [rules, setRules] = useState(null),
    [policies, setPolicies] = useState(null),
    [account, setAccount] = useState(null),
    [receipt, setReceipt] = useState(null);
  const [created, setCreated] = useState(null),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [visible, setVisible] = useState(false),
    [uncertain, setUncertain] = useState(false);
  const busyRef = useRef(false),
    generation = useRef(0),
    title = useRef(null);
  const set = (key, value) => setValues((old) => ({ ...old, [key]: value }));
  const load = useCallback(async () => {
    const stamp = ++generation.current;
    try {
      const me = await currentAccount();
      if (stamp !== generation.current) return;
      if (me) {
        const saved = await readAcceptance();
        if (stamp !== generation.current) return;
        setAccount(saved.account);
        setReceipt(saved.acceptance);
        setValues(empty);
        setPolicies(null);
        setPhase("signed-in");
        return;
      }
      if (registering) {
        const [configuration, collection] = await Promise.all([
          registrationRules(),
          readPolicies(),
        ]);
        if (stamp !== generation.current) return;
        setRules(configuration);
        setPolicies(collection);
      }
      setPhase("form");
    } catch (failure) {
      if (stamp === generation.current) {
        setError(failure.message);
        setPhase("error");
      }
    }
  }, [registering]);
  useEffect(() => {
    load();
    return () => {
      ++generation.current;
    };
  }, [load]);
  useEffect(() => {
    title.current?.focus({ preventScroll: true });
  }, [phase]);
  useEffect(() => {
    if (phase !== "signed-in") return;
    const refresh = () => {
      if (!document.hidden && !busyRef.current) {
        setAccount(null);
        setReceipt(null);
        setPhase("loading");
        load();
      }
    };
    window.addEventListener("focus", refresh);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      window.removeEventListener("focus", refresh);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [phase, load]);
  async function run(operation) {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    setError("");
    try {
      await operation();
    } catch (failure) {
      setError(
        failure.message ||
          "We couldn’t complete this request. Please try again.",
      );
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  }
  async function refreshPolicies() {
    setValues((old) => ({ ...old, terms: false, privacy: false }));
    try {
      setPolicies(await readPolicies());
    } catch (failure) {
      setPolicies(null);
      throw failure;
    }
  }
  async function submitRegistration() {
    if (!policies || !rules || uncertain) return;
    const fields = [
      ["username", "username"],
      ["displayName", "display name"],
      ["password", "password"],
    ];
    for (const [key, label] of fields) {
      const value = key === "password" ? values[key] : values[key].trim(),
        length = [...value].length;
      if (length < rules[key].minLength || length > rules[key].maxLength)
        throw new Error(
          `Use between ${rules[key].minLength} and ${rules[key].maxLength} characters for your ${label}.`,
        );
    }
    if (!values.terms || !values.privacy)
      throw new Error(
        "Read the Terms and Privacy policy and choose each checkbox to continue.",
      );
    if (!values.email.trim() && !values.phone.trim())
      throw new Error(
        "Enter an email address or an international phone number.",
      );
    if (rules.registration.phoneRequired && !values.phone.trim())
      throw new Error("Enter the phone number required by this marketplace.");
    if (rules.registration.emailRequired && !values.email.trim())
      throw new Error(
        "Enter the email address required for your platform account.",
      );
    try {
      const user = await createAccount(
        {
          ...values,
          username: values.username.trim(),
          displayName: values.displayName.trim(),
        },
        policies.id,
      );
      setCreated(user);
      setValues(empty);
      setPhase("created");
    } catch (failure) {
      if (failure.legalChanged) {
        await refreshPolicies();
        throw new Error(
          "The policies have changed. Your other details are kept. Read the updated documents and make both choices again.",
        );
      }
      if (failure.uncertain) {
        setUncertain(true);
        setPhase("uncertain");
      }
      throw failure;
    }
  }
  async function signIn(recovery = false) {
    const name = recovery ? values.username.trim() : identifier.trim();
    if (!name || !values.password)
      throw new Error("Enter your account details and password.");
    await loginAccount(name, values.password);
    const saved = await readAcceptance();
    setValues(empty);
    setAccount(saved.account);
    setReceipt(saved.acceptance);
    setUncertain(false);
    setPolicies(null);
    setPhase("signed-in");
  }
  const terms = policies?.documents.find((d) => d.slug === "terms"),
    privacy = policies?.documents.find((d) => d.slug === "privacy");
  const contactAvailable =
    rules?.registration.emailEnabled || rules?.registration.phoneEnabled;
  return (
    <div className="account-app">
      <a className="skip-link" href="#account-main">
        Skip to account content
      </a>
      <header className="site-header">
        <a className="site-wordmark" href="/">
          <Compass size={25} aria-hidden="true" />
          <span>
            fuzcake
            <span className="wordmark-divider" />
            accounts
          </span>
        </a>
        <nav className="account-header-links" aria-label="Account navigation">
          <a href="/policies">Policies</a>
          <a href={registering ? "/sign-in" : "/register"}>
            {registering ? "Sign in" : "Create account"}
            <ArrowUpRight size={17} aria-hidden="true" />
          </a>
        </nav>
      </header>
      <main id="account-main" className="account-main">
        <aside className="account-intro">
          <p className="eyebrow">A PLACE FOR YOUR NEXT FIND</p>
          <h1 ref={title} tabIndex={-1}>
            {phase === "signed-in"
              ? "A familiar face.\nA fresh start."
              : registering
                ? "Make yourself\nat home."
                : "Good to\nsee you again."}
          </h1>
          <p>
            {registering
              ? "Create a Customer account with your own details. Read the policies, make your choices and keep control of what you share."
              : "Sign in with your email, international phone number or username. Your account and saved choices stay yours."}
          </p>
          <div className="account-intro-note">
            <ShieldCheck size={27} aria-hidden="true" />
            <p>
              Informed, never assumed.
              <span>
                Opening a policy does not accept it. Prepared accounts do not
                gain a registration acceptance automatically.
              </span>
            </p>
          </div>
          <a href="/" className="text-link">
            <ArrowLeft size={17} aria-hidden="true" />
            Back to the collection
          </a>
        </aside>
        <section className="account-workspace" aria-label="Account action">
          {error && (
            <div role="alert" className="account-error">
              <CircleAlert size={21} aria-hidden="true" />
              <p>{error}</p>
            </div>
          )}
          {phase === "loading" && (
            <p className="account-loading" role="status">
              Preparing your account page…
            </p>
          )}
          {phase === "error" && (
            <div className="account-panel">
              <h2>Let’s try that again.</h2>
              <p>
                Your account service or policies couldn’t be loaded. No account
                has been created by opening this page.
              </p>
              <button
                className="solid-button"
                onClick={() => run(load)}
                disabled={busy}
              >
                <RefreshCw size={18} aria-hidden="true" />
                Try again
              </button>
            </div>
          )}
          {phase === "form" && (
            <form
              className="account-panel"
              noValidate
              autoComplete="on"
              onSubmit={(event) => {
                event.preventDefault();
                run(registering ? submitRegistration : () => signIn());
              }}
            >
              <p className="eyebrow">
                {registering
                  ? (
                      rules.accountLabel || "Your Customer account"
                    ).toUpperCase()
                  : "WELCOME BACK"}
              </p>
              <h2>
                {registering
                  ? "Start with the essentials."
                  : "Sign in to continue."}
              </h2>
              {registering && (
                <>
                  <label htmlFor="account-display-name">Display name</label>
                  <input
                    id="account-display-name"
                    autoComplete="nickname"
                    value={values.displayName}
                    onChange={(e) => set("displayName", e.target.value)}
                    disabled={busy}
                    aria-describedby="account-display-help"
                  />
                  <p className="account-field-help" id="account-display-help">
                    The name people can see. {rules.displayName.minLength}–
                    {rules.displayName.maxLength} characters.
                  </p>
                  <label htmlFor="account-username">Username</label>
                  <input
                    id="account-username"
                    autoComplete="username"
                    autoCapitalize="none"
                    spellCheck="false"
                    value={values.username}
                    onChange={(e) => set("username", e.target.value)}
                    disabled={busy}
                    aria-describedby="account-username-help"
                  />
                  <p className="account-field-help" id="account-username-help">
                    {rules.usernameGuidance} {rules.username.minLength}–
                    {rules.username.maxLength} characters.
                  </p>
                  {rules.registration.emailEnabled && (
                    <>
                      <label htmlFor="account-email">
                        Email address
                        {!rules.registration.phoneRequired ||
                        rules.registration.emailRequired
                          ? ""
                          : " (optional)"}
                      </label>
                      <input
                        id="account-email"
                        type="email"
                        autoComplete="email"
                        value={values.email}
                        onChange={(e) => set("email", e.target.value)}
                        disabled={busy}
                      />
                    </>
                  )}
                  {rules.registration.phoneEnabled && (
                    <>
                      <label htmlFor="account-phone">
                        Phone number
                        {rules.registration.phoneRequired
                          ? ""
                          : " (optional when email is provided)"}
                      </label>
                      <input
                        id="account-phone"
                        type="tel"
                        autoComplete="tel"
                        placeholder="+84901234567"
                        value={values.phone}
                        onChange={(e) => set("phone", e.target.value)}
                        disabled={busy}
                        aria-describedby="account-phone-help"
                      />
                      <p id="account-phone-help" className="account-field-help">
                        Start with + and your country code.
                      </p>
                    </>
                  )}
                  {!contactAvailable && (
                    <p className="account-field-help" role="status">
                      This marketplace is not accepting new account contact
                      details right now. Please try again later.
                    </p>
                  )}
                </>
              )}
              {!registering && (
                <>
                  <label htmlFor="account-identifier">
                    Email, phone or username
                  </label>
                  <input
                    id="account-identifier"
                    autoComplete="username"
                    value={identifier}
                    onChange={(e) => setIdentifier(e.target.value)}
                    disabled={busy}
                  />
                </>
              )}
              <label htmlFor="account-password">Password</label>
              <div className="account-password-field">
                <input
                  id="account-password"
                  type={visible ? "text" : "password"}
                  autoComplete={
                    registering ? "new-password" : "current-password"
                  }
                  value={values.password}
                  onChange={(e) => set("password", e.target.value)}
                  disabled={busy}
                  aria-describedby={
                    registering ? "account-password-help" : undefined
                  }
                />
                <button
                  type="button"
                  className="icon-button"
                  aria-label={visible ? "Hide password" : "Show password"}
                  aria-pressed={visible}
                  onClick={() => setVisible((v) => !v)}
                  disabled={busy}
                >
                  {visible ? (
                    <EyeOff size={19} aria-hidden="true" />
                  ) : (
                    <Eye size={19} aria-hidden="true" />
                  )}
                </button>
              </div>
              {registering && (
                <>
                  <p id="account-password-help" className="account-field-help">
                    {rules.password.minLength}–{rules.password.maxLength}{" "}
                    characters. Use a password you do not use elsewhere.
                  </p>
                  <section
                    className="account-policy-choices"
                    aria-label="Policy choices"
                  >
                    <div className="account-policy-heading">
                      <h3>Read. Choose. Continue.</h3>
                      <button
                        className="text-link"
                        type="button"
                        onClick={() => run(refreshPolicies)}
                        disabled={busy}
                      >
                        <RefreshCw size={15} aria-hidden="true" />
                        Refresh policies
                      </button>
                    </div>
                    {[
                      ["terms", terms, "Terms of service"],
                      ["privacy", privacy, "Privacy policy"],
                    ].map(([key, doc, label]) => (
                      <div className="account-consent" key={key}>
                        <span className="account-check">
                          <input
                            id={`accept-${key}`}
                            type="checkbox"
                            checked={values[key]}
                            onChange={(e) => set(key, e.target.checked)}
                            aria-labelledby={`consent-text-${key}`}
                            disabled={busy || !doc}
                          />
                          <Check size={17} aria-hidden="true" />
                        </span>
                        <span id={`consent-text-${key}`}>
                          <label htmlFor={`accept-${key}`}>
                            I agree to the{" "}
                          </label>
                          {doc ? (
                            <a
                              href={doc.url}
                              target="_blank"
                              rel="noopener noreferrer"
                            >
                              {label}
                              <ArrowUpRight size={14} aria-hidden="true" />
                              <span className="sr-only">
                                {" "}
                                opens in a new tab
                              </span>
                            </a>
                          ) : (
                            <span>{label}</span>
                          )}
                          <small>
                            {doc
                              ? `Version ${doc.version}, effective ${doc.effectiveOn}`
                              : "This policy is unavailable. Refresh before continuing."}
                          </small>
                        </span>
                      </div>
                    ))}
                    <p className="account-field-help">
                      Policy links open in a new tab so you can keep your form.
                      These choices do not turn on activity recording.
                    </p>
                  </section>
                </>
              )}
              <button
                className="solid-button account-submit"
                disabled={
                  busy || (registering && (!policies || !contactAvailable))
                }
              >
                {registering ? "Create Customer account" : "Sign in"}
                <ArrowRight size={18} aria-hidden="true" />
              </button>
              <p className="account-switch">
                {registering ? "Already have an account?" : "New here?"}{" "}
                <a href={registering ? "/sign-in" : "/register"}>
                  {registering ? "Sign in" : "Create a Customer account"}
                  <ArrowUpRight size={14} aria-hidden="true" />
                </a>
              </p>
              {!registering && (
                <div className="account-security-links">
                  <a href="/verify-email">Verify email</a>
                  <a href="/forgot-password">Forgot password?</a>
                </div>
              )}
            </form>
          )}
          {phase === "created" && (
            <section className="account-panel account-success">
              <CheckCircle2 size={38} aria-hidden="true" />
              <p className="eyebrow">ACCOUNT CREATED</p>
              <h2>Welcome, {created.displayName}.</h2>
              <p>
                Your Customer account has been created. You are not signed in
                yet, and contact verification has not been assumed.
              </p>
              {(rules.registration.emailVerificationRequired ||
                rules.registration.phoneVerificationRequired) && (
                <p>
                  Your marketplace requires contact verification before sign-in.
                  Verify your email before continuing. If phone verification is
                  also required, follow your marketplace’s supported phone
                  verification process.
                </p>
              )}
              <div className="account-accepted-links">
                <h3>Your registration choices</h3>
                {[terms, privacy].filter(Boolean).map((doc) => (
                  <a
                    key={doc.slug}
                    href={doc.url}
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    {doc.title}
                    <small>Version {doc.version}</small>
                    <ArrowUpRight size={17} aria-hidden="true" />
                  </a>
                ))}
              </div>
              <a href="/sign-in" className="solid-button">
                Go to sign in
                <ArrowRight size={18} aria-hidden="true" />
              </a>
              <a href="/verify-email" className="text-link">
                Verify your email
                <ArrowUpRight size={17} aria-hidden="true" />
              </a>
            </section>
          )}
          {phase === "uncertain" && (
            <section className="account-panel">
              <RefreshCw size={30} aria-hidden="true" />
              <h2>Check before creating another account.</h2>
              <p>
                The response was interrupted. Your account may already exist. We
                haven’t sent another registration request.
              </p>
              <p>
                You can check by signing in with the details you just entered.
                If sign-in cannot confirm it, keep the same details and contact
                your marketplace’s support before creating a different account.
              </p>
              <button
                className="solid-button"
                onClick={() => run(() => signIn(true))}
                disabled={busy}
              >
                Check by signing in
                <ArrowRight size={18} aria-hidden="true" />
              </button>
            </section>
          )}
          {phase === "signed-in" && account && (
            <section className="account-panel account-success">
              <UserRound size={34} aria-hidden="true" />
              <p className="eyebrow">YOU’RE SIGNED IN</p>
              <h2>Hello, {account.displayName}.</h2>
              <p className="account-role">
                {
                  { CUSTOMER: "Customer", SELLER: "Seller", ADMIN: "Admin" }[
                    account.role
                  ]
                }{" "}
                account
              </p>
              <div className="account-accepted-links">
                <h3>Your saved policy choices</h3>
                {receipt ? (
                  <>
                    <p>
                      Recorded{" "}
                      {new Intl.DateTimeFormat("en-GB", {
                        dateStyle: "medium",
                        timeStyle: "short",
                      }).format(new Date(receipt.acceptedAt))}
                      .
                    </p>
                    {receipt.documents.map((doc) => (
                      <a key={doc.slug} href={`/account/policies/${doc.slug}`}>
                        {doc.title}
                        <small>Version {doc.version}</small>
                        <ArrowUpRight size={17} aria-hidden="true" />
                      </a>
                    ))}
                  </>
                ) : (
                  <p>
                    This account has no versioned registration acceptance. We
                    have not assigned the latest policies to it.
                  </p>
                )}
              </div>
              <div className="account-success-actions">
                <a href="/" className="solid-button">
                  Explore the collection
                  <ArrowUpRight size={17} aria-hidden="true" />
                </a>
                <a href="/wallet" className="text-link">
                  Your wallet
                  <ArrowRight size={17} aria-hidden="true" />
                </a>
                <a href="/account/security" className="text-link">
                  Change password
                  <ArrowUpRight size={17} aria-hidden="true" />
                </a>
                <button
                  className="text-link"
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      await logoutAccount();
                      ++generation.current;
                      setAccount(null);
                      setReceipt(null);
                      setValues(empty);
                      setCreated(null);
                      setUncertain(false);
                      setError("");
                      setPhase("loading");
                      await load();
                    })
                  }
                >
                  <LogOut size={17} aria-hidden="true" />
                  Sign out
                </button>
              </div>
            </section>
          )}
          {busy && (
            <p className="account-busy" role="status">
              Checking your request…
            </p>
          )}
        </section>
      </main>
      <footer className="site-footer">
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
        <span>Your choices stay separate.</span>
      </footer>
    </div>
  );
}
