/** 初始化向导的步骤列表与总体进度视图。 */

import React from "react";
import { RhineBadge, RhineButton } from "../../ui/RhineControls";
import { stepMeta, useInitWizardController } from "./initWizardController";

export const InitWizardBody: React.FC<{
  ctrl: ReturnType<typeof useInitWizardController>;
}> = ({ ctrl }) => (
  <div className="flex flex-col h-full gap-3" style={{ fontSize: "var(--fs-base)" }}>
    <div className="flex items-center justify-between gap-2 shrink-0">
      <span className="text-[var(--text-secondary)]">
        实时 SSE 并发检查与下载游戏数据（SDE 单飞复用，已就绪步骤自动跳过）。
      </span>
      <span
        className="shrink-0"
        style={{
          fontSize: "var(--fs-sm)",
          color:
            ctrl.esiStatus.ok === true
              ? "var(--accent-green)"
              : ctrl.esiStatus.ok === false
              ? "var(--accent-red)"
              : "var(--text-secondary)",
        }}
      >
        ● {ctrl.esiStatus.text}
      </span>
    </div>

    <div className="flex-1 min-h-0 overflow-auto space-y-1.5 pr-1">
      {ctrl.steps.map((step) => {
        const meta = stepMeta(step.status);
        const runningStep = step.status === "running";
        const failedStep = step.status === "failed" || step.status === "error";
        const canSkip = !step.critical && (step.status === "pending" || failedStep);
        const pct = Math.min(100, Math.max(0, Number(step.percent ?? 0)));
        return (
          <div
            key={step.key}
            className="flex items-center gap-2.5 px-3 py-2 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)]"
          >
            <span className="w-6 text-center shrink-0" style={{ color: meta.color, fontSize: "var(--fs-md)" }}>
              {meta.icon}
            </span>
            <div className="flex-1 min-w-0">
              <div className="flex items-center gap-1.5 font-semibold text-[var(--text-primary)] truncate">
                <span className="truncate">{step.name || step.label || step.key}</span>
                <RhineBadge tone={step.critical ? "primary" : "neutral"}>
                  {step.critical ? "关键" : "可选"}
                </RhineBadge>
              </div>
              <div className="text-[var(--text-secondary)] truncate" style={{ fontSize: "var(--fs-xs)" }}>
                {step.detail || step.message || (step.status === "completed" ? "已就绪" : step.critical ? "等待中" : "可选")}
              </div>
            </div>

            {runningStep && (
              <div className="relative w-[132px] h-4 shrink-0 rounded-[2px] bg-[var(--bg-surface-light)] border border-[var(--border)] overflow-hidden">
                <div className="h-full bg-[var(--primary)] transition-all duration-150" style={{ width: `${pct}%` }} />
                <span
                  className="absolute inset-0 flex items-center justify-center text-[var(--text-primary)] tabular-nums"
                  style={{ fontSize: "var(--fs-xs)" }}
                >
                  {pct}%
                </span>
              </div>
            )}

            {failedStep && (
              <RhineButton size="compact" onClick={() => void ctrl.runAction({ action: "retry", step: step.key })}>
                重试
              </RhineButton>
            )}

            {canSkip && (
              <RhineButton size="compact" onClick={() => void ctrl.runAction({ action: "skip", step: step.key })}>
                跳过
              </RhineButton>
            )}
          </div>
        );
      })}
    </div>

    <div className="shrink-0 space-y-1">
      <div className="relative h-[22px] w-full rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] overflow-hidden">
        <div className="h-full bg-[var(--primary)] transition-all duration-150" style={{ width: `${ctrl.totalPct}%` }} />
        <div
          className="absolute inset-0 flex items-center justify-center text-[var(--text-primary)] tabular-nums"
          style={{ fontSize: "var(--fs-sm)" }}
        >
          {ctrl.doneCount} / {ctrl.totalCount} ({ctrl.totalPct}%)
        </div>
      </div>
      <div className="flex items-center justify-between text-[var(--text-secondary)] tabular-nums" style={{ fontSize: "var(--fs-xs)" }}>
        <span>{ctrl.etaText}</span>
        {ctrl.criticalDone && !ctrl.allDone && (
          <span className="text-[var(--accent-green)]">关键数据已就绪，可先后台继续进入主界面</span>
        )}
      </div>
    </div>
  </div>
);
