/** 工业制造页顶部指挥带：标题/视图切换、核心入口、清单入口与排程 / 一键最优动作。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { openToolWindow } from "../../../lib/desktop";
import { RhineButton, RhineTabs } from "../../../components/ui/RhineControls";
import { RhineIcon } from "../../../components/ui/RhineIcon";
import type { BpAuditSummary, BpReuseStrategy, IndustryView, SlotSummary } from "../types";

export interface IndustryPageHeaderProps {
  view: IndustryView;
  onViewChange: (view: IndustryView) => void;
  plansLength: number;
  totalPlans: number;
  bpAuditSummary: BpAuditSummary;
  slotSummary: SlotSummary;
  onOpenBlueprintList: () => void;
  onOpenBpAuditAll: () => void;
  onOpenMaterialsSummary: () => void;
  onOpenCoverage: () => void;
  onOpenOutputsSummary: () => void;
  onOpenCharUsage: () => void;
  esiReconcileOpen?: boolean;
  onToggleEsiReconcile?: () => void;
  esiDiffCount?: number;
  esiReadyCount?: number;
  openStrategyDialog: () => void;
  minBuyNetPct: number;
  minBuyNetIsk: number;
  minMakeSavePct: number;
  minMakeSaveIsk: number;
  targetChildHours: number;
  bpReuseStrategy: BpReuseStrategy;
  onOpenMassParallel: () => void;
  optimizingAll: boolean;
  onOptimizeAll: () => void;
}

export const IndustryPageHeader: React.FC<IndustryPageHeaderProps> = ({
  view,
  onViewChange,
  plansLength,
  totalPlans,
  bpAuditSummary,
  slotSummary,
  onOpenBlueprintList,
  onOpenBpAuditAll,
  onOpenMaterialsSummary,
  onOpenCoverage,
  onOpenOutputsSummary,
  onOpenCharUsage,
  esiReconcileOpen,
  onToggleEsiReconcile,
  esiDiffCount = 0,
  esiReadyCount = 0,
  openStrategyDialog,
  minBuyNetPct,
  minBuyNetIsk,
  minMakeSavePct,
  minMakeSaveIsk,
  targetChildHours,
  bpReuseStrategy,
  onOpenMassParallel,
  optimizingAll,
  onOptimizeAll,
}) => {
  const { t } = useTranslation();
  const navTabs: { key: IndustryView; label: string; icon: string }[] = [
    { key: "data", label: t("industry.header.viewData"), icon: "table" },
    { key: "gantt", label: t("industry.header.viewGantt"), icon: "chart-bar" },
    { key: "startable", label: t("industry.header.viewStartable"), icon: "play" },
    { key: "manufacturable", label: t("industry.header.viewManufacturable"), icon: "wrench" },
  ];
  return (
    <>
      {/* L1 标题与核心动作栏 */}
      <div className="flex flex-wrap items-center justify-between px-3 py-1.5 min-h-11 h-auto shrink-0 gap-x-3 gap-y-1.5 border-b border-[var(--border)]/60">
        <div className="flex items-center gap-3 min-w-0">
          <h1 className="text-[16px] font-bold text-[var(--text-bright)] shrink-0">{t("industry.header.title")}</h1>
          <span className="text-[11px] text-[var(--text-secondary)] shrink-0 tabular-nums">
            {plansLength === totalPlans
              ? t("industry.header.planCount", { count: totalPlans })
              : `${plansLength}/${totalPlans}`}
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-2 shrink-0 pl-3 border-l border-[var(--border)]/60">
          <RhineButton size="compact" variant="ghost" onClick={openStrategyDialog} title={t("industry.header.strategyTip")}>
            {t("industry.header.strategy")}
          </RhineButton>
          <RhineButton
            size="compact"
            icon="clipboard-text"
            onClick={() =>
              void openToolWindow("procurement", "/window/procurement", t("industry.header.procurementWindowTitle"), 720, 820, true)
            }
            title={t("industry.header.procurement")}
          >
            {t("industry.header.procurement")}
          </RhineButton>
          <RhineButton
            size="compact"
            icon="play"
            onClick={() =>
              void openToolWindow("launcher", "/window/launcher", t("industry.header.launcherWindowTitle"), 680, 760, true)
            }
            title={t("industry.header.launcher")}
          >
            {t("industry.header.launcher")}
          </RhineButton>
        </div>
      </div>

      {/* 通栏等宽主视图页签 */}
      <RhineTabs
        variant="page"
        ariaLabel={t("industry.header.title")}
        value={view}
        onChange={onViewChange}
        items={navTabs.map((tab) => ({
          key: tab.key,
          label: tab.label,
          icon: tab.icon,
          title: tab.label,
        }))}
      />

      {/* L2 盘点核对 & 一键排程带（在全物品制造视图下折叠） */}
      {view !== "manufacturable" && (
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1.5 px-3 py-1.5 shrink-0 bg-[var(--bg-surface)] border-b border-[var(--border)]/70">
        <div className="flex items-center gap-1.5 flex-wrap">
          <div className="inline-flex items-center">
            <RhineButton
              size="compact"
              onClick={onOpenBlueprintList}
              title={t("industry.header.blueprintListTip")}
              className={
                bpAuditSummary.short_count > 0 ? "rounded-r-none border-r-0" : ""
              }
            >
              {t("industry.header.blueprintList")}
            </RhineButton>
            {bpAuditSummary.short_count > 0 && (
              <RhineButton
                size="compact"
                onClick={onOpenBpAuditAll}
                title={t("industry.header.bpAuditTip")}
                className="rounded-l-none border-[var(--accent-red)]/60 text-[var(--accent-red)] bg-[var(--accent-red)]/10 hover:bg-[var(--accent-red)]/20"
              >
                {t("industry.header.bpAuditShort", { count: bpAuditSummary.short_count })}
              </RhineButton>
            )}
          </div>
          <RhineButton
            size="compact"
            onClick={onOpenMaterialsSummary}
            title={t("industry.header.materialsSummary")}
          >
            {t("industry.header.materialsSummary")}
          </RhineButton>
          <RhineButton
            size="compact"
            onClick={onOpenCoverage}
            title={t("industry.header.coverage")}
          >
            {t("industry.header.coverage")}
          </RhineButton>
          <RhineButton
            size="compact"
            onClick={onOpenOutputsSummary}
            title={t("industry.header.outputsSummary")}
          >
            {t("industry.header.outputsSummary")}
          </RhineButton>
          <RhineButton
            size="compact"
            onClick={onOpenCharUsage}
            title={t("industry.header.charUsageTip")}
            className={
              slotSummary.overloaded > 0
                ? "border-[var(--accent-red)]/60 text-[var(--accent-red)] bg-[var(--accent-red)]/10"
                : ""
            }
          >
            {slotSummary.overloaded > 0
              ? t("industry.header.slotsOverloaded", {
                  planned: slotSummary.planned,
                  total: slotSummary.total,
                  overloaded: slotSummary.overloaded,
                })
              : t("industry.header.slots", { planned: slotSummary.planned, total: slotSummary.total })}
          </RhineButton>
          {onToggleEsiReconcile && (
            <RhineButton
              size="compact"
              variant={esiReconcileOpen ? "primary" : "default"}
              onClick={onToggleEsiReconcile}
              title={t("industry.esiReconcile.toggleTip")}
              className={
                !esiReconcileOpen && esiDiffCount > 0
                  ? "border-[var(--accent-red)]/60 text-[var(--accent-red)] bg-[var(--accent-red)]/10"
                  : !esiReconcileOpen && esiReadyCount > 0
                  ? "border-[var(--accent-orange)]/60 text-[var(--accent-orange)] bg-[var(--accent-orange)]/10"
                  : ""
              }
            >
              {esiDiffCount > 0
                ? t("industry.esiReconcile.toggleDiff", { count: esiDiffCount })
                : esiReadyCount > 0
                ? t("industry.esiReconcile.toggleReady", { count: esiReadyCount })
                : t("industry.esiReconcile.toggleDefault")}
            </RhineButton>
          )}
        </div>

        <div className="flex items-center gap-1.5 flex-wrap">
          <button
            type="button"
            onClick={openStrategyDialog}
            title={t("industry.header.thresholdTip")}
            className="inline-flex items-center gap-1.5 h-7 px-2 text-[11px] rounded-[var(--radius-control)] border border-[var(--border)] bg-[var(--bg-surface-light)]/60 text-[var(--text-secondary)] hover:text-[var(--text-bright)] hover:border-[var(--primary)] cursor-pointer tabular-nums transition-colors"
          >
            <RhineIcon name="gear-six" size={12} className="shrink-0" />
            <span>
            {[
              t("industry.header.thresholdBuy", {
                pct: minBuyNetPct,
                isk: Math.round((minBuyNetIsk / 1_000_000) * 10) / 10,
              }),
              t("industry.header.thresholdMake", {
                pct: minMakeSavePct,
                isk: Math.round((minMakeSaveIsk / 1_000_000) * 10) / 10,
              }),
              targetChildHours > 0
                ? targetChildHours >= 24
                  ? t("industry.header.targetDays", { days: targetChildHours / 24 })
                  : t("industry.header.targetHours", { hours: targetChildHours })
                : t("industry.header.noSplit"),
              bpReuseStrategy === "slot_saver"
                ? t("industry.header.bpReuseShort.slotSaver")
                : bpReuseStrategy === "speed"
                ? t("industry.header.bpReuseShort.speed")
                : t("industry.header.bpReuseShort.clearScraps"),
            ].join(" · ")}
            </span>
          </button>
          <RhineButton
            size="compact"
            title={t("industry.header.massParallelTip")}
            onClick={onOpenMassParallel}
          >
            {t("industry.header.massParallel")}
          </RhineButton>
          <RhineButton
            size="compact"
            variant="primary"
            disabled={optimizingAll}
            title={t("industry.header.optimizeAllTip")}
            onClick={onOptimizeAll}
          >
            {optimizingAll ? t("industry.header.optimizing") : t("industry.header.optimizeAll")}
          </RhineButton>
        </div>
      </div>
      )}
    </>
  );
};
