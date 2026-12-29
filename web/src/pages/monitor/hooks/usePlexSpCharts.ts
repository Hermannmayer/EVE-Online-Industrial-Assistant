/** PLEX 与 SP 面板的图表状态与 option 计算逻辑。 */

import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import type * as echarts from "echarts";
import type { PlexResponse, PlexSpChartMode } from "../types/plexSp";
import {
  buildBrainChartOption,
  buildExtractorChartOption,
  buildInjectorChartOption,
  buildPlexChartOption,
} from "../components/plexSp/plexSpChartOptions";

export function usePlexSpCharts(data: PlexResponse | null) {
  const { t } = useTranslation();
  const [chartMode, setChartMode] = useState<PlexSpChartMode>("plex");
  const [brainMode, setBrainMode] = useState<"tube" | "monthly_gross" | "monthly_net">("monthly_net");
  const [selectedAccounts, setSelectedAccounts] = useState<number[]>([1, 3, 5, 10]);

  const toggleAccountSeries = (n: number) => {
    setSelectedAccounts((prev) => {
      if (prev.includes(n)) {
        return prev.length > 1 ? prev.filter((x) => x !== n) : prev;
      }
      return [...prev, n].sort((a, b) => a - b);
    });
  };

  const plexChartOption = useMemo<echarts.EChartsOption>(
    () => buildPlexChartOption(data, t),
    [data, t]
  );

  const extractorChartOption = useMemo<echarts.EChartsOption>(
    () => buildExtractorChartOption(data, t),
    [data, t]
  );

  const injectorChartOption = useMemo<echarts.EChartsOption>(
    () => buildInjectorChartOption(data, t),
    [data, t]
  );

  const brainChartOption = useMemo<echarts.EChartsOption>(
    () => buildBrainChartOption(data, brainMode, selectedAccounts, t),
    [data, brainMode, selectedAccounts, t]
  );

  return {
    chartMode,
    setChartMode,
    brainMode,
    setBrainMode,
    selectedAccounts,
    toggleAccountSeries,
    plexChartOption,
    extractorChartOption,
    injectorChartOption,
    brainChartOption,
  };
}
