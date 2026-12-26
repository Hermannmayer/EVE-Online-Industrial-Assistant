/** AI 投资简报面板的 7 日历史复盘统计与表格卡片展示组件。 */

import React from "react";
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
}) => (
  <RhineCard
    title={`历史研判 7 日复盘（${historyItems.length} 条）`}
    extra={
      <div className="flex items-center gap-1.5">
        <RhineButton size="compact" disabled={loadingHistory} onClick={onRefreshHistory}>
          {loadingHistory ? "刷新中..." : "刷新复盘"}
        </RhineButton>
        <RhineButton size="compact" onClick={onToggleExpanded}>
          {historyExpanded ? "收起" : "展开"}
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
              胜率 {historyStats?.winRateText ?? "—"}
            </span>
            <span className="text-[var(--accent-green)]">命中 {historyStats?.hits ?? 0}</span>
            <span className="text-[var(--accent-red)]">未命中 {historyStats?.misses ?? 0}</span>
            <span className="text-[var(--text-secondary)]">观察中 {historyStats?.observing ?? 0}</span>
            <span className="text-[var(--text-primary)]">
              平均涨跌 {historyStats?.avgChgText ?? "—"}
            </span>
          </div>

          <div className="flex items-center gap-1">
            {([
              { key: "all", label: "全部" },
              { key: "hit", label: "命中" },
              { key: "miss", label: "未命中" },
              { key: "observing", label: "观察中" },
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
            emptyText={historyItems.length === 0 ? "暂无历史复盘记录。" : "当前筛选条件下无匹配的复盘记录。"}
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
