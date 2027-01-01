/** 选品表格紧凑持仓/挂单/在产感知微标组件。 */

import React from "react";
import { useTranslation } from "react-i18next";
import type { InventoryAwarenessEntry } from "../../hooks/useInventoryAwareness";

interface InventoryAwarenessBadgeProps {
  entry?: InventoryAwarenessEntry;
}

function fmtCompactQty(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 10_000) return `${(n / 1_000).toFixed(1)}k`;
  return String(n);
}

export const InventoryAwarenessBadge: React.FC<InventoryAwarenessBadgeProps> = ({ entry }) => {
  const { t } = useTranslation();
  if (!entry) {
    return <span className="text-[var(--text-secondary)]/50">—</span>;
  }
  const parts: string[] = [];
  if (entry.on_hand_qty > 0) {
    parts.push(t("common.awareness.onHand", { qty: fmtCompactQty(entry.on_hand_qty) }));
  }
  if (entry.active_sell_qty > 0) {
    parts.push(t("common.awareness.sell", { qty: fmtCompactQty(entry.active_sell_qty) }));
  }
  if (entry.active_buy_qty > 0) {
    parts.push(t("common.awareness.buy", { qty: fmtCompactQty(entry.active_buy_qty) }));
  }
  if (entry.in_production_qty > 0) {
    parts.push(t("common.awareness.prod", { qty: fmtCompactQty(entry.in_production_qty) }));
  }
  if (parts.length === 0) {
    return <span className="text-[var(--text-secondary)]/50">—</span>;
  }
  const title = t("common.awareness.tooltip", {
    onHand: entry.on_hand_qty.toLocaleString(),
    sell: entry.active_sell_qty.toLocaleString(),
    buy: entry.active_buy_qty.toLocaleString(),
    prod: entry.in_production_qty.toLocaleString(),
  });
  return (
    <span
      title={title}
      className="inline-flex items-center px-1 py-0.5 rounded-[2px] border border-[var(--accent-cyan)]/40 bg-[var(--accent-cyan)]/10 text-[10px] text-[var(--accent-cyan)] tabular-nums whitespace-nowrap"
    >
      {parts.slice(0, 2).join(" · ")}
      {parts.length > 2 ? ` +${parts.length - 2}` : ""}
    </span>
  );
};
