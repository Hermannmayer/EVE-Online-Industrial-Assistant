/** 市场脉搏交易信号、计划成本影响与物料预警表的列定义工厂。 */

import type { ColumnDef } from "@tanstack/react-table";
import type { TFunction } from "i18next";
import { fmtIsk, fmtNum } from "../../../../lib/api";
import { RhineButton } from "../../../../components/ui/RhineControls";
import type { AffectedAlertRow, MoverRow, PlanImpactRow } from "../../types/pulse";
import { fmtPct, numOrNull, pctTone } from "./pulseFormat";

/** 构建交易信号表的列定义。 */
export function buildMoverColumns({
  signalTab,
  watchedIds,
  onToggleWatch,
  onSelectItem,
  onAskAi,
  t,
}: {
  signalTab: "pullback" | "volume" | "spread";
  watchedIds: Set<number>;
  onToggleWatch: (typeId: number, name: string) => Promise<void>;
  onSelectItem: (typeId: number, name: string) => void;
  onAskAi: (prompt: string) => void;
  t: TFunction;
}): ColumnDef<MoverRow, unknown>[] {
  return [
    {
      accessorKey: "name",
      header: t("monitor.pulse.itemSignal"),
      size: 180,
      meta: { stretch: true },
      cell: ({ row }) => (
        <div className="flex items-center gap-1.5 min-w-0">
          <span className="truncate font-medium">{row.original.name}</span>
          {row.original.signal_note && (
            <span
              className="shrink-0 px-1 rounded-[2px] border border-[var(--accent-cyan)]/50 text-[var(--accent-cyan)] bg-[var(--bg-surface-light)] truncate max-w-[130px]"
              style={{ fontSize: "var(--fs-xs)" }}
            >
              {row.original.signal_note}
            </span>
          )}
        </div>
      ),
    },
    {
      accessorKey: "price",
      header: t("monitor.common.priceNow"),
      size: 80,
      meta: { numeric: true },
      cell: ({ getValue }) => fmtIsk(getValue() as number | null),
    },
    {
      id: "metric",
      header:
        signalTab === "spread"
          ? t("monitor.pulse.netSpreadAfterTax")
          : t("monitor.pulse.chg7dFull"),
      size: 84,
      meta: { numeric: true },
      accessorFn: (row) => (signalTab === "spread" ? row.net_spread_pct : row.chg_7d ?? row.chg_pct),
      cell: ({ getValue }) => {
        const v = numOrNull(getValue());
        return <span className={`font-semibold ${pctTone(v)}`}>{fmtPct(v)}</span>;
      },
    },
    {
      id: "vol_ratio",
      header: t("monitor.common.volumeRatio"),
      size: 62,
      meta: { numeric: true },
      accessorFn: (row) => row.volume_ratio ?? row.vol_ratio,
      cell: ({ getValue }) => {
        const v = numOrNull(getValue());
        return v !== null ? `${v.toFixed(1)}x` : "—";
      },
    },
    {
      accessorKey: "daily_isk",
      header: t("monitor.pulse.dailyAverageIsk"),
      size: 78,
      meta: { numeric: true },
      cell: ({ getValue }) => (
        <span className="text-[var(--text-secondary)]">{fmtIsk(getValue() as number | null)}</span>
      ),
    },
    {
      id: "actions",
      header: t("monitor.common.actions"),
      size: 152,
      enableSorting: false,
      cell: ({ row }) => {
        const watched = watchedIds.has(row.original.type_id);
        return (
          <div className="flex items-center justify-end gap-1" onClick={(e) => e.stopPropagation()}>
            <RhineButton
              size="compact"
              variant={watched ? "primary" : "default"}
              onClick={() => void onToggleWatch(row.original.type_id, row.original.name)}
            >
              {watched ? "✓" : t("monitor.common.follow")}
            </RhineButton>
            <RhineButton size="compact" onClick={() => onSelectItem(row.original.type_id, row.original.name)}>
              {t("monitor.pulse.details")}
            </RhineButton>
            <RhineButton
              size="compact"
              onClick={() =>
                onAskAi(
                  t("monitor.pulse.aiPromptSignal", {
                    name: row.original.name,
                    typeId: row.original.type_id,
                    note: row.original.signal_note || "",
                    price: fmtIsk(row.original.price, 2),
                  })
                )
              }
            >
              AI
            </RhineButton>
          </div>
        );
      },
    },
  ];
}

/** 构建排产计划成本影响表的列定义。 */
export function buildPlanColumns({
  onSelectItem,
  t,
}: {
  onSelectItem: (typeId: number, name: string) => void;
  t: TFunction;
}): ColumnDef<PlanImpactRow, unknown>[] {
  return [
    {
      accessorKey: "plan_name",
      header: t("monitor.pulse.planName"),
      size: 130,
      meta: { stretch: true },
      cell: ({ row }) => (
        <div className="min-w-0 leading-tight">
          <div className="truncate font-semibold text-[var(--text-primary)]">{row.original.plan_name}</div>
          <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
            {t("monitor.pulse.planRunsOutput", {
              runs: row.original.runs,
              output: fmtNum(row.original.out_qty),
            })}
          </div>
        </div>
      ),
    },
    {
      accessorKey: "bom_delta_isk",
      header: t("monitor.pulse.materialChange7d"),
      size: 96,
      meta: { numeric: true },
      cell: ({ row }) => {
        const v = row.original.bom_delta_isk;
        return (
          <span className={`font-semibold ${v > 0 ? "text-[var(--accent-red)]" : v < 0 ? "text-[var(--accent-green)]" : "text-[var(--text-secondary)]"}`}>
            {v > 0 ? "+" : ""}
            {fmtIsk(v)}
          </span>
        );
      },
    },
    {
      accessorKey: "net_impact_isk",
      header: t("monitor.pulse.marginImpact"),
      size: 90,
      meta: { numeric: true },
      cell: ({ getValue }) => {
        const v = numOrNull(getValue());
        return (
          <span className={`font-semibold ${pctTone(v)}`}>
            {v === null ? "—" : `${v > 0 ? "+" : ""}${fmtIsk(v)}`}
          </span>
        );
      },
    },
    {
      accessorKey: "top_driver_name",
      header: t("monitor.pulse.topDriver"),
      size: 132,
      cell: ({ row }) =>
        row.original.top_driver_type_id && row.original.top_driver_name ? (
          <RhineButton
            size="compact"
            onClick={(e) => {
              e.stopPropagation();
              onSelectItem(row.original.top_driver_type_id!, row.original.top_driver_name);
            }}
          >
            {row.original.top_driver_name} {fmtPct(row.original.top_driver_chg_7d, 1)}
          </RhineButton>
        ) : (
          <span className="text-[var(--text-secondary)]">—</span>
        ),
    },
  ];
}

/** 构建机库与排产物料预警表的列定义。 */
export function buildAlertColumns(t: TFunction): ColumnDef<AffectedAlertRow, unknown>[] {
  return [
    { accessorKey: "name", header: t("monitor.pulse.materialName"), size: 140, meta: { stretch: true } },
    {
      accessorKey: "source_label",
      header: t("monitor.common.source"),
      size: 76,
      cell: ({ row }) => (
        <span className="text-[var(--text-secondary)]">
          {row.original.source_label || row.original.source || t("monitor.pulse.productionLineHangar")}
        </span>
      ),
    },
    {
      id: "chg_7d",
      accessorFn: (r) => r.chg_7d ?? r.chg_pct ?? null,
      header: t("monitor.pulse.chg7dFull"),
      size: 74,
      meta: { numeric: true },
      cell: ({ getValue }) => {
        const v = numOrNull(getValue());
        return <span className={`font-semibold ${pctTone(v)}`}>{fmtPct(v)}</span>;
      },
    },
    {
      accessorKey: "impact_isk",
      header: t("monitor.pulse.estimatedImpact"),
      size: 86,
      meta: { numeric: true },
      cell: ({ getValue }) => fmtIsk(getValue() as number | null),
    },
  ];
}
