/** AI 助手停靠栏的上下文过长/已压缩横幅，提供压缩、新开会话与关闭操作。 */
import React from "react";
import { useTranslation } from "react-i18next";
import { RhineButton } from "../../ui/RhineControls";
import type { AiChatController } from "./useAiChat";

type ContextNoticeProps = Pick<
  AiChatController,
  | "contextCompacted"
  | "contextBannerText"
  | "running"
  | "messages"
  | "compacting"
  | "handleCompactSession"
  | "handleNewSession"
  | "setBannerDismissed"
>;

export const ContextNotice: React.FC<ContextNoticeProps> = ({
  contextCompacted,
  contextBannerText,
  running,
  messages,
  compacting,
  handleCompactSession,
  handleNewSession,
  setBannerDismissed,
}) => {
  const { t } = useTranslation();
  return (
  <div
    className={`shrink-0 mx-3 mb-1.5 px-2 py-1.5 rounded-[2px] bg-[var(--bg-surface-light)] border flex items-center gap-1.5 ${
      contextCompacted ? "border-[var(--accent-cyan)]" : "border-[var(--accent-orange)]"
    }`}
    style={{ fontSize: "var(--fs-xs)" }}
  >
    <span className="flex-1 text-[var(--text-primary)] leading-snug">{contextBannerText}</span>
    {!contextCompacted && !running && messages.length > 6 && (
      <RhineButton size="compact" disabled={compacting} onClick={() => void handleCompactSession()}>
        {compacting ? t("common.ai.context.compacting") : t("common.ai.context.compact")}
      </RhineButton>
    )}
    <RhineButton size="compact" variant="primary" onClick={() => void handleNewSession()}>
      {t("common.ai.context.newSession")}
    </RhineButton>
    <button
      type="button"
      onClick={() => setBannerDismissed(true)}
      className="px-1 text-[var(--text-secondary)] hover:text-[var(--text-bright)] cursor-pointer"
      aria-label={t("common.ai.context.dismiss")}
    >
      ✕
    </button>
  </div>
  );
};
