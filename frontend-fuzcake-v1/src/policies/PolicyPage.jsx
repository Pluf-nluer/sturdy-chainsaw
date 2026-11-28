// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
import React, { useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowUp,
  ArrowUpRight,
  BookOpen,
  ChevronRight,
  FileText,
  PanelLeftClose,
  PanelLeftOpen,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import { readPolicies, readPolicy, readAcceptance } from "../api/policies";
import PolicyLinks from "../components/PolicyLinks";
import "./policies.css";
export const policyDate = (value) =>
  new Intl.DateTimeFormat("en-GB", {
    year: "numeric",
    month: "long",
    day: "numeric",
    timeZone: "UTC",
  }).format(new Date(value + "T00:00:00Z"));
export function PolicyText({ document }) {
  return (
    <article className="policy-article" aria-labelledby="policy-title">
      <p className="eyebrow">POLICY DOCUMENT</p>
      <h1 id="policy-title">{document.title}</h1>
      <p className="policy-summary">{document.summary}</p>
      <dl className="policy-metadata">
        <div>
          <dt>Version</dt>
          <dd>{document.version}</dd>
        </div>
        <div>
          <dt>Effective from</dt>
          <dd>
            <time dateTime={document.effectiveOn}>
              {policyDate(document.effectiveOn)}
            </time>
          </dd>
        </div>
      </dl>
      {document.sections.map((section, index) => (
        <section
          key={section.id}
          id={section.id}
          className="policy-section"
          aria-labelledby={`heading-${section.id}`}
        >
          <span className="policy-section-number" aria-hidden="true">
            {String(index + 1).padStart(2, "0")}
          </span>
          <div>
            <h2 id={`heading-${section.id}`}>{section.title}</h2>
            {section.paragraphs.map((paragraph, i) => (
              <p key={i}>{paragraph}</p>
            ))}
          </div>
        </section>
      ))}
    </article>
  );
}
export default function PolicyPage({
  slug = null,
  version = null,
  accepted = false,
}) {
  const [state, setState] = useState({
      status: "loading",
      collection: null,
      document: null,
      error: "",
      account: null,
    }),
    [revision, setRevision] = useState(0),
    [toc, setToc] = useState(true),
    [top, setTop] = useState(false);
  const generation = useRef(0);
  useEffect(() => {
    const stamp = ++generation.current;
    let active = true;
    setState((old) => ({
      ...old,
      status: "loading",
      error: "",
      document: null,
      account: null,
    }));
    async function read() {
      try {
        if (accepted) {
          const receipt = await readAcceptance();
          if (!active || stamp !== generation.current) return;
          const doc = receipt.acceptance?.documents.find(
            (d) => d.slug === (slug || "terms"),
          );
          setState({
            status: doc ? "ready" : "no-receipt",
            collection: null,
            document: doc || null,
            error: "",
            account: receipt.account,
            receipt: receipt.acceptance,
          });
        } else if (slug) {
          const results = await Promise.allSettled([
            readPolicy(slug, version),
            readPolicies(),
          ]);
          if (!active || stamp !== generation.current) return;
          if (results[0].status !== "fulfilled") throw results[0].reason;
          setState({
            status: "ready",
            document: results[0].value,
            collection:
              results[1].status === "fulfilled" ? results[1].value : null,
            error: "",
            account: null,
          });
        } else {
          const collection = await readPolicies();
          if (active && stamp === generation.current)
            setState({
              status: "ready",
              collection,
              document: null,
              error: "",
              account: null,
            });
        }
      } catch (error) {
        if (active && stamp === generation.current)
          setState({
            status: error.status === 401 ? "guest" : "error",
            collection: null,
            document: null,
            error: error.message,
            account: null,
          });
      }
    }
    read();
    return () => {
      active = false;
    };
  }, [slug, version, revision, accepted]);
  useEffect(() => {
    const onScroll = () => setTop(window.scrollY > 650);
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);
  useEffect(() => {
    if (!accepted) return;
    const refresh = () => {
      if (!document.hidden) setRevision((v) => v + 1);
    };
    window.addEventListener("focus", refresh);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      window.removeEventListener("focus", refresh);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [accepted]);
  const latest = state.collection?.documents.find((d) => d.slug === slug);
  return (
    <div className="policy-app">
      <a className="skip-link" href="#policy-main">
        Skip to policy content
      </a>
      <header className="site-header">
        <a href="/" className="site-wordmark">
          <BookOpen size={25} aria-hidden="true" />
          <span>
            fuzcake
            <span className="wordmark-divider" />
            policies
          </span>
        </a>
        <nav className="policy-header-nav" aria-label="Page navigation">
          <a href="/policies">Policy library</a>
          <a href="/register">
            Create account
            <ArrowUpRight size={17} aria-hidden="true" />
          </a>
        </nav>
      </header>
      <main id="policy-main" className="policy-main">
        {accepted && state.account && (
          <p className="policy-account-line">
            <ShieldCheck size={18} aria-hidden="true" />
            Saved choices for {state.account.displayName}
          </p>
        )}
        {state.status === "loading" && (
          <p className="policy-loading" role="status">
            Opening the policy…
          </p>
        )}
        {state.status === "guest" && (
          <section className="policy-state">
            <h1>Sign in to view your saved choices.</h1>
            <p>Your registration record belongs to your account.</p>
            <a className="solid-button" href="/sign-in">
              Sign in
              <ArrowUpRight size={18} aria-hidden="true" />
            </a>
          </section>
        )}
        {state.status === "no-receipt" && (
          <section className="policy-state">
            <h1>No saved registration record.</h1>
            <p>
              This account has no versioned registration acceptance. We haven’t
              assigned the latest policies to it automatically.
            </p>
            <a className="text-link" href="/policies">
              Read the current policies
              <ArrowUpRight size={18} aria-hidden="true" />
            </a>
          </section>
        )}
        {state.status === "error" && (
          <section className="policy-state" role="alert">
            <FileText size={30} aria-hidden="true" />
            <h1>This policy needs another look.</h1>
            <p>{state.error}</p>
            <button
              className="solid-button"
              onClick={() => setRevision((v) => v + 1)}
            >
              <RefreshCw size={18} aria-hidden="true" />
              Try again
            </button>
            <a className="text-link" href="/policies">
              Back to the library
            </a>
          </section>
        )}
        {state.status === "ready" && state.document && (
          <>
            <div className="policy-reading-tools">
              <a
                className="text-link"
                href={accepted ? "/sign-in" : "/policies"}
              >
                <ArrowLeft size={17} aria-hidden="true" />
                {accepted ? "Your account" : "All policies"}
              </a>
              <button
                className="text-link"
                onClick={() => setToc((v) => !v)}
                aria-expanded={toc}
                aria-controls="policy-toc"
              >
                {toc ? (
                  <PanelLeftClose size={18} aria-hidden="true" />
                ) : (
                  <PanelLeftOpen size={18} aria-hidden="true" />
                )}
                {toc ? "Hide contents" : "Show contents"}
              </button>
            </div>
            {accepted && (
              <div className="policy-version-note">
                <ShieldCheck size={19} aria-hidden="true" />
                <p>
                  This is the text recorded with your registration on{" "}
                  {new Intl.DateTimeFormat("en-GB", {
                    dateStyle: "long",
                    timeStyle: "short",
                  }).format(new Date(state.receipt.acceptedAt))}
                  . Reading it does not change your choices.
                </p>
                <a
                  href={
                    slug === "privacy"
                      ? "/account/policies/terms"
                      : "/account/policies/privacy"
                  }
                >
                  {slug === "privacy" ? "Accepted Terms" : "Accepted Privacy"}
                  <ChevronRight size={16} aria-hidden="true" />
                </a>
              </div>
            )}
            {!accepted &&
              latest &&
              latest.version !== state.document.version && (
                <div className="policy-version-note">
                  <FileText size={19} aria-hidden="true" />
                  <p>You’re reading an earlier published version.</p>
                  <a href={latest.url}>
                    Read the current version
                    <ArrowUpRight size={16} aria-hidden="true" />
                  </a>
                </div>
              )}
            <div
              className={`policy-reading-layout ${toc ? "" : "is-collapsed"}`}
            >
              <aside
                id="policy-toc"
                className="policy-toc"
                aria-hidden={!toc}
                inert={toc ? undefined : ""}
              >
                <p className="eyebrow">IN THIS DOCUMENT</p>
                <nav aria-label="Document contents">
                  {state.document.sections.map((s, i) => (
                    <a key={s.id} href={`#${s.id}`}>
                      <span>{String(i + 1).padStart(2, "0")}</span>
                      {s.title}
                    </a>
                  ))}
                </nav>
                {!accepted && (
                  <p>
                    Viewing a policy does not accept it. Choices are made in the
                    relevant form.
                  </p>
                )}
              </aside>
              <PolicyText document={state.document} />
            </div>
          </>
        )}
        {state.status === "ready" && !state.document && state.collection && (
          <>
            <section className="policy-intro">
              <p className="eyebrow">THE POLICY LIBRARY</p>
              <h1>
                Clear words.
                <br />
                <em>Considered choices.</em>
              </h1>
              <p>
                Read how accounts, purchases and participation work. Each
                document has its own version and effective date.
              </p>
              <span>
                {state.collection.documents.length} published documents
              </span>
            </section>
            <div className="policy-library">
              {state.collection.documents.map((d, i) => (
                <a className="policy-library-card" key={d.slug} href={d.url}>
                  <div className="policy-card-heading">
                    <span>{String(i + 1).padStart(2, "0")}</span>
                    <ArrowUpRight size={20} aria-hidden="true" />
                  </div>
                  <h2>{d.title}</h2>
                  <p>{d.summary}</p>
                  <div className="policy-card-meta">
                    <span>Version {d.version}</span>
                    <span>{policyDate(d.effectiveOn)}</span>
                  </div>
                </a>
              ))}
            </div>
            <aside className="policy-library-note">
              <ShieldCheck size={25} aria-hidden="true" />
              <p>
                Reading is a choice to understand.
                <span>
                  Opening these pages does not create an account or record
                  acceptance. Your registration form shows the documents that
                  apply when you make your choices.
                </span>
              </p>
              <a className="text-link" href="/register">
                Create an account
                <ArrowUpRight size={18} aria-hidden="true" />
              </a>
            </aside>
          </>
        )}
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
        <a href="/">Explore the collection</a>
      </footer>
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
