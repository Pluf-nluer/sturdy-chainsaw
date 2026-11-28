// Copyright (C) 2026 cxtra contributors.
// SPDX-License-Identifier: AGPL-3.0-only
/** All feature calls live in this directory, one named module per GraphQL operation. */
import catalog from "./catalog.json";
const modules = import.meta.glob("./operations/*.js");
export { catalog };
export async function loadOperation(name) {
  const loader = modules[`./operations/${name}.js`];
  if (!loader) throw new Error(`Unknown API operation: ${name}`);
  return loader();
}
