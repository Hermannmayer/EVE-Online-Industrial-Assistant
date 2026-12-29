/**
 * RhineDataTable 共享类型、单元格序列化、Multibuy 格式化与排序持久化工具函数。
 */

import type React from "react";
import type { SortingState } from "@tanstack/react-table";
import { formatBlueprintGameName } from "../../lib/desktop";

export interface RhineColumnMeta<TData = unknown> {
  align?: "left" | "center" | "right";
  stretch?: boolean;
  numeric?: boolean;
  barPos?: (row: TData) => number;
  barColor?: string | ((row: TData) => string);
  tooltip?: (row: TData) => string;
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

export function extractPrimaryName(item: unknown): string {
  if (!item || typeof item !== "object") return "";
  const rec = item as Record<string, unknown>;
  for (const key of PRIMARY_NAME_KEYS) {
    const v = rec[key];
    if (typeof v === "string" && v.trim()) return formatBlueprintGameName(v.trim());
  }
  return "";
}

export function formatMultibuyLine(item: unknown): string {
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

export function serializeCellValue(val: unknown): string {
  if (val === null || val === undefined) return "";
  if (typeof val === "string") return val.replace(/[\r\n\t]+/g, " ").trim();
  if (typeof val === "number" || typeof val === "boolean") return String(val);
  return "";
}

export function colFlexStyle(size: number, stretch: boolean | undefined): React.CSSProperties {
  if (stretch) {
    return { flex: "1 1 auto", minWidth: size };
  }
  return { width: size, flex: `0 0 ${size}px` };
}

export function alignClass(align: "left" | "center" | "right"): string {
  if (align === "right") return "justify-end text-right";
  if (align === "center") return "justify-center text-center";
  return "justify-start text-left";
}

export function isEditableTarget(el: Element | null): boolean {
  if (!el) return false;
  const tag = el.tagName.toUpperCase();
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || (el as HTMLElement).isContentEditable;
}

const TABLE_SORT_STORAGE_KEY = "rhine_table_sort_v1";

export function sanitizeSortingState(raw: unknown): SortingState {
  if (!Array.isArray(raw)) return [];
  return raw
    .filter((it): it is { id: string; desc?: boolean } =>
      Boolean(it && typeof it === "object" && typeof (it as { id?: unknown }).id === "string")
    )
    .map((it) => ({ id: it.id, desc: Boolean(it.desc) }));
}

export function readPersistedSorting(persistKey: string): SortingState | null {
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

export function writePersistedSorting(persistKey: string, sorting: SortingState): void {
  try {
    const raw = window.localStorage.getItem(TABLE_SORT_STORAGE_KEY);
    const map = raw ? (JSON.parse(raw) as Record<string, unknown>) : {};
    map[persistKey] = sorting;
    window.localStorage.setItem(TABLE_SORT_STORAGE_KEY, JSON.stringify(map));
  } catch {
    // ignore storage errors
  }
}

export function buildBuiltinRowMenuItems<T>(params: {
  row: T;
  activeItems: T[];
  activeRowCount: number;
  hasCustomSizing: boolean;
  labels: {
    copyName: (name: string) => string;
    copyMultibuy: (count: number) => string;
    copySelectedRows: (count: number) => string;
    resetAllWidths: string;
  };
  onCopyName: (name: string) => void;
  onCopyMultibuy: (items: T[]) => void;
  onCopyTsv: () => void;
  onResetWidths: () => void;
}): TableContextItem<T>[] {
  const { row, activeItems, activeRowCount, hasCustomSizing, labels } = params;
  const builtin: TableContextItem<T>[] = [];
  const primary = extractPrimaryName(row);
  if (primary) {
    const shortName = primary.length > 16 ? `${primary.slice(0, 16)}…` : primary;
    builtin.push({
      label: labels.copyName(shortName),
      onClick: () => params.onCopyName(primary),
    });
  }
  const multibuyCount = activeItems.map(extractPrimaryName).filter(Boolean).length;
  if (multibuyCount > 1 || (multibuyCount === 1 && !primary)) {
    builtin.push({
      label: labels.copyMultibuy(multibuyCount),
      onClick: () => params.onCopyMultibuy(activeItems),
    });
  }
  if (activeRowCount > 0) {
    builtin.push({
      label: labels.copySelectedRows(activeRowCount),
      onClick: params.onCopyTsv,
    });
  }
  if (hasCustomSizing) {
    builtin.push({ label: "", separator: true });
    builtin.push({ label: labels.resetAllWidths, onClick: params.onResetWidths });
  }
  return builtin;
}
