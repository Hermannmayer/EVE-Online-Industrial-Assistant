/** 工业计划行右键菜单项构造：状态流转、备料、工作台、批量拆解/并行、复制蓝图名与级联删除。 */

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
  const { handleStatusAction, handleBatchMaterialsReady, handleDelete } = actions;
  const {
    setPartialTarget,
    setCompleteTargets,
    setDecomposeTargets,
    setParallelTargets,
    setInventionOutcomeTarget,
  } = dialogs;

  return (row: ExtendedPlanRow, targets: ExtendedPlanRow[]): RhineMenuItem[] => {
    if (row._synthetic) {
      const gid = Number(row.group_id ?? row.group_number ?? -1);
      return [{ key: "toggle-group", label: "展开/折叠共享组件", onClick: () => toggleGroupCollapse(gid) }];
    }
    const st = (row.status || "pending").toLowerCase();
    const simpleTargets = targets.map(toSimplePlan);
    const motherTargets = targets.filter((t) => !t._synthetic && Number(t.indent ?? t.child_level ?? 0) === 0);
    const items: RhineMenuItem[] = [];

    if (st === "pending") {
      items.push({
        key: "start-plan",
        label: targets.length > 1 ? `项目启动 (${targets.length} 项)` : "项目启动",
        onClick: () => void handleStatusAction(targets, "start"),
      });
      if ((row.parallels ?? 1) > 1) {
        items.push({ key: "partial-start", label: "部分启动...", onClick: () => setPartialTarget(row) });
      }
    } else if (isRunningStatus(st)) {
      items.push({
        key: "complete-now",
        label: targets.length > 1 ? `立即完成 (${targets.length} 项)` : "立即完成（不等倒计时）",
        onClick: () => setCompleteTargets(targets),
      });
      items.push({
        key: "revert-plan",
        label: "撤销启动（返还材料）",
        onClick: () => void handleStatusAction(targets, "revert"),
      });
    } else if (isReadyStatus(st)) {
      items.push({
        key: "complete-ready",
        label: targets.length > 1 ? `批量下线 (${targets.length} 项)` : "下线",
        onClick: () => setCompleteTargets(targets),
      });
    } else if (isDoneStatus(st)) {
      items.push({
        key: "reuse-plan",
        label: "设为待生产（复用）",
        onClick: () => void handleStatusAction(targets, "reset_for_reuse"),
      });
    }

    const isReadyFlag = Boolean(row.materials_ready);
    items.push({
      key: "toggle-ready",
      label: isReadyFlag ? "取消勾选备料" : "勾选备料",
      onClick: () => void handleBatchMaterialsReady(targets, isReadyFlag ? 0 : 1),
    });

    items.push({
      key: "open-workbench",
      label: "打开决策工作台",
      onClick: () => setWorkbenchPlanId(row.id),
    });

    items.push({
      key: "smart-adjust",
      label: "批量拆解 / 并行调整",
      children: [
        {
          key: "decompose",
          label: motherTargets.length > 1 ? `母项拆解（${motherTargets.length} 项）` : "母项拆解（BOM 递归）",
          onClick: () => {
            const list = motherTargets.length > 0 ? motherTargets : [row];
            setDecomposeTargets(list.map(toSimplePlan));
          },
        },
        {
          key: "mass-parallel",
          label: targets.length > 1 ? `大规模产线排程 (${targets.length} 项)` : "大规模产线排程",
          onClick: () => setParallelTargets(simpleTargets),
        },
        ...(row.category === "invention" || row.activity === "invention"
          ? [{ key: "invention-outcome", label: "T2 发明结果结算", onClick: () => setInventionOutcomeTarget(toSimplePlan(row)) }]
          : []),
      ],
    });

    items.push({
      key: "copy-bp",
      label: "复制蓝图名称",
      onClick: () => {
        const name = formatBlueprintGameName(String(row.bp_name ?? row.product_name ?? ""));
        void copyToClipboard(name);
        pushToast("已复制蓝图名", name, "success");
      },
    });

    items.push({ key: "sep-del", divider: true });
    items.push({
      key: "delete-plan",
      label: targets.length > 1 ? `删除产线 (${targets.length} 项，级联)` : "删除产线（级联）",
      danger: true,
      onClick: () => void handleDelete(targets),
    });
    return items;
  };
}
