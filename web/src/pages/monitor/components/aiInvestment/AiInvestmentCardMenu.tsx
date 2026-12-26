/** AI 投资简报面板的推荐卡片右键菜单展示组件。 */

import React from "react";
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
}) => (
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
                label: "写入预警线",
                icon: "bell",
                disabled: tid <= 0,
                onClick: () => void onAddWatchlist(c),
              },
              {
                key: "plan-draft",
                label: "生成制造草案",
                icon: "factory",
                disabled: tid <= 0,
                onClick: () => void onCreatePlanDraft(c),
              },
              {
                key: "kline",
                label: "看 K 线",
                icon: "chart-line",
                disabled: tid <= 0,
                onClick: () => onSelectItem?.(tid, name),
              },
              {
                key: "watch",
                label: watched ? "更新关注预警" : "加关注",
                icon: "star",
                disabled: tid <= 0,
                onClick: () => void onAddWatchlist(c),
              },
              { key: "div-1", divider: true },
              {
                key: "copy-mb",
                label: "复制 Multibuy",
                icon: "copy",
                disabled: !name,
                onClick: () => onCopyMultibuy(name),
              },
              ...(showAskAi
                ? [
                    {
                      key: "ask-ai",
                      label: "问 AI",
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
