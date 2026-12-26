/** AI 助手停靠栏底栏：运行状态、模型名、上下文 Tokens 与今日用量。 */
import React from "react";
import { useTranslation } from "react-i18next";
import type { AiChatController } from "./useAiChat";

type StatusBarProps = Pick<
  AiChatController,
  | "statusText"
  | "aiConfigured"
  | "aiModelName"
  | "contextTokensText"
  | "contextRatio"
  | "contextCompacted"
  | "usageText"
  | "messages"
>;

export const StatusBar: React.FC<StatusBarProps> = ({
  statusText,
  aiConfigured,
  aiModelName,
  contextTokensText,
  contextRatio,
  contextCompacted,
  usageText,
  messages,
}) => {
  const { t } = useTranslation();
  return (
  <div
    className="shrink-0 h-[24px] px-3 border-t border-[var(--border)] bg-[var(--bg-surface)] flex items-center justify-between gap-2 text-[var(--text-secondary)]"
    style={{ fontSize: "var(--fs-xs)" }}
  >
    <span className="truncate flex-1">
      {statusText ||
        t("common.ai.status.model", {
          model: aiConfigured ? aiModelName || t("common.ai.status.configured") : t("common.ai.status.localReadonly"),
        })}
    </span>
    {contextTokensText && (
      <span
        className={`shrink-0 tabular-nums ${
          contextRatio >= 0.75
            ? "text-[var(--accent-orange)]"
            : contextCompacted
            ? "text-[var(--accent-cyan)]"
            : "text-[var(--text-secondary)]"
        }`}
      >
        {contextTokensText}
      </span>
    )}
    <span className="shrink-0 tabular-nums">
      {usageText || t("common.ai.status.count", { count: messages.length })}
    </span>
  </div>
  );
};
