/**
 * Toolbar vertical divider matching the Rhine Bespoke subtle border token.
 */

import React from "react";

export const ToolbarDivider: React.FC<{ className?: string }> = ({ className = "" }) => (
  <span
    aria-hidden="true"
    className={`inline-block h-4 w-px bg-[var(--border-subtle)] shrink-0 mx-0.5 ${className}`}
  />
);
