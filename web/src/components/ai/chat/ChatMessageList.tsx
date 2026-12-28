/** AI 助手停靠栏的消息流：空会话提示与逐条消息渲染。 */
import React from "react";
import { useTranslation } from "react-i18next";
import { RhineIcon } from "../../ui/RhineIcon";
import { MessageItem } from "./MessageItem";
import type { AiChatController } from "./useAiChat";

type ChatMessageListProps = Pick<
  AiChatController,
  "messages" | "running" | "isEmptySession" | "sendPrompt" | "pushToast" | "setNav" | "scrollRef" | "handleScroll"
> & {
  onCompactAndRetry?: (prompt: string) => void;
  onOpenSettings?: () => void;
  onUndoAction?: (undoToken?: string) => void;
  onEntityClick?: (entity: { type: "plan" | "contract" | "item"; value: string }) => void;
};

export const ChatMessageList: React.FC<ChatMessageListProps> = ({
  messages,
  running,
  isEmptySession,
  sendPrompt,
  pushToast,
  setNav,
  scrollRef,
  handleScroll,
  onCompactAndRetry,
  onOpenSettings,
  onUndoAction,
  onEntityClick,
}) => {
  const { t } = useTranslation();
  return (
  <div ref={scrollRef} onScroll={handleScroll} className="flex-1 overflow-auto p-3 space-y-2.5">
    {isEmptySession && (
      <div className="h-full flex flex-col items-center justify-center text-center px-4 text-[var(--text-secondary)] space-y-2.5">
        <RhineIcon name="spiral" size={26} className="text-[var(--accent-cyan)]/70" />
        <div style={{ fontSize: "var(--fs-base)" }}>
          {t("common.ai.empty.hint")}
        </div>
        <div style={{ fontSize: "var(--fs-xs)" }} className="opacity-75">
          {t("common.ai.empty.shortcuts")}
        </div>
        <div className="flex flex-col gap-1.5 w-full max-w-[300px] pt-1">
          {(["mfg", "trade", "plans"] as const).map((k) => {
            const promptText = t(`onboarding.aiPrompts.${k}`);
            return (
              <button
                key={k}
                type="button"
                onClick={() => void sendPrompt(promptText)}
                className="px-3 py-1.5 text-left text-[11px] rounded-[3px] border border-[var(--border)] bg-[var(--bg-surface)] hover:border-[var(--primary)] hover:text-[var(--text-bright)] cursor-pointer transition-colors"
              >
                {promptText}
              </button>
            );
          })}
        </div>
      </div>
    )}

    {messages.map((msg, i) => {
      const isUser = msg.role === "user";
      const isLast = i === messages.length - 1;
      const isPending = running && isLast && !isUser;
      const prevUser = !isUser && i > 0 && messages[i - 1]?.role === "user" ? messages[i - 1] : null;
      return (
        <MessageItem
          key={i}
          msg={msg}
          isUser={isUser}
          isLast={isLast}
          isPending={isPending}
          prevUser={prevUser}
          running={running}
          sendPrompt={sendPrompt}
          pushToast={pushToast}
          setNav={setNav}
          onCompactRetry={prevUser && onCompactAndRetry ? () => onCompactAndRetry(prevUser.content) : undefined}
          onOpenSettings={onOpenSettings}
          onUndoAction={onUndoAction ? (action) => onUndoAction(action.undo_token ?? action.undoToken) : undefined}
          onEntityClick={onEntityClick}
        />
      );
    })}
  </div>
  );
};
