/** 工业计划表操作条：快速添加/粘贴批量添加、更多新增、筛选、双栏密度、刷新与批量工具。 */

import React from "react";
import { openToolWindow } from "../../../lib/desktop";
import { RhineButton, RhineSearchField } from "../../../components/ui/RhineControls";
import { CATEGORY_OPTIONS, STATUS_OPTIONS } from "../constants";
import type { SuggestHit, TableMode } from "../types";

export interface IndustryPlanToolbarProps {
  quickQuery: string;
  onQuickQueryChange: (value: string) => void;
  quickHits: SuggestHit[];
  onSuggest: (q: string) => Promise<void>;
  onQuickAdd: (nameOrHit: string | SuggestHit) => void;
  onPasteAdd: (raw: string) => Promise<void>;
  moreAddOpen: boolean;
  setMoreAddOpen: React.Dispatch<React.SetStateAction<boolean>>;
  onOpenAddDialog: () => void;
  onOpenResearch: () => void;
  onOpenStartableFill: () => void;
  statusFilter: string;
  onStatusFilterChange: (value: string) => void;
  categoryFilter: string;
  onCategoryFilterChange: (value: string) => void;
  tableMode: TableMode;
  onToggleTableMode: () => void;
  allExpandableGroupIdsLength: number;
  hasExpandedAny: boolean;
  onToggleExpandAll: () => void;
  workbenchOpen: boolean;
  onToggleWorkbenchOpen: () => void;
  refreshing: boolean;
  onRefresh: () => void;
  batchMenuOpen: boolean;
  setBatchMenuOpen: React.Dispatch<React.SetStateAction<boolean>>;
  onAutoBindAll: () => void;
  onAutoAssignChars: () => void;
  onBatchDecomposeMothers: () => void;
  onBatchParallel: () => void;
}

export const IndustryPlanToolbar: React.FC<IndustryPlanToolbarProps> = ({
  quickQuery,
  onQuickQueryChange,
  quickHits,
  onSuggest,
  onQuickAdd,
  onPasteAdd,
  moreAddOpen,
  setMoreAddOpen,
  onOpenAddDialog,
  onOpenResearch,
  onOpenStartableFill,
  statusFilter,
  onStatusFilterChange,
  categoryFilter,
  onCategoryFilterChange,
  tableMode,
  onToggleTableMode,
  allExpandableGroupIdsLength,
  hasExpandedAny,
  onToggleExpandAll,
  workbenchOpen,
  onToggleWorkbenchOpen,
  refreshing,
  onRefresh,
  batchMenuOpen,
  setBatchMenuOpen,
  onAutoBindAll,
  onAutoAssignChars,
  onBatchDecomposeMothers,
  onBatchParallel,
}) => {
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1.5 px-3 py-1.5 shrink-0 text-[12px]">
      {/* 组 1：新增计划 */}
      <div className="flex items-center gap-1.5 flex-wrap">
        <div
          className="relative"
          onPaste={(e) => {
            const raw = e.clipboardData?.getData("text") || "";
            if (!raw.includes("\n")) return;
            e.preventDefault();
            void onPasteAdd(raw);
          }}
        >
          <RhineSearchField
            value={quickQuery}
            onChange={onQuickQueryChange}
            debounceMs={120}
            onDebouncedChange={(q) => void onSuggest(q)}
            onSubmit={(q) => void onQuickAdd(q)}
            placeholder="搜蓝图名或粘贴剪贴板..."
            className="w-52"
          />
          {quickHits.length > 0 && (
            <div className="absolute left-0 top-full mt-1 z-40 w-80 max-h-64 overflow-auto bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-2xl">
              {quickHits.map((h) => (
                <button
                  key={h.type_id}
                  type="button"
                  onClick={() => void onQuickAdd(h)}
                  className="w-full text-left px-2.5 py-1.5 text-[12px] hover:bg-[var(--bg-hover)] flex items-center justify-between cursor-pointer border-b border-[var(--border)]/30 last:border-b-0"
                >
                  <span className="truncate">
                    {h.zh_name || h.en_name}
                    {h.en_name && h.zh_name ? (
                      <span className="text-[var(--text-secondary)] ml-1">({h.en_name})</span>
                    ) : null}
                  </span>
                  <span className="text-[10px] text-[var(--primary)] ml-2 shrink-0">+ 添加</span>
                </button>
              ))}
            </div>
          )}
        </div>
        <RhineButton size="compact" variant="primary" onClick={() => void onQuickAdd(quickQuery)}>
          添加
        </RhineButton>
        <div className="relative">
          <RhineButton size="compact" icon="plus" onClick={() => setMoreAddOpen((v) => !v)}>
            更多新增 ▾
          </RhineButton>
          {moreAddOpen && (
            <div
              className="fixed inset-0 z-30"
              onClick={() => setMoreAddOpen(false)}
            />
          )}
          {moreAddOpen && (
            <div className="absolute left-0 top-full mt-1 z-40 w-40 bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-2xl py-1 text-[12px]">
              <button
                type="button"
                onClick={() => {
                  setMoreAddOpen(false);
                  onOpenAddDialog();
                }}
                className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)]"
              >
                详细新增计划...
              </button>
              <button
                type="button"
                onClick={() => {
                  setMoreAddOpen(false);
                  onOpenResearch();
                }}
                className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)]"
              >
                研发 / 发明计划...
              </button>
              <button
                type="button"
                onClick={() => {
                  setMoreAddOpen(false);
                  void openToolWindow("manufacturable", "/window/manufacturable", "可制造物品浏览器", 1040, 680, true);
                }}
                className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)]"
              >
                从全物品添加...
              </button>
              <button
                type="button"
                onClick={() => {
                  setMoreAddOpen(false);
                  onOpenStartableFill();
                }}
                className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)]"
              >
                从库存填充...
              </button>
            </div>
          )}
        </div>
      </div>

      {/* 组 2：筛选与双栏密度 */}
      <div className="flex items-center gap-1.5 flex-wrap">
        <select
          value={statusFilter}
          onChange={(e) => onStatusFilterChange(e.target.value)}
          className="h-7 w-22 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 text-[11px]"
        >
          {STATUS_OPTIONS.map((opt) => (
            <option key={opt} value={opt}>
              {opt === "全部" ? "全部状态" : opt}
            </option>
          ))}
        </select>
        <select
          value={categoryFilter}
          onChange={(e) => onCategoryFilterChange(e.target.value)}
          className="h-7 w-22 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 text-[11px]"
        >
          {CATEGORY_OPTIONS.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>
        <RhineButton
          size="compact"
          onClick={onToggleTableMode}
          title="切换极简 5 列 / 完整 20 列"
        >
          {tableMode === "compact" ? "标准7列" : "完整20列"}
        </RhineButton>
        {allExpandableGroupIdsLength > 0 && (
          <RhineButton
            size="compact"
            onClick={onToggleExpandAll}
            title="一键展开或收起所有母项子工序与共享组件"
          >
            {hasExpandedAny ? "收起工序" : "展开工序"}
          </RhineButton>
        )}
        <RhineButton
          size="compact"
          variant={workbenchOpen ? "primary" : "default"}
          onClick={onToggleWorkbenchOpen}
        >
          {workbenchOpen ? "收起工作台" : "显示工作台"}
        </RhineButton>
      </div>

      {/* 组 3：刷新 + 批量工具 */}
      <div className="flex items-center gap-1.5 flex-wrap">
        <RhineButton size="compact" icon="arrows-clockwise" disabled={refreshing} onClick={onRefresh}>
          {refreshing ? "刷新中..." : "刷新"}
        </RhineButton>
        <div className="relative">
          <RhineButton size="compact" onClick={() => setBatchMenuOpen((v) => !v)}>
            批量工具 ▾
          </RhineButton>
          {batchMenuOpen && (
            <div className="fixed inset-0 z-30" onClick={() => setBatchMenuOpen(false)} />
          )}
          {batchMenuOpen && (
            <div className="absolute right-0 top-full mt-1 z-40 w-44 bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-2xl py-1 text-[12px]">
              <button
                type="button"
                onClick={() => {
                  setBatchMenuOpen(false);
                  onAutoBindAll();
                }}
                className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)] text-[var(--primary)] font-medium"
              >
                一键自动绑定蓝图
              </button>
              <button
                type="button"
                onClick={() => {
                  setBatchMenuOpen(false);
                  onAutoAssignChars();
                }}
                className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)]"
              >
                一键自动分配空闲角色
              </button>
              <div className="my-1 border-t border-[var(--border)]/50" />
              <button
                type="button"
                onClick={() => {
                  setBatchMenuOpen(false);
                  onBatchDecomposeMothers();
                }}
                className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)]"
              >
                批量母项拆解...
              </button>
              <button
                type="button"
                onClick={() => {
                  setBatchMenuOpen(false);
                  onBatchParallel();
                }}
                className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)]"
              >
                批量产线并行...
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
