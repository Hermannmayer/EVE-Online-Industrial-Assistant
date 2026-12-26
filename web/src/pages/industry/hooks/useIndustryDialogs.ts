/** 工业制造页业务弹窗、研究预填与蓝图审计弹窗的显隐状态。 */

import { useState } from "react";
import type { IndustryPlanRow } from "../../../components/dialogs/IndustryDialogs";
import type { SimplePlanRow } from "../../../components/dialogs/AdvancedDialogs";
import type { ExtendedPlanRow, ResearchPrefill } from "../types";

export function useIndustryDialogs() {
  const [addOpen, setAddOpen] = useState(false);
  const [editingPlan, setEditingPlan] = useState<IndustryPlanRow | null>(null);
  const [batchEditingPlans, setBatchEditingPlans] = useState<IndustryPlanRow[]>([]);
  const [noteTarget, setNoteTarget] = useState<ExtendedPlanRow | null>(null);
  const [noteTargets, setNoteTargets] = useState<ExtendedPlanRow[]>([]);
  const [noteDraft, setNoteDraft] = useState("");
  const [costPlanId, setCostPlanId] = useState<number | null>(null);
  const [completeTargets, setCompleteTargets] = useState<IndustryPlanRow[]>([]);
  const [partialTarget, setPartialTarget] = useState<ExtendedPlanRow | null>(null);
  const [summaryKind, setSummaryKind] = useState<"blueprints" | "materials" | "outputs" | null>(null);
  const [charUsageOpen, setCharUsageOpen] = useState(false);
  const [researchOpen, setResearchOpen] = useState(false);
  const [researchPrefill, setResearchPrefill] = useState<ResearchPrefill | null>(null);
  const [parallelTargets, setParallelTargets] = useState<SimplePlanRow[]>([]);
  const [decomposeTargets, setDecomposeTargets] = useState<SimplePlanRow[]>([]);
  const [inventionOutcomeTarget, setInventionOutcomeTarget] = useState<SimplePlanRow | null>(null);
  const [materialsTarget, setMaterialsTarget] = useState<SimplePlanRow | null>(null);
  const [startableFillOpen, setStartableFillOpen] = useState(false);
  const [blueprintTarget, setBlueprintTarget] = useState<ExtendedPlanRow | null>(null);
  const [childParallelTarget, setChildParallelTarget] = useState<ExtendedPlanRow | null>(null);
  const [childParallelIds, setChildParallelIds] = useState<number[]>([]);
  const [coverageOpen, setCoverageOpen] = useState(false);
  const [researchCostTarget, setResearchCostTarget] = useState<ExtendedPlanRow | null>(null);
  const [bpAuditOpen, setBpAuditOpen] = useState(false);
  const [bpAuditMother, setBpAuditMother] = useState<{ id: number; name: string } | null>(null);

  return {
    addOpen,
    setAddOpen,
    editingPlan,
    setEditingPlan,
    batchEditingPlans,
    setBatchEditingPlans,
    noteTarget,
    setNoteTarget,
    noteTargets,
    setNoteTargets,
    noteDraft,
    setNoteDraft,
    costPlanId,
    setCostPlanId,
    completeTargets,
    setCompleteTargets,
    partialTarget,
    setPartialTarget,
    summaryKind,
    setSummaryKind,
    charUsageOpen,
    setCharUsageOpen,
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
    bpAuditOpen,
    setBpAuditOpen,
    bpAuditMother,
    setBpAuditMother,
  };
}
