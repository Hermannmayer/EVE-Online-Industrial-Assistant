/**
 * 系统设置对话框「备份」分组面板。
 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineButton } from "../../ui/RhineControls";
import { apiFetch, apiGet, apiSend } from "../../../lib/api";
import { useShellStore } from "../../../stores/useShellStore";
import { formatBackupEntry } from "./helpers";
import type { BackupItem } from "./types";
import type { BackupSettingsController } from "./useBackupSettings";

export const BackupSettingsTab: React.FC<{ backup: BackupSettingsController }> = ({ backup }) => {
  const { t } = useTranslation();
  const { backupDir, autoBackup, backupKeep, saveBackupPolicy, backups, setBackups, pushToast } = backup;

  return (

              <div className="space-y-3">
                <div className="flex items-center gap-2">
                  <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-lg)" }}>
                    {t("dialogs.settings.backupSettings.title")}
                  </div>
                  <span
                    className="px-2 py-0.5 rounded-full bg-[var(--accent-green)]/16 border border-[var(--accent-green)]/45 text-[var(--accent-green)]"
                    style={{ fontSize: "var(--fs-xs)" }}
                  >
                    {t("dialogs.settings.backupSettings.liveEffective")}
                  </span>
                </div>

                <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2.5">
                  <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-md)" }}>
                    {t("dialogs.settings.backupSettings.autoBackup")}
                  </div>
                  <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                    {t("dialogs.settings.backupSettings.autoBackupDesc")}
                  </div>
                  <div className="text-[var(--text-secondary)] break-all" style={{ fontSize: "var(--fs-sm)" }}>
                    {t("dialogs.settings.backupSettings.directory", { path: backupDir || "—" })}
                  </div>
                  <div className="flex flex-wrap items-center gap-4">
                    <label className="flex items-center gap-1.5 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={autoBackup}
                        onChange={(e) => void saveBackupPolicy(e.target.checked, backupKeep)}
                        className="accent-[var(--primary)]"
                      />
                      {t("dialogs.settings.backupSettings.dailyAutoBackup")}
                    </label>
                    <label className="flex items-center gap-1.5">
                      <span className="text-[var(--text-secondary)]">
                        {t("dialogs.settings.backupSettings.keepCount")}
                      </span>
                      <select
                        value={backupKeep}
                        onChange={(e) => void saveBackupPolicy(autoBackup, Number(e.target.value))}
                        className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-0.5"
                      >
                        {[3, 5, 10, 20].map((n) => (
                          <option key={n} value={n}>
                            {t("dialogs.settings.backupSettings.keepCountValue", { n })}
                          </option>
                        ))}
                      </select>
                    </label>
                  </div>
                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <RhineButton
                      variant="primary"
                      size="compact"
                      onClick={async () => {
                        try {
                          await apiSend("POST", "/api/system/backups/create");
                          pushToast(
                            t("dialogs.settings.backupSettings.backupSuccessTitle"),
                            t("dialogs.settings.backupSettings.backupSuccessMessage"),
                            "success"
                          );
                          const res = await apiGet<{ backup_dir: string; items: BackupItem[] }>("/api/system/backups");
                          setBackups(res.items || []);
                        } catch (err) {
                          pushToast(
                            t("backup.failedTitle"),
                            t("backup.failedMessage", { error: String(err) }),
                            "error"
                          );
                        }
                      }}
                    >
                      {t("dialogs.settings.backupSettings.backupNow")}
                    </RhineButton>
                    <RhineButton
                      size="compact"
                      onClick={async () => {
                        try {
                          const resp = await apiFetch("/api/system/backups/export");
                          if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
                          const blob = await resp.blob();
                          const url = URL.createObjectURL(blob);
                          const anchor = document.createElement("a");
                          anchor.href = url;
                          anchor.download = "user.db";
                          document.body.appendChild(anchor);
                          anchor.click();
                          anchor.remove();
                          window.setTimeout(() => URL.revokeObjectURL(url), 1000);
                        } catch (err) {
                          pushToast(
                            t("dialogs.settings.backupSettings.exportFailedTitle"),
                            t("dialogs.settings.backupSettings.exportFailed", { error: String(err) }),
                            "error"
                          );
                        }
                      }}
                    >
                      {t("dialogs.settings.backupSettings.exportData")}
                    </RhineButton>
                    <RhineButton
                      size="compact"
                      onClick={async () => {
                        try {
                          await apiSend("POST", "/api/system/backups/open-dir");
                        } catch (err) {
                          pushToast(
                            t("dialogs.settings.backupSettings.openBackupDirFailedTitle"),
                            t("dialogs.settings.backupSettings.openBackupDirFailed", { error: String(err) }),
                            "error"
                          );
                        }
                      }}
                    >
                      {t("dialogs.settings.backupSettings.openBackupDir")}
                    </RhineButton>
                  </div>
                </div>

                <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-1.5">
                  <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-md)" }}>
                    {t("dialogs.settings.backupSettings.restoreHeading", { n: backups.length })}
                  </div>
                  {backups.length === 0 ? (
                    <div className="text-[var(--text-secondary)]">
                      {t("dialogs.settings.backupSettings.noBackups")}
                    </div>
                  ) : (
                    backups.slice(0, 12).map((b, i) => {
                      const entry = formatBackupEntry(b);
                      return (
                        <div
                          key={entry.path || entry.name || i}
                          className="flex items-center justify-between gap-2 py-1 border-b border-[var(--border)]/40 last:border-b-0"
                        >
                          <div className="min-w-0">
                            <div className="truncate text-[var(--text-primary)]" title={entry.path}>
                              {entry.name}
                            </div>
                            {entry.meta && (
                              <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                                {entry.meta}
                              </div>
                            )}
                          </div>
                          <RhineButton
                            size="compact"
                            disabled={!entry.path}
                            onClick={async () => {
                              if (!entry.path) return;
                              const ok = await useShellStore.getState().openConfirm({
                                title: t("dialogs.settings.backupSettings.restoreConfirmTitle"),
                                message: t("dialogs.settings.backupSettings.restoreConfirmMessage", {
                                  name: entry.name,
                                }),
                                confirmText: t("dialogs.settings.backupSettings.confirmRestore"),
                                danger: true,
                              });
                              if (!ok) return;
                              await apiSend("POST", "/api/system/backups/restore", { path: entry.path });
                              pushToast(
                                t("dialogs.settings.backupSettings.restoreSuccessTitle"),
                                t("dialogs.settings.backupSettings.restoreSuccessMessage"),
                                "warning"
                              );
                            }}
                          >
                            {t("dialogs.settings.backupSettings.restore")}
                          </RhineButton>
                        </div>
                      );
                    })
                  )}
                </div>
              </div>

  );
};
