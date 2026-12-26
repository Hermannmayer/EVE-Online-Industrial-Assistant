/** 市场脉搏指数/产业链卡片的 AI 提问行为。 */

import { useCallback } from "react";
import type { MouseEvent } from "react";
import { useTranslation } from "react-i18next";
import { useShellStore } from "../../../stores/useShellStore";
import type { PulseIndexCardsProps } from "../types/pulse";
import { fmtPct } from "../components/pulse/pulseFormat";

/** 提供卡片「问 AI」回调，未传入 onAskAi 时写入全局 AI 上下文。 */
export const usePulseIndexCards = ({ onAskAi }: Pick<PulseIndexCardsProps, "onAskAi">) => {
  const { t } = useTranslation();
  const storeAskAi = useShellStore((s) => s.askAi);
  const addAiContextPill = useShellStore((s) => s.addAiContextPill);

  const askChainAi = useCallback(
    (
      e: MouseEvent,
      key: string,
      name: string,
      prod7: number | null,
      cost7: number | null,
      spread7: number | null,
      chg1d: number | null
    ) => {
      e.stopPropagation();
      const prompt = t("monitor.pulse.aiPromptChain", {
        name,
        prod: fmtPct(prod7),
        cost: fmtPct(cost7),
        spread: fmtPct(spread7),
        chg1d: fmtPct(chg1d),
      });
      const pills = [{ id: `chain:${key}`, label: name, type: "chain" }];
      if (onAskAi) {
        onAskAi(prompt, pills);
      } else {
        for (const p of pills) addAiContextPill(p);
        storeAskAi(prompt);
      }
    },
    [onAskAi, addAiContextPill, storeAskAi, t]
  );

  return { askChainAi };
};
