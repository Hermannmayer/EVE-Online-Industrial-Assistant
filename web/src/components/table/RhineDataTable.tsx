/**
 * 基于 TanStack Table v8 + TanStack Virtual 的高性能莱茵数据表格。
 * 支持排序、列宽拖拽调宽（持久化到 ui_layout）、单选/多选、右键菜单、双击回调与虚拟滚动。
 */

import React, { useMemo, useRef, useState } from "react";
import {
  type ColumnDef,
  type ColumnSizingState,
  flexRender,
  getCoreRowModel,
  getSortedRowModel,
  type SortingState,
  useReactTable,
} from "@tanstack/react-table";
import { useVirtualizer } from "@tanstack/react-virtual";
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
  onRowClick?: (row: T, index: number, ev: React.MouseEvent) => void;
  onRowDoubleClick?: (row: T, index: number) => void;
  getContextMenu?: (row: T, selected: T[]) => TableContextItem<T>[];
}

export function RhineDataTable<T>({
  data,
  columns,
  persistKey,
  rowHeight = 28,
  emptyText = "暂无数据",
  className = "",
  selectedIndex,
  onRowClick,
  onRowDoubleClick,
  getContextMenu,
}: RhineDataTableProps<T>) {
  const getUiLayout = useShellStore((s) => s.getUiLayout);
  const setUiLayout = useShellStore((s) => s.setUiLayout);

  const [sorting, setSorting] = useState<SortingState>([]);
  const [columnSizing, setColumnSizing] = useState<ColumnSizingState>(() =>
    persistKey ? getUiLayout<ColumnSizingState>(`${persistKey}.cols`, {}) : {}
  );
  const [selectedSet, setSelectedSet] = useState<Set<number>>(new Set());
  const [menuState, setMenuState] = useState<{ x: number; y: number; row: T } | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);

  const table = useReactTable({
    data,
    columns,
    state: { sorting, columnSizing },
    onSortingChange: setSorting,
    onColumnSizingChange: (updater) => {
      setColumnSizing((prev) => {
        const next = typeof updater === "function" ? updater(prev) : updater;
        if (persistKey) setUiLayout(`${persistKey}.cols`, next);
        return next;
      });
    },
    columnResizeMode: "onChange",
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
  });

  const rows = table.getRowModel().rows;
  const virtualizer = useVirtualizer({
    count: rows.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => rowHeight,
    overscan: 18,
  });

  const selectedRows = useMemo(() => {
    const out: T[] = [];
    selectedSet.forEach((idx) => {
      const r = rows[idx];
      if (r) out.push(r.original);
    });
    return out;
  }, [selectedSet, rows]);

  const virtualItems = virtualizer.getVirtualItems();
  const totalSize = virtualizer.getTotalSize();

  return (
    <div
      className={`relative w-full h-full flex flex-col min-h-0 min-w-0 bg-[var(--bg-surface)]/80 ${className}`}
      onClick={() => menuState && setMenuState(null)}
    >
      <div ref={scrollRef} className="flex-1 overflow-auto min-h-0">
        <div style={{ minWidth: table.getTotalSize() }}>
          {/* Sticky Header */}
          <div className="sticky top-0 z-10 flex bg-[var(--bg-surface-light)] border-b border-[var(--header-border)] text-[11px] font-semibold text-[var(--text-secondary)]">
            {table.getHeaderGroups().map((hg) =>
              hg.headers.map((header) => (
                <div
                  key={header.id}
                  style={{ width: header.getSize(), flex: `0 0 ${header.getSize()}px` }}
                  className="relative px-2 py-1.5 select-none flex items-center gap-1 border-r border-[var(--border)]/40 last:border-r-0 truncate cursor-pointer hover:text-[var(--text-bright)]"
                  onClick={header.column.getToggleSortingHandler()}
                >
                  <span className="truncate">
                    {header.isPlaceholder ? null : flexRender(header.column.columnDef.header, header.getContext())}
                  </span>
                  {header.column.getIsSorted() === "asc" && <span className="text-[var(--primary)]">▲</span>}
                  {header.column.getIsSorted() === "desc" && <span className="text-[var(--primary)]">▼</span>}
                  {header.column.getCanResize() && (
                    <div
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
              ))
            )}
          </div>

          {/* Virtual Body */}
          {rows.length === 0 ? (
            <div className="py-12 text-center text-[12px] text-[var(--text-secondary)]">{emptyText}</div>
          ) : (
            <div style={{ height: totalSize, position: "relative" }}>
              {virtualItems.map((vi) => {
                const row = rows[vi.index];
                const isSelected = selectedIndex === vi.index || selectedSet.has(vi.index);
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
                      if (ev.ctrlKey || ev.metaKey) {
                        setSelectedSet((prev) => {
                          const next = new Set(prev);
                          if (next.has(vi.index)) next.delete(vi.index);
                          else next.add(vi.index);
                          return next;
                        });
                      } else {
                        setSelectedSet(new Set([vi.index]));
                      }
                      onRowClick?.(row.original, vi.index, ev);
                    }}
                    onDoubleClick={() => onRowDoubleClick?.(row.original, vi.index)}
                    onContextMenu={(ev) => {
                      if (!getContextMenu) return;
                      ev.preventDefault();
                      if (!selectedSet.has(vi.index)) setSelectedSet(new Set([vi.index]));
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
      {menuState && getContextMenu && (
        <div
          className="fixed z-[100] min-w-[160px] bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-2xl py-1 rhine-frame"
          style={{
            left: Math.min(menuState.x, window.innerWidth - 180),
            top: Math.min(menuState.y, window.innerHeight - 240),
          }}
          onClick={(e) => e.stopPropagation()}
        >
          {getContextMenu(menuState.row, selectedRows.length > 0 ? selectedRows : [menuState.row]).map((item, idx) =>
            item.separator ? (
              <div key={`sep-${idx}`} className="my-1 border-t border-[var(--border)]" />
            ) : (
              <button
                key={item.label}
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
