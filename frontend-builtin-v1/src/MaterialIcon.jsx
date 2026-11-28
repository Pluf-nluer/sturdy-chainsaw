// Copyright (C) 2026 cxtra contributors. SPDX-License-Identifier: AGPL-3.0-only
import React from "react";
import { CalendarDays, MessagesSquare, CircleHelp } from "lucide-react";
import manifest from "./assets/material-symbols.json";
/** Local Google Material Symbols glyph. Decorative by default; label standalone controls. */
export default function MaterialIcon({
  name,
  label,
  className = "",
  ...props
}) {
  if (!manifest.icons.includes(name)) {
    const Icon = {forum: MessagesSquare, event: CalendarDays}[name] || CircleHelp;
    return <Icon {...props} className={className} size={20} aria-hidden={label ? undefined : true} role={label ? "img" : undefined} aria-label={label} />;
  }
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
