/** 工业计划行右键菜单项构造：状态流转、备料、工作台、批量拆解/并行、复制蓝图名与级联删除。 */

import { useTranslation } from "react-i18next";
import { copyToClipboard, formatBlueprintGameName } from "../../../lib/desktop";
import type { RhineMenuItem } from "../../../components/ui/RhineContextMenu";
import { isDoneStatus, isReadyStatus, isRunningStatus, toSimplePlan } from "../helpers";
import type { useIndustryActions } from "./useIndustryActions";
import type { useIndustryDialogs } from "./useIndustryDialogs";
import type { ExtendedPlanRow, ToastFn } from "../types";

interface Params {
  toggleGroupCollapse: (gid: number) => void;
  setWorkbenchPlanId: (planId: number) => void;
  pushToast: ToastFn;
  actions: ReturnType<typeof useIndustryActions>;
  dialogs: ReturnType<typeof useIndustryDialogs>;
}

export function useIndustryRowMenu({ toggleGroupCollapse, setWorkbenchPlanId, pushToast, actions, dialogs }: Params) {
  const { t } = useTranslation();
  const { handleStatusAction, handleBatchMaterialsReady, handleDelete } = actions;
  const {
    setEditingPlan,
    setBatchEditingPlans,
    setPartialTarget,
    setCompleteTargets,
    setDecomposeTargets,
    setParallelTargets,
    setInventionOutcomeTarget,
  } = dialogs;

  return (row: ExtendedPlanRow, targets: ExtendedPlanRow[]): RhineMenuItem[] => {
    if (row._synthetic) {
      const gid = Number(row.group_id ?? row.group_number ?? -1);
      return [{ key: "toggle-group", label: t("industry.rowMenu.toggleShared"), onClick: () => toggleGroupCollapse(gid) }];
    }
    const st = (row.status || "pending").toLowerCase();
    const simpleTargets = targets.map(toSimplePlan);
    const motherTargets = targets.filter((t) => !t._synthetic && Number(t.indent ?? t.child_level ?? 0) === 0);
    const items: RhineMenuItem[] = [];

    if (st === "pending") {
      items.push({
        key: "start-plan",
        label:
          targets.length > 1
            ? t("industry.rowMenu.startWithCount", { count: targets.length })
            : t("industry.rowMenu.start"),
        onClick: () => void handleStatusAction(targets, "start"),
      });
      if ((row.parallels ?? 1) > 1) {
        items.push({ key: "partial-start", label: t("industry.rowMenu.partialStart"), onClick: () => setPartialTarget(row) });
      }
    } else if (isRunningStatus(st)) {
      items.push({
        key: "complete-now",
        label:
          targets.length > 1
            ? t("industry.rowMenu.completeNowWithCount", { count: targets.length })
            : t("industry.rowMenu.completeNow"),
        onClick: () => setCompleteTargets(targets),
      });
      items.push({
        key: "revert-plan",
        label: t("industry.rowMenu.revert"),
        onClick: () => void handleStatusAction(targets, "revert"),
      });
    } else if (isReadyStatus(st)) {
      items.push({
        key: "complete-ready",
        label:
          targets.length > 1
            ? t("industry.rowMenu.deliverWithCount", { count: targets.length })
            : t("industry.rowMenu.deliver"),
        onClick: () => setCompleteTargets(targets),
      });
    } else if (isDoneStatus(st)) {
      items.push({
        key: "reuse-plan",
        label: t("industry.rowMenu.reuse"),
        onClick: () => void handleStatusAction(targets, "reset_for_reuse"),
      });
    }

    const isReadyFlag = Boolean(row.materials_ready);
    items.push({
      key: "toggle-ready",
      label: isReadyFlag ? t("industry.rowMenu.materialsReadyOff") : t("industry.rowMenu.materialsReadyOn"),
      onClick: () => void handleBatchMaterialsReady(targets, isReadyFlag ? 0 : 1),
    });

    items.push({
      key: "edit-plan",
      label:
        targets.length > 1
          ? t("industry.rowMenu.editPlanWithCount", { count: targets.length })
          : t("industry.rowMenu.editPlan"),
      onClick: () => {
        setEditingPlan(row);
        setBatchEditingPlans(targets.length > 1 ? targets : []);
      },
    });

    items.push({
      key: "open-workbench",
      label: t("industry.rowMenu.openWorkbench"),
      onClick: () => setWorkbenchPlanId(row.id),
    });

    items.push({
      key: "smart-adjust",
      label: t("industry.rowMenu.smartAdjust"),
      children: [
        {
          key: "decompose",
          label:
            motherTargets.length > 1
              ? t("industry.rowMenu.decomposeWithCount", { count: motherTargets.length })
              : t("industry.rowMenu.decompose"),
          onClick: () => {
            const list = motherTargets.length > 0 ? motherTargets : [row];
            setDecomposeTargets(list.map(toSimplePlan));
          },
        },
        {
          key: "mass-parallel",
          label:
            targets.length > 1
              ? t("industry.rowMenu.massParallelWithCount", { count: targets.length })
              : t("industry.rowMenu.massParallel"),
          onClick: () => setParallelTargets(simpleTargets),
        },
        ...(row.category === "invention" || row.activity === "invention"
          ? [{ key: "invention-outcome", label: t("industry.rowMenu.inventionOutcome"), onClick: () => setInventionOutcomeTarget(toSimplePlan(row)) }]
          : []),
      ],
    });

    items.push({
      key: "copy-bp",
      label: t("industry.rowMenu.copyBlueprintName"),
      onClick: () => {
        const name = formatBlueprintGameName(String(row.bp_name ?? row.product_name ?? ""));
        void copyToClipboard(name);
        pushToast(t("industry.rowMenu.copiedBlueprintName"), name, "success");
      },
    });

    items.push({ key: "sep-del", divider: true });
    items.push({
      key: "delete-plan",
      label:
        targets.length > 1
          ? t("industry.rowMenu.deleteWithCount", { count: targets.length })
          : t("industry.rowMenu.delete"),
      danger: true,
      onClick: () => void handleDelete(targets),
    });
    return items;
  };
}
