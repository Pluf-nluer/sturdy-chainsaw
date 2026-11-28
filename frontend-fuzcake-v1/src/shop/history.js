// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
/** Optional device history, separate from account sync, browser history and analytics. */
const key = (kind) => `fuzzy-pancake.device-search.v1.${kind}`;
export function readHistory(kind) {
  try {
    const raw = localStorage.getItem(key(kind));
    if (!raw) return { enabled: false, entries: [], available: true };
    if (raw.length > 2500000) throw new Error();
    const data = JSON.parse(raw);
    if (
      typeof data.enabled !== "boolean" ||
      !Array.isArray(data.entries) ||
      data.entries.length > 1000 ||
      !data.entries.every(
        (e) =>
          typeof e.term === "string" &&
          e.term.trim() &&
          e.term.length <= 1000 &&
          Number.isFinite(Date.parse(e.usedAt)),
      )
    )
      throw new Error();
    return { ...data, available: true };
  } catch {
    return { enabled: false, entries: [], available: false };
  }
}
export function saveHistory(kind, data) {
  try {
    localStorage.setItem(
      key(kind),
      JSON.stringify({
        enabled: data.enabled,
        entries: data.entries.slice(0, 1000),
      }),
    );
    return { ...data, available: true };
  } catch {
    return { ...data, enabled: false, available: false };
  }
}
export function rememberSearch(kind, term) {
  const data = readHistory(kind);
  term = term.trim();
  if (!data.enabled || !term || term.length > 1000) return data;
  return saveHistory(kind, {
    ...data,
    entries: [
      { term, usedAt: new Date().toISOString() },
      ...data.entries.filter(
        (e) => e.term.toLocaleLowerCase("en") !== term.toLocaleLowerCase("en"),
      ),
    ].slice(0, 1000),
  });
}
