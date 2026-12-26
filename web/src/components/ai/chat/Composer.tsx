/** AI 助手停靠栏的底部输入区：待发送图片、附图/换图、文本框、发送/停止与上下文进度条。 */
import React from "react";
import { useTranslation } from "react-i18next";
import { RhineButton } from "../../ui/RhineControls";
import type { AiChatController } from "./useAiChat";

type ComposerProps = Pick<
  AiChatController,
  | "pastedImage"
  | "setPastedImage"
  | "fileInputRef"
  | "handlePickImage"
  | "supportsImage"
  | "running"
  | "input"
  | "setInput"
  | "handlePaste"
  | "sendPrompt"
  | "stopStream"
  | "contextRatio"
  | "contextCompacted"
>;

export const Composer: React.FC<ComposerProps> = ({
  pastedImage,
  setPastedImage,
  fileInputRef,
  handlePickImage,
  supportsImage,
  running,
  input,
  setInput,
  handlePaste,
  sendPrompt,
  stopStream,
  contextRatio,
  contextCompacted,
}) => {
  const { t } = useTranslation();
  return (
  <div className="shrink-0 px-3 py-2 border-t border-[var(--border)] bg-[var(--bg-surface)] space-y-1.5">
    {pastedImage && (
      <div className="relative inline-block border border-[var(--border)] rounded-[2px] p-1 bg-[var(--bg-dark)]">
        <img src={pastedImage} alt={t("common.ai.composer.pendingImageAlt")} className="max-h-20 rounded-[2px]" />
        <button
          type="button"
          onClick={() => setPastedImage(null)}
          className="absolute -top-1.5 -right-1.5 w-4 h-4 rounded-full bg-[var(--accent-red)] text-white flex items-center justify-center cursor-pointer"
          style={{ fontSize: "var(--fs-xs)" }}
          aria-label={t("common.ai.composer.removeImage")}
        >
          ×
        </button>
      </div>
    )}

    <div className="flex gap-1.5 items-end">
      <input ref={fileInputRef} type="file" accept="image/*" onChange={handlePickImage} className="hidden" />
      <RhineButton
        size="compact"
        title={
          supportsImage
            ? t("common.ai.composer.attachTooltip")
            : t("common.ai.composer.imageUnsupportedTooltip")
        }
        onClick={() => fileInputRef.current?.click()}
        disabled={running || !supportsImage}
      >
        {pastedImage ? t("common.ai.composer.replace") : t("common.ai.composer.attach")}
      </RhineButton>
      <textarea
        rows={2}
        value={input}
        onChange={(e) => setInput(e.target.value)}
        onPaste={handlePaste}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            void sendPrompt(input, pastedImage);
          }
        }}
        placeholder={
          running
            ? t("common.ai.composer.placeholderRunning")
            : t("common.ai.composer.placeholderIdle")
        }
        style={{ fontSize: "var(--fs-base)" }}
        className="flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1.5 outline-none focus:border-[var(--primary)] resize-none selectable"
      />
      {running ? (
        <RhineButton variant="danger" size="compact" onClick={stopStream}>
          {t("shell.stop")}
        </RhineButton>
      ) : (
        <RhineButton
          variant="primary"
          size="compact"
          disabled={!input.trim() && !pastedImage}
          onClick={() => void sendPrompt(input, pastedImage)}
        >
          {t("common.actions.send")}
        </RhineButton>
      )}
    </div>

    {/* Token 上下文进度条 */}
    {contextRatio > 0 && (
      <div className="h-[3px] w-full rounded-[1px] bg-[var(--bg-surface-light)] overflow-hidden">
        <div
          className="h-full transition-all duration-200"
          style={{
            width: `${Math.round(contextRatio * 100)}%`,
            backgroundColor:
              contextRatio >= 0.75
                ? "var(--accent-orange)"
                : contextCompacted
                ? "var(--accent-cyan)"
                : "var(--primary)",
          }}
        />
      </div>
    )}
  </div>
  );
};
