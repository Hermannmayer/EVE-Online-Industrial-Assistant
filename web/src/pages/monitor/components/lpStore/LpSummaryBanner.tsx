/** LP 商店面板顶部引导横幅的展示组件。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineBadge } from "../../../../components/ui/RhineControls";
import type { LpResponse } from "../../types/lpStore";

export interface LpSummaryBannerProps {
  data: LpResponse | null;
  rowsCount: number;
}

export const LpSummaryBanner: React.FC<LpSummaryBannerProps> = ({ data, rowsCount }) => {
  const { t } = useTranslation();
  return (
    <div
      className="shrink-0 flex items-center justify-between gap-2 px-2.5 py-1.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
      style={{ fontSize: "var(--fs-sm)" }}
    >
      <span className="text-[var(--text-secondary)]">{t("monitor.lp.bannerHint")}</span>
      <div className="flex items-center gap-1.5 shrink-0">
        <RhineBadge tone="neutral">
          {t("monitor.common.salesTax")}{" "}
          {data?.sales_tax_pct != null ? `${data.sales_tax_pct.toFixed(2)}%` : "—"} {t("monitor.common.brokerFeeDot")}{" "}
          {data?.broker_fee_pct != null ? `${data.broker_fee_pct.toFixed(2)}%` : "—"}
        </RhineBadge>
        <span className="text-[var(--text-secondary)] tabular-nums">
          {rowsCount} / {data?.total ?? 0} {t("monitor.lp.rowsUnit")} ·{" "}
          {data?.updated_at ? t("monitor.lp.updatedAt", { time: data.updated_at }) : t("monitor.lp.notSynced")}
        </span>
      </div>
    </div>
  );
};
