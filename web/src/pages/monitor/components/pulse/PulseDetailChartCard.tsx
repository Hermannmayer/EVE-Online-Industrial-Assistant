/** 市场脉搏单品详情抽屉的价格走势卡片。 */

import React from "react";
import { useTranslation } from "react-i18next";
import type * as echarts from "echarts";
import { fmtIsk } from "../../../../lib/api";
import { RhineButton, RhineCard } from "../../../../components/ui/RhineControls";
import { RhineEChart } from "../../../../components/chart/RhineEChart";
import type { AnchorLine, ItemDetailPayload } from "../../types/pulse";

export const PulseDetailChartCard: React.FC<{
  chartType: "band" | "candle";
  days: number;
  fullscreen: boolean;
  loading: boolean;
  data: ItemDetailPayload | null;
  chartOption: echarts.EChartsOption;
  effectiveRefs: AnchorLine[];
  onSelectChartType: (chartType: "band" | "candle") => void;
  onSelectDays: (days: number) => void;
}> = ({
  chartType,
  days,
  fullscreen,
  loading,
  data,
  chartOption,
  effectiveRefs,
  onSelectChartType,
  onSelectDays,
}) => {
  const { t } = useTranslation();
  return (
  <RhineCard
    title={t("monitor.pulse.priceTrendTitle")}
    extra={
      <div className="flex items-center gap-1">
        <RhineButton
          size="compact"
          variant={chartType === "band" ? "primary" : "default"}
          onClick={() => onSelectChartType("band")}
        >
          {t("monitor.pulse.priceBand")}
        </RhineButton>
        <RhineButton
          size="compact"
          variant={chartType === "candle" ? "primary" : "default"}
          onClick={() => onSelectChartType("candle")}
        >
          {t("monitor.common.kline")}
        </RhineButton>
        {([30, 90, 180, 365] as const).map((d) => (
          <RhineButton
            key={d}
            size="compact"
            variant={days === d ? "primary" : "default"}
            onClick={() => onSelectDays(d)}
          >
              {t("monitor.common.daysShort", { days: d })}
          </RhineButton>
        ))}
      </div>
    }
  >
    <div className="p-2 flex flex-col gap-1.5">
      <div style={{ height: fullscreen ? 420 : 240 }}>
        {loading && !data ? (
          <div className="h-full flex items-center justify-center text-[var(--text-secondary)]">
            {t("monitor.pulse.loadingPriceTrend")}
          </div>
        ) : (data?.price_band?.length || 0) === 0 ? (
          <div className="h-full flex items-center justify-center text-[var(--text-secondary)]">
            {t("monitor.pulse.noTradeHistory")}
          </div>
        ) : (
          <RhineEChart option={chartOption} height="100%" />
        )}
      </div>

      {effectiveRefs.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5">
          {effectiveRefs.map((r, idx) => (
            <span
              key={`${r.kind || r.label}-${idx}`}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded-[2px] border bg-[var(--bg-surface-light)] tabular-nums"
              style={{ borderColor: r.color || "var(--border)", fontSize: "var(--fs-xs)" }}
            >
              <span
                className="inline-block w-2 h-0.5"
                style={{ backgroundColor: r.color || "var(--accent-cyan)" }}
              />
              <span className="text-[var(--text-primary)] font-medium">{r.label}</span>
              <span className="text-[var(--text-secondary)]">{fmtIsk(r.value, 2)} ISK</span>
            </span>
          ))}
        </div>
      )}
    </div>
  </RhineCard>
  );
};
