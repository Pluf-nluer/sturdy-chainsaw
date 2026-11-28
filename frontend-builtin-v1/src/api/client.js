// Copyright (C) 2026 cxtra contributors.
// SPDX-License-Identifier: AGPL-3.0-only
/** Session transport. No credentials persist in storage; POSTs are never retried automatically. */
export class ApiFailure extends Error {
  constructor(message, { status = 0, body = null, requestId = null } = {}) {
    super(message);
    this.status = status;
    this.body = body;
    this.requestId = requestId;
  }
}
export async function csrfToken() {
  const response = await fetch("/auth/csrf/", {
    credentials: "same-origin",
    cache: "no-store",
  });
  if (!response.ok)
    throw new ApiFailure("Cannot initialize CSRF protection.", {
      status: response.status,
    });
  const value = await response.json();
  if (!value.csrfToken)
    throw new ApiFailure("The API did not return a CSRF token.");
  return value.csrfToken;
}
export async function graphql(document, variables = {}, operationName) {
  // A new token also handles session rotation on login/logout. Never retry a mutation.
  const token = await csrfToken();
  let response;
  try {
    response = await fetch("/graphql/", {
      method: "POST",
      credentials: "same-origin",
      cache: "no-store",
      headers: { "Content-Type": "application/json", "X-CSRFToken": token },
      body: JSON.stringify({
        query: document,
        variables,
        ...(operationName ? { operationName } : {}),
      }),
    });
  } catch {
    throw new ApiFailure(
      "The response was lost or the API is unavailable. A submitted mutation may have completed. Keep its UUID and reconcile before retrying.",
    );
  }
  let body;
  try {
    body = await response.json();
  } catch {
    throw new ApiFailure("The API returned a non-JSON response.", {
      status: response.status,
    });
  }
  if (!response.ok)
    throw new ApiFailure(body.error?.message || `HTTP ${response.status}`, {
      status: response.status,
      body,
      requestId: response.headers.get("X-Request-ID"),
    });
  return { ...body, requestId: response.headers.get("X-Request-ID") };
}
