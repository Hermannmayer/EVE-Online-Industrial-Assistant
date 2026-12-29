/** PLEX 日K线与 SP 农场收益曲线的图表展示区。 */

import React from "react";
import type { Dispatch, SetStateAction } from "react";
import { useTranslation } from "react-i18next";
import type * as echarts from "echarts";
import { RhineButton } from "../../../../components/ui/RhineControls";
import { RhineChartStage, RhineEChart } from "../../../../components/chart/RhineEChart";
import type { PlexSpBrainMode, PlexSpChartMode } from "../../types/plexSp";

const ACCOUNT_COUNTS = [1, 3, 5, 10] as const;

const DAY_OPTIONS = [
  { days: 90, labelKey: "monitor.common.last90Days" },
  { days: 180, labelKey: "monitor.common.last180Days" },
  { days: 365, labelKey: "monitor.plex.last1Year" },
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
  extractorChartOption: echarts.EChartsOption;
  injectorChartOption: echarts.EChartsOption;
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
  extractorChartOption,
  injectorChartOption,
  brainChartOption,
}) => {
  const { t } = useTranslation();
  const titleByMode: Record<PlexSpChartMode, string> = {
    plex: t("monitor.plex.plexChartTitle"),
    extractor: t("monitor.plex.extractorChartTitle"),
    injector: t("monitor.plex.injectorChartTitle"),
    brain: t("monitor.plex.brainChartTitle"),
  };
  const optionByMode: Record<PlexSpChartMode, echarts.EChartsOption> = {
    plex: plexChartOption,
    extractor: extractorChartOption,
    injector: injectorChartOption,
    brain: brainChartOption,
  };
  return (
    <RhineChartStage
      title={titleByMode[chartMode]}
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
            {t("monitor.plex.plexDailyKline")}
          </RhineButton>
          <RhineButton
            size="compact"
            variant={chartMode === "extractor" ? "primary" : "default"}
            onClick={() => setChartMode("extractor")}
          >
            {t("monitor.plex.extractorDailyKline")}
          </RhineButton>
          <RhineButton
            size="compact"
            variant={chartMode === "injector" ? "primary" : "default"}
            onClick={() => setChartMode("injector")}
          >
            {t("monitor.plex.injectorDailyKline")}
          </RhineButton>
          <RhineButton
            size="compact"
            variant={chartMode === "brain" ? "primary" : "default"}
            onClick={() => setChartMode("brain")}
          >
            {t("monitor.plex.spFarmCurve")}
          </RhineButton>

          {chartMode === "brain" && (
            <>
              <span className="h-4 w-[1px] bg-[var(--border)] mx-0.5" />
              {(
                [
                  { key: "tube", labelKey: "monitor.plex.singleTubeNet" },
                  { key: "monthly_gross", labelKey: "monitor.plex.monthlyGross" },
                  { key: "monthly_net", labelKey: "monitor.plex.monthlyNet" },
                ] as const
              ).map((m) => (
                <RhineButton
                  key={m.key}
                  size="compact"
                  variant={brainMode === m.key ? "primary" : "default"}
                  onClick={() => setBrainMode(m.key)}
                >
                  {t(m.labelKey)}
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
                      {t("monitor.plex.accountButton", { n })}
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
                {t(opt.labelKey)}
              </RhineButton>
            ))}
          </div>
        </div>

        <div className="flex-1 min-h-0">
          <RhineEChart option={optionByMode[chartMode]} height="100%" />
        </div>
      </div>
    </RhineChartStage>
  );
};
