/** AI 投资简报面板的结构化机会与风险卡片列表展示组件。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { fmtIsk } from "../../../../lib/api";
import { RhineBadge, RhineButton, RhineCard } from "../../../../components/ui/RhineControls";
import type { BriefCard, CardMenuState } from "../../types/aiInvestment";
import {
  cardCategoryTone,
  cardItemName,
  cardTypeId,
  directionBadge,
  numOpt,
  riskTone,
} from "./aiInvestmentUtils";

export const AiInvestmentOpportunityCards: React.FC<{
  cards: BriefCard[];
  degraded?: boolean;
  watchedIds: Set<number>;
  showAskAi: boolean;
  onSelectItem?: (typeId: number, name: string) => void;
  onAskCard: (card: BriefCard) => void;
  onAddWatchlist: (card: BriefCard) => Promise<void>;
  onCopyMultibuy: (name: string) => void;
  onOpenCardMenu: (menu: CardMenuState) => void;
}> = ({
  cards,
  degraded,
  watchedIds,
  showAskAi,
  onSelectItem,
  onAskCard,
  onAddWatchlist,
  onCopyMultibuy,
  onOpenCardMenu,
}) => {
  const { t } = useTranslation();
  return (
    <RhineCard
      title={t("monitor.ai.cardsTitle", { count: cards.length })}
      extra={degraded ? <RhineBadge tone="yellow">{t("monitor.ai.degradedBadge")}</RhineBadge> : undefined}
      className="shrink-0"
    >
      <div className="p-2.5 flex flex-col gap-2">
        {cards.length === 0 ? (
          <div className="py-6 text-center text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
            {t("monitor.ai.cardsEmpty")}
          </div>
        ) : (
          cards.map((card, idx) => {
            const tid = cardTypeId(card);
            const name = cardItemName(card);
            const dir = directionBadge(card.direction);
            const buyLine = numOpt(card.buyLine ?? card.buy_line);
            const sellLine = numOpt(card.sellLine ?? card.sell_line);
            const stopLoss = numOpt(card.stopLoss ?? card.stop_loss);
            const roi =
              card.expectedRoiPct !== null && card.expectedRoiPct !== undefined && Number.isFinite(Number(card.expectedRoiPct))
                ? Number(card.expectedRoiPct)
                : null;
            const watched = tid > 0 && watchedIds.has(tid);

            return (
              <div
                key={`${tid}-${idx}`}
                onContextMenu={(ev) => {
                  ev.preventDefault();
                  onOpenCardMenu({ x: ev.clientX, y: ev.clientY, card });
                }}
                className="bg-[var(--bg-dark)] border border-[var(--border)] rounded-[2px] p-2.5 flex flex-col gap-1.5 hover:border-[var(--primary)]/50 transition-colors"
              >
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <div className="flex items-center gap-2 min-w-0">
                    <RhineBadge tone={cardCategoryTone(card)}>
                      {card.category || t("monitor.ai.categoryFallback")}
                    </RhineBadge>
                    <span className="font-semibold text-[var(--text-bright)] truncate" style={{ fontSize: "var(--fs-base)" }}>
                      {card.title || name}
                    </span>
                  </div>
                  <div className="flex items-center gap-1 shrink-0">
                    {tid > 0 && (
                      <RhineButton size="compact" onClick={() => onSelectItem?.(tid, name)}>
                        {t("monitor.common.kline")}
                      </RhineButton>
                    )}
                    {tid > 0 && (
                      <RhineButton
                        size="compact"
                        variant={watched ? "primary" : "default"}
                        onClick={() => void onAddWatchlist(card)}
                      >
                        {watched ? t("monitor.ai.watchedBadge") : t("monitor.ai.followAlert")}
                      </RhineButton>
                    )}
                    {showAskAi && (
                      <RhineButton size="compact" onClick={() => onAskCard(card)}>
                        {t("monitor.ai.pushToAiQa")}
                      </RhineButton>
                    )}
                    {name && (
                      <RhineButton size="compact" onClick={() => onCopyMultibuy(name)}>
                        {t("monitor.common.copyMultibuy")}
                      </RhineButton>
                    )}
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-1.5">
                  {dir && <RhineBadge tone={dir.tone}>{t(dir.labelKey)}</RhineBadge>}
                  {card.horizon && <RhineBadge tone="neutral">{card.horizon}</RhineBadge>}
                  {card.confidence !== undefined && card.confidence > 0 && (
                    <RhineBadge tone={card.confidence >= 75 ? "cyan" : "neutral"}>
                      {t("monitor.ai.confidence", { confidence: card.confidence })}
                    </RhineBadge>
                  )}
                  {card.riskLevel && (
                    <RhineBadge tone={riskTone(card.riskLevel)}>
                      {card.riskLevel.includes("风险")
                        ? card.riskLevel
                        : t("monitor.ai.riskSuffix", { risk: card.riskLevel })}
                    </RhineBadge>
                  )}
                  {card.diffBadge && <RhineBadge tone="cyan">{card.diffBadge}</RhineBadge>}
                </div>

                {(buyLine !== null || sellLine !== null || stopLoss !== null || roi !== null || card.currentPriceText) && (
                  <div
                    className="flex flex-wrap items-center gap-3 px-2 py-1 bg-[var(--bg-surface)] border border-[var(--border)]/60 rounded-[2px] tabular-nums"
                    style={{ fontSize: "var(--fs-sm)" }}
                  >
                    {card.currentPriceText && (
                      <span className="text-[var(--text-primary)]">
                        {t("monitor.common.priceNow")} {card.currentPriceText}
                      </span>
                    )}
                    {buyLine !== null && (
                      <span className="text-[var(--accent-green)] font-semibold">
                        {t("monitor.ai.entryPrice", { price: fmtIsk(buyLine, 2) })}
                      </span>
                    )}
                    {sellLine !== null && (
                      <span className="text-[var(--accent-cyan)] font-semibold">
                        {t("monitor.ai.takeProfitPrice", { price: fmtIsk(sellLine, 2) })}
                      </span>
                    )}
                    {stopLoss !== null && (
                      <span className="text-[var(--accent-red)]">
                        {t("monitor.ai.stopLossPrice", { price: fmtIsk(stopLoss, 2) })}
                      </span>
                    )}
                    {roi !== null && (
                      <span
                        className={`font-semibold ${
                          roi >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"
                        }`}
                      >
                        {t("monitor.ai.expectedRoi", { sign: roi >= 0 ? "+" : "", roi: roi.toFixed(1) })}
                      </span>
                    )}
                  </div>
                )}

                {card.reason && (
                  <div className="text-[var(--text-primary)]" style={{ fontSize: "var(--fs-sm)" }}>
                    {card.reason}
                  </div>
                )}
                {card.evidence && (
                  <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                    {t("monitor.ai.evidencePrefix", { evidence: card.evidence })}
                  </div>
                )}
                {card.actionHint && (
                  <div className="text-[var(--accent-cyan)] font-semibold" style={{ fontSize: "var(--fs-sm)" }}>
                    {t("monitor.ai.actionHintPrefix", { hint: card.actionHint })}
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>
    </RhineCard>
  );
};
