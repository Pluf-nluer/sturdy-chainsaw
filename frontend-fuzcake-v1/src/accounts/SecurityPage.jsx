// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
import React, { useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  CheckCircle2,
  CircleAlert,
  Eye,
  EyeOff,
  KeyRound,
  MailCheck,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import {
  changeAccountPassword,
  confirmVerificationCode,
  currentAccount,
  registrationRules,
  resetAccountPassword,
  sendPasswordRecovery,
  sendVerificationCode,
} from "../api/accounts";
import PolicyLinks from "../components/PolicyLinks";
import "./accounts.css";
import "./security.css";
const wording = {
  verify: {
    title: "Your email.\nYour account.",
    heading: "Verify your email.",
    intro:
      "Use your account password and the code delivered to your registered email. You can do this before signing in.",
    action: "Verify email",
  },
  recover: {
    title: "A way\nback in.",
    heading: "Forgot your password?",
    intro:
      "Request a code at your registered email, then choose a new password. Your password stays unchanged until you confirm the reset.",
    action: "Request reset code",
  },
  reset: {
    title: "A fresh\nstart.",
    heading: "Reset your password.",
    intro:
      "Paste the code from your email and choose a new password. Completing a reset signs this browser out and ends your other password sessions.",
    action: "Reset password",
  },
  change: {
    title: "Keep it\npersonal.",
    heading: "Change your password.",
    intro:
      "Confirm your current password before choosing a new one. You stay signed in here; your other password sessions end.",
    action: "Change password",
  },
};
const empty = {
  identifier: "",
  password: "",
  token: "",
  email: "",
  newPassword: "",
  repeat: "",
};
export default function SecurityPage({ mode = "verify" }) {
  const copy = wording[mode],
    protectedPage = mode === "change";
  const [phase, setPhase] = useState("loading"),
    [fields, setFields] = useState(empty),
    [rules, setRules] = useState(null),
    [owner, setOwner] = useState(null);
  const [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [fieldErrors, setFieldErrors] = useState({}),
    [notice, setNotice] = useState(""),
    [visible, setVisible] = useState({});
  const pending = useRef(false),
    generation = useRef(0),
    title = useRef(null);
  useEffect(() => {
    const stamp = ++generation.current;
    Promise.all([
      registrationRules(),
      protectedPage ? currentAccount() : Promise.resolve(null),
    ])
      .then(([configuration, account]) => {
        if (stamp !== generation.current) return;
        setRules(configuration);
        setOwner(account);
        setPhase(protectedPage && !account ? "guest" : "form");
      })
      .catch((failure) => {
        if (stamp === generation.current) {
          setError(failure.message);
          setPhase("error");
        }
      });
    return () => {
      ++generation.current;
    };
  }, [mode, protectedPage]);
  useEffect(() => {
    title.current?.focus({ preventScroll: true });
  }, [phase]);
  useEffect(() => {
    if (!protectedPage || !owner || phase !== "form") return;
    const refresh = async () => {
      if (document.hidden || pending.current) return;
      const stamp = ++generation.current;
      // Hide the owner-specific form until the session has been checked again.
      setPhase("checking");
      setError("");
      try {
        const account = await currentAccount();
        if (stamp !== generation.current) return;
        if (!account || account.id !== owner.id) {
          setFields(empty);
          setFieldErrors({});
          setOwner(null);
          setPhase("changed");
        } else setPhase("form");
      } catch (failure) {
        if (stamp === generation.current) {
          setFields(empty);
          setError(failure.message);
          setPhase("error");
        }
      }
    };
    window.addEventListener("focus", refresh);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      window.removeEventListener("focus", refresh);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [protectedPage, owner, phase]);
  function set(key, value) {
    setFields((old) => ({
      ...old,
      [key]: value,
      ...(key === "identifier" || (key === "password" && mode === "verify")
        ? { token: "" }
        : {}),
    }));
    setFieldErrors((old) => ({ ...old, [key]: "" }));
    setError("");
    setNotice("");
  }
  function validate(sending) {
    const errors = {};
    if (mode === "verify" && !fields.identifier.trim())
      errors.identifier = "Enter your email, phone number or username.";
    if ((mode === "verify" || mode === "change") && !fields.password)
      errors.password = "Enter your current password.";
    if (
      mode === "recover" &&
      !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(fields.email.trim())
    )
      errors.email = "Enter your complete registered email address.";
    if (
      ((mode === "verify" && !sending) || mode === "reset") &&
      !fields.token.trim()
    )
      errors.token = "Paste the confirmation code from your email.";
    if (mode === "change" || mode === "reset") {
      const length = [...fields.newPassword].length;
      if (
        length < rules.password.minLength ||
        length > rules.password.maxLength
      )
        errors.newPassword = `Use ${rules.password.minLength}–${rules.password.maxLength} characters for your new password.`;
      if (fields.newPassword !== fields.repeat)
        errors.repeat = "Enter the same new password in both fields.";
    }
    setFieldErrors(errors);
    return !Object.keys(errors).length;
  }
  async function perform(sending = false) {
    if (pending.current || !rules || !validate(sending)) return;
    pending.current = true;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      if (mode === "verify" && sending) {
        await sendVerificationCode(fields.identifier.trim(), fields.password);
        setFields((old) => ({ ...old, token: "" }));
        setNotice(
          "Your request was accepted. If your email still needs verification, check its registered mailbox for a new code. If it was already verified, go to sign in. A new code replaces any earlier verification code.",
        );
      } else if (mode === "recover") {
        await sendPasswordRecovery(fields.email.trim());
        setFields(empty);
        setPhase("requested");
      } else {
        if (mode === "verify")
          await confirmVerificationCode(
            fields.identifier.trim(),
            fields.password,
            fields.token.trim(),
          );
        else if (mode === "reset")
          await resetAccountPassword(fields.token.trim(), fields.newPassword);
        else
          await changeAccountPassword(
            fields.password,
            fields.newPassword,
            owner.id,
          );
        setFields(empty);
        setPhase("success");
      }
    } catch (failure) {
      if (failure.uncertain) {
        if (sending || mode === "recover")
          setNotice(
            "We couldn’t confirm whether a code was sent. Check your email first. We have not repeated the request. Request another code only if needed; it replaces the earlier code.",
          );
        else {
          setFields(empty);
          setPhase("uncertain");
        }
      } else if (failure.field === "expectedAccountId") {
        setFields(empty);
        setOwner(null);
        setPhase("changed");
      } else {
        const map = {
          currentPassword: "password",
          newPassword: "newPassword",
          password:
            mode === "change" || mode === "reset" ? "newPassword" : "password",
          phoneNumber: "identifier",
        };
        if (failure.field)
          setFieldErrors({
            [map[failure.field] || failure.field]: failure.message,
          });
        setError(
          failure.message ||
            "We couldn’t complete this request. Please try again.",
        );
      }
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }
  function input(key, label, options = {}) {
    const password = options.password;
    return (
      <div className="security-field" key={key}>
        <label htmlFor={`security-${key}`}>{label}</label>
        <div className={password ? "security-password" : "security-input"}>
          <input
            id={`security-${key}`}
            type={
              password && !visible[key] ? "password" : options.type || "text"
            }
            value={fields[key]}
            onChange={(event) => set(key, event.target.value)}
            disabled={busy}
            autoComplete={
              password
                ? key === "password"
                  ? "current-password"
                  : "new-password"
                : options.autoComplete || "off"
            }
            autoCapitalize="none"
            spellCheck="false"
            maxLength={
              options.maxLength || (password ? rules?.password.maxLength : 254)
            }
            aria-invalid={Boolean(fieldErrors[key])}
            aria-describedby={
              fieldErrors[key]
                ? `security-${key}-error`
                : options.help
                  ? `security-${key}-help`
                  : undefined
            }
          />
          {password && (
            <button
              type="button"
              className="icon-button"
              aria-label={`${visible[key] ? "Hide" : "Show"} ${label.toLowerCase()}`}
              aria-pressed={Boolean(visible[key])}
              onClick={() =>
                setVisible((old) => ({ ...old, [key]: !old[key] }))
              }
              disabled={busy}
            >
              {visible[key] ? (
                <EyeOff size={18} aria-hidden="true" />
              ) : (
                <Eye size={18} aria-hidden="true" />
              )}
            </button>
          )}
        </div>
        {options.help && (
          <p className="account-field-help" id={`security-${key}-help`}>
            {options.help}
          </p>
        )}
        {fieldErrors[key] && (
          <p className="security-field-error" id={`security-${key}-error`}>
            {fieldErrors[key]}
          </p>
        )}
      </div>
    );
  }
  return (
    <div className="account-app security-app">
      <a className="skip-link" href="#security-main">
        Skip to account security
      </a>
      <header className="site-header">
        <a href="/" className="site-wordmark">
          <ShieldCheck size={25} aria-hidden="true" />
          <span>
            fuzcake
            <span className="wordmark-divider" />
            <span className="security-wordmark-title">account security</span>
          </span>
        </a>
        <a className="text-link" href="/sign-in">
          Your account
          <ArrowUpRight size={17} aria-hidden="true" />
        </a>
      </header>
      <main className="account-main" id="security-main">
        <aside className="account-intro">
          <p className="eyebrow">ACCOUNT ACCESS</p>
          <h1 ref={title} tabIndex={-1}>
            {copy.title}
          </h1>
          <p>{copy.intro}</p>
          <div className="account-intro-note">
            <KeyRound size={27} aria-hidden="true" />
            <p>
              Only your choices.
              <span>
                Opening this page does not send an email or change your
                password. Codes and passwords are never saved in browser
                storage.
              </span>
            </p>
          </div>
          <a className="text-link" href="/sign-in">
            <ArrowLeft size={17} aria-hidden="true" />
            Back to sign in
          </a>
        </aside>
        <section
          className="account-workspace"
          aria-label="Account security action"
        >
          {error && (
            <div className="account-error" role="alert">
              <CircleAlert size={21} aria-hidden="true" />
              <p>{error}</p>
            </div>
          )}
          {notice && (
            <div className="security-notice" role="status">
              <MailCheck size={22} aria-hidden="true" />
              <p>{notice}</p>
            </div>
          )}
          {(phase === "loading" || phase === "checking") && (
            <p role="status" className="account-loading">
              Checking account access…
            </p>
          )}
          {phase === "error" && (
            <div className="account-panel">
              <h2>Account security is unavailable.</h2>
              <p>
                We haven’t sent an email or changed a password by opening this
                page.
              </p>
              <a className="solid-button" href={window.location.pathname}>
                <RefreshCw size={18} aria-hidden="true" />
                Reload page
              </a>
            </div>
          )}
          {(phase === "guest" || phase === "changed") && (
            <div className="account-panel">
              <h2>
                {phase === "guest"
                  ? "Sign in to change your password."
                  : "Your signed-in account changed."}
              </h2>
              <p>
                Open the account page and confirm which account you want to use
                before continuing.
              </p>
              <a className="solid-button" href="/sign-in">
                Your account
                <ArrowRight size={18} aria-hidden="true" />
              </a>
            </div>
          )}
          {phase === "form" && (
            <form
              className="account-panel"
              noValidate
              onSubmit={(event) => {
                event.preventDefault();
                perform();
              }}
            >
              <p className="eyebrow">
                {mode === "verify"
                  ? "CONFIRM YOUR EMAIL"
                  : "PASSWORD AND ACCESS"}
              </p>
              <h2>{copy.heading}</h2>
              {mode === "change" && (
                <p className="security-owner">
                  Signed in as {owner.displayName}
                </p>
              )}
              {mode === "verify" && (
                <>
                  {input("identifier", "Email, phone number or username", {
                    autoComplete: "username",
                  })}
                  {input("password", "Account password", { password: true })}
                  <button
                    className="text-link security-send"
                    type="button"
                    disabled={busy}
                    onClick={() => perform(true)}
                  >
                    <MailCheck size={18} aria-hidden="true" />
                    Send verification code
                  </button>
                  <p className="account-field-help">
                    Already have a code? Paste it below. Sending another code
                    replaces it. Verifying email does not verify a phone number
                    or sign you in.
                  </p>
                </>
              )}
              {mode === "recover" &&
                input("email", "Registered email address", {
                  type: "email",
                  autoComplete: "email",
                  help: "We show the same response whether or not an account is found.",
                })}
              {(mode === "verify" || mode === "reset") &&
                input("token", "Confirmation code", {
                  maxLength: 4096,
                  help: "Paste the full code from the latest email for this action. Keep it private.",
                })}
              {mode === "change" &&
                input("password", "Current password", { password: true })}
              {(mode === "change" || mode === "reset") && (
                <>
                  {input("newPassword", "New password", {
                    password: true,
                    help: `Use ${rules.password.minLength}–${rules.password.maxLength} characters and avoid a password you use elsewhere.`,
                  })}
                  {input("repeat", "Confirm new password", { password: true })}
                </>
              )}
              <button className="solid-button account-submit" disabled={busy}>
                {copy.action}
                <ArrowRight size={18} aria-hidden="true" />
              </button>
              <div className="security-other-actions">
                <a href="/verify-email">Verify email</a>
                <a href="/forgot-password">Request reset code</a>
                <a href="/reset-password">Use a reset code</a>
              </div>
            </form>
          )}
          {phase === "requested" && (
            <section className="account-panel account-success">
              <MailCheck size={36} aria-hidden="true" />
              <h2>Check your email.</h2>
              <p>
                If an eligible account uses that address and email delivery is
                available, it will receive a reset code. We do not confirm
                whether an account exists.
              </p>
              <p>
                Check spam as well. Your password has not changed. A new reset
                code replaces an earlier one.
              </p>
              <a href="/reset-password" className="solid-button">
                Use your reset code
                <ArrowRight size={18} aria-hidden="true" />
              </a>
              <a href="/forgot-password" className="text-link">
                Request another code
              </a>
            </section>
          )}
          {phase === "success" && (
            <section className="account-panel account-success">
              <CheckCircle2 size={36} aria-hidden="true" />
              <h2>
                {mode === "verify"
                  ? "Your email is verified."
                  : "Your password has changed."}
              </h2>
              <p>
                {mode === "verify"
                  ? "You can now try signing in. Your marketplace may still require other contact checks. You have not been signed in automatically."
                  : mode === "change"
                    ? "You remain signed in here. Your other password sessions have ended."
                    : "Sign in with your new password. Your previous password sessions have ended; email verification and other account restrictions still apply."}
              </p>
              <a href="/sign-in" className="solid-button">
                {mode === "change" ? "Your account" : "Go to sign in"}
                <ArrowRight size={18} aria-hidden="true" />
              </a>
            </section>
          )}
          {phase === "uncertain" && (
            <section className="account-panel">
              <CircleAlert size={36} aria-hidden="true" />
              <h2>Check your account before trying again.</h2>
              <p>
                The response was interrupted, so the change may already be
                complete. We have not repeated your request.{" "}
                {mode === "verify"
                  ? "Try signing in to check whether email verification is complete."
                  : "Try signing in with your new password. If it does not work, request a new reset code or contact your marketplace for help."}
              </p>
              <a href="/sign-in" className="solid-button">
                Check by signing in
                <ArrowRight size={18} aria-hidden="true" />
              </a>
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
        <a href="/policies/privacy">Your privacy</a>
      </footer>
    </div>
  );
}
