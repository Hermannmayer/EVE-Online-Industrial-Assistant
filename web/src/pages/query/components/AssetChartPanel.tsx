/** 看板中栏，展示资产构成占比条、资产汇总、资产折线图、图例筛选与时间跨度。 */

import React, { useMemo } from "react";
import { useTranslation } from "react-i18next";
import type { EChartsOption } from "echarts";
import { RhineCard } from "../../../components/ui/RhineControls";
import { RhineEChart } from "../../../components/chart/RhineEChart";
import type { NavKey } from "../../../theme/tokens";
import { fmtExact, tokenToCssColor } from "../format";
import type { DashboardRangeKey, DashboardResp } from "../types";

export interface AssetChartPanelProps {
  dashboard: DashboardResp | null;
  rangeKey: DashboardRangeKey;
  hiddenSeries: Record<string, boolean>;
  assetChartOption: EChartsOption;
  onRefresh?: () => void;
  onRangeChange: (key: DashboardRangeKey) => void;
  onToggleSeries: (key: string) => void;
  setNav?: (nav: NavKey) => void;
}

export const AssetChartPanel: React.FC<AssetChartPanelProps> = ({
  dashboard,
  rangeKey,
  hiddenSeries,
  assetChartOption,
  onRangeChange,
  onToggleSeries,
  setNav,
}) => {
  const { t } = useTranslation();
  const summaryRows = dashboard?.asset_summary ?? [];
  const seriesMeta = dashboard?.asset_series_meta ?? [];

  const segments = useMemo(() => {
    const walletRow = summaryRows.find((r) => r.key === "wallet");
    const inventoryRow = summaryRows.find((r) => r.key === "inventory");
    const lineRow = summaryRows.find((r) => r.key === "line_value");
    const walletVal = Math.max(0, Number(walletRow?.latest ?? dashboard?.wallet_balance ?? 0) || 0);
    const sellVal = (dashboard?.sell_orders ?? []).reduce(
      (acc, r) => acc + Math.max(0, (r.price || 0) * (r.volume_remain || 0)),
      0
    );
    const buyVal = (dashboard?.buy_orders ?? []).reduce(
      (acc, r) => acc + Math.max(0, (r.price || 0) * (r.volume_remain || 0)),
      0
    );
    const inventoryVal = Math.max(0, Number(inventoryRow?.latest ?? 0) || 0);
    const lineVal = Math.max(0, Number(lineRow?.latest ?? 0) || 0);

    const items = [
      { key: "wallet", label: t("query.asset.segWallet"), value: walletVal, color: "var(--accent-yellow)" },
      { key: "sell", label: t("query.asset.segSell"), value: sellVal, color: "var(--accent-red)" },
      { key: "buy", label: t("query.asset.segBuy"), value: buyVal, color: "var(--accent-green)" },
      { key: "inventory", label: t("query.asset.segInventory"), value: inventoryVal, color: "var(--accent-orange)" },
      { key: "line_value", label: t("query.asset.segLines"), value: lineVal, color: "var(--accent-cyan)" },
    ];
    const total = items.reduce((acc, s) => acc + s.value, 0);
    return {
      total,
      items: items.map((s) => ({
        ...s,
        pct: total > 0 ? (s.value / total) * 100 : 0,
      })),
    };
  }, [dashboard, summaryRows]);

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
        </div>

        {segments.total > 0 && (
          <div className="shrink-0 space-y-1">
            <div className="h-[10px] w-full rounded-[2px] overflow-hidden bg-[var(--bg-hover)]/50 flex gap-[1px]">
              {segments.items.map((seg) => {
                if (seg.value <= 0) return null;
                const isInventory = seg.key === "inventory";
                const tip = `${seg.label}：${fmtExact(seg.value)} ISK（${seg.pct.toFixed(1)}%）${
                  isInventory && setNav ? t("query.asset.clickToStorage") : ""
                }`;
                return (
                  <div
                    key={seg.key}
                    title={tip}
                    onClick={isInventory && setNav ? () => setNav("storage") : undefined}
                    style={{
                      width: `${seg.pct}%`,
                      background: seg.color,
                    }}
                    className={`h-full transition-opacity hover:opacity-85 ${
                      isInventory && setNav ? "cursor-pointer" : ""
                    }`}
                  />
                );
              })}
            </div>
            <div className="flex flex-wrap items-center gap-x-2.5 gap-y-0.5 text-[10px] text-[var(--text-secondary)] tabular-nums">
              {segments.items.map((seg) => {
                const isInventory = seg.key === "inventory";
                const tip = `${seg.label}：${fmtExact(seg.value)} ISK（${seg.pct.toFixed(1)}%）${
                  isInventory && setNav ? t("query.asset.clickToStorage") : ""
                }`;
                if (isInventory && setNav) {
                  return (
                    <button
                      key={seg.key}
                      type="button"
                      onClick={() => setNav("storage")}
                      title={tip}
                      className="inline-flex items-center gap-1 cursor-pointer hover:text-[var(--text-bright)] hover:underline"
                    >
                      <span
                        className="w-1.5 h-1.5 rounded-full shrink-0"
                        style={{ background: seg.color }}
                      />
                      <span>{seg.label}</span>
                      <span>{seg.pct.toFixed(1)}%</span>
                    </button>
                  );
                }
                return (
                  <span key={seg.key} title={tip} className="inline-flex items-center gap-1">
                    <span
                      className="w-1.5 h-1.5 rounded-full shrink-0"
                      style={{ background: seg.color }}
                    />
                    <span>{seg.label}</span>
                    <span>{seg.pct.toFixed(1)}%</span>
                  </span>
                );
              })}
            </div>
          </div>
        )}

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
