/** 关注列表面板右侧的单品 K 线图表容器。 */

import React from "react";
import { useTranslation } from "react-i18next";
import type * as echarts from "echarts";
import { RhineButton } from "../../../../components/ui/RhineControls";
import { RhineChartStage, RhineEChart } from "../../../../components/chart/RhineEChart";
import { fmtIsk } from "../../../../lib/api";
import type { FullscreenChart, WatchDetailPayload } from "../../types/watchlist";

export interface WatchlistKlineCardProps {
  detail: WatchDetailPayload | null;
  detailLoading: boolean;
  klineDays: number;
  fullscreenChart: FullscreenChart | null;
  klineOption: echarts.EChartsOption;
  onKlineDaysChange: (days: number) => void;
  onFullscreenChange: (value: FullscreenChart | null) => void;
}

export const WatchlistKlineCard: React.FC<WatchlistKlineCardProps> = ({
  detail,
  detailLoading,
  klineDays,
  fullscreenChart,
  klineOption,
  onKlineDaysChange,
  onFullscreenChange,
}) => {
  const { t } = useTranslation();
  return (
  <RhineChartStage
    title={t("monitor.watchlist.kline.title")}
    note={detail?.source ? t("monitor.watchlist.kline.source", { source: detail.source }) : ""}
    initialHeight={260}
    minHeight={180}
    persistKey="watchlist_kline"
    expanded={fullscreenChart === "kline"}
    onExpandedChange={(exp) => onFullscreenChange(exp ? "kline" : null)}
    extra={
      <div className="flex items-center gap-1">
        {([30, 90, 180] as const).map((d) => (
          <RhineButton
            key={d}
            size="compact"
            variant={klineDays === d ? "primary" : "default"}
            onClick={() => onKlineDaysChange(d)}
          >
              {t("monitor.common.daysShort", { days: d })}
          </RhineButton>
        ))}
      </div>
    }
  >
    <div className="h-full flex flex-col min-h-0">
      {(detail?.ref_lines?.length || 0) > 0 && (
        <div className="shrink-0 flex flex-wrap items-center gap-1.5 px-2 pt-1">
          {detail?.ref_lines.map((r, i) => (
            <span
              key={`${r.kind || r.label}-${i}`}
              className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-[2px] border bg-[var(--bg-surface-light)] tabular-nums"
              style={{ borderColor: r.color || "var(--border)", fontSize: "var(--fs-xs)" }}
            >
              <span
                className="inline-block w-2 h-0.5"
                style={{ backgroundColor: r.color || "var(--accent-cyan)" }}
              />
              <span>{r.label}</span>
              <span className="text-[var(--text-secondary)]">{fmtIsk(r.value, 2)}</span>
            </span>
          ))}
        </div>
      )}
      <div className="flex-1 min-h-0">
        {detailLoading && !detail ? (
          <div className="h-full flex items-center justify-center text-[var(--text-secondary)]">
            {t("monitor.watchlist.kline.loading")}
          </div>
        ) : (detail?.candles?.length || 0) === 0 ? (
          <div className="h-full flex items-center justify-center text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-base)" }}>
            {t("monitor.watchlist.kline.empty")}
          </div>
        ) : (
          <RhineEChart option={klineOption} height="100%" />
        )}
      </div>
    </div>
  </RhineChartStage>
  );
};
