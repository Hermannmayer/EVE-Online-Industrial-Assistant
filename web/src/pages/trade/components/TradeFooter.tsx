/** 市场贸易套利页状态栏与购物车入口。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineButton } from "../../../components/ui/RhineControls";

interface TradeFooterProps {
  statusText: string;
  dirtyHint: string;
  cartSummaryText: string;
  cartCount: number;
  onOpenCart: () => void;
}

export const TradeFooter: React.FC<TradeFooterProps> = ({
  statusText,
  dirtyHint,
  cartSummaryText,
  cartCount,
  onOpenCart,
}) => {
  const { t } = useTranslation();

  return (
    <>
      <div className="h-[28px] shrink-0 px-3 bg-[var(--bg-surface)] border-t border-[var(--border)] flex items-center justify-between gap-2 text-[11px]">
        <span className={`truncate ${dirtyHint ? "text-[var(--accent-yellow)]" : "text-[var(--text-secondary)]"}`}>
          {statusText}
        </span>
        <span className="text-[var(--text-primary)] tabular-nums shrink-0">{cartSummaryText}</span>
      </div>

      <div className="flex items-center justify-end gap-2 px-2 py-1.5 shrink-0 bg-[var(--page-bg)]">
        <RhineButton icon="sailboat" onClick={onOpenCart}>
          {t("trade.footer.cart")}{cartCount > 0 ? ` (${cartCount})` : ""}
        </RhineButton>
      </div>
    </>
  );
};
