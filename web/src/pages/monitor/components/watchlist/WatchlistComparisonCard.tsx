/** 关注列表面板右侧的多周期价格对比表卡片。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineCard } from "../../../../components/ui/RhineControls";
import { fmtIsk } from "../../../../lib/api";
import type { WatchDetailPayload } from "../../types/watchlist";
import { fmtPct, pctClass } from "./watchlistFormat";

export interface WatchlistComparisonCardProps {
  detail: WatchDetailPayload | null;
  detailLoading: boolean;
}

export const WatchlistComparisonCard: React.FC<WatchlistComparisonCardProps> = ({ detail, detailLoading }) => {
  const { t } = useTranslation();
  return (
  <RhineCard title={t("monitor.watchlist.comparison.title")} className="shrink-0">
    <div className="overflow-x-auto">
      <table className="w-full border-collapse tabular-nums" style={{ fontSize: "var(--fs-base)" }}>
        <thead>
          <tr className="border-b border-[var(--border)] text-[var(--text-secondary)] bg-[var(--bg-surface-light)]/60" style={{ fontSize: "var(--fs-sm)" }}>
            <th className="text-left px-3 py-1.5 font-medium">{t("monitor.watchlist.comparison.tier")}</th>
            <th className="text-left px-3 py-1.5 font-medium">{t("monitor.common.basis")}</th>
            <th className="text-right px-3 py-1.5 font-medium">{t("monitor.watchlist.priceIsk")}</th>
            <th className="text-right px-3 py-1.5 font-medium">{t("monitor.common.change")}</th>
            <th className="text-right px-3 py-1.5 font-medium">{t("monitor.watchlist.changePct")}</th>
          </tr>
        </thead>
        <tbody>
          {(detail?.comparisons || []).map((row, idx) => (
            <tr
              key={row.period}
              className={`border-b border-[var(--border)]/30 ${idx % 2 === 1 ? "bg-[var(--row-stripe-bg)]" : ""}`}
            >
              <td className="px-3 py-1.5 font-medium text-[var(--text-primary)]">{row.label}</td>
              <td className="px-3 py-1.5 text-[var(--text-secondary)]">{row.caliber}</td>
              <td className="px-3 py-1.5 text-right">{fmtIsk(row.price, 2)}</td>
              <td className={`px-3 py-1.5 text-right ${pctClass(row.delta)}`}>
                {row.delta === null ? "—" : `${row.delta > 0 ? "+" : ""}${fmtIsk(row.delta, 2)}`}
              </td>
              <td className={`px-3 py-1.5 text-right font-semibold ${pctClass(row.pct)}`}>
                {fmtPct(row.pct)}
              </td>
            </tr>
          ))}
          {(!detail || detail.comparisons.length === 0) && (
            <tr>
              <td colSpan={5} className="px-3 py-4 text-center text-[var(--text-secondary)]">
                {detailLoading
                  ? t("monitor.watchlist.comparison.loading")
                  : t("monitor.watchlist.comparison.empty")}
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  </RhineCard>
  );
};
