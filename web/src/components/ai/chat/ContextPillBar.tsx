/** AI 助手停靠栏的 @ 实体上下文胶囊栏，点击可移除。 */
import React from "react";
import { useTranslation } from "react-i18next";
import type { AiChatController } from "./useAiChat";

type ContextPillBarProps = Pick<AiChatController, "contextPills" | "removeContextPill">;

export const ContextPillBar: React.FC<ContextPillBarProps> = ({ contextPills, removeContextPill }) => {
  const { t } = useTranslation();
  return (
  <div className="shrink-0 px-3 pb-1.5 flex flex-wrap gap-1">
    {contextPills.map((pill) => (
      <button
        key={pill.id}
        type="button"
        onClick={() => removeContextPill?.(pill.id)}
        title={t("common.ai.context.removePill")}
        className="px-2 py-0.5 rounded-[2px] bg-[var(--bg-surface-light)] border border-[var(--accent-purple)] text-[var(--text-primary)] hover:border-[var(--accent-red)] cursor-pointer"
        style={{ fontSize: "var(--fs-xs)" }}
      >
        @{pill.label} ✕
      </button>
    ))}
  </div>
  );
};
