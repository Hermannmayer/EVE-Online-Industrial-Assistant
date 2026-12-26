/**
 * 可制造物品评分表的行右键菜单构建器（9 项菜单与复制/规划/弹窗回调）。
 */

import type { TableContextItem } from "../../../components/table/RhineDataTable";
import {
  copyToClipboard,
  formatBlueprintGameName,
  isDesktopEnv,
  openToolWindow,
} from "../../../lib/desktop";
import type { ToastItem } from "../../../stores/useShellStore";
import type { MfgAddPlanTarget, MfgAdviceTarget, MfgRow } from "./types";

export type PushToast = (title: string, message: string, level?: ToastItem["level"]) => void;

export interface MfgRowContextMenuArgs {
  row: MfgRow;
  hub: string;
  bpMe: number;
  bpTe: number;
  bpNameCache: Record<number, string>;
  pushToast: PushToast;
  resolveBlueprintName: (typeId: number) => Promise<string>;
  addResearchPlan: (row: MfgRow, activity: "copying" | "invention" | "research_material") => Promise<void>;
  copyRowTsv: (row: MfgRow) => void;
  setBreakdownTarget: (row: MfgRow) => void;
  setAdviceTarget: (target: MfgAdviceTarget | null) => void;
  setCompareOpen: (open: boolean) => void;
  setAddPlanTarget: (target: MfgAddPlanTarget | null) => void;
}

/**
 * 生成某一可制造物品行的右键菜单项。
 * @returns 与原实现一致的分组菜单项（含复制、核算明细、挂单建议、规划与对比）。
 */
export function buildMfgRowContextMenu(args: MfgRowContextMenuArgs): TableContextItem<MfgRow>[] {
  const {
    row,
    hub,
    bpMe,
    bpTe,
    bpNameCache,
    pushToast,
    resolveBlueprintName,
    addResearchPlan,
    copyRowTsv,
    setBreakdownTarget,
    setAdviceTarget,
    setCompareOpen,
    setAddPlanTarget,
  } = args;
  const label = row.zh_name || row.en_name || String(row.type_id);
  const bpName = row.blueprint_name || bpNameCache[row.type_id] || "";
  return [
    // 1. 复制名称
    { label: `复制名称: ${label}`, onClick: () => void copyToClipboard(label) },
    // 2. 复制蓝图名称
    {
      label: bpName ? `复制蓝图名称: ${bpName}` : "复制蓝图名称",
      onClick: async () => {
        const resolved = bpName || (await resolveBlueprintName(row.type_id));
        if (!resolved) {
          pushToast("无蓝图", "该物品没有制造蓝图", "info");
          return;
        }
        const gameName = formatBlueprintGameName(resolved);
        void copyToClipboard(gameName);
        pushToast("已复制蓝图名称", gameName, "success");
      },
    },
    // 3. 复制整行
    { label: "复制整行", onClick: () => copyRowTsv(row) },
    { separator: true, label: "" },
    // 4. 制造核算明细
    {
      label: "制造核算明细",
      disabled: Boolean(row.status && row.status !== "no_depth"),
      onClick: () => setBreakdownTarget(row),
    },
    // 5. 挂单建议
    {
      label: "挂单建议",
      onClick: () => {
        const tid = row.type_id;
        if (isDesktopEnv()) {
          void openToolWindow(
            `market-advice:${tid || "search"}`,
            `/window/market-advice?typeId=${tid || ""}&itemName=${encodeURIComponent(label)}&region=${encodeURIComponent(hub)}`,
            `挂单建议 — ${label || "选择物品"}`,
            560,
            460,
            false
          );
        } else {
          setAdviceTarget({ typeId: tid, name: label });
        }
      },
    },
    { separator: true, label: "" },
    // 6. 加入制造列表
    {
      label: "加入制造列表",
      onClick: () => setAddPlanTarget({ row, runs: 1, parallels: 1, me: bpMe, te: bpTe }),
    },
    { separator: true, label: "" },
    // 7. 加入拷贝规划
    { label: "加入拷贝规划", onClick: () => void addResearchPlan(row, "copying") },
    // 8. 加入发明规划
    { label: "加入发明规划", onClick: () => void addResearchPlan(row, "invention") },
    // 9. 加入效率研究规划
    { label: "加入效率研究规划", onClick: () => void addResearchPlan(row, "research_material") },
    { separator: true, label: "" },
    {
      label: "多物品对比",
      onClick: () => {
        if (isDesktopEnv()) {
          void openToolWindow(
            "compare",
            `/window/compare?items=${row.type_id}&mode=manufacturing&hub=${encodeURIComponent(hub)}`,
            "批量对比",
            1000,
            620,
            false
          );
        } else {
          setCompareOpen(true);
        }
      },
    },
  ];
}
