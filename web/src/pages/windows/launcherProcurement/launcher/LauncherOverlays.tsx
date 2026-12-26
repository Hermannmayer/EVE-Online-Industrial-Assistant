/**
 * LauncherWindow 的浮层：行右键菜单、备注编辑、部分启动与完成下线弹窗。
 */

import React from "react";
import { useTranslation } from "react-i18next";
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
  const { t } = useTranslation();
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
                  label: t("windows.launcher.overlays.addNote"),
                  onClick: () => {
                    setNoteTarget(ctxMenu.plan);
                    setNoteDraft(ctxMenu.plan.notes ?? "");
                  },
                },
                ...((ctxMenu.plan.status ?? "pending") === "pending" && (ctxMenu.plan.parallels ?? 1) > 1
                  ? [
                      {
                        key: "partial-start",
                        label: t("windows.launcher.overlays.partialStart"),
                        onClick: () => setPartialTarget(ctxMenu.plan),
                      },
                    ]
                  : []),
                {
                  key: "copy-name",
                  label: t("windows.launcher.overlays.copyItemName"),
                  onClick: () => {
                    const name = formatBlueprintGameName(ctxMenu.plan.bp_name || ctxMenu.plan.product_name || "");
                    void copyToClipboard(name);
                    pushToast(t("windows.launcher.overlays.copiedItemName"), name, "success");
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
        title={
          noteTarget
            ? t("windows.launcher.overlays.editNoteTitleWithId", { id: noteTarget.id })
            : t("windows.launcher.overlays.editNoteTitle")
        }
        width={420}
      >
        <div className="space-y-3">
          <div className="text-[12px] text-[var(--text-secondary)]">
            {noteTarget?.product_name ?? noteTarget?.bp_name ?? ""}
          </div>
          <RhineInput
            label={t("windows.launcher.overlays.noteLabel")}
            value={noteDraft}
            onChange={(e) => setNoteDraft(e.target.value)}
            placeholder={t("windows.launcher.overlays.notePlaceholder")}
            onKeyDown={(e) => {
              if (e.key === "Enter") void saveNote();
            }}
          />
          <div className="flex justify-end gap-2">
            <RhineButton size="compact" onClick={() => setNoteTarget(null)}>
              {t("windows.common.cancel")}
            </RhineButton>
            <RhineButton size="compact" variant="primary" onClick={() => void saveNote()}>
              {t("windows.launcher.overlays.saveNote")}
            </RhineButton>
          </div>
        </div>
      </RhineDialog>

      <PartialStartDialog
        open={Boolean(partialTarget)}
        plan={partialTarget}
        onOpenChange={(o) => !o && setPartialTarget(null)}
        onStarted={() => {
          pushToast(
            t("windows.launcher.toast.partialStartSuccess"),
            t("windows.launcher.toast.linesSplit"),
            "success"
          );
          loadLauncher(true);
        }}
        onError={(title, detail) => pushToast(title, detail, "error")}
      />
      <CompletePlansDialog
        open={completeTargets.length > 0}
        plans={completeTargets}
        onOpenChange={(o) => !o && setCompleteTargets([])}
        onCompleted={(msg) => {
          pushToast(t("windows.launcher.toast.completed"), msg, "success");
          loadLauncher(true);
        }}
        onError={(title, detail) => pushToast(title, detail, "error")}
      />
    </>
  );
};
