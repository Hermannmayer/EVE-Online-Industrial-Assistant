/** 市场脉搏指数/产业链卡片的 AI 提问行为。 */

import { useCallback } from "react";
import type { MouseEvent } from "react";
import { useShellStore } from "../../../stores/useShellStore";
import type { PulseIndexCardsProps } from "../types/pulse";
import { fmtPct } from "../components/pulse/pulseFormat";

/** 提供卡片「问 AI」回调，未传入 onAskAi 时写入全局 AI 上下文。 */
export const usePulseIndexCards = ({ onAskAi }: Pick<PulseIndexCardsProps, "onAskAi">) => {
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
      const prompt = `请分析产业链「${name}」近 7 日成品涨跌 ${fmtPct(prod7)}、原料涨跌 ${fmtPct(cost7)}、剪刀差 ${fmtPct(spread7)}（今日涨跌 ${fmtPct(chg1d)}），当前适合扩产还是观望？`;
      const pills = [{ id: `chain:${key}`, label: name, type: "chain" }];
      if (onAskAi) {
        onAskAi(prompt, pills);
      } else {
        for (const p of pills) addAiContextPill(p);
        storeAskAi(prompt);
      }
    },
    [onAskAi, addAiContextPill, storeAskAi]
  );

  return { askChainAi };
};
