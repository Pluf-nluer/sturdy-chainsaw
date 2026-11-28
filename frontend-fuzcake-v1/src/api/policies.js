// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
import { SessionFailure, sessionRequest } from "./session";
const slug = (value) =>
  typeof value === "string" && /^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$/.test(value);
export function validateDocument(value) {
  if (
    !value ||
    !slug(value.slug) ||
    typeof value.version !== "string" ||
    !/^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/.test(value.version) ||
    ![value.title, value.summary, value.effectiveOn, value.digest].every(
      (v) => typeof v === "string" && v.length > 0,
    ) ||
    !/^\d{4}-\d{2}-\d{2}$/.test(value.effectiveOn) ||
    !Number.isFinite(Date.parse(value.effectiveOn + "T00:00:00Z")) ||
    !/^[a-f0-9]{64}$/.test(value.digest) ||
    !Array.isArray(value.sections) ||
    !value.sections.length ||
    !value.sections.every(
      (s) =>
        s &&
        slug(s.id) &&
        typeof s.title === "string" &&
        Array.isArray(s.paragraphs) &&
        s.paragraphs.length &&
        s.paragraphs.every((p) => typeof p === "string" && p.length > 0),
    )
  )
    throw new SessionFailure(
      "We couldn’t read this policy. Please open it again before making a choice.",
    );
  return {
    ...value,
    url: `/policies/${encodeURIComponent(value.slug)}/${encodeURIComponent(value.version)}`,
  };
}
export async function readPolicies() {
  const body = await sessionRequest("/api/legal/policies/");
  if (
    !body ||
    typeof body.id !== "string" ||
    !/^[a-f0-9-]{36}$/.test(body.id) ||
    !Array.isArray(body.documents) ||
    !body.documents.length ||
    typeof body.platformName !== "string"
  )
    throw new SessionFailure(
      "The policy library is unavailable. Please try again shortly.",
    );
  const documents = body.documents.map(validateDocument);
  if (
    new Set(documents.map((d) => d.slug)).size !== documents.length ||
    !["terms", "privacy"].every((key) => documents.some((d) => d.slug === key))
  )
    throw new SessionFailure(
      "The full policy collection is unavailable. Please try again shortly.",
    );
  return { ...body, documents };
}
export const readPolicy = async (name, version) =>
  validateDocument(
    (
      await sessionRequest(
        `/api/legal/policies/${encodeURIComponent(name)}/${version ? `versions/${encodeURIComponent(version)}/` : ""}`,
      )
    ).document,
  );
export async function readAcceptance() {
  const body = await sessionRequest("/api/legal/acceptance/");
  if (
    !body.account ||
    typeof body.account.id !== "string" ||
    typeof body.account.displayName !== "string" ||
    !["CUSTOMER", "SELLER", "ADMIN"].includes(body.account.role) ||
    (body.acceptance !== null &&
      (!body.acceptance ||
        typeof body.acceptance.acceptedAt !== "string" ||
        !Number.isFinite(Date.parse(body.acceptance.acceptedAt)) ||
        !Array.isArray(body.acceptance.documents) ||
        body.acceptance.documents.length !== 2))
  )
    throw new SessionFailure(
      "We couldn’t read your saved policy choices. Please try again.",
    );
  if (body.acceptance)
    body.acceptance.documents = body.acceptance.documents.map(validateDocument);
  return body;
}
