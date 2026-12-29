/**
 * MacroMatrixPane shared types, formatting helpers, heat background styling, and signal labels.
 */

import type React from "react";
import type { TFunction } from "i18next";

export interface MacroBenchmarkItem {
  type_id?: number;
  typeId?: number;
  name?: string;
  price?: number | null;
  chg_1d?: number | null;
  chg_7d?: number | null;
  chg_30d?: number | null;
  daily_isk?: number | null;
  weight_pct?: number | null;
}

export interface MacroSectorRow {
  key: string;
  name: string;
  item_count: number;
  daily_isk_30d: number | null;
  chg_1d: number | null;
  chg_7d: number | null;
  chg_30d: number | null;
  chg_90d: number | null;
  benchmarks?: MacroBenchmarkItem[];
  all_items?: MacroBenchmarkItem[];
}

export interface MacroResponse {
  region_id: number;
  updated_date: string | null;
  include_components: boolean;
  sectors: MacroSectorRow[];
}

export type SectorSortKey =
  | "name"
  | "item_count"
  | "chg_1d"
  | "chg_7d"
  | "chg_30d"
  | "chg_90d"
  | "daily_isk_30d";

export function cleanItemName(name: string): string {
  return name.replace(/\*+$/g, "").trim();
}

export function fmtPct(val: number | null | undefined): string {
  if (val === null || val === undefined || !Number.isFinite(Number(val))) return "—";
  const n = Number(val);
  return `${n > 0 ? "+" : ""}${n.toFixed(2)}%`;
}

export function chgToneClass(val: number | null | undefined): string {
  if (val === null || val === undefined || !Number.isFinite(Number(val))) {
    return "text-[var(--text-secondary)]";
  }
  if (val > 0.05) return "text-[var(--accent-green)]";
  if (val < -0.05) return "text-[var(--accent-red)]";
  return "text-[var(--text-secondary)]";
}

export function heatBgStyle(val: number | null | undefined): React.CSSProperties {
  if (val === null || val === undefined || !Number.isFinite(Number(val))) {
    return { backgroundColor: "transparent", borderColor: "var(--border)" };
  }
  const v = Number(val);
  const alpha = Math.min(0.32, Math.max(0.08, Math.abs(v) / 25));
  if (v > 0.05) {
    return {
      backgroundColor: `rgba(52, 211, 153, ${alpha.toFixed(2)})`,
      borderColor: "rgba(52, 211, 153, 0.45)",
    };
  }
  if (v < -0.05) {
    return {
      backgroundColor: `rgba(255, 77, 90, ${alpha.toFixed(2)})`,
      borderColor: "rgba(255, 77, 90, 0.45)",
    };
  }
  return {
    backgroundColor: "rgba(139, 149, 167, 0.12)",
    borderColor: "var(--border)",
  };
}

export function sectorSignal(
  row: MacroSectorRow,
  t: TFunction
): { label: string; tone: "green" | "red" | "yellow" | "neutral" } {
  const c7 = row.chg_7d;
  const c30 = row.chg_30d;
  if (c7 === null || c7 === undefined || !Number.isFinite(c7)) {
    return { label: t("monitor.macro.signalPending"), tone: "neutral" };
  }
  if (c7 >= 5) return { label: t("monitor.macro.signalStrongUp"), tone: "green" };
  if (c7 <= -5) return { label: t("monitor.macro.signalPullback"), tone: "red" };
  if (c30 !== null && c30 !== undefined && Number.isFinite(c30)) {
    if (c7 > 1 && c30 > 0) return { label: t("monitor.macro.signalMildUp"), tone: "green" };
    if (c7 < -1 && c30 < 0) return { label: t("monitor.macro.signalWeakening"), tone: "red" };
    if (c7 * c30 < -2) return { label: t("monitor.macro.signalTurningPoint"), tone: "yellow" };
  }
  return { label: t("monitor.macro.signalSideways"), tone: "neutral" };
}

export function itemTypeId(item: MacroBenchmarkItem): number {
  return Number(item.type_id ?? item.typeId ?? 0) || 0;
}
