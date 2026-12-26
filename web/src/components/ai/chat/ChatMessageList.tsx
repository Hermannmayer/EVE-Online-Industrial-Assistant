/** AI 助手停靠栏的消息流：空会话提示与逐条消息渲染。 */
import React from "react";
import { RhineIcon } from "../../ui/RhineIcon";
import { MessageItem } from "./MessageItem";
import type { AiChatController } from "./useAiChat";

type ChatMessageListProps = Pick<
  AiChatController,
  "messages" | "running" | "isEmptySession" | "sendPrompt" | "pushToast" | "setNav" | "scrollRef" | "handleScroll"
>;

export const ChatMessageList: React.FC<ChatMessageListProps> = ({
  messages,
  running,
  isEmptySession,
  sendPrompt,
  pushToast,
  setNav,
  scrollRef,
  handleScroll,
}) => (
  <div ref={scrollRef} onScroll={handleScroll} className="flex-1 overflow-auto p-3 space-y-2.5">
    {isEmptySession && (
      <div className="h-full flex flex-col items-center justify-center text-center px-4 text-[var(--text-secondary)] space-y-2">
        <RhineIcon name="spiral" size={26} className="text-[var(--accent-cyan)]/70" />
        <div style={{ fontSize: "var(--fs-base)" }}>
          查询库存、蓝图、排产、化矿或行情；写入操作需手动确认。
        </div>
        <div style={{ fontSize: "var(--fs-xs)" }} className="opacity-75">
          Ctrl+/ 开关 · Esc 关闭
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
        />
      );
    })}
  </div>
);
