// Copyright (C) 2026 cxtra contributors.
// SPDX-License-Identifier: AGPL-3.0-only
import { loadOperation } from "../registry";
export class RejectedAction extends Error {
  constructor(issues) {
    super(issues.map((v) => v.message || v.code).join(" · "));
    this.definitive = true;
    this.issues = issues;
  }
}
export function unpack(response, name) {
  if (response.errors?.length) {
    const error = new RejectedAction(response.errors);
    error.definitive = false;
    throw error;
  }
  if (!Object.prototype.hasOwnProperty.call(response.data || {}, name))
    throw new Error(
      "The platform returned an incomplete response. Check the current state before retrying.",
    );
  const value = response.data?.[name];
  if (value?.ok === false || value?.errors?.length) {
    const error = new RejectedAction(
      value.errors?.length
        ? value.errors
        : [{ message: "This action could not be completed." }],
    );
    error.placement = value.placement;
    if (
      ["UNKNOWN", "SUBMITTING"].includes(value.placement?.status) ||
      value.errors?.some((issue) => issue.code === "ORDER_OUTCOME_UNKNOWN")
    )
      error.definitive = false;
    throw error;
  }
  return value;
}
export async function call(name, variables = {}) {
  const op = await loadOperation(name);
  return unpack(await op.execute(variables), name);
}
