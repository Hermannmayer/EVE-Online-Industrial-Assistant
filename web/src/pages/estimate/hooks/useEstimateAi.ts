/** 组装估价页的 AI 上下文并触发 estimate.analyze 处置建议提问。 */

import { useTranslation } from "react-i18next";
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
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const addAiContextPill = useShellStore((s) => s.addAiContextPill);
  const askAi = useShellStore((s) => s.askAi);

  const handleAskAiEstimate = () => {
    const matchedRows = rows.filter((r) => r.matched);
    const checkedMatched = matchedRows.filter((r) => r.selected);
    const targetRows = checkedMatched.length > 0 ? checkedMatched : matchedRows;
    if (targetRows.length === 0) {
      pushToast(t("estimate.ai.noMatchedTitle"), t("estimate.ai.noMatchedMsg"), "info");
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
      .join(t("estimate.ai.listSeparator"));
    addAiContextPill({
      id: `estimate:${hub}:${targetRows.length}`,
      label: t("estimate.ai.pillLabel", { count: targetRows.length, hub }),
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
    const previewSuffix = previewNames
      ? t("estimate.ai.promptPreview", {
          names: previewNames,
          more: targetRows.length > 5 ? t("estimate.ai.promptMore") : "",
        })
      : "";
    askAi(
      t("estimate.ai.prompt", {
        hub,
        discount,
        count: targetRows.length,
        preview: previewSuffix,
      })
    );
  };

  return { handleAskAiEstimate };
}
