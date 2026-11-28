// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
/** Cookie/CSRF transport: no storage and no automatic POST retries. */
export class SessionFailure extends Error {
  constructor(message, status = 0, uncertain = false) {
    super(message);
    this.status = status;
    this.uncertain = uncertain;
  }
}
let csrfFlight = null;
async function csrfToken() {
  // Share only a request currently in flight. A later write fetches a new token
  // so login/logout rotation is never hidden behind a persistent token cache.
  if (!csrfFlight)
    csrfFlight = (async () => {
      const response = await fetch("/auth/csrf/", {
        credentials: "same-origin",
        cache: "no-store",
      });
      if (!response.ok) throw new Error();
      const token = (await response.json()).csrfToken;
      if (typeof token !== "string" || !token) throw new Error();
      return token;
    })();
  const current = csrfFlight;
  try {
    return await current;
  } finally {
    if (csrfFlight === current) csrfFlight = null;
  }
}
export async function sessionRequest(path, values) {
  const options = { credentials: "same-origin", cache: "no-store" };
  if (values !== undefined) {
    let csrf;
    try {
      csrf = await csrfToken();
    } catch {
      throw new SessionFailure(
        "We couldn’t start this request. Please try again.",
      );
    }
    Object.assign(options, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
      body: JSON.stringify(values),
    });
  }
  let response, body;
  try {
    response = await fetch(path, options);
    body = await response.json();
  } catch {
    throw new SessionFailure(
      "We haven’t received a confirmed result. Check the request before continuing.",
      0,
      values !== undefined,
    );
  }
  if (!response.ok) {
    const failure = new SessionFailure(
      (body?.error?.code === "CSRF_FAILED"
        ? "Your sign-in check has expired. Refresh this page and try again. This request was not repeated."
        : null) ||
        (typeof body?.message === "string" ? body.message : null) ||
        (typeof body?.error?.message === "string"
          ? body.error.message
          : null) ||
        "We couldn’t complete this request. Please check the result and try again.",
      response.status,
      values !== undefined && response.status >= 500,
    );
    failure.walletChanged = body?.error?.params?.walletChanged === true;
    failure.legalChanged = body?.error?.params?.legalChanged === true;
    throw failure;
  }
  if (!body || typeof body !== "object")
    throw new SessionFailure(
      "We couldn’t read the result. Please check the result.",
      0,
      values !== undefined,
    );
  return body;
}
