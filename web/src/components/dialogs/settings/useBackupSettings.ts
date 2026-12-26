/**
 * 系统设置对话框「备份」分组的状态、列表加载与策略保存逻辑。
 */

import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend } from "../../../lib/api";
import { useShellStore } from "../../../stores/useShellStore";
import type { BackupItem } from "./types";

export function useBackupSettings(open: boolean, initialTab: number) {
  const { t } = useTranslation();
  const settingsRaw = useShellStore((s) => s.settingsRaw);
  const pushToast = useShellStore((s) => s.pushToast);

  const [backups, setBackups] = useState<BackupItem[]>([]);
  const [backupDir, setBackupDir] = useState("");
  const [autoBackup, setAutoBackup] = useState(true);
  const [backupKeep, setBackupKeep] = useState(10);

  useEffect(() => {
    if (!open) return;

    setAutoBackup(Boolean(settingsRaw.backup_enabled ?? true));
    setBackupKeep(Number(settingsRaw.backup_keep ?? 10) || 10);

    void apiGet<{ backup_dir: string; items: BackupItem[] }>("/api/system/backups")
      .then((res) => {
        setBackupDir(res.backup_dir || "");
        setBackups(res.items || []);
      })
      .catch(() => {});

  }, [open, initialTab]);

  const saveBackupPolicy = async (nextAuto: boolean, nextKeep: number) => {
    setAutoBackup(nextAuto);
    setBackupKeep(nextKeep);
    try {
      await apiSend("PATCH", "/api/system/settings", {
        backup_enabled: nextAuto,
        backup_keep: nextKeep,
      });
      useShellStore.setState((st) => ({
        settingsRaw: { ...st.settingsRaw, backup_enabled: nextAuto, backup_keep: nextKeep },
      }));
      pushToast(
        t("dialogs.settings.useBackupSettings.backupPolicyTitle"),
        t("dialogs.settings.useBackupSettings.backupPolicySaved"),
        "success"
      );
    } catch (err) {
      pushToast(t("dialogs.settings.useBackupSettings.backupPolicyFailed"), String(err), "error");
    }
  };

  return {
    backups,
    setBackups,
    backupDir,
    autoBackup,
    backupKeep,
    saveBackupPolicy,
    pushToast,
  };
}

export type BackupSettingsController = ReturnType<typeof useBackupSettings>;
