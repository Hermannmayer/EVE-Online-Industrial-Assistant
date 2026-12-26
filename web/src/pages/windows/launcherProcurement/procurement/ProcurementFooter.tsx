/**
 * ProcurementWindow 的底部汇总条与 5 秒复制提示。
 */

import React from "react";
import { fmtIsk } from "../../../../lib/api";
import { fmtExact } from "./helpers";

export interface ProcurementFooterProps {
  buyOrderTotal: number;
  sellOrderTotal: number;
  allNeedBuyTotal: number;
  summary?: string;
  copyHint: string;
}

export const ProcurementFooter: React.FC<ProcurementFooterProps> = ({
  buyOrderTotal,
  sellOrderTotal,
  allNeedBuyTotal,
  summary,
  copyHint,
}) => {
  return (
    <div className="flex items-center gap-2 px-2 py-1 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] text-[11px] shrink-0">
      <span className="text-[var(--text-primary)] tabular-nums shrink-0">
        买单 <b>{fmtIsk(buyOrderTotal, 2)}</b> · 卖单 <b>{fmtIsk(sellOrderTotal, 2)}</b> · 合计{" "}
        <b className="text-[var(--primary)]">{fmtExact(allNeedBuyTotal, 2)}</b> ISK
      </span>
      <span className="flex-1 text-[var(--text-secondary)] truncate">{summary || "加载汇总中..."}</span>
      {copyHint && <span className="text-[var(--accent-green)] shrink-0">{copyHint}</span>}
    </div>
  );
};
