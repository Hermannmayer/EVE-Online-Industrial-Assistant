/** 工业制造页业务弹窗集合：新增/编辑/下线/核算/研究/蓝图审计/并行/拆解/发明/材料/填充等。 */

import React from "react";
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
          pushToast("已创建计划", "新计划已写入数据库", "success");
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
          pushToast("计划已更新", "参数已保存并重算指标", "success");
          loadPlans();
        }}
        onError={(t, d) => pushToast(t, d, "error")}
      />
      <CompletePlansDialog
        open={completeTargets.length > 0}
        plans={completeTargets}
        onOpenChange={(o) => !o && setCompleteTargets([])}
        onCompleted={(msg) => {
          pushToast("下线处理完成", msg, "success");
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
          pushToast("蓝图绑定已更新", `#${blueprintTarget?.id ?? ""}`, "success");
          loadPlans();
        }}
        onError={(m) => pushToast("绑定蓝图失败", m, "error")}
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
          pushToast("子计划并行已更新", "已重算产线配置", "success");
          loadPlans();
        }}
        onError={(m) => pushToast("更新并行配置失败", m, "error")}
      />
      <MaterialCoverageDialog
        open={coverageOpen}
        hangarId={defaultCoverageHangarId}
        hangarName={defaultCoverageHangarName}
        onOpenChange={setCoverageOpen}
        onError={(m) => pushToast("读取物料覆盖失败", m, "error")}
      />
      <ResearchCostDialog
        open={researchCostTarget !== null}
        blueprintTypeId={researchCostTarget?.blueprint_type_id ?? researchCostTarget?.product_type_id ?? null}
        blueprintName={researchCostTarget?.bp_name ?? researchCostTarget?.product_name}
        onOpenChange={(o) => !o && setResearchCostTarget(null)}
        onError={(m) => pushToast("测算研究费用失败", m, "error")}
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
          pushToast("已加入计划", "研究/拷贝/发明计划已创建", "success");
          loadPlans();
        }}
        onError={(m) => pushToast("创建计划失败", m, "error")}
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
          if (msg) pushToast("蓝图齐套", msg, "success");
          loadPlans(true);
          loadBlueprintAuditSummary();
        }}
        onError={(m) => pushToast("蓝图齐套检查失败", m, "error")}
      />
      <MassParallelDialog
        open={parallelTargets.length > 0}
        planIds={parallelTargets.map((p) => p.id)}
        onOpenChange={(o) => !o && setParallelTargets([])}
        onApplied={(summary) => {
          pushToast("并行数已更新", summary || "已批量更新产线并行配置", "success");
          loadPlans();
        }}
        onError={(m) => pushToast("更新并行失败", m, "error")}
      />
      <DecomposeDialog
        open={decomposeTargets.length > 0}
        plans={decomposeTargets}
        onOpenChange={(o) => !o && setDecomposeTargets([])}
        onApplied={(summary) => {
          pushToast("BOM 拆解完成", summary || "已批量生成子制造计划", "success");
          loadPlans();
        }}
        onError={(m) => pushToast("BOM 拆解失败", m, "error")}
      />
      <InventionOutcomeDialog
        open={inventionOutcomeTarget !== null}
        plan={inventionOutcomeTarget}
        onOpenChange={(o) => !o && setInventionOutcomeTarget(null)}
        onCompleted={() => {
          pushToast("发明结算完成", "已登记 T2 蓝图产出并更新状态", "success");
          loadPlans();
        }}
        onError={(m) => pushToast("发明结算失败", m, "error")}
      />
      <PlanMaterialsDialog
        open={materialsTarget !== null}
        plan={materialsTarget}
        onOpenChange={(o) => !o && setMaterialsTarget(null)}
        onCopied={() => pushToast("已复制缺料清单", "可直接粘贴至游戏内批量购买", "success")}
      />
      <StartableFillDialog
        open={startableFillOpen}
        candidates={startableItems}
        onOpenChange={setStartableFillOpen}
        onCreated={(n) => {
          pushToast("已批量排产", `成功加入 ${n} 条可开工制造计划`, "success");
          loadPlans();
        }}
        onError={(m) => pushToast("批量排产失败", m, "error")}
      />
      <PartialStartDialog
        open={Boolean(partialTarget)}
        plan={partialTarget}
        onOpenChange={(o) => !o && setPartialTarget(null)}
        onStarted={() => {
          pushToast("部分启动成功", "已拆分并启动指定产线", "success");
          loadPlans();
        }}
        onError={(t, d) => pushToast(t, d, "error")}
      />
    </>
  );
};
