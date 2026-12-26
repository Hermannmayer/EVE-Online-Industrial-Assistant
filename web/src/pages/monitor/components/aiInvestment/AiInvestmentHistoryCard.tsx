/** AI 投资简报面板的 7 日历史复盘统计与表格卡片展示组件。 */

import React from "react";
import { useTranslation } from "react-i18next";
import type { ColumnDef } from "@tanstack/react-table";
import { RhineButton, RhineCard } from "../../../../components/ui/RhineControls";
import { RhineDataTable, type TableContextItem } from "../../../../components/table/RhineDataTable";
import type { BriefHistoryRow, HistoryFilter, HistoryStats } from "../../types/aiInvestment";
import { historyRowTid } from "./aiInvestmentUtils";

export const AiInvestmentHistoryCard: React.FC<{
  historyItems: BriefHistoryRow[];
  historyStats: HistoryStats | null;
  historyExpanded: boolean;
  historyFilter: HistoryFilter;
  filteredHistory: BriefHistoryRow[];
  historyColumns: ColumnDef<BriefHistoryRow, unknown>[];
  loadingHistory: boolean;
  getHistoryContextMenu: (row: BriefHistoryRow) => TableContextItem<BriefHistoryRow>[];
  onSelectItem?: (typeId: number, name: string) => void;
  onRefreshHistory: () => void;
  onToggleExpanded: () => void;
  onFilterChange: (filter: HistoryFilter) => void;
}> = ({
  historyItems,
  historyStats,
  historyExpanded,
  historyFilter,
  filteredHistory,
  historyColumns,
  loadingHistory,
  getHistoryContextMenu,
  onSelectItem,
  onRefreshHistory,
  onToggleExpanded,
  onFilterChange,
}) => {
  const { t } = useTranslation();
  return (
    <RhineCard
      title={t("monitor.ai.historyTitle", { count: historyItems.length })}
      extra={
        <div className="flex items-center gap-1.5">
          <RhineButton size="compact" disabled={loadingHistory} onClick={onRefreshHistory}>
            {loadingHistory ? t("monitor.common.refreshing") : t("monitor.ai.refreshReview")}
          </RhineButton>
          <RhineButton size="compact" onClick={onToggleExpanded}>
            {historyExpanded ? t("monitor.common.collapse") : t("monitor.ai.expand")}
          </RhineButton>
        </div>
      }
      className="shrink-0"
    >
      {historyExpanded && (
        <div className="flex flex-col">
          <div
            className="px-2.5 py-2 border-b border-[var(--border)]/60 flex flex-wrap items-center justify-between gap-2 tabular-nums"
            style={{ fontSize: "var(--fs-sm)" }}
          >
            <div className="flex flex-wrap items-center gap-3">
              <span className="text-[var(--accent-cyan)] font-semibold">
                {t("monitor.ai.winRate", { rate: historyStats?.winRateText ?? "—" })}
              </span>
              <span className="text-[var(--accent-green)]">
                {t("monitor.ai.filterHit")} {historyStats?.hits ?? 0}
              </span>
              <span className="text-[var(--accent-red)]">
                {t("monitor.ai.filterMiss")} {historyStats?.misses ?? 0}
              </span>
              <span className="text-[var(--text-secondary)]">
                {t("monitor.ai.filterObserving")} {historyStats?.observing ?? 0}
              </span>
              <span className="text-[var(--text-primary)]">
                {t("monitor.ai.avgChange", { value: historyStats?.avgChgText ?? "—" })}
              </span>
            </div>

            <div className="flex items-center gap-1">
              {([
                { key: "all", label: t("monitor.common.all") },
                { key: "hit", label: t("monitor.ai.filterHit") },
                { key: "miss", label: t("monitor.ai.filterMiss") },
                { key: "observing", label: t("monitor.ai.filterObserving") },
              ] as const).map((f) => (
                <RhineButton
                  key={f.key}
                  size="compact"
                  variant={historyFilter === f.key ? "primary" : "default"}
                  onClick={() => onFilterChange(f.key)}
                >
                  {f.label}
                </RhineButton>
              ))}
            </div>
          </div>

          <div className="h-[300px]">
            <RhineDataTable
              data={filteredHistory}
              columns={historyColumns}
              persistKey="pulse.ai_brief.history"
              emptyText={historyItems.length === 0 ? t("monitor.ai.historyEmpty") : t("monitor.ai.historyFilterEmpty")}
              getRowId={(r, i) => `${historyRowTid(r)}-${r.createdAtText || i}-${i}`}
              onRowDoubleClick={(r) => {
                const tid = historyRowTid(r);
                if (tid > 0) onSelectItem?.(tid, String(r.itemName || r.name || tid));
              }}
              getContextMenu={getHistoryContextMenu}
            />
          </div>
        </div>
      )}
    </RhineCard>
  );
};
