/** 市场脉搏指数/产业链卡片展示组件。 */

import React from "react";
import { useTranslation } from "react-i18next";
import type { PulseIndexCardsProps } from "../../types/pulse";
import { usePulseIndexCards } from "../../hooks/usePulseIndexCards";
import { PulseChainCard, PulseIndexCard } from "./PulseIndexCardItems";
import { strOr } from "./pulseFormat";

export const PulseIndexCards: React.FC<PulseIndexCardsProps> = ({ cards, selectedKey, onSelect, onAskAi }) => {
  const { t } = useTranslation();
  const { askChainAi } = usePulseIndexCards({ onAskAi });

  if (!cards || cards.length === 0) {
    return (
      <div
        className="px-3 py-2.5 bg-[var(--bg-surface)]/85 border border-[var(--border)] rounded-[2px] text-[var(--text-secondary)]"
        style={{ fontSize: "var(--fs-sm)" }}
      >
        {t("monitor.pulse.noCardsHint")}
      </div>
    );
  }

  const isChainMode =
    "spread_7d" in cards[0] || "product_chg_7d" in cards[0] || "cost_chg_7d" in cards[0];

  if (isChainMode) {
    return (
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-2">
        {cards.map((card, idx) => {
          const key = strOr(card.key, `chain_${idx}`);
          return (
            <PulseChainCard
              key={key}
              card={card}
              idx={idx}
              cardKey={key}
              selectedKey={selectedKey}
              onSelect={onSelect}
              onAskAi={askChainAi}
            />
          );
        })}
      </div>
    );
  }

  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5 gap-2">
      {cards.map((card, idx) => {
        const key = strOr(card.key, `idx_${idx}`);
        return (
          <PulseIndexCard
            key={key}
            card={card}
            idx={idx}
            cardKey={key}
            selectedKey={selectedKey}
            onSelect={onSelect}
          />
        );
      })}
    </div>
  );
};
