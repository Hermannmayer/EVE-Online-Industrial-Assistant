/** AI 助手停靠栏视图：根容器、扫描线样式与各纯展示子组件编排。 */
import React from "react";
import { useTranslation } from "react-i18next";
import { ChatHeader } from "./ChatHeader";
import { ChatMessageList } from "./ChatMessageList";
import { Composer } from "./Composer";
import { ContextNotice } from "./ContextNotice";
import { ContextPillBar } from "./ContextPillBar";
import { ProposalPanel } from "./ProposalPanel";
import { QuickPrompts } from "./QuickPrompts";
import { SessionTabs } from "./SessionTabs";
import { StatusBar } from "./StatusBar";
import type { AiChatController } from "./useAiChat";

export const AiChatOverlayView: React.FC<AiChatController> = (chat) => {
  const { t } = useTranslation();
  const {
    scanTick,
    aiConfigured,
    sessions,
    activeSessionId,
    messages,
    running,
    quickPrompts,
    contextPills,
    showContextBanner,
    isEmptySession,
    hasProposals,
    proposalEntries,
    proposalDrafts,
    appliedUndoMap,
    showScrollBottom,
    scrollRef,
    handleScroll,
    scrollToBottom,
  } = chat;

  return (
    <div
      className="flex flex-col h-full min-h-0 relative overflow-hidden"
      style={{ fontSize: "var(--fs-base)" }}
    >
      {/* 展开时 420ms 顶部主色激光扫描线 */}
      {scanTick > 0 && (
        <div
          key={scanTick}
          aria-hidden="true"
          className="pointer-events-none absolute left-0 right-0 z-50 h-6"
          style={{
            top: "-24px",
            background:
              "linear-gradient(180deg, transparent 0%, color-mix(in srgb, var(--primary) 24%, transparent) 78%, var(--primary) 100%)",
            animation: "rhine-ai-scan 420ms cubic-bezier(0.22, 1, 0.36, 1) forwards",
          }}
        />
      )}
      <style>{`
        @keyframes rhine-ai-scan {
          0% { transform: translateY(0); opacity: 0; }
          19% { opacity: 0.85; }
          100% { transform: translateY(calc(100vh + 24px)); opacity: 0; }
        }
      `}</style>

      <ChatHeader
        onNewSession={() => void chat.handleNewSession()}
        onExportMarkdown={() => void chat.handleExportMarkdown()}
        onClearSession={() => void chat.handleClearSession()}
        onOpenSettings={() => chat.openDialog("settings", 2)}
        onClose={() => chat.setAiOpen(false)}
      />

      {/* 未配置提示条 */}
      {aiConfigured === false && (
        <div
          className="shrink-0 px-2.5 py-1.5 bg-[var(--accent-yellow)]/10 border-b border-[var(--accent-yellow)]/30 flex items-center justify-between gap-2"
          style={{ fontSize: "var(--fs-sm)" }}
        >
          <span className="text-[var(--accent-yellow)] truncate">{t("common.ai.unconfiguredBanner")}</span>
          <button
            type="button"
            onClick={() => chat.openDialog("settings", 2)}
            className="shrink-0 px-2 py-0.5 bg-[var(--primary)] text-[var(--text-on-primary)] rounded-[2px] cursor-pointer"
            style={{ fontSize: "var(--fs-xs)" }}
          >
            {t("common.ai.goConfigure")}
          </button>
        </div>
      )}

      {/* 多会话横向可关闭标签栏（≥2 个会话显示） */}
      {sessions.length >= 2 && (
        <SessionTabs
          sessions={sessions}
          activeSessionId={activeSessionId}
          onSwitchSession={(sid) => void chat.handleSwitchSession(sid)}
          onDeleteSession={(sid) => void chat.handleDeleteSessionById(sid)}
          onNewSession={() => void chat.handleNewSession()}
        />
      )}

      {/* 消息流 */}
      <ChatMessageList
        messages={messages}
        running={running}
        isEmptySession={isEmptySession}
        sendPrompt={chat.sendPrompt}
        pushToast={chat.pushToast}
        setNav={chat.setNav}
        scrollRef={scrollRef}
        handleScroll={handleScroll}
      />

      {/* 回到底部悬浮钮 */}
      {showScrollBottom && (
        <button
          type="button"
          onClick={scrollToBottom}
          className="absolute right-4 bottom-36 z-20 px-2.5 py-1 rounded-full bg-[var(--bg-surface-light)] border border-[var(--accent-cyan)] text-[var(--accent-cyan)] shadow-lg cursor-pointer hover:brightness-110"
          style={{ fontSize: "var(--fs-xs)" }}
        >
          {t("common.ai.scrollToBottom")}
        </button>
      )}

      {/* 多提案卡片区域（按 pid 并存，不互相覆盖） */}
      {hasProposals && (
        <ProposalPanel
          proposalEntries={proposalEntries}
          proposalDrafts={proposalDrafts}
          appliedUndoMap={appliedUndoMap}
          running={running}
          setNav={chat.setNav}
          removeProposal={chat.removeProposal}
          updateProposalDraft={chat.updateProposalDraft}
          handleApplyProposal={chat.handleApplyProposal}
          handleUndoProposal={chat.handleUndoProposal}
          handleCopyMultibuy={chat.handleCopyMultibuy}
        />
      )}

      {/* @ 实体上下文胶囊栏 */}
      {contextPills.length > 0 && (
        <ContextPillBar contextPills={contextPills} removeContextPill={chat.removeContextPill} />
      )}

      {/* 上下文过长 / 已压缩横幅 */}
      {showContextBanner && (
        <ContextNotice
          contextCompacted={chat.contextCompacted}
          contextBannerText={chat.contextBannerText}
          running={running}
          messages={messages}
          compacting={chat.compacting}
          handleCompactSession={chat.handleCompactSession}
          handleNewSession={chat.handleNewSession}
          setBannerDismissed={chat.setBannerDismissed}
        />
      )}

      {/* 仅空会话展示快捷提问栏 */}
      {isEmptySession && !running && quickPrompts.length > 0 && (
        <QuickPrompts quickPrompts={quickPrompts} sendPrompt={chat.sendPrompt} />
      )}

      {/* 底部输入区 */}
      <Composer
        pastedImage={chat.pastedImage}
        setPastedImage={chat.setPastedImage}
        fileInputRef={chat.fileInputRef}
        handlePickImage={chat.handlePickImage}
        supportsImage={chat.supportsImage}
        running={running}
        input={chat.input}
        setInput={chat.setInput}
        handlePaste={chat.handlePaste}
        sendPrompt={chat.sendPrompt}
        stopStream={chat.stopStream}
        contextRatio={chat.contextRatio}
        contextCompacted={chat.contextCompacted}
      />

      <StatusBar
        statusText={chat.statusText}
        aiConfigured={aiConfigured}
        aiModelName={chat.aiModelName}
        contextTokensText={chat.contextTokensText}
        contextRatio={chat.contextRatio}
        contextCompacted={chat.contextCompacted}
        usageText={chat.usageText}
        messages={messages}
      />
    </div>
  );
};
