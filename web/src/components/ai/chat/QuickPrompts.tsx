/** AI 助手停靠栏的快捷提问栏，仅空会话且未生成时展示。 */
import React from "react";
import type { AiChatController } from "./useAiChat";

type QuickPromptsProps = Pick<AiChatController, "quickPrompts" | "sendPrompt">;

export const QuickPrompts: React.FC<QuickPromptsProps> = ({ quickPrompts, sendPrompt }) => (
  <div className="shrink-0 px-3 pb-1.5 flex flex-wrap gap-1">
    {quickPrompts.map((p) => (
      <button
        key={p}
        type="button"
        onClick={() => void sendPrompt(p)}
        className="px-2 py-0.5 rounded-[2px] bg-[var(--bg-surface-light)] border border-[var(--border)] text-[var(--text-primary)] hover:border-[var(--primary)]/60 cursor-pointer"
        style={{ fontSize: "var(--fs-xs)" }}
      >
        {p}
      </button>
    ))}
  </div>
);
