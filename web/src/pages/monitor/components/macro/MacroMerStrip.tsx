/** 宏观风向顶部 6 张可点击 MER 风向卡与按需展开的历史归一化折线图。 */

import React, { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import type * as echarts from "echarts";
import { RhineEChart } from "../../../../components/chart/RhineEChart";
import { RhineButton } from "../../../../components/ui/RhineControls";

export interface MerCardItem {
  key?: string;
  label?: string;
  value?: number | null;
  chg7?: number | null;
  chg30?: number | null;
  chg_7d?: number | null;
  chg_30d?: number | null;
}

export interface MerSeriesItem {
  key?: string;
  label?: string;
  color?: string;
  points?: Array<{ date: string; value: number; raw_value?: number }>;
}

export interface MerSummaryState {
  cards: MerCardItem[];
  series: MerSeriesItem[];
  advancers?: number | null;
  decliners?: number | null;
  verdictText?: string;
}

const INDEX_CARDS: ReadonlyArray<{
  key: string;
  labelKey: string;
  descKey: string;
  color: string;
}> = [
  { key: "mpi", labelKey: "monitor.macro.cardMpiLabel", descKey: "monitor.macro.cardMpiDesc", color: "#ff6b2b" },
  { key: "pppi", labelKey: "monitor.macro.cardPppiLabel", descKey: "monitor.macro.cardPppiDesc", color: "#f5b82e" },
  { key: "sppi", labelKey: "monitor.macro.cardSppiLabel", descKey: "monitor.macro.cardSppiDesc", color: "#a78bfa" },
  { key: "cpi", labelKey: "monitor.macro.cardCpiLabel", descKey: "monitor.macro.cardCpiDesc", color: "#22d3ee" },
  { key: "plex", labelKey: "monitor.macro.cardPlexLabel", descKey: "monitor.macro.cardPlexDesc", color: "#34d399" },
];

export const MacroMerStrip: React.FC<{ merSummary: MerSummaryState }> = ({ merSummary }) => {
  const { t } = useTranslation();
  const [expandedKey, setExpandedKey] = useState<string | null>(null);

  const activeSeries = useMemo(() => {
    if (!expandedKey) return null;
    return merSummary.series.find((s) => String(s.key || "").toLowerCase() === expandedKey) ?? null;
  }, [expandedKey, merSummary.series]);

  const chartOption = useMemo<echarts.EChartsOption | null>(() => {
    if (!activeSeries || !Array.isArray(activeSeries.points) || activeSeries.points.length === 0) return null;
    const pts = activeSeries.points;
    const cardMeta = INDEX_CARDS.find((c) => c.key === expandedKey);
    const color = activeSeries.color || cardMeta?.color || "#ff6b2b";
    return {
      animation: false,
      tooltip: { trigger: "axis" },
      grid: { left: 48, right: 16, top: 20, bottom: 24 },
      xAxis: { type: "category", data: pts.map((p) => p.date), axisLabel: { fontSize: 10 } },
      yAxis: { type: "value", scale: true, axisLabel: { fontSize: 10 } },
      series: [
        {
          name: activeSeries.label || expandedKey?.toUpperCase(),
          type: "line",
          showSymbol: false,
          smooth: true,
          data: pts.map((p) => p.value),
          lineStyle: { width: 2, color },
          itemStyle: { color },
        },
      ],
    };
  }, [activeSeries, expandedKey]);

  const toggleCard = (key: string) => {
    setExpandedKey((prev) => (prev === key ? null : key));
  };

  return (
    <div className="shrink-0 flex flex-col gap-2">
      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-2">
        {INDEX_CARDS.map((meta) => {
          const c = merSummary.cards.find((x) => String(x.key || "").toLowerCase() === meta.key);
          const chg7 = c?.chg7 ?? c?.chg_7d;
          const chg30 = c?.chg30 ?? c?.chg_30d;
          const isSelected = expandedKey === meta.key;
          return (
            <button
              key={meta.key}
              type="button"
              onClick={() => toggleCard(meta.key)}
              aria-pressed={isSelected}
              className={`p-2 text-left rounded-[2px] border transition-colors cursor-pointer ${
                isSelected
                  ? "bg-[var(--bg-surface-light)] border-[var(--primary)]"
                  : "bg-[var(--bg-surface)] border-[var(--border)] hover:border-[var(--primary)]"
              }`}
              title={t(meta.descKey)}
            >
              <div className="flex items-center justify-between gap-1">
                <span className="text-[11px] font-semibold text-[var(--text-bright)] truncate">{t(meta.labelKey)}</span>
                <span className="text-[10px] text-[var(--text-secondary)] shrink-0">{t("monitor.common.chg7d")}</span>
              </div>
              <div className="mt-1 flex items-baseline gap-1.5 font-mono">
                <span
                  className={`text-[14px] font-semibold ${
                    chg7 == null
                      ? "text-[var(--text-secondary)]"
                      : chg7 >= 0
                      ? "text-[var(--accent-green)]"
                      : "text-[var(--accent-red)]"
                  }`}
                >
                  {chg7 == null ? "—" : `${chg7 >= 0 ? "+" : ""}${chg7.toFixed(1)}%`}
                </span>
                {chg30 != null && (
                  <span className="text-[10px] text-[var(--text-secondary)] truncate">
                    {t("monitor.common.chg30d")} {chg30 >= 0 ? "+" : ""}
                    {chg30.toFixed(1)}%
                  </span>
                )}
              </div>
              <div className="text-[10px] text-[var(--text-secondary)] mt-0.5 truncate">{t(meta.descKey)}</div>
            </button>
          );
        })}

        <div className="p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
          <div className="text-[11px] font-semibold text-[var(--text-bright)]">{t("monitor.macro.marketBreadth")}</div>
          <div className="mt-1 flex items-baseline gap-1.5 font-mono text-[14px] font-semibold">
            <span className="text-[var(--accent-green)]">{merSummary.advancers ?? "—"}</span>
            <span className="text-[var(--text-secondary)] text-[11px]">/</span>
            <span className="text-[var(--accent-red)]">{merSummary.decliners ?? "—"}</span>
          </div>
          <div className="text-[10px] text-[var(--text-secondary)] mt-0.5 truncate" title={merSummary.verdictText}>
            {merSummary.verdictText || t("monitor.macro.breadthHint")}
          </div>
        </div>
      </div>

      {expandedKey && (
        <div className="p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
          <div className="flex items-center justify-between mb-1">
            <span className="text-[11px] font-semibold text-[var(--text-bright)]">
              {activeSeries?.label || expandedKey.toUpperCase()} · {t("monitor.macro.merTrendTitle")}
            </span>
            <RhineButton size="compact" onClick={() => setExpandedKey(null)}>
              {t("monitor.common.collapse")}
            </RhineButton>
          </div>
          <div className="h-[160px]">
            {chartOption ? (
              <RhineEChart option={chartOption} height="100%" />
            ) : (
              <div className="h-full flex items-center justify-center text-[var(--text-secondary)] text-[12px]">
                {t("monitor.pulse.noTradeHistory")}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
