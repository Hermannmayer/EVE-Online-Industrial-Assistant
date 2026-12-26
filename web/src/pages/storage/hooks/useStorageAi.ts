/**
 * 仓库管理页 AI 推送 Hook：机库/蓝图摘要、规划缺口与蓝图研究分析的上下文与提示词。
 */

import { useTranslation } from "react-i18next";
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
  const { t } = useTranslation();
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
        label: t("storage.ai.hangarPill", { hangar: currentHangarLabel }),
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
        t("storage.ai.inventoryPrompt", {
          hangar: currentHangarLabel,
          items: itemTotals.item_count,
          sellValue: fmtIsk(itemTotals.sell_total_value, 0),
          bookCost: fmtIsk(itemTotals.book_total_cost, 0),
          shortage: shortageItems.length,
        })
      );
      return;
    }

    addAiContextPill({
      id: `storage:blueprints:${hangarId ?? "all"}`,
      label: t("storage.ai.blueprintPill", { hangar: currentHangarLabel }),
      type: "blueprint_summary",
      data: {
        hangar_id: hangarId,
        hangar_label: currentHangarLabel,
        summary: bpSummary,
        price_settings: priceSettings,
      },
    });
    askAi(
      t("storage.ai.blueprintPrompt", {
        hangar: currentHangarLabel,
        total: bpSummary.total,
        bpo: bpSummary.bpo,
        bpc: bpSummary.bpc,
        unused: bpSummary.unused,
        matHub: priceSettings.mat_hub,
        matType: priceSettings.mat_price_type,
        matMult: priceSettings.mat_mult.toFixed(2),
        prodHub: priceSettings.prod_hub,
        prodType: priceSettings.prod_price_type,
        prodMult: priceSettings.prod_mult.toFixed(2),
      })
    );
  };

  const handleCopyShortageMultibuy = () => {
    const text = shortageItems.map((r) => `${itemDisplayName(r)}\t${r.shortage}`).join("\n");
    void copyToClipboard(text);
    pushToast(
      t("storage.toasts.copiedMultibuy"),
      t("storage.toasts.copiedMultibuyMsg", { count: shortageItems.length }),
      "success"
    );
  };

  const handleAskAiForShortage = (onDone: () => void) => {
    const summary = shortageItems
      .slice(0, 12)
      .map((r) => t("storage.ai.shortageItem", { name: itemDisplayName(r), qty: r.shortage }))
      .join(t("storage.ai.shortageSeparator"));
    askAi(
      t("storage.ai.shortagePrompt", {
        hangar: currentHangarLabel,
        summary,
      })
    );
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
      t("storage.ai.researchPrompt", {
        name,
        id: target.blueprint_type_id,
        kind: target.is_bpo
          ? "BPO"
          : t("storage.ai.bpcRuns", { runs: target.runs }),
        me: target.me_level,
        te: target.te_level,
      })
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
