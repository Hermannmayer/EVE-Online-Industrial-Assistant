/** 看板中栏，展示资产汇总、资产折线图、图例筛选与时间跨度。 */

import React from "react";
import { useTranslation } from "react-i18next";
import type { EChartsOption } from "echarts";
import { RhineButton, RhineCard } from "../../../components/ui/RhineControls";
import { RhineEChart } from "../../../components/chart/RhineEChart";
import { tokenToCssColor } from "../format";
import type { DashboardRangeKey, DashboardResp } from "../types";

export interface AssetChartPanelProps {
  dashboard: DashboardResp | null;
  rangeKey: DashboardRangeKey;
  hiddenSeries: Record<string, boolean>;
  assetChartOption: EChartsOption;
  onRefresh: () => void;
  onRangeChange: (key: DashboardRangeKey) => void;
  onToggleSeries: (key: string) => void;
}

export const AssetChartPanel: React.FC<AssetChartPanelProps> = ({
  dashboard,
  rangeKey,
  hiddenSeries,
  assetChartOption,
  onRefresh,
  onRangeChange,
  onToggleSeries,
}) => {
  const { t } = useTranslation();
  const summaryRows = dashboard?.asset_summary ?? [];
  const seriesMeta = dashboard?.asset_series_meta ?? [];

  return (
    <RhineCard title={t("query.asset.title")} className="h-full mx-1">
      <div className="flex flex-col h-full p-2 gap-1.5 min-h-0">
        <div className="flex items-center justify-between gap-2 shrink-0">
          <span className="text-[11px] text-[var(--text-secondary)]">
            {t("query.asset.tableLabel")}
            {dashboard?.asset_baseline_date
              ? t("query.asset.baseline", { date: dashboard.asset_baseline_date })
              : ""}
          </span>
          <RhineButton size="compact" onClick={onRefresh} title={t("query.common.refresh")}>
            {t("query.common.refresh")}
          </RhineButton>
        </div>

        <div className="shrink-0 space-y-0.5 max-h-[145px] overflow-auto">
          {summaryRows.map((row) => (
            <div
              key={row.key}
              className="grid grid-cols-[10px_1fr_1fr_1fr] items-center gap-1.5 text-[11px] h-[22px] tabular-nums"
            >
              <span
                className="w-2 h-2 rounded-full"
                style={{ background: tokenToCssColor(row.color_token) }}
              />
              <span className="text-[var(--text-primary)] truncate" title={row.label}>{row.label}</span>
              <span
                className="text-right text-[var(--text-primary)] truncate"
                title={row.value_text || "—"}
              >
                {row.value_text || "—"}
              </span>
              <span
                className={`text-right truncate ${
                  row.delta_text === "—"
                    ? "text-[var(--text-secondary)]"
                    : row.delta_pos
                    ? "text-[var(--accent-green)]"
                    : "text-[var(--accent-red)]"
                }`}
                title={row.delta_text}
              >
                {row.delta_text}
              </span>
            </div>
          ))}
        </div>

        <div className="border-t border-[var(--border)] shrink-0" />

        <div className="flex-1 min-h-[100px]">
          {(dashboard?.asset_history?.length ?? 0) === 0 ? (
            <div className="h-full flex items-center justify-center text-[11px] text-[var(--text-secondary)] text-center px-3">
              {t("query.asset.empty")}
            </div>
          ) : (
            <RhineEChart option={assetChartOption} height="100%" />
          )}
        </div>

        <div className="flex flex-wrap gap-1 shrink-0">
          {seriesMeta.map((m) => {
            const hidden = Boolean(hiddenSeries[m.key]);
            return (
              <button
                key={m.key}
                type="button"
                onClick={() => onToggleSeries(m.key)}
                title={m.label}
                className={`inline-flex items-center gap-1 px-1.5 py-0.5 text-[10px] rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)] cursor-pointer transition-opacity ${
                  hidden ? "opacity-40" : "opacity-100"
                }`}
              >
                <span
                  className="w-2 h-2 rounded-full"
                  style={{ background: tokenToCssColor(m.color_token) }}
                />
                {m.label}
              </button>
            );
          })}
        </div>

        <div className="flex items-center gap-1 shrink-0">
          <span className="text-[11px] text-[var(--text-secondary)] shrink-0 mr-1">{t("query.asset.range")}</span>
          {(
            [
              ["7d", t("query.asset.range7d")],
              ["month", t("query.asset.rangeMonth")],
              ["year", t("query.asset.rangeYear")],
              ["all", t("query.asset.rangeAll")],
            ] as const
          ).map(([k, lbl]) => (
            <button
              key={k}
              type="button"
              onClick={() => onRangeChange(k)}
              title={lbl}
              className={`flex-1 py-0.5 text-[11px] rounded-[2px] border cursor-pointer ${
                rangeKey === k
                  ? "bg-[var(--primary)] text-[var(--text-on-primary)] border-[var(--primary)] font-medium"
                  : "border-[var(--border)] text-[var(--text-secondary)] hover:text-[var(--text-bright)]"
              }`}
            >
              {lbl}
            </button>
          ))}
        </div>
      </div>
    </RhineCard>
  );
};
