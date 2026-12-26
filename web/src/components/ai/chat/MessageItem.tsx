/** AI 助手停靠栏的单条消息：图片、工具步骤、思考过程、Markdown 正文与证据芯片。 */
import React from "react";
import { useTranslation } from "react-i18next";
import { copyToClipboard } from "../../../lib/desktop";
import { RhineButton } from "../../ui/RhineControls";
import { routeForTool } from "./helpers";
import { SafeMarkdown } from "./SafeMarkdown";
import type { AiChatController } from "./useAiChat";
import type { ChatMsg } from "./types";

interface MessageItemProps {
  msg: ChatMsg;
  isUser: boolean;
  isLast: boolean;
  isPending: boolean;
  prevUser: ChatMsg | null;
  running: boolean;
  sendPrompt: AiChatController["sendPrompt"];
  pushToast: AiChatController["pushToast"];
  setNav: AiChatController["setNav"];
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
}) => {
  const { t } = useTranslation();
  return (
  <div
    className={`group relative rounded-[2px] border p-2.5 space-y-1.5 ${
      isUser
        ? "ml-8 bg-[var(--bg-surface-light)] border-[var(--border)] text-[var(--text-bright)]"
        : `mr-3 bg-[var(--bg-surface)] ${msg.failed ? "border-[var(--accent-red)]" : "border-[var(--border)]"} text-[var(--text-primary)]`
    }`}
    style={{
      borderLeftWidth: isUser ? 1 : 3,
      borderLeftColor: isUser
        ? "var(--border)"
        : msg.failed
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
        {msg.meta && <span className="truncate opacity-80">{msg.meta}</span>}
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

    {/* 工具步骤卡片（含 duration_ms、运行脉冲与扫描条、点击跳转对应证据页） */}
    {msg.toolSteps && msg.toolSteps.length > 0 && (
      <div className="flex flex-wrap gap-1">
        {msg.toolSteps.map((step, stepIdx) => {
          const targetNav = routeForTool(step.name);
          const clickable = step.status !== "running" && Boolean(targetNav);
          return (
            <button
              key={`${step.name}-${stepIdx}`}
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
              {step.duration_ms && step.duration_ms > 0 ? (
                <span className="opacity-75 tabular-nums">· {step.duration_ms}ms</span>
              ) : null}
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

    {/* 正文 */}
    {msg.content ? (
      <SafeMarkdown text={msg.content} />
    ) : (
      <div className="text-[var(--text-secondary)]">{isPending ? t("common.ai.message.thinking") : ""}</div>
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
  </div>
  );
};
