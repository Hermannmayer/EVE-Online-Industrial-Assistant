/**
 * LauncherWindow 的浮层：行右键菜单、备注编辑、部分启动与完成下线弹窗。
 */

import React from "react";
import { RhineContextMenu } from "../../../../components/ui/RhineContextMenu";
import type { RhineMenuItem } from "../../../../components/ui/RhineContextMenu";
import { RhineDialog } from "../../../../components/ui/RhineDialog";
import { RhineButton, RhineInput } from "../../../../components/ui/RhineControls";
import { CompletePlansDialog, PartialStartDialog } from "../../../../components/dialogs/IndustryDialogs";
import type { IndustryPlanRow } from "../../../../components/dialogs/IndustryDialogs";
import { copyToClipboard, formatBlueprintGameName } from "../../../../lib/desktop";
import type { LauncherContextMenu, LauncherPlanRow, PushToast } from "../types";

export interface LauncherOverlaysProps {
  ctxMenu: LauncherContextMenu | null;
  setCtxMenu: React.Dispatch<React.SetStateAction<LauncherContextMenu | null>>;
  noteTarget: LauncherPlanRow | null;
  setNoteTarget: React.Dispatch<React.SetStateAction<LauncherPlanRow | null>>;
  noteDraft: string;
  setNoteDraft: React.Dispatch<React.SetStateAction<string>>;
  saveNote: () => Promise<void>;
  partialTarget: IndustryPlanRow | null;
  setPartialTarget: React.Dispatch<React.SetStateAction<IndustryPlanRow | null>>;
  completeTargets: IndustryPlanRow[];
  setCompleteTargets: React.Dispatch<React.SetStateAction<IndustryPlanRow[]>>;
  pushToast: PushToast;
  loadLauncher: (silent?: boolean) => void;
}

export const LauncherOverlays: React.FC<LauncherOverlaysProps> = ({
  ctxMenu,
  setCtxMenu,
  noteTarget,
  setNoteTarget,
  noteDraft,
  setNoteDraft,
  saveNote,
  partialTarget,
  setPartialTarget,
  completeTargets,
  setCompleteTargets,
  pushToast,
  loadLauncher,
}) => {
  return (
    <>
      {/* 行右键菜单 */}
      <RhineContextMenu
        open={Boolean(ctxMenu)}
        x={ctxMenu?.x ?? 0}
        y={ctxMenu?.y ?? 0}
        items={
          ctxMenu
            ? ([
                {
                  key: "note",
                  label: "添加备注…",
                  onClick: () => {
                    setNoteTarget(ctxMenu.plan);
                    setNoteDraft(ctxMenu.plan.notes ?? "");
                  },
                },
                ...((ctxMenu.plan.status ?? "pending") === "pending" && (ctxMenu.plan.parallels ?? 1) > 1
                  ? [
                      {
                        key: "partial-start",
                        label: "部分启动…",
                        onClick: () => setPartialTarget(ctxMenu.plan),
                      },
                    ]
                  : []),
                {
                  key: "copy-name",
                  label: "复制物品名称",
                  onClick: () => {
                    const name = formatBlueprintGameName(ctxMenu.plan.bp_name || ctxMenu.plan.product_name || "");
                    void copyToClipboard(name);
                    pushToast("已复制物品名", name, "success");
                  },
                },
              ] as RhineMenuItem[])
            : []
        }
        onClose={() => setCtxMenu(null)}
      />

      {/* 备注编辑弹窗 */}
      <RhineDialog
        open={Boolean(noteTarget)}
        onOpenChange={(o) => !o && setNoteTarget(null)}
        title={noteTarget ? `编辑备注 · #${noteTarget.id}` : "编辑备注"}
        width={420}
      >
        <div className="space-y-3">
          <div className="text-[12px] text-[var(--text-secondary)]">
            {noteTarget?.product_name ?? noteTarget?.bp_name ?? ""}
          </div>
          <RhineInput
            label="备注内容"
            value={noteDraft}
            onChange={(e) => setNoteDraft(e.target.value)}
            placeholder="输入计划备注..."
            onKeyDown={(e) => {
              if (e.key === "Enter") void saveNote();
            }}
          />
          <div className="flex justify-end gap-2">
            <RhineButton size="compact" onClick={() => setNoteTarget(null)}>
              取消
            </RhineButton>
            <RhineButton size="compact" variant="primary" onClick={() => void saveNote()}>
              保存备注
            </RhineButton>
          </div>
        </div>
      </RhineDialog>

      <PartialStartDialog
        open={Boolean(partialTarget)}
        plan={partialTarget}
        onOpenChange={(o) => !o && setPartialTarget(null)}
        onStarted={() => {
          pushToast("部分启动成功", "已拆分产线", "success");
          loadLauncher(true);
        }}
        onError={(t, d) => pushToast(t, d, "error")}
      />
      <CompletePlansDialog
        open={completeTargets.length > 0}
        plans={completeTargets}
        onOpenChange={(o) => !o && setCompleteTargets([])}
        onCompleted={(msg) => {
          pushToast("下线完成", msg, "success");
          loadLauncher(true);
        }}
        onError={(t, d) => pushToast(t, d, "error")}
      />
    </>
  );
};
