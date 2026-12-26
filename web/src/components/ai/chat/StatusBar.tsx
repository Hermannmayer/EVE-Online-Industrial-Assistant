/** AI 助手停靠栏底栏：运行状态、模型名、上下文 Tokens 与今日用量。 */
import React from "react";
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
}) => (
  <div
    className="shrink-0 h-[24px] px-3 border-t border-[var(--border)] bg-[var(--bg-surface)] flex items-center justify-between gap-2 text-[var(--text-secondary)]"
    style={{ fontSize: "var(--fs-xs)" }}
  >
    <span className="truncate flex-1">
      {statusText || `模型：${aiConfigured ? aiModelName || "已配置" : "本地只读工具模式"}`}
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
    <span className="shrink-0 tabular-nums">{usageText || `${messages.length} 条`}</span>
  </div>
);
