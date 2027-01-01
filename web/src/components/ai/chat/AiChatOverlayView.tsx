/** AI 助手视图容器：根容器、扫描线样式、历史会话抽屉编排与各展示子组件集成。 */
import React, { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { ChatHeader } from "./ChatHeader";
import { ChatMessageList } from "./ChatMessageList";
import { Composer } from "./Composer";
import { ContextNotice } from "./ContextNotice";
import { ContextPillBar } from "./ContextPillBar";
import { ProposalPanel } from "./ProposalPanel";
import { QuickPrompts } from "./QuickPrompts";
import { SessionDrawer } from "./SessionDrawer";
import { StatusBar } from "./StatusBar";
import type { AiChatController } from "./useAiChat";

export type AiChatOverlayViewProps = AiChatController & {
  standalone?: boolean;
  onToggleWidthPreset?: () => void;
  onPopout?: () => void;
  onDockBack?: () => void;
};

export const AiChatOverlayView: React.FC<AiChatOverlayViewProps> = ({
  standalone = false,
  onToggleWidthPreset,
  onPopout,
  onDockBack,
  ...chat
}) => {
  const { t } = useTranslation();
  const rootRef = useRef<HTMLDivElement>(null);
  const [isWide, setIsWide] = useState<boolean>(standalone);
  const [drawerOpen, setDrawerOpen] = useState<boolean>(standalone);
  const userToggledRef = useRef(false);

  useEffect(() => {
    const el = rootRef.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver((entries) => {
      const width = entries[0]?.contentRect?.width ?? 0;
      const wide = standalone || width >= 680;
      setIsWide((prev) => {
        if (prev !== wide && !userToggledRef.current) {
          setDrawerOpen(wide);
        }
        return wide;
      });
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, [standalone]);

  const {
    scanTick,
    aiConfigured,
    sessions,
    activeSessionId,
    activeSession,
    runningBySession,
    unreadDoneSessions,
    executionMode,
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

  const rawTitle = activeSession?.title?.trim() || "";
  const sessionTitle =
    !rawTitle || rawTitle === "\u9ed8\u8ba4\u5bf9\u8bdd" || rawTitle === "\u65b0\u5bf9\u8bdd"
      ? t("common.ai.session.newTitle")
      : rawTitle;
  const pinnedOpen = isWide && drawerOpen;

  return (
    <div
      ref={rootRef}
      data-ai-chat-root="true"
      className="flex flex-col h-full min-h-0 relative overflow-hidden"
      style={{ fontSize: "var(--fs-base)" }}
    >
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
        sessionTitle={sessionTitle}
        drawerOpen={drawerOpen}
        onToggleDrawer={() => {
          userToggledRef.current = true;
          setDrawerOpen((v) => !v);
        }}
        onRenameSession={(title) => {
          if (activeSessionId) void chat.handleRenameSession(activeSessionId, title);
        }}
        executionMode={executionMode}
        onChangeExecutionMode={chat.setExecutionMode}
        standalone={standalone}
        onToggleWidthPreset={onToggleWidthPreset}
        onPopout={onPopout}
        onDockBack={onDockBack}
        onNewSession={() => void chat.handleNewSession()}
        onExportMarkdown={() => void chat.handleExportMarkdown()}
        onClearSession={() => void chat.handleClearSession()}
        onOpenSettings={() => chat.openDialog("settings", 2)}
        onClose={() => chat.setAiOpen(false)}
      />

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

      <div className="flex-1 min-h-0 flex relative overflow-hidden">
        <SessionDrawer
          open={drawerOpen}
          pinnedOpen={pinnedOpen}
          sessions={sessions}
          activeSessionId={activeSessionId}
          runningBySession={runningBySession}
          unreadDoneSessions={unreadDoneSessions}
          onClose={() => {
            userToggledRef.current = true;
            setDrawerOpen(false);
          }}
          onNewSession={() => void chat.handleNewSession()}
          onSwitchSession={(sid) => void chat.handleSwitchSession(sid)}
          onDeleteSession={(sid) => void chat.handleDeleteSessionById(sid)}
          onRenameSession={(sid, title) => void chat.handleRenameSession(sid, title)}
          onTogglePinSession={(sid, pinned) => void chat.handleTogglePinSession(sid, pinned)}
          onSearchSessions={chat.handleSearchSessions}
        />

        <div className="flex-1 min-w-0 min-h-0 flex flex-col relative overflow-hidden">
          <ChatMessageList
            messages={messages}
            running={running}
            isEmptySession={isEmptySession}
            sendPrompt={chat.sendPrompt}
            pushToast={chat.pushToast}
            setNav={chat.setNav}
            scrollRef={scrollRef}
            handleScroll={handleScroll}
            onCompactAndRetry={(prompt) => {
              void (async () => {
                await chat.handleCompactSession();
                void chat.sendPrompt(prompt, null, { regenerate: true });
              })();
            }}
            onOpenSettings={() => chat.openDialog("settings", 2)}
            onUndoAction={(token) => void chat.handleUndoAction(token)}
            onEntityClick={(entity) => {
              if (entity.type === "plan") chat.setNav("industry");
              else if (entity.type === "contract") chat.setNav("contract");
              else chat.setNav("query");
            }}
          />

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

          {contextPills.length > 0 && (
            <ContextPillBar contextPills={contextPills} removeContextPill={chat.removeContextPill} />
          )}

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

          {isEmptySession && !running && quickPrompts.length > 0 && (
            <QuickPrompts quickPrompts={quickPrompts} sendPrompt={chat.sendPrompt} />
          )}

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
            stopStream={() => chat.stopStream()}
            contextRatio={chat.contextRatio}
            contextCompacted={chat.contextCompacted}
            onOpenSettings={() => chat.openDialog("settings", 2)}
            onAttachImage={(dataUrl) => chat.setPastedImage(dataUrl)}
            active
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
      </div>
    </div>
  );
};
