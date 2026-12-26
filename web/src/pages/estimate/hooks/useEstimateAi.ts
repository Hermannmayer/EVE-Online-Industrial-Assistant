/** 组装估价页的 AI 上下文并触发 estimate.analyze 处置建议提问。 */

import { useShellStore } from "../../../stores/useShellStore";
import type { EstimateRow, EstimateTotals } from "../types";

export interface EstimateAiInput {
  rows: EstimateRow[];
  hub: string;
  discount: number;
  charName: string;
  isPlayerFacility: boolean;
  displayTotals: EstimateTotals;
}

export function useEstimateAi({ rows, hub, discount, charName, isPlayerFacility, displayTotals }: EstimateAiInput) {
  const pushToast = useShellStore((s) => s.pushToast);
  const addAiContextPill = useShellStore((s) => s.addAiContextPill);
  const askAi = useShellStore((s) => s.askAi);

  const handleAskAiEstimate = () => {
    const matchedRows = rows.filter((r) => r.matched);
    const checkedMatched = matchedRows.filter((r) => r.selected);
    const targetRows = checkedMatched.length > 0 ? checkedMatched : matchedRows;
    if (targetRows.length === 0) {
      pushToast("提示", "当前没有已匹配的估价条目", "info");
      return;
    }
    const itemsSummary = targetRows.slice(0, 25).map((r) => ({
      type_id: r.type_id,
      name: r.name,
      qty: r.qty,
      sell_total: r.sell_total,
      buy_total: r.buy_total,
      refine_value: r.refine_value,
      volume: r.volume,
    }));
    const previewNames = targetRows
      .slice(0, 5)
      .map((r) => `${r.name}×${r.qty}`)
      .join("、");
    addAiContextPill({
      id: `estimate:${hub}:${targetRows.length}`,
      label: `估价：${targetRows.length} 项 (${hub})`,
      type: "estimate",
      data: {
        hub,
        discount,
        char_name: charName,
        is_player_facility: isPlayerFacility,
        item_count: targetRows.length,
        sell_total: displayTotals.sell,
        buy_total: displayTotals.buy,
        volume: displayTotals.volume,
        items: itemsSummary,
      },
    });
    askAi(
      `请调用 estimate.analyze 分析当前估价列表（价格中心 ${hub}，折扣 ${discount}，共 ${targetRows.length} 项${
        previewNames ? `：${previewNames}${targetRows.length > 5 ? " 等" : ""}` : ""
      }），按直卖/化矿/自制/跨区运卖给出分流处置建议，并在合适时生成 plan_create_custom 或 trade_cart_apply 提案。`
    );
  };

  return { handleAskAiEstimate };
}
