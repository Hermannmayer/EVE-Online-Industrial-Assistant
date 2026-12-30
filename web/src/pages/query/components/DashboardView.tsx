/** 看板视图，组合顶部经营 KPI 概览条与产线详情、资产折线图、挂单列表三栏。 */

import React, { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet } from "../../../lib/api";
import { fetchCached, STALE_TIME } from "../../../lib/queryClient";
import { RhineSplitView } from "../../../components/ui/RhineControls";
import { OnboardingChecklistCard } from "../../../components/onboarding/OnboardingChecklistCard";
import { useShellStore } from "../../../stores/useShellStore";
import type { NavKey } from "../../../theme/tokens";
import { formatAxisMoney } from "../format";
import { AssetChartPanel, type AssetChartPanelProps } from "./AssetChartPanel";
import { OccupancyPanel, type OccupancyPanelProps } from "./OccupancyPanel";
import { OpenOrdersPanel, type OpenOrdersPanelProps } from "./OpenOrdersPanel";

interface DashboardViewProps {
  occupancy: OccupancyPanelProps;
  assetChart: AssetChartPanelProps;
  openOrders: OpenOrdersPanelProps;
  setNav: (nav: NavKey) => void;
}

export const DashboardView: React.FC<DashboardViewProps> = ({
  occupancy,
  assetChart,
  openOrders,
  setNav,
}) => {
  const { t } = useTranslation();
  const aiAlertBadge = useShellStore((s) => s.aiAlertBadge);
  const openOrdersWrapRef = useRef<HTMLDivElement | null>(null);
  const highlightTimerRef = useRef<number | null>(null);
  const [ordersHighlighted, setOrdersHighlighted] = useState(false);

  const dashboard = assetChart.dashboard ?? occupancy.dashboard ?? openOrders.dashboard;

  useEffect(() => {
    return () => {
      if (highlightTimerRef.current !== null) {
        window.clearTimeout(highlightTimerRef.current);
      }
    };
  }, []);

  const kpi = useMemo(() => {
    const summaryRows = dashboard?.asset_summary ?? [];
    const totalRow = summaryRows.find((r) => r.key === "total") ?? summaryRows[0];
    const totalText = totalRow?.value_text
      ? totalRow.latest !== null && totalRow.latest !== undefined
        ? `${formatAxisMoney(totalRow.latest)} ISK`
        : totalRow.value_text
      : "—";
    const totalDeltaText = totalRow?.delta_text && totalRow.delta_text !== "—" ? totalRow.delta_text : t("query.occupancy.kpiNoBaseline");
    const totalDeltaClass =
      !totalRow || totalRow.delta_text === "—"
        ? "text-[var(--text-secondary)]"
        : totalRow.delta_pos
        ? "text-[var(--accent-green)]"
        : "text-[var(--accent-red)]";

    let mfgActive = 0;
    let mfgMax = 0;
    let resActive = 0;
    let resMax = 0;
    let reaActive = 0;
    let reaMax = 0;
    let readyN = 0;
    const byLine = (dashboard?.occupancy as { by_line?: Record<string, { active?: number; max?: number; ready?: number; free?: number }> } | undefined)?.by_line;
    if (byLine && (byLine.manufacturing || byLine.research || byLine.reaction)) {
      mfgActive = byLine.manufacturing?.active || 0;
      mfgMax = byLine.manufacturing?.max || 0;
      resActive = byLine.research?.active || 0;
      resMax = byLine.research?.max || 0;
      reaActive = byLine.reaction?.active || 0;
      reaMax = byLine.reaction?.max || 0;
      readyN = (byLine.manufacturing?.ready || 0) + (byLine.research?.ready || 0) + (byLine.reaction?.ready || 0);
    } else {
      for (const block of dashboard?.occupancy?.by_char ?? []) {
        for (const line of block.lines ?? []) {
          const k = line.key || line.line;
          if (k === "research") {
            resActive += line.active || 0;
            resMax += line.max || 0;
          } else if (k === "reaction") {
            reaActive += line.active || 0;
            reaMax += line.max || 0;
          } else {
            mfgActive += line.active || 0;
            mfgMax += line.max || 0;
          }
          readyN += line.readyN || 0;
        }
      }
    }

    const sellOrders = dashboard?.sell_orders ?? [];
    const buyOrders = dashboard?.buy_orders ?? [];
    const sellTotal = sellOrders.reduce((acc, r) => acc + (r.price || 0) * (r.volume_remain || 0), 0);
    const buyCount = buyOrders.length;

    return {
      totalText,
      totalTitle: totalRow?.value_text ? `${totalRow.value_text} ISK` : undefined,
      totalDeltaText,
      totalDeltaClass,
      mfgActive,
      mfgMax,
      resActive,
      resMax,
      reaActive,
      reaMax,
      readyN,
      sellTotal,
      sellCount: sellOrders.length,
      buyCount,
    };
  }, [dashboard]);

  const [hasConfiguredChars, setHasConfiguredChars] = useState(false);
  const [hasConfiguredHangars, setHasConfiguredHangars] = useState(false);

  useEffect(() => {
    let cancelled = false;
    void Promise.allSettled([
      fetchCached(
        ["system", "characters"],
        () => apiGet<{ items?: unknown[]; characters?: unknown[] }>("/api/system/characters"),
        STALE_TIME.CATALOG
      ),
      fetchCached(
        ["system", "hangars"],
        () => apiGet<{ items?: unknown[]; hangars?: unknown[] }>("/api/system/hangars"),
        STALE_TIME.CATALOG
      ),
    ]).then(([charRes, hangarRes]) => {
      if (cancelled) return;
      if (charRes.status === "fulfilled" && charRes.value) {
        const list = Array.isArray(charRes.value)
          ? charRes.value
          : charRes.value.items ?? charRes.value.characters ?? [];
        setHasConfiguredChars(list.length > 0);
      }
      if (hangarRes.status === "fulfilled" && hangarRes.value) {
        const list = Array.isArray(hangarRes.value)
          ? hangarRes.value
          : hangarRes.value.items ?? hangarRes.value.hangars ?? [];
        setHasConfiguredHangars(list.length > 0);
      }
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const handleFocusOpenOrders = () => {
    openOrdersWrapRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    setOrdersHighlighted(true);
    if (highlightTimerRef.current !== null) {
      window.clearTimeout(highlightTimerRef.current);
    }
    highlightTimerRef.current = window.setTimeout(() => {
      setOrdersHighlighted(false);
    }, 1400);
  };

  return (
    <div className="flex flex-col h-full gap-1.5 min-h-0">
      <OnboardingChecklistCard
        hasCharacters={hasConfiguredChars || (dashboard?.occupancy?.by_char?.length ?? 0) > 0}
        hasHangars={hasConfiguredHangars}
        onOpenSyncCenter={() => useShellStore.getState().openDialog("sync-config")}
      />
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-1.5 shrink-0">
        <button
          type="button"
          onClick={() => setNav("storage")}
          title={t("query.occupancy.kpiTotalAssetTitle")}
          className="group flex flex-col justify-between gap-0.5 px-2.5 py-1.5 rounded-[var(--radius-panel)] border border-[var(--border)] bg-[var(--bg-surface)] hover:border-[var(--primary)] hover:bg-[var(--bg-surface-light)] transition-colors text-left cursor-pointer min-w-0"
        >
          <span className="text-[10px] text-[var(--text-secondary)] flex items-center justify-between gap-1">
            <span>{t("query.occupancy.kpiTotalAssetLabel")}</span>
            <span className="opacity-0 group-hover:opacity-100 text-[var(--primary)] transition-opacity">{t("query.occupancy.kpiGoStorage")}</span>
          </span>
          <span
            className="text-[14px] font-semibold font-mono text-[var(--text-bright)] tabular-nums truncate"
            title={kpi.totalTitle}
          >
            {kpi.totalText}
          </span>
          <span className={`text-[10px] tabular-nums truncate ${kpi.totalDeltaClass}`} title={kpi.totalDeltaText}>
            {kpi.totalDeltaText}
          </span>
        </button>

        <button
          type="button"
          onClick={() => setNav("industry")}
          title={t("query.occupancy.kpiIndustryTitle")}
          className="group flex flex-col justify-between gap-0.5 px-2.5 py-1.5 rounded-[var(--radius-panel)] border border-[var(--border)] bg-[var(--bg-surface)] hover:border-[var(--accent-orange)] hover:bg-[var(--bg-surface-light)] transition-colors text-left cursor-pointer min-w-0"
        >
          <span className="text-[10px] text-[var(--text-secondary)] flex items-center justify-between gap-1">
            <span>{t("query.occupancy.kpiIndustryLabel")}</span>
            <span className="opacity-0 group-hover:opacity-100 text-[var(--accent-orange)] transition-opacity">{t("query.occupancy.kpiGoIndustry")}</span>
          </span>
          <span className="text-[14px] font-semibold font-mono text-[var(--text-bright)] tabular-nums truncate">
            {t("query.occupancy.kpiMfg", { active: kpi.mfgActive, max: kpi.mfgMax })}
          </span>
          <span className="text-[10px] tabular-nums truncate flex items-center gap-2">
            <span className={kpi.readyN > 0 ? "text-[var(--accent-orange)] font-medium" : "text-[var(--text-secondary)]"}>
              {t("query.occupancy.kpiReady", { count: kpi.readyN })}
            </span>
            <span className="text-[var(--text-secondary)]">
              {t("query.occupancy.kpiResRea", {
                resActive: kpi.resActive,
                resMax: kpi.resMax,
                reaActive: kpi.reaActive,
                reaMax: kpi.reaMax,
              })}
            </span>
          </span>
        </button>

        <button
          type="button"
          onClick={handleFocusOpenOrders}
          title={t("query.occupancy.kpiOrdersTitle")}
          className="group flex flex-col justify-between gap-0.5 px-2.5 py-1.5 rounded-[var(--radius-panel)] border border-[var(--border)] bg-[var(--bg-surface)] hover:border-[var(--accent-green)] hover:bg-[var(--bg-surface-light)] transition-colors text-left cursor-pointer min-w-0"
        >
          <span className="text-[10px] text-[var(--text-secondary)] flex items-center justify-between gap-1">
            <span>{t("query.occupancy.kpiOrdersLabel")}</span>
            <span className="opacity-0 group-hover:opacity-100 text-[var(--accent-green)] transition-opacity">{t("query.occupancy.kpiFocusOrders")}</span>
          </span>
          <span className="text-[14px] font-semibold font-mono text-[var(--text-bright)] tabular-nums truncate">
            {formatAxisMoney(kpi.sellTotal)} ISK
          </span>
          <span className="text-[10px] text-[var(--text-secondary)] tabular-nums truncate">
            {t("query.occupancy.kpiOrdersCount", { sell: kpi.sellCount, buy: kpi.buyCount })}
          </span>
        </button>

        <button
          type="button"
          onClick={() => setNav("watchlist")}
          title={t("query.occupancy.kpiAlertsTitle")}
          className="group flex flex-col justify-between gap-0.5 px-2.5 py-1.5 rounded-[var(--radius-panel)] border border-[var(--border)] bg-[var(--bg-surface)] hover:border-[var(--accent-cyan)] hover:bg-[var(--bg-surface-light)] transition-colors text-left cursor-pointer min-w-0"
        >
          <span className="text-[10px] text-[var(--text-secondary)] flex items-center justify-between gap-1">
            <span>{t("query.occupancy.kpiAlertsLabel")}</span>
            <span className="opacity-0 group-hover:opacity-100 text-[var(--accent-cyan)] transition-opacity">{t("query.occupancy.kpiGoMonitor")}</span>
          </span>
          <span
            className={`text-[14px] font-semibold font-mono tabular-nums truncate ${
              aiAlertBadge > 0 ? "text-[var(--accent-orange)]" : "text-[var(--text-bright)]"
            }`}
          >
            {t("query.occupancy.kpiAlertsActive", { count: aiAlertBadge })}
          </span>
          <span className="text-[10px] text-[var(--text-secondary)] truncate">
            {aiAlertBadge > 0 ? t("query.occupancy.kpiAlertsHasPending") : t("query.occupancy.kpiAlertsNone")}
          </span>
        </button>
      </div>

      <div className="flex-1 min-h-0">
        <RhineSplitView
          direction="horizontal"
          initialRatio={0.22}
          persistKey="query_dashboard.left"
          minFirstPx={190}
          first={<OccupancyPanel {...occupancy} setNav={occupancy.setNav ?? setNav} />}
          second={
            <RhineSplitView
              direction="horizontal"
              initialRatio={0.59}
              persistKey="query_dashboard.right"
              first={<AssetChartPanel {...assetChart} setNav={assetChart.setNav ?? setNav} />}
              second={
                <div
                  ref={openOrdersWrapRef}
                  className={`h-full rounded-[2px] transition-shadow duration-300 ${
                    ordersHighlighted
                      ? "ring-2 ring-[var(--primary)] ring-inset"
                      : ""
                  }`}
                >
                  <OpenOrdersPanel {...openOrders} />
                </div>
              }
            />
          }
        />
      </div>
    </div>
  );
};
