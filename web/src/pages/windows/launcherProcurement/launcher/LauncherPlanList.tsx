/**
 * LauncherWindow 的 L3 产线列表区：层级缩进、状态徽章、时长倒计时与右侧动作槽。
 */

import React, { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { RhineBadge, RhineButton, RhineSelect } from "../../../../components/ui/RhineControls";
import { ItemIcon } from "../../../../components/ui/RhineIcon";
import { copyToClipboard, formatBlueprintGameName } from "../../../../lib/desktop";
import type { LauncherContextMenu, LauncherPlanRow } from "../types";
import { fmtHms } from "./helpers";

const LiveRemainingText: React.FC<{ initialSec: number; resetKey: number }> = React.memo(
  ({ initialSec, resetKey }) => {
    const { t } = useTranslation();
    const [rem, setRem] = useState(initialSec);
    useEffect(() => {
      setRem(initialSec);
      if (initialSec <= 0) return;
      const endMs = Date.now() + initialSec * 1000;
      const timer = window.setInterval(() => {
        if (document.hidden) return;
        setRem(Math.max(0, Math.round((endMs - Date.now()) / 1000)));
      }, 1000);
      return () => window.clearInterval(timer);
    }, [initialSec, resetKey]);
    if (rem <= 0) {
      return <span className="text-[var(--accent-red)] font-medium">{t("windows.launcher.planList.overdue")}</span>;
    }
    return <>{t("windows.launcher.planList.remaining", { time: fmtHms(rem) })}</>;
  }
);

export interface LauncherPlanListProps {
  listScrollRef: React.RefObject<HTMLDivElement | null>;
  visiblePlans: LauncherPlanRow[];
  selectedId: number | null;
  collapsedGroups: Set<number>;
  executorChoices: Record<number, string>;
  tickOffset: number;
  onSelect: (id: number) => void;
  onContextMenu: (menu: LauncherContextMenu) => void;
  onCopyName: (text: string) => void;
  onToggleGroup: (gid: number) => void;
  onComplete: (plan: LauncherPlanRow) => void;
  onStart: (plan: LauncherPlanRow) => void;
  onBlockedClick: (plan: LauncherPlanRow) => void;
  onExecutorChange: (planId: number, charName: string) => void;
}

export const LauncherPlanList: React.FC<LauncherPlanListProps> = ({
  listScrollRef,
  visiblePlans,
  selectedId,
  collapsedGroups,
  executorChoices,
  tickOffset,
  onSelect,
  onContextMenu,
  onCopyName,
  onToggleGroup,
  onComplete,
  onStart,
  onBlockedClick,
  onExecutorChange,
}) => {
  const { t } = useTranslation();
  return (
    <div
      ref={listScrollRef}
      className="flex-1 min-h-0 overflow-auto space-y-1 px-0.5"
    >
      {visiblePlans.length === 0 ? (
        <div className="py-12 text-center text-[13px] text-[var(--text-secondary)]">
          {t("windows.launcher.planList.empty")}
        </div>
      ) : (
        visiblePlans.map((p) => {
          const st = (p.status || "pending").toLowerCase();
          const isRunning = st === "in_progress" || st === "running";
          const isSelected = selectedId === p.id;
          const indent = Number(p.indent ?? p.child_level ?? p.sub_level ?? 0);
          const gid = Number(p.group_id ?? p.group_number ?? 0);
          const actionKind = p.action_kind || "none";
          const execOptions = p.executor_options || [];
          const chosenChar = executorChoices[p.id] ?? p.char_name ?? execOptions[0]?.value ?? "";

          const durationDisplay =
            isRunning && p.remaining_sec !== null && p.remaining_sec !== undefined ? (
              <LiveRemainingText initialSec={Number(p.remaining_sec)} resetKey={tickOffset} />
            ) : (
              p.duration_text || ""
            );

          const slotMinWidth = actionKind === "start" && execOptions.length > 1 ? 196 : 112;

          return (
            <div
              key={p.id}
              onClick={() => {
                onSelect(p.id);
                const copyName = formatBlueprintGameName(p.bp_name || p.product_name || "");
                if (copyName) {
                  void copyToClipboard(copyName);
                  onCopyName(copyName);
                }
              }}
              onContextMenu={(e) => {
                e.preventDefault();
                onSelect(p.id);
                onContextMenu({ x: e.clientX, y: e.clientY, plan: p });
              }}
              style={{ paddingLeft: 10 + indent * 14 }}
              className={`flex items-center gap-2.5 pr-2.5 py-1.5 min-h-[64px] rounded-[2px] border transition-colors cursor-pointer ${
                isSelected
                  ? "bg-[var(--bg-surface-light)] border-[var(--primary)]/70"
                  : "bg-[var(--bg-dark)] border-[var(--border)] hover:bg-[var(--bg-surface-light)]/70"
              }`}
            >
              {indent > 0 && <span className="w-0.5 self-stretch bg-[var(--border)] shrink-0" />}

              {/* 图标 */}
              <div className="w-8 h-8 shrink-0 flex items-center justify-center rounded-[2px] bg-[var(--bg-surface)]">
                <ItemIcon typeId={p.icon_type_id || p.product_type_id} size={32} />
              </div>

              {/* 标题、状态徽章、副标题 */}
              <div className="flex-1 min-w-0 space-y-1">
                <div className="flex items-center gap-1.5 min-w-0">
                  <span className="text-[13px] font-medium text-[var(--text-bright)] truncate">
                    {p.product_name ?? p.bp_name ?? `#${p.id}`}
                  </span>
                  <span
                    className="px-1.5 h-5 inline-flex items-center rounded-[2px] bg-[var(--bg-surface-light)] text-[11px] text-[var(--text-primary)] shrink-0"
                    title={p.block_reason || p.action_tip || ""}
                  >
                    {st === "ready"
                      ? t("windows.launcher.planList.statusReady")
                      : isRunning
                      ? t("windows.launcher.planList.statusRunning")
                      : t("windows.launcher.planList.statusPending")}
                  </span>
                  {p.bp_short && (
                    <RhineBadge tone="red" className="shrink-0" >
                      {t("windows.launcher.planList.missingBlueprint")}
                    </RhineBadge>
                  )}
                  {Number(p.shortfall_count || 0) > 0 && st === "pending" && (
                    <RhineBadge tone="yellow" className="shrink-0">
                      {t("windows.launcher.planList.materialShortBadge", { count: p.shortfall_count })}
                    </RhineBadge>
                  )}
                  {st === "pending" && Number(p.esi_unmatched_runs || 0) > 0 && (
                    <RhineBadge tone="cyan" className="shrink-0">
                      {t("windows.launcher.planList.esiUnmatchedBadge", {
                        esi: p.esi_unmatched_runs,
                        planned: p.planned_total_runs ?? Math.max(1, Number(p.runs || 1)) * Math.max(1, Number(p.parallels || 1)),
                      })}
                    </RhineBadge>
                  )}
                  {isRunning &&
                    Number(p.esi_bound_runs || 0) > 0 &&
                    Number(p.esi_bound_runs || 0) !== Number(p.planned_total_runs || 0) && (
                      <RhineBadge tone="yellow" className="shrink-0">
                        {t("windows.launcher.planList.esiBoundMismatchBadge", {
                          esi: p.esi_bound_runs,
                          planned: p.planned_total_runs,
                        })}
                      </RhineBadge>
                    )}
                </div>
                <div className="text-[11px] text-[var(--text-secondary)] truncate flex items-center gap-2">
                  <span>
                    #{p.id} · {p.line_label || p.category || t("windows.launcher.categories.manufacturing")} ·{" "}
                    {p.parallels ?? 1}×{p.runs ?? 1}
                  </span>
                  {p.char_name && <span>· {p.char_name}</span>}
                  {p.notes && <span className="text-[var(--accent-cyan)] truncate">· {p.notes}</span>}
                </div>
              </div>

              {/* 右侧自适应动作槽（时长 + 5 态互斥操作，防长英文文案溢出） */}
              <div
                className="flex flex-col items-end gap-1 shrink-0"
                style={{ minWidth: slotMinWidth }}
                onClick={(e) => e.stopPropagation()}
              >
                <span
                  className={`text-[11px] tabular-nums truncate max-w-full text-right ${
                    isRunning && p.remaining_sec !== null && p.remaining_sec !== undefined && Number(p.remaining_sec) <= 0
                      ? "text-[var(--accent-red)] font-medium"
                      : "text-[var(--text-primary)]"
                  }`}
                  title={p.duration_tip || ""}
                >
                  {durationDisplay}
                </span>
                <div className="flex items-center justify-end gap-1 w-full min-h-[26px]">
                  {actionKind === "toggle" && (
                    <RhineButton size="compact" className="min-w-fit w-full whitespace-nowrap" onClick={() => onToggleGroup(gid)}>
                      {collapsedGroups.has(gid)
                        ? t("windows.launcher.planList.expand", { count: p._pending_children ?? 0 })
                        : p.action_text || t("windows.launcher.planList.collapse")}
                    </RhineButton>
                  )}
                  {actionKind === "complete" && (
                    <RhineButton
                      size="compact"
                      variant="primary"
                      className="min-w-fit w-full whitespace-nowrap"
                      title={p.action_tip || t("windows.launcher.planList.completeTip")}
                      onClick={() => onComplete(p)}
                    >
                      {p.action_text || t("windows.launcher.planList.completeAction")}
                    </RhineButton>
                  )}
                  {actionKind === "start" && (
                    <>
                      {execOptions.length > 1 && (
                        <RhineSelect
                          size="compact"
                          stopPropagation
                          value={chosenChar}
                          onChange={(val) => onExecutorChange(p.id, val)}
                          title={t("windows.launcher.planList.executorTitle")}
                          options={execOptions.map((opt) => ({ value: opt.value, label: opt.label }))}
                          className="w-[104px] min-w-0"
                        />
                      )}
                      <RhineButton
                        size="compact"
                        variant="primary"
                        className="flex-1 min-w-fit whitespace-nowrap"
                        title={p.action_tip || t("windows.launcher.planList.startLineTip")}
                        onClick={() => onStart(p)}
                      >
                        {p.action_text || t("windows.launcher.planList.start")}
                      </RhineButton>
                    </>
                  )}
                  {actionKind === "blocked" && (
                    <RhineButton
                      size="compact"
                      className="min-w-fit w-full whitespace-nowrap text-[var(--accent-yellow)]"
                      title={p.action_tip || p.block_reason || t("windows.launcher.blockedDefault")}
                      onClick={() => onBlockedClick(p)}
                    >
                      {p.action_text || t("windows.launcher.planList.blocked")}
                    </RhineButton>
                  )}
                </div>
              </div>
            </div>
          );
        })
      )}
    </div>
  );
};
