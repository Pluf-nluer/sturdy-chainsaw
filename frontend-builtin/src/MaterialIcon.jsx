// Copyright (C) 2026 cxtra contributors. SPDX-License-Identifier: AGPL-3.0-only
import React from "react";
/** Local Google Material Symbols glyph. Decorative by default; label standalone controls. */
export default function MaterialIcon({
  name,
  label,
  className = "",
  ...props
}) {
  return (
    <span
      {...props}
      className={`material-symbols-rounded ${className}`}
      aria-hidden={label ? undefined : true}
      role={label ? "img" : undefined}
      aria-label={label}
    >
      {name}
    </span>
  );
}
