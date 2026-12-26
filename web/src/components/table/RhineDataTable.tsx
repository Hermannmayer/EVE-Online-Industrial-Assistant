/**
 * 基于 TanStack Table v8 + TanStack Virtual 的高性能莱茵数据表格。
 * 支持排序（numeric 列默认首次降序）、stretch 自适应列宽、内置筛选、列宽拖拽与显隐持久化、
 * 占比条与全文 title、斑马纹与左侧主色指示条、稳定行ID单选/多选/Shift连选、键盘上下选行、
 * Ctrl+C 批量复制 TSV、行与表头右键菜单（视口边界 clamp）、双击透传列 ID 与虚拟滚动。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  type ColumnDef,
  type ColumnFiltersState,
  type ColumnSizingState,
  type Row,
  type RowData,
  type VisibilityState,
  flexRender,
  getCoreRowModel,
  getFilteredRowModel,
  getSortedRowModel,
  type SortingState,
  useReactTable,
} from "@tanstack/react-table";
import { useVirtualizer } from "@tanstack/react-virtual";
import { copyToClipboard, formatBlueprintGameName } from "../../lib/desktop";
import { useShellStore } from "../../stores/useShellStore";
import { RhineContextMenu, type RhineMenuItem } from "../ui/RhineContextMenu";

export interface RhineColumnMeta<TData = unknown> {
  align?: "left" | "center" | "right";
  stretch?: boolean;
  numeric?: boolean;
  barPos?: (row: TData) => number;
  barColor?: string | ((row: TData) => string);
  tooltip?: (row: TData) => string;
}

declare module "@tanstack/react-table" {
  // eslint-disable-next-line @typescript-eslint/no-unused-vars
  interface ColumnMeta<TData extends RowData, TValue> extends RhineColumnMeta<TData> {}
}

export interface TableContextItem<T> {
  label: string;
  icon?: string;
  shortcut?: string;
  checked?: boolean;
  danger?: boolean;
  disabled?: boolean;
  separator?: boolean;
  children?: TableContextItem<T>[];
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
  onRowDoubleClick?: (row: T, index: number, columnId: string) => void;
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
    if (typeof v === "string" && v.trim()) return formatBlueprintGameName(v.trim());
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

function colFlexStyle(size: number, stretch: boolean | undefined): React.CSSProperties {
  if (stretch) {
    return { flex: "1 1 auto", minWidth: size };
  }
  return { width: size, flex: `0 0 ${size}px` };
}

function alignClass(align: "left" | "center" | "right"): string {
  if (align === "right") return "justify-end text-right";
  if (align === "center") return "justify-center text-center";
  return "justify-start text-left";
}

function isEditableTarget(el: Element | null): boolean {
  if (!el) return false;
  const tag = el.tagName.toUpperCase();
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || (el as HTMLElement).isContentEditable;
}

const TABLE_SORT_STORAGE_KEY = "rhine_table_sort_v1";

function sanitizeSortingState(raw: unknown): SortingState {
  if (!Array.isArray(raw)) return [];
  return raw
    .filter((it): it is { id: string; desc?: boolean } => Boolean(it && typeof it === "object" && typeof (it as { id?: unknown }).id === "string"))
    .map((it) => ({ id: it.id, desc: Boolean(it.desc) }));
}

function readPersistedSorting(persistKey: string): SortingState | null {
  try {
    const raw = window.localStorage.getItem(TABLE_SORT_STORAGE_KEY);
    if (!raw) return null;
    const map = JSON.parse(raw) as Record<string, unknown>;
    if (!(persistKey in map)) return null;
    return sanitizeSortingState(map[persistKey]);
  } catch {
    return null;
  }
}

function writePersistedSorting(persistKey: string, sorting: SortingState): void {
  try {
    const raw = window.localStorage.getItem(TABLE_SORT_STORAGE_KEY);
    const map = raw ? (JSON.parse(raw) as Record<string, unknown>) : {};
    map[persistKey] = sorting;
    window.localStorage.setItem(TABLE_SORT_STORAGE_KEY, JSON.stringify(map));
  } catch {
    // ignore storage errors
  }
}

export function RhineDataTable<T>({
  data,
  columns,
  persistKey,
  rowHeight = 28,
  emptyText,
  className = "",
  selectedIndex,
  getRowId,
  globalFilter: controlledFilter,
  onGlobalFilterChange,
  showSearchBar = false,
  searchPlaceholder,
  initialSorting = [],
  onRowClick,
  onRowDoubleClick,
  getContextMenu,
}: RhineDataTableProps<T>) {
  const { t } = useTranslation();
  const getUiLayout = useShellStore((s) => s.getUiLayout);
  const setUiLayout = useShellStore((s) => s.setUiLayout);
  const pushToast = useShellStore((s) => s.pushToast);
  const fontSize = useShellStore((s) => s.fontSize);

  const fontScale = fontSize > 0 ? fontSize / 13 : 1;
  const scaledRowHeight = Math.max(22, Math.round(rowHeight * fontScale));

  const enhancedColumns = useMemo<ColumnDef<T, unknown>[]>(
    () =>
      columns.map((col) => {
        if (col.meta?.numeric && col.sortDescFirst === undefined) {
          return { ...col, sortDescFirst: true };
        }
        return col;
      }),
    [columns]
  );

  const resolveInitialSorting = useCallback(
    (key: string | undefined): SortingState => {
      if (!key) return initialSorting;
      const local = readPersistedSorting(key);
      if (local !== null) return local;
      const fromLayout = sanitizeSortingState(getUiLayout<SortingState>(`${key}.sort`, []));
      return fromLayout.length > 0 ? fromLayout : initialSorting;
    },
    [getUiLayout, initialSorting]
  );

  const [sorting, setSorting] = useState<SortingState>(() => resolveInitialSorting(persistKey));
  const [internalFilter, setInternalFilter] = useState("");
  const [columnFilters, setColumnFilters] = useState<ColumnFiltersState>([]);
  const [columnSizing, setColumnSizing] = useState<ColumnSizingState>(() =>
    persistKey ? getUiLayout<ColumnSizingState>(`${persistKey}.cols`, {}) : {}
  );
  const [columnVisibility, setColumnVisibility] = useState<VisibilityState>(() =>
    persistKey ? getUiLayout<VisibilityState>(`${persistKey}.vis`, {}) : {}
  );
  const prevPersistKeyRef = useRef<string | undefined>(persistKey);

  useEffect(() => {
    if (prevPersistKeyRef.current === persistKey) return;
    prevPersistKeyRef.current = persistKey;
    setSorting(resolveInitialSorting(persistKey));
    setColumnSizing(persistKey ? getUiLayout<ColumnSizingState>(`${persistKey}.cols`, {}) : {});
    setColumnVisibility(persistKey ? getUiLayout<VisibilityState>(`${persistKey}.vis`, {}) : {});
  }, [persistKey, resolveInitialSorting, getUiLayout]);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const lastClickedIdxRef = useRef<number | null>(null);
  const [menuState, setMenuState] = useState<{ x: number; y: number; row: T } | null>(null);
  const [headerMenuPos, setHeaderMenuPos] = useState<{ x: number; y: number } | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);

  const activeGlobalFilter = controlledFilter !== undefined ? controlledFilter : internalFilter;
  const setActiveGlobalFilter = (val: string) => {
    if (onGlobalFilterChange) onGlobalFilterChange(val);
    else setInternalFilter(val);
  };

  const table = useReactTable({
    data,
    columns: enhancedColumns,
    getRowId,
    state: {
      sorting,
      columnSizing,
      columnVisibility,
      globalFilter: activeGlobalFilter,
      columnFilters,
    },
    onSortingChange: (updater) => {
      setSorting((prev) => {
        const next = typeof updater === "function" ? updater(prev) : updater;
        if (persistKey) {
          writePersistedSorting(persistKey, next);
          setUiLayout(`${persistKey}.sort`, next);
        }
        return next;
      });
    },
    onGlobalFilterChange: setActiveGlobalFilter,
    onColumnFiltersChange: setColumnFilters,
    onColumnVisibilityChange: (updater) => {
      setColumnVisibility((prev) => {
        const next = typeof updater === "function" ? updater(prev) : updater;
        if (persistKey) setUiLayout(`${persistKey}.vis`, next);
        return next;
      });
    },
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
    estimateSize: () => scaledRowHeight,
    overscan: 18,
  });

  useEffect(() => {
    virtualizer.measure();
  }, [scaledRowHeight, virtualizer]);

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
      pushToast(
        t("common.table.copiedTitle"),
        t("common.table.copiedMessage", { count: targetRowModels.length }),
        "success"
      );
    },
    [table, pushToast, t]
  );

  const copyRowsAsMultibuy = useCallback(
    (targetItems: T[]) => {
      const lines = targetItems.map(formatMultibuyLine).filter(Boolean);
      if (lines.length === 0) return;
      void copyToClipboard(lines.join("\n"));
      pushToast(
        t("common.table.copiedMultibuyTitle"),
        t("common.table.copiedMultibuyMessage", { count: lines.length }),
        "success"
      );
    },
    [pushToast, t]
  );

  const resetAllColumnWidths = useCallback(() => {
    setColumnSizing({});
    if (persistKey) setUiLayout(`${persistKey}.cols`, {});
    pushToast(t("common.table.resetWidthsTitle"), t("common.table.resetWidthsMessage"), "info");
  }, [persistKey, setUiLayout, pushToast, t]);

  const resetColumnVisibilityAndWidths = useCallback(() => {
    setColumnVisibility({});
    setColumnSizing({});
    if (persistKey) {
      setUiLayout(`${persistKey}.vis`, {});
      setUiLayout(`${persistKey}.cols`, {});
    }
    pushToast(t("common.table.resetColumnsTitle"), t("common.table.resetColumnsMessage"), "info");
  }, [persistKey, setUiLayout, pushToast, t]);

  const handleKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (isEditableTarget(document.activeElement)) return;

    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      if (rows.length === 0) return;
      e.preventDefault();
      let currentIdx = lastClickedIdxRef.current;
      if (currentIdx === null) {
        if (typeof selectedIndex === "number" && selectedIndex >= 0 && selectedIndex < rows.length) {
          currentIdx = selectedIndex;
        } else if (selectedIds.size > 0) {
          currentIdx = rows.findIndex((r) => selectedIds.has(r.id));
        }
      }
      let nextIdx: number;
      if (currentIdx === null || currentIdx < 0) {
        nextIdx = e.key === "ArrowDown" ? 0 : rows.length - 1;
      } else {
        nextIdx = e.key === "ArrowDown" ? Math.min(rows.length - 1, currentIdx + 1) : Math.max(0, currentIdx - 1);
      }
      const nextRow = rows[nextIdx];
      if (!nextRow) return;
      setSelectedIds(new Set([nextRow.id]));
      lastClickedIdxRef.current = nextIdx;
      virtualizer.scrollToIndex(nextIdx, { align: "auto" });
      return;
    }

    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "a") {
      if (rows.length === 0) return;
      e.preventDefault();
      setSelectedIds(new Set(rows.map((r) => r.id)));
      return;
    }

    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "c") {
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
        label: t("common.table.copyName", {
          name: primary.length > 16 ? `${primary.slice(0, 16)}…` : primary,
        }),
        onClick: () => {
          void copyToClipboard(primary);
          pushToast(t("common.table.nameCopiedTitle"), primary, "success");
        },
      });
    }

    const multibuyCount = activeItems.map(extractPrimaryName).filter(Boolean).length;
    if (multibuyCount > 1 || (multibuyCount === 1 && !primary)) {
      builtin.push({
        label: t("common.table.copyMultibuy", { count: multibuyCount }),
        onClick: () => copyRowsAsMultibuy(activeItems),
      });
    }

    if (activeModels.length > 0) {
      builtin.push({
        label: t("common.table.copySelectedRows", { count: activeModels.length }),
        onClick: () => copyRowsAsTsv(activeModels),
      });
    }

    if (persistKey && Object.keys(columnSizing).length > 0) {
      builtin.push({ label: "", separator: true });
      builtin.push({
        label: t("common.table.resetAllWidths"),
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
    t,
  ]);

  const allLeafColumns = table.getAllLeafColumns();
  const visibleLeafCount = table.getVisibleLeafColumns().length;
  const virtualItems = virtualizer.getVirtualItems();
  const totalSize = virtualizer.getTotalSize();

  const rowRhineItems = useMemo<RhineMenuItem[]>(() => {
    if (!menuState) return [];
    const target = menuState.row;
    const activeItems = selectedRows.length > 0 ? selectedRows : [target];
    const mapItems = (list: TableContextItem<T>[], prefix: string): RhineMenuItem[] =>
      list.map((item, idx) =>
        item.separator
          ? { key: `${prefix}-sep-${idx}`, divider: true }
          : {
              key: `${prefix}-${item.label}-${idx}`,
              label: item.label,
              icon: item.icon,
              shortcut: item.shortcut,
              checked: item.checked,
              danger: item.danger,
              disabled: item.disabled,
              children: item.children ? mapItems(item.children, `${prefix}-${idx}`) : undefined,
              onClick: item.onClick ? () => item.onClick?.(target, activeItems) : undefined,
            }
      );
    return mapItems(resolvedMenuItems, "row");
  }, [menuState, selectedRows, resolvedMenuItems]);

  const headerRhineItems = useMemo<RhineMenuItem[]>(() => {
    if (!headerMenuPos) return [];
    const cols = allLeafColumns.filter((col) => col.getCanHide());
    const colItems: RhineMenuItem[] = cols.map((col) => {
      const visible = col.getIsVisible();
      const disableHide = visible && visibleLeafCount <= 1;
      const label = typeof col.columnDef.header === "string" ? col.columnDef.header : col.id;
      return {
        key: `col-${col.id}`,
        label,
        checked: visible,
        disabled: disableHide,
        onClick: () => col.toggleVisibility(!visible),
      };
    });
    return [
      { key: "hdr-title", label: t("common.table.columnConfig"), disabled: true },
      { key: "hdr-div-1", divider: true },
      ...colItems,
      { key: "hdr-div-2", divider: true },
      {
        key: "hdr-reset",
        label: t("common.table.resetColumns"),
        icon: "arrows-clockwise",
        onClick: resetColumnVisibilityAndWidths,
      },
    ];
  }, [headerMenuPos, allLeafColumns, visibleLeafCount, resetColumnVisibilityAndWidths, t]);

  return (
    <div
      tabIndex={0}
      onKeyDown={handleKeyDown}
      className={`relative w-full h-full flex flex-col min-h-0 min-w-0 outline-none bg-[var(--bg-surface)]/80 ${className}`}
      onClick={() => {
        if (menuState) setMenuState(null);
        if (headerMenuPos) setHeaderMenuPos(null);
      }}
    >
      {showSearchBar && (
        <div
          className="shrink-0 flex items-center gap-2 px-2 py-1 border-b border-[var(--border)] bg-[var(--bg-surface)]"
          style={{ fontSize: "var(--fs-sm)" }}
        >
          <input
            value={activeGlobalFilter}
            onChange={(e) => setActiveGlobalFilter(e.target.value)}
            placeholder={searchPlaceholder ?? t("common.table.searchPlaceholder")}
            className="w-56 px-2 py-0.5 bg-[var(--bg-dark)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
            style={{ fontSize: "var(--fs-sm)" }}
          />
          {activeGlobalFilter && (
            <button
              type="button"
              onClick={() => setActiveGlobalFilter("")}
              className="px-1.5 py-0.5 text-[var(--text-secondary)] hover:text-[var(--text-bright)] cursor-pointer"
            >
              {t("common.actions.clear")}
            </button>
          )}
          <span className="ml-auto text-[var(--text-secondary)] tabular-nums">
            {rows.length} / {data.length}
          </span>
        </div>
      )}

      <div ref={scrollRef} className="flex-1 overflow-auto min-h-0">
        <div style={{ minWidth: table.getTotalSize(), width: "100%" }}>
          {/* Sticky Header */}
          <div
            className="sticky top-0 z-10 flex w-full bg-[var(--bg-surface-light)] border-b border-[var(--header-border)] font-semibold text-[var(--text-secondary)]"
            style={{ fontSize: "var(--fs-sm)" }}
            onContextMenu={(ev) => {
              ev.preventDefault();
              setMenuState(null);
              setHeaderMenuPos({ x: ev.clientX, y: ev.clientY });
            }}
          >
            {table.getHeaderGroups().map((hg) =>
              hg.headers.map((header) => {
                const canSort = header.column.getCanSort();
                const meta = header.column.columnDef.meta;
                const align = meta?.align ?? (meta?.numeric ? "right" : "left");
                const isSorted = header.column.getIsSorted();
                const headerDef = header.column.columnDef.header;
                const headerTitle = typeof headerDef === "string" ? headerDef : undefined;
                return (
                  <div
                    key={header.id}
                    title={headerTitle}
                    style={colFlexStyle(header.getSize(), meta?.stretch)}
                    className={`relative px-2 py-1.5 select-none flex items-center gap-1 border-r border-[var(--border)]/40 last:border-r-0 truncate ${alignClass(
                      align
                    )} ${canSort ? "cursor-pointer hover:text-[var(--text-bright)]" : "cursor-default"} ${
                      isSorted ? "text-[var(--primary)]" : ""
                    }`}
                    onClick={canSort ? header.column.getToggleSortingHandler() : undefined}
                  >
                    <span className="truncate">
                      {header.isPlaceholder ? null : flexRender(header.column.columnDef.header, header.getContext())}
                    </span>
                    {isSorted === "asc" && <span className="text-[var(--primary)] shrink-0">▲</span>}
                    {isSorted === "desc" && <span className="text-[var(--primary)] shrink-0">▼</span>}
                    {header.column.getCanResize() && (
                      <div
                        title={t("common.table.resizeHint")}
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
            <div
              className="py-12 text-center text-[var(--text-secondary)]"
              style={{ fontSize: "var(--fs-base)" }}
            >
              {emptyText ?? t("common.table.empty")}
            </div>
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
                      backgroundColor: isSelected
                        ? "var(--row-selected-bg)"
                        : vi.index % 2 === 1
                        ? "var(--row-stripe-bg)"
                        : undefined,
                      fontSize: "var(--fs-base)",
                    }}
                    className="group flex items-center border-b border-[var(--border)]/30 text-[var(--text-primary)] hover:bg-[var(--row-hover-bg)] cursor-default transition-colors"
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
                    onDoubleClick={(ev) => {
                      const target = (ev.target as HTMLElement | null)?.closest("[data-col-id]");
                      const colId = target?.getAttribute("data-col-id") ?? "";
                      if (onRowDoubleClick) {
                        onRowDoubleClick(row.original, vi.index, colId);
                      } else {
                        const primary = extractPrimaryName(row.original);
                        if (primary) {
                          void copyToClipboard(primary);
                          pushToast(t("common.table.nameCopiedTitle"), primary, "success");
                        }
                      }
                    }}
                    onContextMenu={(ev) => {
                      ev.preventDefault();
                      setHeaderMenuPos(null);
                      if (!selectedIds.has(row.id)) {
                        setSelectedIds(new Set([row.id]));
                        lastClickedIdxRef.current = vi.index;
                      }
                      setMenuState({ x: ev.clientX, y: ev.clientY, row: row.original });
                    }}
                  >
                    {/* 选中行左侧 3px 主色竖条 / 悬停行左侧 2px 主色指示条 */}
                    <span
                      aria-hidden="true"
                      className={`pointer-events-none absolute left-0 top-0 bottom-0 bg-[var(--primary)] transition-opacity ${
                        isSelected ? "w-[3px] opacity-100" : "w-[2px] opacity-0 group-hover:opacity-100"
                      }`}
                    />
                    {row.getVisibleCells().map((cell) => {
                      const meta = cell.column.columnDef.meta;
                      const align = meta?.align ?? (meta?.numeric ? "right" : "left");
                      const rawTip = meta?.tooltip
                        ? meta.tooltip(row.original)
                        : serializeCellValue(cell.getValue());
                      const rawBarPos = meta?.barPos ? meta.barPos(row.original) : 0;
                      const clampedBarPos =
                        typeof rawBarPos === "number" && Number.isFinite(rawBarPos)
                          ? Math.min(1, Math.max(0, rawBarPos))
                          : 0;
                      const barBg =
                        typeof meta?.barColor === "function"
                          ? meta.barColor(row.original)
                          : meta?.barColor || "var(--primary)";
                      return (
                        <div
                          key={cell.id}
                          data-col-id={cell.column.id}
                          title={rawTip || undefined}
                          style={colFlexStyle(cell.column.getSize(), meta?.stretch)}
                          className={`relative h-full flex items-center px-2 tabular-nums overflow-hidden ${alignClass(
                            align
                          )}`}
                        >
                          {clampedBarPos > 0 && (
                            <span
                              aria-hidden="true"
                              className="pointer-events-none absolute left-1 top-1/2 -translate-y-1/2 rounded-[2px] opacity-30"
                              style={{
                                width: `calc((100% - 8px) * ${clampedBarPos.toFixed(4)})`,
                                height: "42%",
                                minHeight: 3,
                                backgroundColor: barBg,
                              }}
                            />
                          )}
                          <span className="relative z-[1] truncate min-w-0 max-w-full">
                            {flexRender(cell.column.columnDef.cell, cell.getContext())}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {/* Floating Row Context Menu */}
      <RhineContextMenu
        open={Boolean(menuState) && rowRhineItems.length > 0}
        x={menuState?.x ?? 0}
        y={menuState?.y ?? 0}
        items={rowRhineItems}
        onClose={() => setMenuState(null)}
      />

      {/* Floating Header Column Visibility Menu */}
      <RhineContextMenu
        open={Boolean(headerMenuPos) && headerRhineItems.length > 0}
        x={headerMenuPos?.x ?? 0}
        y={headerMenuPos?.y ?? 0}
        items={headerRhineItems}
        onClose={() => setHeaderMenuPos(null)}
      />
    </div>
  );
}
