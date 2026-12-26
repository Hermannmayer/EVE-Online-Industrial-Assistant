/** 经典 MER 面板的归一化指数曲线与钉住/区间统计条。 */

import React from "react";
import { useTranslation } from "react-i18next";
import type * as echarts from "echarts";
import { type ChartRangeSelection, RhineChartStage, RhineEChart } from "../../../../components/chart/RhineEChart";
import { RhineButton } from "../../../../components/ui/RhineControls";
import type { MerPinnedRow, MerRangeStatRow, MerSeries } from "../../types/legacyMer";
import { fmtPct, pctToneClass } from "./legacyMerFormat";

interface LegacyMerChartSectionProps {
  activeSeries: MerSeries | null;
  selectedKey: string;
  chartOption: echarts.EChartsOption;
  pinnedDateIdx: number | null;
  rangeSel: ChartRangeSelection | null;
  pinnedRows: MerPinnedRow[];
  rangeStatsRows: MerRangeStatRow[];
  allDates: string[];
  onPointClick: (params: unknown) => void;
  onRangeSelect: (range: ChartRangeSelection) => void;
  onClearSelection: () => void;
}

export const LegacyMerChartSection: React.FC<LegacyMerChartSectionProps> = ({
  activeSeries,
  selectedKey,
  chartOption,
  pinnedDateIdx,
  rangeSel,
  pinnedRows,
  rangeStatsRows,
  allDates,
  onPointClick,
  onRangeSelect,
  onClearSelection,
}) => {
  const { t } = useTranslation();
  return (
    <>
      <RhineChartStage
        title={t("monitor.mer.normalizedTrendTitle", {
          series: activeSeries?.label ?? selectedKey.toUpperCase(),
        })}
        note={
          activeSeries?.stats
            ? t("monitor.mer.rangeNote", {
                start: activeSeries.stats.start?.toFixed(1) ?? "—",
                end: activeSeries.stats.end?.toFixed(1) ?? "—",
                change: fmtPct(activeSeries.stats.chg_pct),
                drawdown: fmtPct(activeSeries.stats.max_drawdown_pct),
              })
            : t("monitor.mer.chartPinHint")
        }
        initialHeight={320}
        minHeight={220}
        persistKey="pulse.mer.chart"
        extra={
          (pinnedDateIdx !== null || rangeSel !== null) ? (
            <RhineButton
              size="compact"
              onClick={onClearSelection}
            >
              {t("monitor.mer.clearSelection")}
            </RhineButton>
          ) : undefined
        }
      >
        <RhineEChart
          option={chartOption}
          height="100%"
          onPointClick={onPointClick}
          onRangeSelect={onRangeSelect}
        />
      </RhineChartStage>
      {(pinnedRows.length > 0 || rangeStatsRows.length > 0) && (
        <div
          className="shrink-0 bg-[var(--bg-surface)] border border-[var(--primary)]/50 rounded-[2px] px-3 py-2 flex flex-col gap-1.5"
          style={{ fontSize: "var(--fs-sm)" }}
        >
          {rangeSel && rangeStatsRows.length > 0 && (
            <div className="flex flex-wrap items-center gap-3">
              <span className="font-semibold text-[var(--primary)]">
                {t("monitor.mer.rangeStats", {
                  from: rangeSel.fromLabel,
                  to: rangeSel.toLabel,
                })}
              </span>
              {rangeStatsRows.map((rs) => (
                <span key={rs.key} className="inline-flex items-center gap-1 tabular-nums">
                  <span className="w-2 h-2 rounded-full inline-block" style={{ backgroundColor: rs.color }} />
                  <span className="text-[var(--text-secondary)]">{rs.label}</span>
                  <span className={`font-semibold ${pctToneClass(rs.chg)}`}>{fmtPct(rs.chg)}</span>
                </span>
              ))}
            </div>
          )}
          {pinnedDateIdx !== null && pinnedRows.length > 0 && (
            <div className="flex flex-wrap items-center gap-3">
              <span className="font-semibold text-[var(--accent-cyan)]">
                {t("monitor.mer.pinnedAt", { date: allDates[pinnedDateIdx] })}
              </span>
              {pinnedRows.map((pr) => (
                <span key={pr.key} className="inline-flex items-center gap-1 tabular-nums">
                  <span className="w-2 h-2 rounded-full inline-block" style={{ backgroundColor: pr.color }} />
                  <span className="text-[var(--text-secondary)]">{pr.label}</span>
                  <span className="text-[var(--text-bright)] font-semibold">
                    {pr.pt ? pr.pt.value.toFixed(2) : "—"}
                  </span>
                </span>
              ))}
            </div>
          )}
        </div>
      )}
      </>
  );
};
