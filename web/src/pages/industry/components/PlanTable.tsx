/** 工业计划 20 列树形表：表头排序/右键列显隐/列宽拖拽、虚拟滚动与行级选择事件编排。 */

import React, { useEffect, useRef } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import { useTranslation } from "react-i18next";
import { COMPACT_COL_WIDTHS, CATEGORY_ICON_META } from "../constants";
import { getBlueprintCellInfo, getStatusDisplay } from "../helpers";
import type {
  ChildCounts,
  EditingCell,
  ExtendedPlanRow,
  PlanColumnDef,
  TableMode,
} from "../types";
import { PlanTableCell, type PlanTableRowMeta } from "./PlanTableCell";

export interface PlanTableViewGroup {
  visibleRows: ExtendedPlanRow[];
  visibleColumns: PlanColumnDef[];
  tableMode: TableMode;
  colWidths: Record<number, number>;
  sortCol: number;
  sortAsc: boolean;
  selectedIds: Set<number>;
  expandedGroups: Set<number>;
  childCounts: ChildCounts;
  editingCell: EditingCell | null;
  effectiveTableMinWidth: number;
  systemCharacters?: string[];
}

export interface PlanTableHeaderActions {
  onHeaderMenu: (e: React.MouseEvent) => void;
  onToggleSort: (col: PlanColumnDef) => void;
  onStartResize: (col: PlanColumnDef, e: React.MouseEvent, width: number) => void;
  onContainerWidthChange?: (width: number) => void;
}

export interface PlanTableRowActions {
  onRowSelect: (e: React.MouseEvent, row: ExtendedPlanRow) => void;
  onRowContextMenu: (e: React.MouseEvent, row: ExtendedPlanRow) => void;
  onToggleGroup: (gid: number) => void;
  onToggleMaterialsReady: (p: ExtendedPlanRow) => void;
  onStartEdit: (planId: number, col: number, value: string) => void;
  onEditChange: (value: string) => void;
  onEditCommit: () => void;
  onEditCancel: () => void;
  onComplete: (p: ExtendedPlanRow) => void;
  onOpenBlueprintInline: (id: number) => void;
  onOpenBpAudit: (p: ExtendedPlanRow) => void;
  onOpenWorkbench: (id: number) => void;
  onPatchPlan?: (planId: number, patch: Record<string, unknown>) => Promise<unknown> | unknown;
}

export interface PlanTableProps {
  view: PlanTableViewGroup;
  headerActions: PlanTableHeaderActions;
  rowActions: PlanTableRowActions;
}

export const PlanTable: React.FC<PlanTableProps> = ({
  view,
  headerActions,
  rowActions,
}) => {
  const {
    visibleRows,
    visibleColumns,
    tableMode,
    colWidths,
    sortCol,
    sortAsc,
    selectedIds,
    expandedGroups,
    childCounts,
    editingCell,
    effectiveTableMinWidth,
    systemCharacters,
  } = view;
  const {
    onHeaderMenu,
    onToggleSort,
    onStartResize,
    onContainerWidthChange,
  } = headerActions;
  const {
    onRowSelect,
    onRowContextMenu,
    onToggleGroup,
    onToggleMaterialsReady,
    onStartEdit,
    onEditChange,
    onEditCommit,
    onEditCancel,
    onComplete,
    onOpenBlueprintInline,
    onOpenBpAudit,
    onOpenWorkbench,
    onPatchPlan,
  } = rowActions;
  const { t } = useTranslation();
  const scrollRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!onContainerWidthChange || !scrollRef.current) return;
    const el = scrollRef.current;
    const emit = () => onContainerWidthChange(el.clientWidth);
    emit();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(emit);
    ro.observe(el);
    return () => ro.disconnect();
  }, [onContainerWidthChange]);
  const rowVirtualizer = useVirtualizer({
    count: visibleRows.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => 32,
    overscan: 10,
  });
  const virtualItems = rowVirtualizer.getVirtualItems();
  const totalSize = rowVirtualizer.getTotalSize();
  const paddingTop = virtualItems.length > 0 ? virtualItems[0]!.start : 0;
  const paddingBottom =
    virtualItems.length > 0 ? Math.max(0, totalSize - virtualItems[virtualItems.length - 1]!.end) : 0;

  return (
    <div ref={scrollRef} className="flex-1 w-full h-full min-h-0 overflow-auto relative bg-[var(--bg-surface)]">
      <table className="w-full border-collapse table-fixed text-[12px]" style={{ minWidth: effectiveTableMinWidth }}>
        <thead className="sticky top-0 z-10 bg-[var(--bg-surface)] shadow-[0_1px_0_var(--border)]">
          <tr>
            {visibleColumns.map((col) => {
              const width =
                tableMode === "full"
                  ? (colWidths[col.index] ?? col.defaultWidth)
                  : (colWidths[col.index] ?? COMPACT_COL_WIDTHS[col.index] ?? col.defaultWidth);
              const isSorted = sortCol === col.index;
              const headerTitle =
                tableMode !== "full" && col.index === 17
                  ? t("industry.columns.profitMarginCompact")
                  : t(col.title);
              return (
                <th
                  key={col.index}
                  style={{
                    width,
                    minWidth: col.minWidth,
                  }}
                  onContextMenu={onHeaderMenu}
                  onClick={() => onToggleSort(col)}
                  className={`relative h-7 px-1.5 font-normal text-[11px] text-[var(--text-primary)] border-r border-b border-[var(--border)] select-none ${
                    col.sortable ? "cursor-pointer hover:bg-[var(--bg-hover)]" : ""
                  } ${isSorted ? "border-b-2 border-b-[var(--primary)]" : ""}`}
                  title={t("industry.table.headerTip")}
                >
                  <div className="flex items-center justify-center gap-1 truncate">
                    <span className="truncate" title={headerTitle}>{headerTitle}</span>
                    {isSorted && (
                      <span className="text-[var(--primary)] text-[9px] shrink-0">{sortAsc ? "▲" : "▼"}</span>
                    )}
                  </div>
                  <span
                    onMouseDown={(e) => onStartResize(col, e, width)}
                    onClick={(e) => e.stopPropagation()}
                    className="absolute right-0 top-0 bottom-0 w-1.5 cursor-col-resize hover:bg-[var(--primary)]/50"
                  />
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {visibleRows.length === 0 ? (
            <tr>
              <td colSpan={visibleColumns.length} className="py-16 text-center text-[var(--text-secondary)]">
                <div className="space-y-1">
                  <div>{t("onboarding.empty.industryTitle")}</div>
                  <div className="text-[11px] opacity-80">{t("industry.table.empty")}</div>
                </div>
              </td>
            </tr>
          ) : (
            <>
              {paddingTop > 0 && (
                <tr aria-hidden="true">
                  <td colSpan={visibleColumns.length} style={{ height: paddingTop, padding: 0, border: 0 }} />
                </tr>
              )}
              {virtualItems.map((vItem) => {
                const rowIdx = vItem.index;
                const p = visibleRows[rowIdx]!;
                const isSyn = Boolean(p._synthetic);
                const isSelected = !isSyn && selectedIds.has(p.id);
                const st = (p.status || "pending").toLowerCase();
                const catKey = String(p.category || "manufacturing");
                const catMeta = CATEGORY_ICON_META[catKey] || CATEGORY_ICON_META.manufacturing;
                const gid = Number(p.group_id ?? p.group_number ?? 0);
                const indent = Number(p.indent ?? p.child_level ?? p.sub_level ?? 0);
                const canFold = Boolean(p.has_children) || isSyn;
                const isCollapsed = gid !== 0 && !expandedGroups.has(gid);
                const bpInfo = getBlueprintCellInfo(p);
                const stInfo = getStatusDisplay(p);
                const rowBg = isSelected
                  ? "var(--row-selected-bg)"
                  : catMeta.tint
                  ? catMeta.tint
                  : rowIdx % 2 === 1
                  ? "var(--bg-surface)"
                  : "var(--bg-dark)";
                const rowMeta: PlanTableRowMeta = {
                  isSyn,
                  isSelected,
                  st,
                  catKey,
                  catMeta,
                  gid,
                  indent,
                  canFold,
                  isCollapsed,
                  bpInfo,
                  stInfo,
                };

                return (
                  <tr
                    key={isSyn ? `syn_${gid}` : p.id}
                    style={{ backgroundColor: rowBg, height: 32 }}
                    onClick={(e) => onRowSelect(e, p)}
                    onContextMenu={(e) => onRowContextMenu(e, p)}
                    onDoubleClick={() => {
                      if (isSyn) {
                        onToggleGroup(gid);
                        return;
                      }
                      onOpenWorkbench(p.id);
                    }}
                    className="hover:brightness-110 transition-[filter] border-b border-[var(--border)]/70"
                  >
                    {visibleColumns.map((col) => {
                      const isEditingThis =
                        editingCell !== null &&
                        editingCell.planId === p.id &&
                        editingCell.col === col.index;
                      return (
                        <PlanTableCell
                          key={col.index}
                          p={p}
                          col={col}
                          tableMode={tableMode}
                          rowMeta={rowMeta}
                          childCounts={childCounts}
                          isEditing={isEditingThis}
                          editValue={isEditingThis ? editingCell.value : ""}
                          onToggleGroup={onToggleGroup}
                          onToggleMaterialsReady={onToggleMaterialsReady}
                          onStartEdit={onStartEdit}
                          onEditChange={onEditChange}
                          onEditCommit={onEditCommit}
                          onEditCancel={onEditCancel}
                          onComplete={onComplete}
                          onOpenBlueprintInline={onOpenBlueprintInline}
                          onOpenBpAudit={onOpenBpAudit}
                          onOpenWorkbench={onOpenWorkbench}
                          systemCharacters={systemCharacters}
                          onPatchPlan={onPatchPlan}
                        />
                      );
                    })}
                  </tr>
                );
              })}
              {paddingBottom > 0 && (
                <tr aria-hidden="true">
                  <td colSpan={visibleColumns.length} style={{ height: paddingBottom, padding: 0, border: 0 }} />
                </tr>
              )}
            </>
          )}
        </tbody>
      </table>
    </div>
  );
};
