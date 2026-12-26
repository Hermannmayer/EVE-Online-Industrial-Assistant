/** 工业制造页右侧单计划决策工作台的选中计划、显隐与内联蓝图展开触发状态。 */

import { useEffect, useState } from "react";
import type { ExtendedPlanRow } from "../types";

export function useIndustryWorkbench(plans: ExtendedPlanRow[]) {
  const [workbenchPlanId, setWorkbenchPlanId] = useState<number | null>(null);
  const [workbenchOpen, setWorkbenchOpen] = useState<boolean>(true);
  const [autoExpandBpSeq, setAutoExpandBpSeq] = useState(0);

  const openWorkbench = (planId: number) => {
    setWorkbenchPlanId(planId);
    setWorkbenchOpen(true);
  };

  const openPlanBlueprintInline = (planId: number) => {
    setWorkbenchPlanId(planId);
    setWorkbenchOpen(true);
    setAutoExpandBpSeq((n) => n + 1);
  };

  useEffect(() => {
    if (plans.length === 0) return;
    const valid = workbenchPlanId !== null && plans.some((p) => !p._synthetic && p.id === workbenchPlanId);
    if (!valid) {
      const firstMother =
        plans.find((p) => !p._synthetic && Number(p.indent ?? p.child_level ?? p.sub_level ?? 0) === 0) ||
        plans.find((p) => !p._synthetic);
      if (firstMother) setWorkbenchPlanId(firstMother.id);
    }
  }, [plans, workbenchPlanId]);

  return {
    workbenchPlanId,
    setWorkbenchPlanId,
    workbenchOpen,
    setWorkbenchOpen,
    autoExpandBpSeq,
    openWorkbench,
    openPlanBlueprintInline,
  };
}
