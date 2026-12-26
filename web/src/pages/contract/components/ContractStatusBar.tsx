/**
 * 合同页状态条与 3px 实时进度条。
 */

import React from "react";

export interface ContractStatusBarProps {
  statusText: string;
  busy: boolean;
  current?: number;
  total?: number;
  taskPct: number | null;
  loading: boolean;
}

export const ContractStatusBar: React.FC<ContractStatusBarProps> = ({
  statusText,
  busy,
  current,
  total,
  taskPct,
  loading,
}) => {
  return (
    <>
      <div className="px-3 pb-1 shrink-0 flex items-center justify-between gap-2 text-[11px] text-[var(--text-secondary)]">
        <span className="truncate">{statusText}</span>
        {busy && taskPct !== null && (
          <span className="tabular-nums shrink-0 text-[var(--primary)]">
            {taskPct}% ({current ?? 0}/{total ?? 0})
          </span>
        )}
      </div>
      <div className="w-full h-[3px] shrink-0 bg-[var(--bg-surface-light)] overflow-hidden relative">
        {(busy || loading) &&
          (taskPct !== null ? (
            <div
              className="h-full bg-[var(--primary)] transition-all duration-200"
              style={{ width: `${taskPct}%` }}
            />
          ) : (
            <div className="h-full w-1/3 bg-[var(--primary)] animate-pulse" />
          ))}
      </div>
    </>
  );
};
