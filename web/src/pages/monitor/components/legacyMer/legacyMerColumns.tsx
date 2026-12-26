/** 经典 MER 面板成分表与异动表的列定义构建。 */

import React from "react";
import type { TFunction } from "i18next";
import type { ColumnDef } from "@tanstack/react-table";
import { fmtIsk, fmtNum } from "../../../../lib/api";
import { RhineBadge } from "../../../../components/ui/RhineControls";
import type { MerMemberRow, MerMoverRow } from "../../types/legacyMer";
import { fmtPct, pctToneClass, rowTid } from "./legacyMerFormat";

export function buildLegacyMerMemberColumns(
  t: TFunction,
  onSelectItem?: (typeId: number, name: string) => void
): ColumnDef<MerMemberRow, unknown>[] {
  return [
    {
      header: t("monitor.mer.colConstituentItem"),
      accessorKey: "name",
      size: 230,
      meta: { stretch: true },
      cell: (c) => {
        const r = c.row.original;
        const tid = rowTid(r);
        const nm = String(r.name || tid);
        return (
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              if (tid > 0) onSelectItem?.(tid, nm);
            }}
            className="text-left truncate text-[var(--text-bright)] hover:text-[var(--primary)] cursor-pointer max-w-full"
          >
            {nm}
          </button>
        );
      },
    },
    {
      header: t("monitor.common.weight"),
      accessorKey: "weight",
      size: 80,
      meta: { numeric: true, align: "right" },
      cell: (c) => {
        const v = c.getValue() as number | null | undefined;
        return v !== null && v !== undefined && Number.isFinite(v) ? `${(v * 100).toFixed(2)}%` : "—";
      },
    },
    {
      header: t("monitor.common.priceNow"),
      accessorKey: "price",
      size: 110,
      meta: { numeric: true, align: "right" },
      cell: (c) => fmtIsk(c.getValue() as number | null, 2),
    },
    {
      header: t("monitor.mer.colChg30d"),
      accessorKey: "chg30",
      size: 95,
      meta: { numeric: true, align: "right" },
      cell: (c) => {
        const v = c.getValue() as number | null;
        return <span className={pctToneClass(v)}>{fmtPct(v)}</span>;
      },
    },
    {
      header: t("monitor.mer.colCapped"),
      accessorKey: "capped",
      size: 72,
      meta: { align: "center" },
      cell: (c) => (c.getValue() ? <RhineBadge tone="yellow">{t("monitor.mer.cappedBadge")}</RhineBadge> : "—"),
    },
    {
      header: t("monitor.common.source"),
      accessorKey: "source",
      size: 110,
      meta: { align: "right" },
      cell: (c) => <span className="text-[var(--text-secondary)]">{String(c.getValue() || "—")}</span>,
    },
  ];
}

export function buildLegacyMerMoverColumns(
  t: TFunction,
  onSelectItem?: (typeId: number, name: string) => void
): ColumnDef<MerMoverRow, unknown>[] {
  return [
    {
      header: t("monitor.common.item"),
      accessorKey: "name",
      size: 220,
      meta: { stretch: true },
      cell: (c) => {
        const r = c.row.original;
        const tid = rowTid(r);
        const nm = String(r.name || tid);
        return (
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              if (tid > 0) onSelectItem?.(tid, nm);
            }}
            className="text-left truncate text-[var(--text-bright)] hover:text-[var(--primary)] cursor-pointer max-w-full"
          >
            {nm}
          </button>
        );
      },
    },
    {
      header: t("monitor.common.priceNow"),
      accessorKey: "price",
      size: 105,
      meta: { numeric: true, align: "right" },
      cell: (c) => fmtIsk(c.getValue() as number | null, 2),
    },
    {
      header: t("monitor.common.change"),
      accessorKey: "chg",
      size: 90,
      meta: { numeric: true, align: "right" },
      cell: (c) => {
        const v = c.getValue() as number | null;
        return <span className={`font-semibold ${pctToneClass(v)}`}>{fmtPct(v)}</span>;
      },
    },
    {
      header: t("monitor.mer.colDailyVolume"),
      accessorKey: "volume",
      size: 100,
      meta: { numeric: true, align: "right" },
      cell: (c) => <span className="text-[var(--text-secondary)]">{fmtNum(c.getValue() as number | null, 0)}</span>,
    },
    {
      header: t("monitor.common.volumeRatio"),
      accessorKey: "volume_ratio",
      size: 74,
      meta: { numeric: true, align: "right" },
      cell: (c) => {
        const v = c.getValue() as number | null | undefined;
        return v !== null && v !== undefined && Number.isFinite(v) ? `${v.toFixed(2)}x` : "—";
      },
    },
    {
      header: t("monitor.mer.colLiquidity"),
      id: "liquidity",
      size: 72,
      meta: { align: "center" },
      cell: (c) => {
        const r = c.row.original;
        if (r.thin) return <RhineBadge tone="yellow">{t("monitor.mer.thinBadge")}</RhineBadge>;
        if (r.extreme) return <RhineBadge tone="red">{t("monitor.mer.extremeBadge")}</RhineBadge>;
        return "—";
      },
    },
    {
      header: t("monitor.mer.colIndexHit"),
      id: "index_keys",
      size: 120,
      meta: { align: "right" },
      cell: (c) => (
        <span className="text-[var(--text-secondary)]">
          {(c.row.original.index_keys ?? []).map((k) => k.toUpperCase()).join(", ") || "—"}
        </span>
      ),
    },
  ];
}
