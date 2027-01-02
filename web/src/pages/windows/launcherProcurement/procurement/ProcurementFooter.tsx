/**
 * ProcurementWindow 的底部汇总条与 5 秒复制提示。
 */

import React from "react";
import { useTranslation } from "react-i18next";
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
  const { t } = useTranslation();
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1 px-2 py-1 min-h-7 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] text-[11px] shrink-0">
      <span className="text-[var(--text-primary)] tabular-nums shrink-0 max-w-full truncate">
        {t("windows.procurement.footer.buy")} <b>{fmtIsk(buyOrderTotal, 2)}</b> ·{" "}
        {t("windows.procurement.footer.sell")} <b>{fmtIsk(sellOrderTotal, 2)}</b> ·{" "}
        {t("windows.procurement.footer.total")}{" "}
        <b className="text-[var(--primary)]">{fmtExact(allNeedBuyTotal, 2)}</b> ISK
      </span>
      <span className="flex-1 min-w-[120px] text-[var(--text-secondary)] truncate" title={summary}>
        {summary || t("windows.procurement.footer.summaryFallback")}
      </span>
      {copyHint && <span className="text-[var(--accent-green)] shrink-0">{copyHint}</span>}
    </div>
  );
};
