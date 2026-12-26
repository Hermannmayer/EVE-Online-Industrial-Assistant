/**
 * 仓库管理页 AI 推送 Hook：机库/蓝图摘要、规划缺口与蓝图研究分析的上下文与提示词。
 */

import { fmtIsk } from "../../../lib/api";
import { copyToClipboard } from "../../../lib/desktop";
import { useShellStore } from "../../../stores/useShellStore";
import {
  bpDisplayName,
  itemDisplayName,
  type BlueprintRow,
  type StorageAiActions,
} from "../types";
import type { StorageData } from "./useStorageData";

export function useStorageAi(data: StorageData): StorageAiActions {
  const {
    activeTab,
    hangarId,
    currentHangarLabel,
    priceSettings,
    bpSummary,
    itemTotals,
    shortageItems,
  } = data;
  const askAi = useShellStore((s) => s.askAi);
  const addAiContextPill = useShellStore((s) => s.addAiContextPill);
  const pushToast = useShellStore((s) => s.pushToast);

  const handlePushDrawerToAi = () => {
    if (activeTab === "items") {
      addAiContextPill({
        id: `storage:hangar:${hangarId ?? "all"}`,
        label: `机库：${currentHangarLabel}`,
        type: "hangar",
        data: {
          hangar_id: hangarId,
          hangar_label: currentHangarLabel,
          item_count: itemTotals.item_count,
          sell_total_value: itemTotals.sell_total_value,
          book_total_cost: itemTotals.book_total_cost,
          unreliable_count: itemTotals.unreliable_count,
          unreliable_value: itemTotals.unreliable_value,
          shortage_count: shortageItems.length,
        },
      });
      askAi(
        `请盘点「${currentHangarLabel}」机库当前库存（共 ${itemTotals.item_count} 项，按卖单总估值 ${fmtIsk(
          itemTotals.sell_total_value,
          0
        )} ISK，账面总成本 ${fmtIsk(itemTotals.book_total_cost, 0)} ISK，缺口物品 ${shortageItems.length} 项），给出补货、变现与高毛利消耗建议。`
      );
      return;
    }

    addAiContextPill({
      id: `storage:blueprints:${hangarId ?? "all"}`,
      label: `蓝图：${currentHangarLabel}`,
      type: "blueprint_summary",
      data: {
        hangar_id: hangarId,
        hangar_label: currentHangarLabel,
        summary: bpSummary,
        price_settings: priceSettings,
      },
    });
    askAi(
      `请分析「${currentHangarLabel}」蓝图组合（总计 ${bpSummary.total} 张，BPO ${bpSummary.bpo} 张，BPC ${bpSummary.bpc} 张，从未使用 ${bpSummary.unused} 张），结合当前价源（材料 ${priceSettings.mat_hub}/${priceSettings.mat_price_type} ×${priceSettings.mat_mult.toFixed(
        2
      )}，成品 ${priceSettings.prod_hub}/${priceSettings.prod_price_type} ×${priceSettings.prod_mult.toFixed(
        2
      )}）推荐优先开工或研究的蓝图。`
    );
  };

  const handleCopyShortageMultibuy = () => {
    const text = shortageItems.map((r) => `${itemDisplayName(r)}\t${r.shortage}`).join("\n");
    void copyToClipboard(text);
    pushToast("已复制 Multibuy", `共 ${shortageItems.length} 项缺口材料`, "success");
  };

  const handleAskAiForShortage = (onDone: () => void) => {
    const summary = shortageItems
      .slice(0, 12)
      .map((r) => `${itemDisplayName(r)} 缺 ${r.shortage}`)
      .join("，");
    askAi(`当前机库「${currentHangarLabel}」存在以下规划缺口材料：${summary}。请给出采购优先级与自制替代建议。`);
    onDone();
  };

  const handleAskAiResearch = (target: BlueprintRow, onDone: () => void) => {
    const name = bpDisplayName(target);
    addAiContextPill({
      id: `bp:${target.blueprint_type_id}`,
      label: name,
      type: "blueprint",
      data: {
        blueprint_type_id: target.blueprint_type_id,
        is_bpo: target.is_bpo,
        me_level: target.me_level,
        te_level: target.te_level,
        runs: target.runs,
        cost_per_run: target.cost_per_run,
        profit_per_run: target.profit_per_run,
        margin_pct: target.margin_pct,
      },
    });
    askAi(
      `请分析蓝图「${name}」(ID=${target.blueprint_type_id}, ${
        target.is_bpo ? "BPO" : `BPC ${target.runs}流程`
      }, ME${target.me_level}/TE${target.te_level}) 的制造、拷贝、发明与效率研究性价比。`
    );
    onDone();
  };

  return {
    handlePushDrawerToAi,
    handleCopyShortageMultibuy,
    handleAskAiForShortage,
    handleAskAiResearch,
  };
}
