/** 买单/卖单切换徽章，供决策树节点与缺料采购清单共用。 */

import React from "react";
import { useTranslation } from "react-i18next";

export interface OrderTypeBadgeProps {
  orderType: "buy" | "sell";
  isOverride: boolean;
  fallback?: boolean;
  onClick: (e: React.MouseEvent) => void;
}

export const OrderTypeBadge: React.FC<OrderTypeBadgeProps> = ({ orderType, isOverride, fallback, onClick }) => {
  const { t } = useTranslation();
  const isBuy = orderType === "buy";
  return (
    <button
      type="button"
      onClick={onClick}
      title={t("industry.order.toggleTip")}
      className={`inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded-[2px] text-[10px] leading-none border cursor-pointer shrink-0 transition-colors ${
        isBuy
          ? "bg-sky-500/15 text-sky-400 border-sky-500/40 hover:bg-sky-500/25"
          : "bg-amber-500/15 text-amber-400 border-amber-500/40 hover:bg-amber-500/25"
      }`}
    >
      {isOverride && <span className="w-1 h-1 rounded-full bg-current" />}
      <span>{isBuy ? t("industry.priceType.buy") : t("industry.priceType.sell")}</span>
      {fallback && <span className="opacity-70">*</span>}
    </button>
  );
};
