/** AI 助手停靠栏的单条消息：图片、工具步骤、思考过程、Markdown 正文、结构化错误卡片与自动执行审计条。 */
import React from "react";
import { useTranslation } from "react-i18next";
import i18n from "../../../i18n";
import { copyToClipboard } from "../../../lib/desktop";
import type { NavKey } from "../../../theme/tokens";
import { RhineButton } from "../../ui/RhineControls";
import { normalizeNav, routeForTool } from "./helpers";
import { SafeMarkdown, type MarkdownEntityPayload } from "./SafeMarkdown";
import type { AiChatController } from "./useAiChat";
import type { ChatErrorInfo, ChatMsg, ExecutedAction, ToolStep } from "./types";

interface ExtendedToolStep extends ToolStep {
  call_id?: string;
}

interface MessageErrorInfo extends Partial<ChatErrorInfo> {
  title?: string;
  reason?: string;
}

interface ExecutedActionItem extends Partial<ExecutedAction> {
  id?: string;
  label?: string;
  summary?: string;
  title?: string;
  undoToken?: string;
  targetNav?: string;
  undone?: boolean;
}

type ExtendedMeta =
  | string
  | {
      mode?: string;
      status?: string;
      online?: boolean;
      tool_count?: number;
      toolCount?: number;
      tokens?: number;
      total_tokens?: number;
      totalTokens?: number;
      duration_ms?: number;
      model?: string;
      text?: string;
      [key: string]: unknown;
    };

export type ExtendedChatMsg = Omit<ChatMsg, "meta" | "toolSteps" | "errorInfo" | "executedActions"> & {
  meta?: ExtendedMeta;
  toolSteps?: ExtendedToolStep[];
  errorInfo?: MessageErrorInfo;
  executedActions?: ExecutedActionItem[];
};

interface MessageItemProps {
  msg: ExtendedChatMsg;
  isUser: boolean;
  isLast: boolean;
  isPending: boolean;
  prevUser: ChatMsg | null;
  running: boolean;
  sendPrompt: AiChatController["sendPrompt"];
  pushToast: AiChatController["pushToast"];
  setNav: AiChatController["setNav"];
  onEntityClick?: (entity: MarkdownEntityPayload) => void;
  onCompactRetry?: () => void;
  onOpenSettings?: () => void;
  onUndoAction?: (action: ExecutedActionItem, index: number) => void;
  onNavigateAction?: (nav: NavKey, action: ExecutedActionItem) => void;
}

function formatMeta(meta: ExtendedMeta | undefined): string {
  if (!meta) return "";
  if (typeof meta === "string") return meta;
  if (typeof meta.text === "string" && meta.text.trim()) return meta.text.trim();

  const parts: string[] = [];
  if (typeof meta.mode === "string" && meta.mode.trim()) {
    parts.push(meta.mode.trim());
  } else if (typeof meta.status === "string" && meta.status.trim()) {
    parts.push(meta.status.trim());
  } else if (typeof meta.online === "boolean") {
    parts.push(meta.online ? i18n.t("common.ai.message.online") : i18n.t("common.ai.message.offline"));
  }

  const toolCount = Number(meta.tool_count ?? meta.toolCount ?? 0);
  if (Number.isFinite(toolCount) && toolCount > 0) {
    parts.push(i18n.t("common.ai.message.toolCount", { count: toolCount }));
  }

  const tokens = Number(meta.tokens ?? meta.total_tokens ?? meta.totalTokens ?? 0);
  if (Number.isFinite(tokens) && tokens > 0) {
    parts.push(tokens >= 1000 ? `${(tokens / 1000).toFixed(1)}k tokens` : `${tokens} tokens`);
  }

  const durationMs = Number(meta.duration_ms ?? 0);
  if (Number.isFinite(durationMs) && durationMs > 0) {
    parts.push(durationMs >= 1000 ? `${(durationMs / 1000).toFixed(1)}s` : `${durationMs}ms`);
  }

  if (typeof meta.model === "string" && meta.model.trim() && parts.length === 0) {
    parts.push(meta.model.trim());
  }

  return parts.join(" · ");
}

export const MessageItem: React.FC<MessageItemProps> = ({
  msg,
  isUser,
  isLast,
  isPending,
  prevUser,
  running,
  sendPrompt,
  pushToast,
  setNav,
  onEntityClick,
  onCompactRetry,
  onOpenSettings,
  onUndoAction,
  onNavigateAction,
}) => {
  const { t } = useTranslation();
  const metaText = formatMeta(msg.meta);
  const showErrorCard = !isUser && (Boolean(msg.failed) || Boolean(msg.errorInfo));
  const errorTitle =
    msg.errorInfo?.title ||
    (msg.errorInfo?.code
      ? t("common.ai.message.requestFailedCode", { code: msg.errorInfo.code })
      : t("common.ai.message.requestFailed"));
  const errorReason = msg.errorInfo?.reason || msg.errorInfo?.message || (msg.failed ? msg.content : "");
  const errorHint = msg.errorInfo?.hint;

  return (
    <div
      className={`group relative rounded-[2px] border p-2.5 space-y-1.5 ${
        isUser
          ? "ml-8 bg-[var(--bg-surface-light)] border-[var(--border)] text-[var(--text-bright)]"
          : `mr-3 bg-[var(--bg-surface)] ${
              msg.failed || msg.errorInfo ? "border-[var(--accent-red)]" : "border-[var(--border)]"
            } text-[var(--text-primary)]`
      }`}
      style={{
        borderLeftWidth: isUser ? 1 : 3,
        borderLeftColor: isUser
          ? "var(--border)"
          : msg.failed || msg.errorInfo
          ? "var(--accent-red)"
          : isPending
          ? "var(--accent-yellow)"
          : "var(--accent-purple)",
      }}
    >
      {/* 消息头 */}
      <div className="flex items-center justify-between gap-2" style={{ fontSize: "var(--fs-xs)" }}>
        <div className="flex items-center gap-2 min-w-0 text-[var(--text-secondary)]">
          <span>{isUser ? t("common.ai.message.user") : "AI"}</span>
          {metaText && <span className="truncate opacity-80">{metaText}</span>}
        </div>
        {!isUser && !isPending && (
          <div className="flex items-center gap-1.5 shrink-0">
            {isLast && !running && prevUser && (
              <RhineButton
                size="compact"
                onClick={() => void sendPrompt(prevUser.content, prevUser.image || null, { regenerate: true })}
              >
                {t("common.actions.retry")}
              </RhineButton>
            )}
            {msg.content && (
              <RhineButton
                size="compact"
                onClick={async () => {
                  await copyToClipboard(msg.content);
                  pushToast(t("common.ai.message.copiedTitle"), t("common.ai.message.copiedMessage"), "info");
                }}
              >
                {t("common.actions.copy")}
              </RhineButton>
            )}
          </div>
        )}
      </div>

      {msg.image && (
        <img
          src={msg.image}
          alt={t("common.ai.message.imageAlt")}
          className="max-h-36 rounded-[2px] border border-[var(--border)] object-contain"
        />
      )}

      {/* 工具步骤卡片（按 call_id || name+index 区分并发同名工具） */}
      {msg.toolSteps && msg.toolSteps.length > 0 && (
        <div className="flex flex-wrap gap-1">
          {msg.toolSteps.map((step, stepIdx) => {
            const targetNav = routeForTool(step.name);
            const clickable = step.status !== "running" && Boolean(targetNav);
            const stepKey = step.call_id || `${step.name}-${stepIdx}`;
            return (
              <button
                key={stepKey}
                type="button"
                disabled={!clickable}
                title={step.summary || (clickable ? t("common.ai.message.goTo", { nav: targetNav }) : step.name)}
                onClick={() => clickable && targetNav && setNav(targetNav)}
                className={`relative overflow-hidden inline-flex items-center gap-1 px-1.5 py-0.5 rounded-[2px] border text-left transition-colors ${
                  step.status === "error"
                    ? "border-[var(--accent-red)] text-[var(--accent-red)] bg-[var(--bg-surface)]"
                    : step.status === "running"
                    ? "border-[var(--accent-yellow)] text-[var(--text-secondary)] bg-[var(--bg-surface)] animate-pulse"
                    : clickable
                    ? "border-[var(--border)] text-[var(--text-secondary)] bg-[var(--bg-surface)] hover:border-[var(--accent-cyan)] hover:text-[var(--accent-cyan)] cursor-pointer"
                    : "border-[var(--border)] text-[var(--text-secondary)] bg-[var(--bg-surface)]"
                }`}
                style={{ fontSize: "var(--fs-xs)" }}
              >
                <span className={step.status === "running" ? "animate-pulse" : undefined}>
                  {step.status === "running" ? "◌" : step.status === "error" ? "✕" : "✓"}
                </span>
                <span className="font-mono">{step.name}</span>
                {Boolean(step.duration_ms && step.duration_ms > 0) && (
                  <span className="opacity-75 tabular-nums">· {step.duration_ms}ms</span>
                )}
                {step.status === "running" && (
                  <span
                    aria-hidden="true"
                    className="absolute bottom-0 left-0 h-[2px] w-1/2 bg-[var(--primary)] rhine-indeterminate"
                  />
                )}
              </button>
            );
          })}
        </div>
      )}

      {/* 思考过程 */}
      {msg.reasoning && (
        <details
          className="text-[var(--text-secondary)] border border-[var(--border)]/60 rounded-[2px] px-2 py-1"
          style={{ fontSize: "var(--fs-sm)" }}
        >
          <summary className="cursor-pointer select-none">
            {t("common.ai.message.reasoning", { count: msg.reasoning.length })}
          </summary>
          <div className="mt-1 whitespace-pre-wrap break-words selectable leading-relaxed">
            {msg.reasoning}
          </div>
        </details>
      )}

      {/* 结构化错误卡片 */}
      {showErrorCard && (
        <div
          className="rounded-[2px] border border-[var(--accent-red)]/80 bg-[var(--bg-dark)] px-2.5 py-2 space-y-1.5"
          style={{ fontSize: "var(--fs-sm)" }}
        >
          <div className="flex items-center gap-1.5 font-semibold text-[var(--accent-red)]">
            <span aria-hidden="true">!</span>
            <span>{errorTitle}</span>
          </div>
          {errorReason && (
            <div className="text-[var(--text-primary)] break-words leading-relaxed">{errorReason}</div>
          )}
          {errorHint && (
            <div className="text-[var(--text-secondary)] break-words leading-relaxed" style={{ fontSize: "var(--fs-xs)" }}>
              {t("common.ai.message.hintPrefix", { hint: errorHint })}
            </div>
          )}
          {!running && (prevUser || onCompactRetry || onOpenSettings) && (
            <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
              {prevUser && (
                <RhineButton
                  size="compact"
                  onClick={() => void sendPrompt(prevUser.content, prevUser.image || null, { regenerate: true })}
                >
                  {t("common.ai.message.retry")}
                </RhineButton>
              )}
              {onCompactRetry && (
                <RhineButton size="compact" onClick={onCompactRetry}>
                  {t("common.ai.message.compactAndRetry")}
                </RhineButton>
              )}
              {onOpenSettings && (
                <RhineButton size="compact" onClick={onOpenSettings}>
                  {t("common.ai.message.openSettings")}
                </RhineButton>
              )}
            </div>
          )}
        </div>
      )}

      {/* 正文（流式报错时若已输出正文仍予以保留） */}
      {(!showErrorCard || (msg.content && msg.content !== errorReason)) && (
        msg.content ? (
          <SafeMarkdown text={msg.content} onEntityClick={onEntityClick} />
        ) : (
          <div className="text-[var(--text-secondary)]">{isPending ? t("common.ai.message.thinking") : ""}</div>
        )
      )}

      {/* 证据芯片（无 toolSteps 时展示） */}
      {(!msg.toolSteps || msg.toolSteps.length === 0) && msg.evidence && msg.evidence.length > 0 && (
        <div className="flex flex-wrap gap-1 pt-1 border-t border-[var(--border)]/50">
          {msg.evidence.map((chip, idx) => (
            <button
              key={`${chip.label}-${idx}`}
              type="button"
              onClick={() => setNav(chip.nav)}
              className="px-1.5 py-0.5 rounded-[2px] bg-[var(--bg-surface-light)] text-[var(--accent-cyan)] border border-[var(--accent-cyan)] hover:bg-[var(--bg-surface)] cursor-pointer"
              style={{ fontSize: "var(--fs-xs)" }}
            >
              {chip.label} ↗
            </button>
          ))}
        </div>
      )}

      {/* 自动执行审计条 */}
      {msg.executedActions && msg.executedActions.length > 0 && (
        <div className="pt-1.5 border-t border-[var(--border)]/60 space-y-1">
          {msg.executedActions.map((action, idx) => {
            const label =
              action.note ||
              action.summary ||
              action.title ||
              action.label ||
              action.kind ||
              t("common.ai.message.actionFallback");
            const navRaw = action.targetNav || action.target_nav;
            const targetNav = navRaw ? normalizeNav(navRaw) : null;
            const undoToken = action.undoToken || action.undo_token;
            return (
              <div
                key={action.id || `act-${idx}`}
                className="flex items-center justify-between gap-2 px-2 py-1 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)]"
                style={{ fontSize: "var(--fs-xs)" }}
              >
                <span className="truncate text-[var(--text-secondary)]">
                  {action.undone ? t("common.ai.message.actionUndonePrefix") : t("common.ai.message.actionDonePrefix")}
                  <span className="text-[var(--text-primary)]">{label}</span>
                </span>
                <div className="flex items-center gap-1 shrink-0">
                  {!action.undone && (onUndoAction || undoToken) && (
                    <RhineButton
                      size="compact"
                      onClick={() => onUndoAction?.(action, idx)}
                      disabled={!onUndoAction}
                    >
                      {t("common.ai.message.undo")}
                    </RhineButton>
                  )}
                  {targetNav && (
                    <RhineButton
                      size="compact"
                      onClick={() => {
                        if (onNavigateAction) onNavigateAction(targetNav, action);
                        else setNav(targetNav);
                      }}
                    >
                      {t("common.ai.message.view")}
                    </RhineButton>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
