/** AI 助手停靠栏的底部输入区：支持全局 Ctrl+V 粘贴截图、拖拽图片、大图自动压缩、视觉能力提醒与发送/停止。 */
import React, { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useShellStore } from "../../../stores/useShellStore";
import { isImeEnter } from "../../../lib/ime";
import { MAX_IMAGE_BYTES } from "./constants";
import { RhineButton } from "../../ui/RhineControls";
import type { AiChatController } from "./useAiChat";

const MAX_RAW_IMAGE_BYTES = 3 * 1024 * 1024;
const MAX_IMAGE_EDGE = 2048;

type BaseComposerProps = Pick<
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

export interface ComposerProps extends BaseComposerProps {
  onOpenSettings?: () => void;
  onAttachImage?: (dataUrl: string) => void;
  active?: boolean;
}

function readBlobAsDataUrl(file: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") resolve(reader.result);
      else reject(new Error("readAsDataURL returned non-string"));
    };
    reader.onerror = () => reject(reader.error || new Error("Failed to read image"));
    reader.readAsDataURL(file);
  });
}

async function compressImageIfNeeded(file: File): Promise<string> {
  const originalDataUrl = await readBlobAsDataUrl(file);
  if (file.size <= MAX_RAW_IMAGE_BYTES) return originalDataUrl;

  return new Promise<string>((resolve) => {
    const img = new Image();
    img.onload = () => {
      try {
        const { naturalWidth: w, naturalHeight: h } = img;
        if (!w || !h) {
          resolve(originalDataUrl);
          return;
        }
        const scale = Math.min(1, MAX_IMAGE_EDGE / Math.max(w, h));
        const targetW = Math.max(1, Math.round(w * scale));
        const targetH = Math.max(1, Math.round(h * scale));
        const canvas = document.createElement("canvas");
        canvas.width = targetW;
        canvas.height = targetH;
        const ctx = canvas.getContext("2d");
        if (!ctx) {
          resolve(originalDataUrl);
          return;
        }
        ctx.drawImage(img, 0, 0, targetW, targetH);
        const preferWebp = file.type === "image/png" || file.type === "image/webp";
        const compressed = preferWebp
          ? canvas.toDataURL("image/webp", 0.85)
          : canvas.toDataURL("image/jpeg", 0.85);
        resolve(compressed.startsWith("data:image/") ? compressed : originalDataUrl);
      } catch {
        resolve(originalDataUrl);
      }
    };
    img.onerror = () => resolve(originalDataUrl);
    img.src = originalDataUrl;
  });
}

function extractImageFileFromDataTransfer(dt: DataTransfer | null): File | null {
  if (!dt) return null;
  if (dt.items && dt.items.length > 0) {
    for (const item of Array.from(dt.items)) {
      if (item.kind === "file" && item.type.startsWith("image/")) {
        const file = item.getAsFile();
        if (file) return file;
      }
    }
  }
  if (dt.files && dt.files.length > 0) {
    for (const file of Array.from(dt.files)) {
      if (file.type.startsWith("image/")) return file;
    }
  }
  return null;
}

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
  onOpenSettings,
  onAttachImage,
  active = true,
}) => {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const [draggingImage, setDraggingImage] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  const attachImageFile = useCallback(
    async (file: File) => {
      if (file.size > MAX_IMAGE_BYTES) {
        pushToast(t("common.ai.image.tooLargeTitle"), t("common.ai.image.tooLargeMessage"), "warning");
        return;
      }
      try {
        const dataUrl = await compressImageIfNeeded(file);
        setPastedImage(dataUrl);
        onAttachImage?.(dataUrl);
      } catch (err) {
        pushToast(t("common.ai.image.unsupportedTitle"), String(err), "error");
      }
    },
    [setPastedImage, onAttachImage, pushToast, t]
  );

  useEffect(() => {
    if (!active) return;
    const onWindowPaste = (e: ClipboardEvent) => {
      const activeEl = document.activeElement;
      const panel = containerRef.current?.closest("[data-ai-chat-root]") ?? containerRef.current;
      if (!panel || !activeEl || !panel.contains(activeEl)) return;
      const file = extractImageFileFromDataTransfer(e.clipboardData);
      if (!file) return;
      e.preventDefault();
      void attachImageFile(file);
    };
    window.addEventListener("paste", onWindowPaste);
    return () => window.removeEventListener("paste", onWindowPaste);
  }, [active, attachImageFile]);

  const handleTextareaPaste = useCallback(
    (e: React.ClipboardEvent<HTMLTextAreaElement>) => {
      const file = extractImageFileFromDataTransfer(e.clipboardData);
      if (file) {
        e.preventDefault();
        e.stopPropagation();
        void attachImageFile(file);
        return;
      }
      handlePaste(e);
    },
    [attachImageFile, handlePaste]
  );

  const handleLocalFileChange = useCallback(
    (e: React.ChangeEvent<HTMLInputElement>) => {
      const file = e.target.files?.[0];
      if (file && file.type.startsWith("image/")) {
        void attachImageFile(file);
        e.target.value = "";
        return;
      }
      handlePickImage(e);
    },
    [attachImageFile, handlePickImage]
  );

  const handleDragOver = useCallback((e: React.DragEvent<HTMLDivElement>) => {
    const hasFiles = Array.from(e.dataTransfer?.types || []).includes("Files");
    if (!hasFiles) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "copy";
    setDraggingImage(true);
  }, []);

  const handleDragLeave = useCallback((e: React.DragEvent<HTMLDivElement>) => {
    if (!e.currentTarget.contains(e.relatedTarget as Node | null)) {
      setDraggingImage(false);
    }
  }, []);

  const handleDrop = useCallback(
    (e: React.DragEvent<HTMLDivElement>) => {
      const file = extractImageFileFromDataTransfer(e.dataTransfer);
      setDraggingImage(false);
      if (!file) return;
      e.preventDefault();
      e.stopPropagation();
      void attachImageFile(file);
    },
    [attachImageFile]
  );

  return (
    <div
      ref={containerRef}
      onDragOver={handleDragOver}
      onDragLeave={handleDragLeave}
      onDrop={handleDrop}
      className={`relative shrink-0 px-3 py-2 border-t bg-[var(--bg-surface)] space-y-1.5 transition-colors ${
        draggingImage
          ? "border-dashed border-2 border-[var(--primary)] bg-[var(--bg-surface-light)]"
          : "border-[var(--border)]"
      }`}
    >
      {draggingImage && (
        <div
          className="pointer-events-none absolute inset-1 z-20 flex items-center justify-center rounded-[2px] border border-dashed border-[var(--primary)] bg-[var(--bg-dark)]/85 text-[var(--primary)] font-medium"
          style={{ fontSize: "var(--fs-sm)" }}
        >
          {t("common.ai.composer.dropToAttach")}
        </div>
      )}

      {pastedImage && (
        <div className="space-y-1">
          <div className="flex items-start gap-2 flex-wrap">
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
            {supportsImage === false && (
              <div
                className="flex-1 min-w-[180px] rounded-[2px] border border-[var(--accent-orange)] bg-[var(--bg-dark)] px-2 py-1 text-[var(--accent-orange)] flex items-center justify-between gap-2 flex-wrap"
                style={{ fontSize: "var(--fs-xs)" }}
              >
                <span>{t("common.ai.composer.visionDisabled")}</span>
                {onOpenSettings && (
                  <button
                    type="button"
                    onClick={onOpenSettings}
                    className="underline font-medium text-[var(--primary)] hover:text-[var(--text-bright)] cursor-pointer"
                  >
                    {t("common.ai.composer.enableInSettings")}
                  </button>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      <div className="flex gap-1.5 items-end">
        <input ref={fileInputRef} type="file" accept="image/*" onChange={handleLocalFileChange} className="hidden" />
        <RhineButton
          size="compact"
          title={
            supportsImage
              ? t("common.ai.composer.attachTooltip")
              : t("common.ai.composer.imageUnsupportedTooltip")
          }
          onClick={() => fileInputRef.current?.click()}
          disabled={running}
        >
          {pastedImage ? t("common.ai.composer.replace") : t("common.ai.composer.attach")}
        </RhineButton>
        <textarea
          rows={2}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onPaste={handleTextareaPaste}
          onKeyDown={(e) => {
            if (isImeEnter(e)) return;
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              if (!running && (input.trim() || pastedImage)) {
                void sendPrompt(input, pastedImage);
              }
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
