/** 右侧 5 合 1 单计划决策工作台（三方案对比、分级买/卖单决策树、缺料采购、参数与蓝图快捷编辑）。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { InlineBlueprintTray, InlineScheduleStrip } from "./InlinePlanControls";
import { WorkbenchDecisionTab } from "./components/WorkbenchDecisionTab";
import { WorkbenchDecisionTree } from "./components/WorkbenchDecisionTree";
import { WorkbenchHeader } from "./components/WorkbenchHeader";
import { WorkbenchParamsTab } from "./components/WorkbenchParamsTab";
import { WorkbenchProcurementTab } from "./components/WorkbenchProcurementTab";
import { WorkbenchTabsBar } from "./components/WorkbenchTabsBar";
import { usePlanWorkbench } from "./hooks/usePlanWorkbench";
import type { PlanWorkbenchDrawerProps } from "./types";

export type { WorkbenchPlanSummary } from "./types";

export const PlanWorkbenchDrawer: React.FC<PlanWorkbenchDrawerProps> = ({
  plan,
  matPriceType,
  onChangeMatPriceType,
  onClose,
  onRefreshPlans,
  onPatchPlan,
  onStartPlan,
  onRevertPlan,
  onCompletePlan,
  onOpenCostWindow,
  onOpenResearchWindow,
  autoExpandBpSeq,
  onCreatePrereq,
}) => {
  const { t } = useTranslation();
  const wb = usePlanWorkbench({
    plan,
    matPriceType,
    onRefreshPlans,
    onPatchPlan,
    onStartPlan,
    onRevertPlan,
    onCompletePlan,
    autoExpandBpSeq,
  });

  if (!plan) {
    return (
      <aside className="w-full h-full bg-[var(--bg-surface)] flex flex-col items-center justify-center p-6 text-center text-[12px] text-[var(--text-secondary)]">
        <div className="mb-1 text-[var(--text-primary)] font-medium">{t("industry.workbench.title")}</div>
        <div>{t("industry.workbench.empty")}</div>
      </aside>
    );
  }

  return (
    <aside className="w-full h-full bg-[var(--bg-surface)] flex flex-col overflow-hidden">
      <WorkbenchHeader
        plan={plan}
        data={wb.data}
        isChild={wb.isChild}
        expandedInline={wb.expandedInline}
        onToggleInline={wb.toggleInline}
        onStart={() => wb.handleStartPlan(plan.id)}
        onRevert={() => wb.handleRevertPlan(plan.id)}
        onComplete={() => onCompletePlan(plan.id)}
        onAskAi={wb.handleAskAi}
        onClose={onClose}
      />

      {/* Tab 与价格模式 */}
      {wb.expandedInline?.planId === plan.id && wb.expandedInline.kind === "schedule" && (
        <InlineScheduleStrip
          planId={plan.id}
          currentParallels={plan.parallels ?? 1}
          currentRuns={plan.runs ?? 1}
          currentCalcSec={wb.data?.root_calculated_time ?? 0}
          isMother={!wb.isChild}
          onApplied={(msg) => {
            wb.pushToast(t("industry.workbench.scheduleUpdated"), msg, "success");
            onRefreshPlans();
            void wb.loadTree(true);
          }}
          onError={(msg) => wb.pushToast(t("industry.tree.scheduleFailed"), msg, "error")}
          onClose={() => wb.setExpandedInline(null)}
        />
      )}
      {wb.expandedInline?.planId === plan.id && wb.expandedInline.kind === "bp" && (
        <InlineBlueprintTray
          planId={plan.id}
          onSaved={(msg) => {
            wb.pushToast(t("industry.tree.bpUpdated"), msg, "success");
            onRefreshPlans();
            void wb.loadTree(true);
          }}
          onError={(msg) => wb.pushToast(t("industry.tree.bpFailed"), msg, "error")}
          onClose={() => wb.setExpandedInline(null)}
          onCreatePrereq={onCreatePrereq}
        />
      )}
      <WorkbenchTabsBar
        tab={wb.tab}
        onTabChange={wb.setTab}
        minSavePct={wb.minSavePct}
        onMinSavePctChange={wb.handleChangeMinSavePct}
        priceMode={wb.priceMode}
        onPriceModeChange={onChangeMatPriceType}
      />

      {/* 内容区 */}
      <div className="flex-1 min-h-0 overflow-auto relative">
        {wb.loading && !wb.data ? (
          <div className="py-12 text-center text-[12px] text-[var(--text-secondary)]">{t("industry.workbench.loading")}</div>
        ) : wb.tab === "decision" ? (
          <WorkbenchDecisionTab
            data={wb.data}
            scOut={wb.scOut}
            scCur={wb.scCur}
            scOpt={wb.scOpt}
            isChild={wb.isChild}
            isDirty={wb.isDirty}
            draftMakeIds={wb.draftMakeIds}
            applying={wb.applying}
            onApplyDecision={(ids, isManual) => void wb.handleApplyDecision(ids, isManual)}
            onResetDraft={() => wb.setDraftMakeIds(new Set(wb.data?.existing_make_ids || []))}
          >
            {wb.data ? (
              <WorkbenchDecisionTree
                tree={wb.data.tree}
                minSavePct={wb.minSavePct}
                draftMakeIds={wb.draftMakeIds}
                collapsedIds={wb.collapsedIds}
                expandedInline={wb.expandedInline}
                isChild={wb.isChild}
                onToggleOrderType={wb.handleToggleOrderType}
                onToggleDraftMake={wb.toggleDraftMake}
                onToggleCollapse={wb.toggleCollapseNode}
                onToggleInline={wb.toggleInline}
                onCloseInline={() => wb.setExpandedInline(null)}
                onCompletePlan={onCompletePlan}
                onStartPlan={wb.handleStartPlan}
                loadTree={wb.loadTree}
                onRefreshPlans={onRefreshPlans}
                pushToast={wb.pushToast}
              />
            ) : null}
          </WorkbenchDecisionTab>
        ) : wb.tab === "procurement" ? (
          <WorkbenchProcurementTab
            data={wb.data}
            showBuyGroup={wb.showBuyGroup}
            showSellGroup={wb.showSellGroup}
            onToggleBuyGroup={() => wb.setShowBuyGroup((v) => !v)}
            onToggleSellGroup={() => wb.setShowSellGroup((v) => !v)}
            onCopyLeafList={(items, label) => void wb.copyLeafList(items, label)}
            onToggleOrderType={wb.handleToggleOrderType}
          />
        ) : (
          <WorkbenchParamsTab
            plan={plan}
            isChild={wb.isChild}
            runsDraft={wb.runsDraft}
            onRunsDraftChange={wb.setRunsDraft}
            parallelsDraft={wb.parallelsDraft}
            onParallelsDraftChange={wb.setParallelsDraft}
            charDraft={wb.charDraft}
            onCharDraftChange={wb.setCharDraft}
            facilityDraft={wb.facilityDraft}
            onFacilityDraftChange={wb.setFacilityDraft}
            notesDraft={wb.notesDraft}
            onNotesDraftChange={wb.setNotesDraft}
            savingParams={wb.savingParams}
            onSave={() => void wb.handleSaveParams()}
            onOpenCostWindow={onOpenCostWindow}
            onOpenResearchWindow={onOpenResearchWindow}
          />
        )}
      </div>
    </aside>
  );
};
