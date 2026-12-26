/** PLEX 日K线与 SP 农场收益曲线的图表展示区。 */

import React from "react";
import type { Dispatch, SetStateAction } from "react";
import type * as echarts from "echarts";
import { RhineButton } from "../../../../components/ui/RhineControls";
import { RhineChartStage, RhineEChart } from "../../../../components/chart/RhineEChart";
import type { PlexSpBrainMode, PlexSpChartMode } from "../../types/plexSp";

const ACCOUNT_COUNTS = [1, 3, 5, 10] as const;

const DAY_OPTIONS = [
  { days: 90, label: "近 90 天" },
  { days: 180, label: "近 180 天" },
  { days: 365, label: "近 1 年 (365天)" },
] as const;

interface PlexSpChartPanelProps {
  chartMode: PlexSpChartMode;
  setChartMode: Dispatch<SetStateAction<PlexSpChartMode>>;
  brainMode: PlexSpBrainMode;
  setBrainMode: Dispatch<SetStateAction<PlexSpBrainMode>>;
  selectedAccounts: number[];
  toggleAccountSeries: (n: number) => void;
  days: number;
  setDays: Dispatch<SetStateAction<number>>;
  note: string;
  plexChartOption: echarts.EChartsOption;
  brainChartOption: echarts.EChartsOption;
}

export const PlexSpChartPanel: React.FC<PlexSpChartPanelProps> = ({
  chartMode,
  setChartMode,
  brainMode,
  setBrainMode,
  selectedAccounts,
  toggleAccountSeries,
  days,
  setDays,
  note,
  plexChartOption,
  brainChartOption,
}) => {
  return (
    <RhineChartStage
      title={chartMode === "plex" ? "PLEX 日K线与 90d / 365d 分位参考线" : "SP 农场收益曲线（1 / 3 / 5 / 10 账号）"}
      note={note}
      initialHeight={360}
      minHeight={280}
      persistKey="pulse_plex_sp_chart"
      className="shrink-0"
    >
      <div className="flex flex-col h-full min-h-0 p-2 gap-1.5">
        <div className="flex items-center flex-wrap gap-1.5 shrink-0">
          <RhineButton
            size="compact"
            variant={chartMode === "plex" ? "primary" : "default"}
            onClick={() => setChartMode("plex")}
          >
            PLEX 日K线
          </RhineButton>
          <RhineButton
            size="compact"
            variant={chartMode === "brain" ? "primary" : "default"}
            onClick={() => setChartMode("brain")}
          >
            SP 农场收益曲线
          </RhineButton>

          {chartMode === "brain" && (
            <>
              <span className="h-4 w-[1px] bg-[var(--border)] mx-0.5" />
              {(
                [
                  { key: "tube", label: "单管净利" },
                  { key: "monthly_gross", label: "月毛利" },
                  { key: "monthly_net", label: "月净利(含月卡)" },
                ] as const
              ).map((m) => (
                <RhineButton
                  key={m.key}
                  size="compact"
                  variant={brainMode === m.key ? "primary" : "default"}
                  onClick={() => setBrainMode(m.key)}
                >
                  {m.label}
                </RhineButton>
              ))}
              {brainMode !== "tube" && (
                <>
                  <span className="h-4 w-[1px] bg-[var(--border)] mx-0.5" />
                  {ACCOUNT_COUNTS.map((n) => (
                    <RhineButton
                      key={n}
                      size="compact"
                      variant={selectedAccounts.includes(n) ? "primary" : "default"}
                      onClick={() => toggleAccountSeries(n)}
                    >
                      {n}号
                    </RhineButton>
                  ))}
                </>
              )}
            </>
          )}

          <div className="ml-auto flex items-center gap-1">
            {DAY_OPTIONS.map((opt) => (
              <RhineButton
                key={opt.days}
                size="compact"
                variant={days === opt.days ? "primary" : "default"}
                onClick={() => setDays(opt.days)}
              >
                {opt.label}
              </RhineButton>
            ))}
          </div>
        </div>

        <div className="flex-1 min-h-0">
          <RhineEChart option={chartMode === "plex" ? plexChartOption : brainChartOption} height="100%" />
        </div>
      </div>
    </RhineChartStage>
  );
};
