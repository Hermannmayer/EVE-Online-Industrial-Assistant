/** 工业制造页业务弹窗集合：新增/编辑/下线/核算/研究/蓝图审计/并行/拆解/发明/材料/填充等。 */

import React from "react";
import { useTranslation } from "react-i18next";
import {
  AddPlanDialog,
  BlueprintPickerDialog,
  CharUsageDialog,
  ChildParallelDialog,
  CompletePlansDialog,
  CostBreakdownDialog,
  MaterialCoverageDialog,
  PartialStartDialog,
  PlanEditDialog,
  ResearchCostDialog,
  SummaryTableDialog,
} from "../../../components/dialogs/IndustryDialogs";
import {
  MassParallelDialog,
  DecomposeDialog,
  ResearchCopyInventionDialog,
} from "../../../components/dialogs/AdvancedDialogs";
import {
  InventionOutcomeDialog,
  PlanMaterialsDialog,
  StartableFillDialog,
} from "../../../components/dialogs/ExtendedDialogs";
import { BlueprintAuditDialog } from "../BlueprintAuditDialog";
import type { useIndustryDialogs } from "../hooks/useIndustryDialogs";
import type { StartableItem, ToastFn } from "../types";

export interface IndustryDialogsProps {
  dialogs: ReturnType<typeof useIndustryDialogs>;
  startableItems: StartableItem[];
  pushToast: ToastFn;
  loadPlans: (silent?: boolean) => void;
  loadBlueprintAuditSummary: () => void;
  defaultCoverageHangarId: number | null;
  defaultCoverageHangarName: string | undefined;
  openPlanBlueprintInline: (planId: number) => void;
}

export const IndustryDialogs: React.FC<IndustryDialogsProps> = ({
  dialogs,
  startableItems,
  pushToast,
  loadPlans,
  loadBlueprintAuditSummary,
  defaultCoverageHangarId,
  defaultCoverageHangarName,
  openPlanBlueprintInline,
}) => {
  const { t } = useTranslation();
  const {
    addOpen,
    setAddOpen,
    editingPlan,
    setEditingPlan,
    batchEditingPlans,
    setBatchEditingPlans,
    completeTargets,
    setCompleteTargets,
    costPlanId,
    setCostPlanId,
    summaryKind,
    setSummaryKind,
    charUsageOpen,
    setCharUsageOpen,
    blueprintTarget,
    setBlueprintTarget,
    childParallelTarget,
    setChildParallelTarget,
    childParallelIds,
    setChildParallelIds,
    coverageOpen,
    setCoverageOpen,
    researchCostTarget,
    setResearchCostTarget,
    researchOpen,
    setResearchOpen,
    researchPrefill,
    setResearchPrefill,
    parallelTargets,
    setParallelTargets,
    decomposeTargets,
    setDecomposeTargets,
    inventionOutcomeTarget,
    setInventionOutcomeTarget,
    materialsTarget,
    setMaterialsTarget,
    startableFillOpen,
    setStartableFillOpen,
    partialTarget,
    setPartialTarget,
    bpAuditOpen,
    bpAuditMother,
    setBpAuditOpen,
    setBpAuditMother,
  } = dialogs;

  return (
    <>
      {/* 业务弹窗集合（与子代理 4 约定导出契约） */}
      <AddPlanDialog
        open={addOpen}
        onOpenChange={setAddOpen}
        onCreated={() => {
          pushToast(t("industry.dialogs.planCreated"), t("industry.dialogs.planCreatedMsg"), "success");
          loadPlans();
        }}
        onError={(t, d) => pushToast(t, d, "error")}
      />
      <PlanEditDialog
        open={Boolean(editingPlan)}
        plan={editingPlan}
        batchPlans={batchEditingPlans}
        onOpenChange={(o) => {
          if (!o) {
            setEditingPlan(null);
            setBatchEditingPlans([]);
          }
        }}
        onSaved={() => {
          pushToast(t("industry.dialogs.planUpdated"), t("industry.dialogs.planUpdatedMsg"), "success");
          loadPlans();
        }}
        onError={(t, d) => pushToast(t, d, "error")}
      />
      <CompletePlansDialog
        open={completeTargets.length > 0}
        plans={completeTargets}
        onOpenChange={(o) => !o && setCompleteTargets([])}
        onCompleted={(msg) => {
          pushToast(t("industry.dialogs.completed"), msg, "success");
          loadPlans();
        }}
        onError={(t, d) => pushToast(t, d, "error")}
      />
      <CostBreakdownDialog open={costPlanId !== null} planId={costPlanId} onOpenChange={(o) => !o && setCostPlanId(null)} />
      <SummaryTableDialog open={summaryKind !== null} kind={summaryKind} onOpenChange={(o) => !o && setSummaryKind(null)} />
      <CharUsageDialog open={charUsageOpen} onOpenChange={setCharUsageOpen} />
      <BlueprintPickerDialog
        open={blueprintTarget !== null}
        planId={blueprintTarget?.id ?? null}
        planName={blueprintTarget?.product_name ?? blueprintTarget?.bp_name}
        onOpenChange={(o) => !o && setBlueprintTarget(null)}
        onSaved={() => {
          pushToast(t("industry.tree.bpUpdated"), `#${blueprintTarget?.id ?? ""}`, "success");
          loadPlans();
        }}
        onError={(m) => pushToast(t("industry.tree.bpFailed"), m, "error")}
        onCreatePrereq={(req) => {
          setResearchPrefill(req);
          setResearchOpen(true);
        }}
      />
      <ChildParallelDialog
        open={childParallelTarget !== null}
        planId={childParallelTarget?.id ?? null}
        planIds={childParallelIds}
        planName={childParallelTarget?.product_name ?? childParallelTarget?.bp_name}
        onOpenChange={(o) => {
          if (!o) {
            setChildParallelTarget(null);
            setChildParallelIds([]);
          }
        }}
        onSaved={() => {
          pushToast(t("industry.dialogs.parallelUpdated"), t("industry.dialogs.parallelUpdatedMsg"), "success");
          loadPlans();
        }}
        onError={(m) => pushToast(t("industry.dialogs.parallelUpdateFailed"), m, "error")}
      />
      <MaterialCoverageDialog
        open={coverageOpen}
        hangarId={defaultCoverageHangarId}
        hangarName={defaultCoverageHangarName}
        onOpenChange={setCoverageOpen}
        onError={(m) => pushToast(t("industry.dialogs.coverageFailed"), m, "error")}
      />
      <ResearchCostDialog
        open={researchCostTarget !== null}
        blueprintTypeId={researchCostTarget?.blueprint_type_id ?? researchCostTarget?.product_type_id ?? null}
        blueprintName={researchCostTarget?.bp_name ?? researchCostTarget?.product_name}
        onOpenChange={(o) => !o && setResearchCostTarget(null)}
        onError={(m) => pushToast(t("industry.dialogs.researchCostFailed"), m, "error")}
      />
      <ResearchCopyInventionDialog
        open={researchOpen}
        onOpenChange={(o) => {
          setResearchOpen(o);
          if (!o) setResearchPrefill(null);
        }}
        initialMode={researchPrefill?.mode}
        initialTypeId={researchPrefill?.typeId}
        initialName={researchPrefill?.name}
        initialRuns={researchPrefill?.runs}
        initialParallels={researchPrefill?.parallels}
        onCreated={() => {
          pushToast(t("industry.dialogs.addedToPlan"), t("industry.dialogs.researchCreatedMsg"), "success");
          loadPlans();
        }}
        onError={(m) => pushToast(t("industry.dialogs.createFailed"), m, "error")}
      />
      <BlueprintAuditDialog
        open={bpAuditOpen}
        motherPlanId={bpAuditMother?.id ?? null}
        motherPlanName={bpAuditMother?.name}
        onClearMotherFilter={() => setBpAuditMother(null)}
        onOpenChange={(o) => {
          setBpAuditOpen(o);
          if (!o) setBpAuditMother(null);
        }}
        onJumpToPlan={(pid) => {
          openPlanBlueprintInline(pid);
        }}
        onChanged={(msg) => {
          if (msg) pushToast(t("industry.dialogs.bpAuditDone"), msg, "success");
          loadPlans(true);
          loadBlueprintAuditSummary();
        }}
        onError={(m) => pushToast(t("industry.dialogs.bpAuditFailed"), m, "error")}
      />
      <MassParallelDialog
        open={parallelTargets.length > 0}
        planIds={parallelTargets.map((p) => p.id)}
        onOpenChange={(o) => !o && setParallelTargets([])}
        onApplied={(summary) => {
          pushToast(t("industry.dialogs.parallelCountUpdated"), summary || t("industry.dialogs.parallelCountUpdatedMsg"), "success");
          loadPlans();
        }}
        onError={(m) => pushToast(t("industry.dialogs.parallelFailed"), m, "error")}
      />
      <DecomposeDialog
        open={decomposeTargets.length > 0}
        plans={decomposeTargets}
        onOpenChange={(o) => !o && setDecomposeTargets([])}
        onApplied={(summary) => {
          pushToast(t("industry.dialogs.decomposeDone"), summary || t("industry.dialogs.decomposeDoneMsg"), "success");
          loadPlans();
        }}
        onError={(m) => pushToast(t("industry.dialogs.decomposeFailed"), m, "error")}
      />
      <InventionOutcomeDialog
        open={inventionOutcomeTarget !== null}
        plan={inventionOutcomeTarget}
        onOpenChange={(o) => !o && setInventionOutcomeTarget(null)}
        onCompleted={() => {
          pushToast(t("industry.dialogs.inventionDone"), t("industry.dialogs.inventionDoneMsg"), "success");
          loadPlans();
        }}
        onError={(m) => pushToast(t("industry.dialogs.inventionFailed"), m, "error")}
      />
      <PlanMaterialsDialog
        open={materialsTarget !== null}
        plan={materialsTarget}
        onOpenChange={(o) => !o && setMaterialsTarget(null)}
        onCopied={() => pushToast(t("industry.dialogs.materialsCopied"), t("industry.dialogs.materialsCopiedMsg"), "success")}
      />
      <StartableFillDialog
        open={startableFillOpen}
        candidates={startableItems}
        onOpenChange={setStartableFillOpen}
        onCreated={(n) => {
          pushToast(t("industry.dialogs.batchScheduled"), t("industry.dialogs.batchScheduledMsg", { count: n }), "success");
          loadPlans();
        }}
        onError={(m) => pushToast(t("industry.dialogs.batchScheduleFailed"), m, "error")}
      />
      <PartialStartDialog
        open={Boolean(partialTarget)}
        plan={partialTarget}
        onOpenChange={(o) => !o && setPartialTarget(null)}
        onStarted={() => {
          pushToast(t("industry.dialogs.partialStartDone"), t("industry.dialogs.partialStartDoneMsg"), "success");
          loadPlans();
        }}
        onError={(t, d) => pushToast(t, d, "error")}
      />
    </>
  );
};
