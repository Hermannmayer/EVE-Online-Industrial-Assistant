/**
 * 基于 TanStack Table v8 + TanStack Virtual 的高性能莱茵数据表格。
 * 支持排序、内置全局/列筛选、列宽拖拽调宽（持久化到 ui_layout，双击分隔条重置单列宽）、
 * 稳定行ID单选/多选/Shift连选、Ctrl+C 批量复制 TSV、通用右键菜单（复制名称/Multibuy/TSV/重置列宽）、
 * 双击默认复制主名称与虚拟滚动。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  type ColumnDef,
  type ColumnFiltersState,
  type ColumnSizingState,
  type Row,
  flexRender,
  getCoreRowModel,
  getFilteredRowModel,
  getSortedRowModel,
  type SortingState,
  useReactTable,
} from "@tanstack/react-table";
import { useVirtualizer } from "@tanstack/react-virtual";
import { copyToClipboard } from "../../lib/desktop";
import { useShellStore } from "../../stores/useShellStore";

export interface TableContextItem<T> {
  label: string;
  danger?: boolean;
  disabled?: boolean;
  separator?: boolean;
  onClick?: (row: T, selected: T[]) => void;
}

interface RhineDataTableProps<T> {
  data: T[];
  columns: ColumnDef<T, unknown>[];
  persistKey?: string;
  rowHeight?: number;
  emptyText?: string;
  className?: string;
  selectedIndex?: number | null;
  getRowId?: (originalRow: T, index: number) => string;
  globalFilter?: string;
  onGlobalFilterChange?: (val: string) => void;
  showSearchBar?: boolean;
  searchPlaceholder?: string;
  initialSorting?: SortingState;
  onRowClick?: (row: T, index: number, ev: React.MouseEvent) => void;
  onRowDoubleClick?: (row: T, index: number) => void;
  getContextMenu?: (row: T, selected: T[]) => TableContextItem<T>[];
}

const PRIMARY_NAME_KEYS = [
  "zh_name",
  "product_name",
  "bp_name",
  "name",
  "item_name",
  "blueprint_name",
  "material_name",
  "title",
  "label",
] as const;

const MULTIBUY_QTY_KEYS = ["shortfall", "missing", "buy_qty", "qty", "quantity", "runs"] as const;

function extractPrimaryName(item: unknown): string {
  if (!item || typeof item !== "object") return "";
  const rec = item as Record<string, unknown>;
  for (const key of PRIMARY_NAME_KEYS) {
    const v = rec[key];
    if (typeof v === "string" && v.trim()) return v.trim();
  }
  return "";
}

function formatMultibuyLine(item: unknown): string {
  const name = extractPrimaryName(item);
  if (!name) return "";
  const rec = item as Record<string, unknown>;
  for (const key of MULTIBUY_QTY_KEYS) {
    const v = rec[key];
    if (typeof v === "number" && Number.isFinite(v) && v > 0) {
      return `${name}\t${Math.ceil(v)}`;
    }
  }
  return name;
}

function serializeCellValue(val: unknown): string {
  if (val === null || val === undefined) return "";
  if (typeof val === "string") return val.replace(/[\r\n\t]+/g, " ").trim();
  if (typeof val === "number" || typeof val === "boolean") return String(val);
  return "";
}

export function RhineDataTable<T>({
  data,
  columns,
  persistKey,
  rowHeight = 28,
  emptyText = "暂无数据",
  className = "",
  selectedIndex,
  getRowId,
  globalFilter: controlledFilter,
  onGlobalFilterChange,
  showSearchBar = false,
  searchPlaceholder = "筛选当前表格...",
  initialSorting = [],
  onRowClick,
  onRowDoubleClick,
  getContextMenu,
}: RhineDataTableProps<T>) {
  const getUiLayout = useShellStore((s) => s.getUiLayout);
  const setUiLayout = useShellStore((s) => s.setUiLayout);
  const pushToast = useShellStore((s) => s.pushToast);

  const [sorting, setSorting] = useState<SortingState>(initialSorting);
  const [internalFilter, setInternalFilter] = useState("");
  const [columnFilters, setColumnFilters] = useState<ColumnFiltersState>([]);
  const [columnSizing, setColumnSizing] = useState<ColumnSizingState>(() =>
    persistKey ? getUiLayout<ColumnSizingState>(`${persistKey}.cols`, {}) : {}
  );
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const lastClickedIdxRef = useRef<number | null>(null);
  const [menuState, setMenuState] = useState<{ x: number; y: number; row: T } | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);

  const activeGlobalFilter = controlledFilter !== undefined ? controlledFilter : internalFilter;
  const setActiveGlobalFilter = (val: string) => {
    if (onGlobalFilterChange) onGlobalFilterChange(val);
    else setInternalFilter(val);
  };

  useEffect(() => {
    if (!menuState) return;
    const close = () => setMenuState(null);
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMenuState(null);
    };
    window.addEventListener("mousedown", close);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("mousedown", close);
      window.removeEventListener("keydown", onKey);
    };
  }, [menuState]);

  const table = useReactTable({
    data,
    columns,
    getRowId,
    state: { sorting, columnSizing, globalFilter: activeGlobalFilter, columnFilters },
    onSortingChange: setSorting,
    onGlobalFilterChange: setActiveGlobalFilter,
    onColumnFiltersChange: setColumnFilters,
    onColumnSizingChange: (updater) => {
      setColumnSizing((prev) => {
        const next = typeof updater === "function" ? updater(prev) : updater;
        if (persistKey) setUiLayout(`${persistKey}.cols`, next);
        return next;
      });
    },
    columnResizeMode: "onChange",
    getCoreRowModel: getCoreRowModel(),
    getFilteredRowModel: getFilteredRowModel(),
    getSortedRowModel: getSortedRowModel(),
  });

  useEffect(() => {
    lastClickedIdxRef.current = null;
  }, [sorting, activeGlobalFilter]);

  const rows = table.getRowModel().rows;
  const virtualizer = useVirtualizer({
    count: rows.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => rowHeight,
    overscan: 18,
  });

  const selectedRowModels = useMemo(() => {
    const out: Row<T>[] = [];
    for (const r of rows) {
      if (selectedIds.has(r.id)) out.push(r);
    }
    return out;
  }, [selectedIds, rows]);

  const selectedRows = useMemo(() => selectedRowModels.map((r) => r.original), [selectedRowModels]);

  const copyRowsAsTsv = useCallback(
    (targetRowModels: Row<T>[]) => {
      if (targetRowModels.length === 0) return;
      const visibleCols = table.getVisibleLeafColumns();
      const headerLine = visibleCols
        .map((c) => (typeof c.columnDef.header === "string" ? c.columnDef.header : c.id))
        .join("\t");
      const bodyLines = targetRowModels.map((r) =>
        r
          .getVisibleCells()
          .map((cell) => serializeCellValue(cell.getValue()))
          .join("\t")
      );
      const tsv = [headerLine, ...bodyLines].join("\n");
      void copyToClipboard(tsv);
      pushToast("已复制表格数据", `已复制 ${targetRowModels.length} 行 (TSV 格式)`, "success");
    },
    [table, pushToast]
  );

  const copyRowsAsMultibuy = useCallback(
    (targetItems: T[]) => {
      const lines = targetItems.map(formatMultibuyLine).filter(Boolean);
      if (lines.length === 0) return;
      void copyToClipboard(lines.join("\n"));
      pushToast("已批量复制名称", `共 ${lines.length} 项已写入剪贴板（支持游戏内 Multibuy）`, "success");
    },
    [pushToast]
  );

  const resetAllColumnWidths = useCallback(() => {
    setColumnSizing({});
    if (persistKey) setUiLayout(`${persistKey}.cols`, {});
    pushToast("已重置列宽", "已恢复默认栏目宽度", "info");
  }, [persistKey, setUiLayout, pushToast]);

  const handleKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "c") {
      const tag = (document.activeElement?.tagName ?? "").toUpperCase();
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (window.getSelection()?.toString()) return;
      if (selectedRowModels.length > 0) {
        e.preventDefault();
        copyRowsAsTsv(selectedRowModels);
      }
    }
  };

  const resolvedMenuItems = useMemo<TableContextItem<T>[]>(() => {
    if (!menuState) return [];
    const activeItems = selectedRows.length > 0 ? selectedRows : [menuState.row];
    const activeModels =
      selectedRowModels.length > 0
        ? selectedRowModels
        : rows.filter((r) => r.original === menuState.row).slice(0, 1);

    const custom = getContextMenu ? getContextMenu(menuState.row, activeItems) : [];
    const builtin: TableContextItem<T>[] = [];
    const primary = extractPrimaryName(menuState.row);

    if (primary) {
      builtin.push({
        label: `复制名称「${primary.length > 16 ? `${primary.slice(0, 16)}…` : primary}」`,
        onClick: () => {
          void copyToClipboard(primary);
          pushToast("已复制名称", primary, "success");
        },
      });
    }

    const multibuyCount = activeItems.map(extractPrimaryName).filter(Boolean).length;
    if (multibuyCount > 1 || (multibuyCount === 1 && !primary)) {
      builtin.push({
        label: `批量复制名称 / Multibuy (${multibuyCount} 项)`,
        onClick: () => copyRowsAsMultibuy(activeItems),
      });
    }

    if (activeModels.length > 0) {
      builtin.push({
        label: `复制选中行 (${activeModels.length} 行 TSV · Ctrl+C)`,
        onClick: () => copyRowsAsTsv(activeModels),
      });
    }

    if (persistKey && Object.keys(columnSizing).length > 0) {
      builtin.push({ label: "", separator: true });
      builtin.push({
        label: "重置全部默认列宽",
        onClick: resetAllColumnWidths,
      });
    }

    if (custom.length > 0 && builtin.length > 0) {
      return [...custom, { label: "", separator: true }, ...builtin];
    }
    return custom.length > 0 ? custom : builtin;
  }, [
    menuState,
    selectedRows,
    selectedRowModels,
    rows,
    getContextMenu,
    persistKey,
    columnSizing,
    pushToast,
    copyRowsAsMultibuy,
    copyRowsAsTsv,
    resetAllColumnWidths,
  ]);

  const virtualItems = virtualizer.getVirtualItems();
  const totalSize = virtualizer.getTotalSize();

  return (
    <div
      tabIndex={0}
      onKeyDown={handleKeyDown}
      className={`relative w-full h-full flex flex-col min-h-0 min-w-0 outline-none bg-[var(--bg-surface)]/80 ${className}`}
      onClick={() => menuState && setMenuState(null)}
    >
      {showSearchBar && (
        <div className="shrink-0 flex items-center gap-2 px-2 py-1 border-b border-[var(--border)] bg-[var(--bg-surface)] text-[11px]">
          <input
            value={activeGlobalFilter}
            onChange={(e) => setActiveGlobalFilter(e.target.value)}
            placeholder={searchPlaceholder}
            className="w-56 px-2 py-0.5 bg-[var(--bg-dark)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
          />
          {activeGlobalFilter && (
            <button
              type="button"
              onClick={() => setActiveGlobalFilter("")}
              className="px-1.5 py-0.5 text-[var(--text-secondary)] hover:text-[var(--text-bright)] cursor-pointer"
            >
              清空
            </button>
          )}
          <span className="ml-auto text-[var(--text-secondary)] tabular-nums">
            {rows.length} / {data.length}
          </span>
        </div>
      )}

      <div ref={scrollRef} className="flex-1 overflow-auto min-h-0">
        <div style={{ minWidth: table.getTotalSize() }}>
          {/* Sticky Header */}
          <div className="sticky top-0 z-10 flex bg-[var(--bg-surface-light)] border-b border-[var(--header-border)] text-[11px] font-semibold text-[var(--text-secondary)]">
            {table.getHeaderGroups().map((hg) =>
              hg.headers.map((header) => {
                const canSort = header.column.getCanSort();
                return (
                  <div
                    key={header.id}
                    style={{ width: header.getSize(), flex: `0 0 ${header.getSize()}px` }}
                    className={`relative px-2 py-1.5 select-none flex items-center gap-1 border-r border-[var(--border)]/40 last:border-r-0 truncate ${
                      canSort ? "cursor-pointer hover:text-[var(--text-bright)]" : "cursor-default"
                    }`}
                    onClick={canSort ? header.column.getToggleSortingHandler() : undefined}
                  >
                    <span className="truncate">
                      {header.isPlaceholder ? null : flexRender(header.column.columnDef.header, header.getContext())}
                    </span>
                    {header.column.getIsSorted() === "asc" && <span className="text-[var(--primary)]">▲</span>}
                    {header.column.getIsSorted() === "desc" && <span className="text-[var(--primary)]">▼</span>}
                    {header.column.getCanResize() && (
                      <div
                        title="拖拽调整列宽，双击重置该列默认宽度"
                        onClick={(e) => e.stopPropagation()}
                        onDoubleClick={(e) => {
                          e.stopPropagation();
                          header.column.resetSize();
                          setColumnSizing((prev) => {
                            const next = { ...prev };
                            delete next[header.column.id];
                            if (persistKey) setUiLayout(`${persistKey}.cols`, next);
                            return next;
                          });
                        }}
                        onMouseDown={(e) => {
                          e.stopPropagation();
                          header.getResizeHandler()(e);
                        }}
                        onTouchStart={(e) => {
                          e.stopPropagation();
                          header.getResizeHandler()(e);
                        }}
                        className="absolute right-0 top-0 h-full w-2 cursor-col-resize hover:bg-[var(--primary)]/50"
                      />
                    )}
                  </div>
                );
              })
            )}
          </div>

          {/* Virtual Body */}
          {rows.length === 0 ? (
            <div className="py-12 text-center text-[12px] text-[var(--text-secondary)]">{emptyText}</div>
          ) : (
            <div style={{ height: totalSize, position: "relative" }}>
              {virtualItems.map((vi) => {
                const row = rows[vi.index];
                const isSelected = selectedIndex === vi.index || selectedIds.has(row.id);
                return (
                  <div
                    key={row.id}
                    style={{
                      position: "absolute",
                      top: 0,
                      left: 0,
                      width: "100%",
                      height: vi.size,
                      transform: `translateY(${vi.start}px)`,
                      backgroundColor: isSelected ? "var(--row-selected-bg)" : undefined,
                    }}
                    className="flex items-center border-b border-[var(--border)]/30 text-[12px] text-[var(--text-primary)] hover:bg-[var(--row-hover-bg)] cursor-default transition-colors"
                    onClick={(ev) => {
                      if (ev.shiftKey && lastClickedIdxRef.current !== null) {
                        const start = Math.min(lastClickedIdxRef.current, vi.index);
                        const end = Math.max(lastClickedIdxRef.current, vi.index);
                        const rangeIds = new Set<string>();
                        for (let i = start; i <= end; i++) {
                          const r = rows[i];
                          if (r) rangeIds.add(r.id);
                        }
                        setSelectedIds(rangeIds);
                      } else if (ev.ctrlKey || ev.metaKey) {
                        setSelectedIds((prev) => {
                          const next = new Set(prev);
                          if (next.has(row.id)) next.delete(row.id);
                          else next.add(row.id);
                          return next;
                        });
                        lastClickedIdxRef.current = vi.index;
                      } else {
                        setSelectedIds(new Set([row.id]));
                        lastClickedIdxRef.current = vi.index;
                      }
                      onRowClick?.(row.original, vi.index, ev);
                    }}
                    onDoubleClick={() => {
                      if (onRowDoubleClick) {
                        onRowDoubleClick(row.original, vi.index);
                      } else {
                        const primary = extractPrimaryName(row.original);
                        if (primary) {
                          void copyToClipboard(primary);
                          pushToast("已复制名称", primary, "success");
                        }
                      }
                    }}
                    onContextMenu={(ev) => {
                      ev.preventDefault();
                      if (!selectedIds.has(row.id)) {
                        setSelectedIds(new Set([row.id]));
                        lastClickedIdxRef.current = vi.index;
                      }
                      setMenuState({ x: ev.clientX, y: ev.clientY, row: row.original });
                    }}
                  >
                    {row.getVisibleCells().map((cell) => (
                      <div
                        key={cell.id}
                        style={{ width: cell.column.getSize(), flex: `0 0 ${cell.column.getSize()}px` }}
                        className="px-2 truncate tabular-nums"
                      >
                        {flexRender(cell.column.columnDef.cell, cell.getContext())}
                      </div>
                    ))}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {/* Floating Context Menu */}
      {menuState && resolvedMenuItems.length > 0 && (
        <div
          className="fixed z-[100] min-w-[180px] bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-2xl py-1 rhine-frame"
          style={{
            left: Math.min(menuState.x, window.innerWidth - 200),
            top: Math.min(menuState.y, window.innerHeight - 280),
          }}
          onMouseDown={(e) => e.stopPropagation()}
          onClick={(e) => e.stopPropagation()}
        >
          {resolvedMenuItems.map((item, idx) =>
            item.separator ? (
              <div key={`sep-${idx}`} className="my-1 border-t border-[var(--border)]" />
            ) : (
              <button
                key={`${item.label}-${idx}`}
                type="button"
                disabled={item.disabled}
                onClick={() => {
                  const target = menuState.row;
                  setMenuState(null);
                  item.onClick?.(target, selectedRows.length > 0 ? selectedRows : [target]);
                }}
                className={`w-full text-left px-3 py-1.5 text-[12px] cursor-pointer disabled:opacity-40 hover:bg-[var(--bg-hover)] ${
                  item.danger ? "text-[var(--accent-red)]" : "text-[var(--text-primary)]"
                }`}
              >
                {item.label}
              </button>
            )
          )}
        </div>
      )}
    </div>
  );
}
