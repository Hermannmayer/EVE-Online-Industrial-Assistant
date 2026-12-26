/** AI 投资简报面板的推荐卡片右键菜单展示组件。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineContextMenu, type RhineMenuItem } from "../../../../components/ui/RhineContextMenu";
import type { BriefCard, CardMenuState } from "../../types/aiInvestment";
import { cardItemName, cardTypeId } from "./aiInvestmentUtils";

export const AiInvestmentCardMenu: React.FC<{
  cardMenu: CardMenuState | null;
  watchedIds: Set<number>;
  showAskAi: boolean;
  onClose: () => void;
  onAddWatchlist: (card: BriefCard) => Promise<void>;
  onCreatePlanDraft: (card: BriefCard) => Promise<void>;
  onSelectItem?: (typeId: number, name: string) => void;
  onCopyMultibuy: (name: string) => void;
  onAskCard: (card: BriefCard) => void;
}> = ({
  cardMenu,
  watchedIds,
  showAskAi,
  onClose,
  onAddWatchlist,
  onCreatePlanDraft,
  onSelectItem,
  onCopyMultibuy,
  onAskCard,
}) => {
  const { t } = useTranslation();
  return (
    <RhineContextMenu
      open={Boolean(cardMenu)}
      x={cardMenu?.x ?? 0}
      y={cardMenu?.y ?? 0}
      onClose={onClose}
      items={
        cardMenu
          ? (() => {
              const c = cardMenu.card;
              const tid = cardTypeId(c);
              const name = cardItemName(c);
              const watched = tid > 0 && watchedIds.has(tid);
              return [
                {
                  key: "alert-line",
                  label: t("monitor.ai.writeAlertLine"),
                  icon: "bell",
                  disabled: tid <= 0,
                  onClick: () => void onAddWatchlist(c),
                },
                {
                  key: "plan-draft",
                  label: t("monitor.ai.createPlanDraft"),
                  icon: "factory",
                  disabled: tid <= 0,
                  onClick: () => void onCreatePlanDraft(c),
                },
                {
                  key: "kline",
                  label: t("monitor.ai.viewKline"),
                  icon: "chart-line",
                  disabled: tid <= 0,
                  onClick: () => onSelectItem?.(tid, name),
                },
                {
                  key: "watch",
                  label: watched ? t("monitor.ai.updateWatchAlert") : t("monitor.ai.addWatch"),
                  icon: "star",
                  disabled: tid <= 0,
                  onClick: () => void onAddWatchlist(c),
                },
                { key: "div-1", divider: true },
                {
                  key: "copy-mb",
                  label: t("monitor.common.copyMultibuy"),
                  icon: "copy",
                  disabled: !name,
                  onClick: () => onCopyMultibuy(name),
                },
                ...(showAskAi
                  ? [
                      {
                        key: "ask-ai",
                        label: t("monitor.common.askAi"),
                        icon: "lightbulb",
                        onClick: () => onAskCard(c),
                      },
                    ]
                  : []),
              ] satisfies RhineMenuItem[];
            })()
          : []
      }
    />
  );
};
