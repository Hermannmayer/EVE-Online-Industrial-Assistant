/**
 * 莱茵系统设置对话框外壳：左侧分组导航、底部保存操作与初始化向导挂载。
 */

import React, { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { RhineDialog } from "../../ui/RhineDialog";
import { InitWizardDialog } from "../ExtendedDialogs";
import { RhineButton } from "../../ui/RhineControls";
import { useShellStore } from "../../../stores/useShellStore";
import { apiSend } from "../../../lib/api";
import { AiSettingsTab } from "./AiSettingsTab";
import { BackupSettingsTab } from "./BackupSettingsTab";
import { GeneralSettingsTab } from "./GeneralSettingsTab";
import { ThemeSettingsTab } from "./ThemeSettingsTab";
import { useAiSettings } from "./useAiSettings";
import { useBackupSettings } from "./useBackupSettings";
import { useGeneralSettings } from "./useGeneralSettings";

export const SettingsDialog: React.FC = () => {
  const { t } = useTranslation();
  const open = useShellStore((s) => s.activeDialog === "settings");
  const initialTab = useShellStore((s) => s.settingsInitialTab);
  const closeDialog = useShellStore((s) => s.closeDialog);
  const pushToast = useShellStore((s) => s.pushToast);

  const [tab, setTab] = useState(initialTab);
  const [wizardOpen, setWizardOpen] = useState(false);

  const general = useGeneralSettings(open, initialTab);
  const ai = useAiSettings(open, initialTab);
  const backup = useBackupSettings(open, initialTab);

  const generalDirty = general.generalDirty;
  const aiDirty = ai.aiDirty;
  const hasDirty = generalDirty || aiDirty;

  useEffect(() => {
    if (!open) return;
    setTab(initialTab);
  }, [open, initialTab]);

  const applyAllDirty = async (): Promise<boolean> => {
    try {
      const tasks: Promise<void>[] = [];
      if (generalDirty) tasks.push(general.applyGeneral());
      if (aiDirty) tasks.push(ai.applyAiConfig());
      if (tasks.length === 0) return true;
      await Promise.all(tasks);
      pushToast(
        t("dialogs.settings.settingsDialog.savedTitle"),
        t("dialogs.settings.settingsDialog.savedMessage"),
        "success"
      );
      return true;
    } catch (err) {
      pushToast(t("dialogs.settings.settingsDialog.saveFailed"), String(err), "error");
      return false;
    }
  };

  const navTabs = [
    { idx: 0, label: t("dialogs.settings.settingsDialog.tabGeneral"), dirty: generalDirty },
    { idx: 1, label: t("dialogs.settings.settingsDialog.tabTheme"), dirty: false },
    { idx: 2, label: t("dialogs.settings.settingsDialog.tabAi"), dirty: aiDirty },
    { idx: 3, label: t("dialogs.settings.settingsDialog.tabBackup"), dirty: false },
  ];

  return (
    <>
      <RhineDialog
        open={open}
        onOpenChange={(v) => !v && closeDialog()}
        title={t("dialogs.settings.settingsDialog.title")}
        subtitle="SYSTEM CONFIGURATION"
        width={860}
        height={620}
        footer={
          <>
            <RhineButton onClick={() => void applyAllDirty()} disabled={!hasDirty}>
              {hasDirty
                ? t("dialogs.settings.settingsDialog.applyDirty")
                : t("dialogs.settings.settingsDialog.apply")}
            </RhineButton>
            <RhineButton onClick={closeDialog}>{t("dialogs.settings.settingsDialog.cancel")}</RhineButton>
            <RhineButton
              variant="primary"
              onClick={async () => {
                const ok = await applyAllDirty();
                if (ok) closeDialog();
              }}
            >
              {t("dialogs.settings.settingsDialog.confirm")}
            </RhineButton>
          </>
        }
      >
        <div className="flex h-full gap-4" style={{ fontSize: "var(--fs-base)" }}>
          {/* 左侧导航栏 */}
          <div className="w-[156px] shrink-0 border-r border-[var(--border)] pr-3 flex flex-col gap-1">
            {navTabs.map((item) => {
              const active = tab === item.idx;
              return (
                <button
                  key={item.idx}
                  type="button"
                  onClick={() => setTab(item.idx)}
                  className={`relative flex items-center justify-between text-left px-3 py-2 rounded-[2px] border cursor-pointer transition-colors ${
                    active
                      ? "bg-[var(--row-selected-bg)] border-[var(--primary)]/40 text-[var(--text-bright)] font-semibold"
                      : "border-transparent text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
                  }`}
                  style={{ fontSize: "var(--fs-md)" }}
                >
                  {active && (
                    <span className="absolute left-0 top-1.5 bottom-1.5 w-[3px] rounded-[1px] bg-[var(--primary)]" />
                  )}
                  <span>{item.label}</span>
                  {item.dirty && <span className="w-1.5 h-1.5 rounded-full bg-[var(--primary)] shrink-0" />}
                </button>
              );
            })}
            <div className="flex-1" />
            {hasDirty && (
              <div
                className="flex items-center justify-center gap-1.5 h-7 rounded-[2px] bg-[var(--primary)]/14 border border-[var(--primary)]/35 text-[var(--text-bright)]"
                style={{ fontSize: "var(--fs-sm)" }}
              >
                <span className="w-1.5 h-1.5 rounded-full bg-[var(--primary)]" />
                {t("dialogs.settings.settingsDialog.unsaved")}
              </div>
            )}
          </div>

          {/* 右侧内容区 */}
          <div className="flex-1 overflow-auto pr-1 space-y-4">
            {/* 0: 常规 */}
            {tab === 0 && <GeneralSettingsTab general={general} setWizardOpen={setWizardOpen} />}

            {/* 1: 主题 */}
            {tab === 1 && <ThemeSettingsTab />}

            {/* 2: AI */}
            {tab === 2 && <AiSettingsTab ai={ai} />}

            {/* 3: 备份 */}
            {tab === 3 && <BackupSettingsTab backup={backup} />}
          </div>
        </div>
      </RhineDialog>

      <InitWizardDialog
        open={wizardOpen}
        onOpenChange={setWizardOpen}
        onOpenChar={() => {
          setWizardOpen(false);
          closeDialog();
          useShellStore.getState().openDialog("char-settings");
        }}
        onOpenHangar={() => {
          setWizardOpen(false);
          closeDialog();
          useShellStore.getState().openDialog("hangar-settings");
        }}
        onTriggerSync={async (domain) => {
          try {
            await apiSend("POST", `/api/system/data-sync/${domain}`);
            pushToast(
              t("dialogs.settings.settingsDialog.syncStartedTitle"),
              t("dialogs.settings.settingsDialog.syncStartedMessage", { domain }),
              "info"
            );
          } catch (e) {
            pushToast(t("dialogs.settings.settingsDialog.syncStartFailed"), String(e), "error");
          }
        }}
      />
    </>
  );
};
