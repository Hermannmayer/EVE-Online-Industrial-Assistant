/** SP 成本阶梯表的列定义构建函数。 */

import type { ColumnDef } from "@tanstack/react-table";
import type { TFunction } from "i18next";
import { fmtIsk, fmtNum } from "../../../../lib/api";
import { RhineBadge } from "../../../../components/ui/RhineControls";
import type { SpCostRow } from "../../types/plexSp";
import { fmtSignedPct } from "./plexSpFormat";

export function buildSpCostColumns(t: TFunction): ColumnDef<SpCostRow, unknown>[] {
  return [
    {
      header: t("monitor.plex.acquisitionMethod"),
      accessorKey: "method",
      size: 280,
      meta: {
        stretch: true,
        tooltip: (row) => [row.method, row.note].filter(Boolean).join("\n"),
      },
      cell: (c) => {
        const row = c.row.original;
        return (
          <div className="flex items-center gap-1.5 min-w-0">
            <span
              className={`truncate ${row.recommended ? "text-[var(--text-bright)] font-semibold" : ""}`}
              title={[row.method, row.note].filter(Boolean).join("\n")}
            >
              {row.method}
            </span>
            {row.recommended && (
              <RhineBadge tone="green" className="shrink-0 py-0 text-[10px]">
                {t("monitor.plex.bestValue")}
              </RhineBadge>
            )}
            {row.is_user_tier && !row.recommended && (
              <RhineBadge tone="primary" className="shrink-0 py-0 text-[10px]">
                {t("monitor.plex.currentTier")}
              </RhineBadge>
            )}
          </div>
        );
      },
    },
    {
      header: t("monitor.plex.spGained"),
      accessorKey: "sp_gain",
      size: 105,
      meta: { numeric: true, align: "right" },
      cell: (c) => {
        const v = c.getValue() as number | null;
        return v && v > 0 ? t("monitor.plex.tenThousandUnit", { value: fmtNum(v / 10000, 1) }) : "—";
      },
    },
    {
      header: t("monitor.plex.currentMarketPrice"),
      accessorKey: "unit_price",
      size: 115,
      meta: { numeric: true, align: "right" },
      cell: (c) => fmtIsk(c.getValue() as number | null, 0),
    },
    {
      header: t("monitor.plex.iskPer10kSp"),
      accessorKey: "isk_per_10k_sp",
      size: 130,
      meta: { numeric: true, align: "right" },
      cell: (c) => {
        const row = c.row.original;
        const v = row.isk_per_10k_sp ?? (row.isk_per_100k_sp != null ? row.isk_per_100k_sp / 10 : null);
        return (
          <span className={row.recommended ? "text-[var(--accent-green)] font-semibold" : "text-[var(--text-primary)]"}>
            {v !== null && v !== undefined ? fmtIsk(v, 0) : "—"}
          </span>
        );
      },
    },
    {
      header: t("monitor.plex.premiumVsOmega"),
      accessorKey: "premium_vs_omega_pct",
      size: 120,
      meta: { numeric: true, align: "right" },
      cell: (c) => {
        const v = c.getValue() as number | null | undefined;
        if (v === null || v === undefined || !Number.isFinite(Number(v))) return "—";
        const cls =
          v <= -0.5 ? "text-[var(--accent-green)] font-semibold" : v > 0.5 ? "text-[var(--accent-red)]" : "text-[var(--text-secondary)]";
        return <span className={cls}>{fmtSignedPct(v, 1)}</span>;
      },
    },
    {
      header: t("monitor.plex.timePerMillionSp"),
      accessorKey: "time_1m_sp",
      size: 130,
      meta: { align: "right" },
      cell: (c) => <span className="text-[var(--text-secondary)]">{String(c.getValue() || "—")}</span>,
    },
  ];
}
