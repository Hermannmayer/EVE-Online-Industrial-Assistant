/** 买单/卖单切换徽章，供决策树节点与缺料采购清单共用。 */

import React from "react";

export interface OrderTypeBadgeProps {
  orderType: "buy" | "sell";
  isOverride: boolean;
  fallback?: boolean;
  onClick: (e: React.MouseEvent) => void;
}

export const OrderTypeBadge: React.FC<OrderTypeBadgeProps> = ({ orderType, isOverride, fallback, onClick }) => {
  const isBuy = orderType === "buy";
  return (
    <button
      type="button"
      onClick={onClick}
      title="点击切换买单/卖单（Alt+点击恢复智能默认）"
      className={`inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded-[2px] text-[10px] leading-none border cursor-pointer shrink-0 transition-colors ${
        isBuy
          ? "bg-sky-500/15 text-sky-400 border-sky-500/40 hover:bg-sky-500/25"
          : "bg-amber-500/15 text-amber-400 border-amber-500/40 hover:bg-amber-500/25"
      }`}
    >
      {isOverride && <span className="w-1 h-1 rounded-full bg-current" />}
      <span>{isBuy ? "买单" : "卖单"}</span>
      {fallback && <span className="opacity-70">*</span>}
    </button>
  );
};
