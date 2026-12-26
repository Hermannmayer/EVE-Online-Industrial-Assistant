/** 关注列表面板右侧的多周期价格对比表卡片。 */

import React from "react";
import { RhineCard } from "../../../../components/ui/RhineControls";
import { fmtIsk } from "../../../../lib/api";
import type { WatchDetailPayload } from "../../types/watchlist";
import { fmtPct, pctClass } from "./watchlistFormat";

export interface WatchlistComparisonCardProps {
  detail: WatchDetailPayload | null;
  detailLoading: boolean;
}

export const WatchlistComparisonCard: React.FC<WatchlistComparisonCardProps> = ({ detail, detailLoading }) => (
  <RhineCard title="价格对比（当前 / 加入锚点 / 1d / 7d / 14d / 30d / 90d）" className="shrink-0">
    <div className="overflow-x-auto">
      <table className="w-full border-collapse tabular-nums" style={{ fontSize: "var(--fs-base)" }}>
        <thead>
          <tr className="border-b border-[var(--border)] text-[var(--text-secondary)] bg-[var(--bg-surface-light)]/60" style={{ fontSize: "var(--fs-sm)" }}>
            <th className="text-left px-3 py-1.5 font-medium">档位</th>
            <th className="text-left px-3 py-1.5 font-medium">口径</th>
            <th className="text-right px-3 py-1.5 font-medium">价格 (ISK)</th>
            <th className="text-right px-3 py-1.5 font-medium">涨跌</th>
            <th className="text-right px-3 py-1.5 font-medium">涨跌%</th>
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
                {detailLoading ? "加载价格对比中..." : "暂无对比数据"}
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  </RhineCard>
);
