/**
 * 系统设置对话框「备份」分组面板。
 */

import React from "react";
import { RhineButton } from "../../ui/RhineControls";
import { apiGet, apiSend } from "../../../lib/api";
import { useShellStore } from "../../../stores/useShellStore";
import { formatBackupEntry } from "./helpers";
import type { BackupItem } from "./types";
import type { BackupSettingsController } from "./useBackupSettings";

export const BackupSettingsTab: React.FC<{ backup: BackupSettingsController }> = ({ backup }) => {
  const { backupDir, autoBackup, backupKeep, saveBackupPolicy, backups, setBackups, pushToast } = backup;

  return (

              <div className="space-y-3">
                <div className="flex items-center gap-2">
                  <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-lg)" }}>
                    备份
                  </div>
                  <span
                    className="px-2 py-0.5 rounded-full bg-[var(--accent-green)]/16 border border-[var(--accent-green)]/45 text-[var(--accent-green)]"
                    style={{ fontSize: "var(--fs-xs)" }}
                  >
                    实时生效
                  </span>
                </div>

                <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2.5">
                  <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-md)" }}>
                    自动备份
                  </div>
                  <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                    仅备份用户数据（计划 / 机库 / 库存 / 蓝图 / ESI 令牌），不含行情与 SDE 缓存。
                  </div>
                  <div className="text-[var(--text-secondary)] break-all" style={{ fontSize: "var(--fs-sm)" }}>
                    目录：{backupDir || "—"}
                  </div>
                  <div className="flex flex-wrap items-center gap-4">
                    <label className="flex items-center gap-1.5 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={autoBackup}
                        onChange={(e) => void saveBackupPolicy(e.target.checked, backupKeep)}
                        className="accent-[var(--primary)]"
                      />
                      每天自动备份
                    </label>
                    <label className="flex items-center gap-1.5">
                      <span className="text-[var(--text-secondary)]">保留份数：</span>
                      <select
                        value={backupKeep}
                        onChange={(e) => void saveBackupPolicy(autoBackup, Number(e.target.value))}
                        className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-0.5"
                      >
                        {[3, 5, 10, 20].map((n) => (
                          <option key={n} value={n}>
                            {n} 份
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
                        await apiSend("POST", "/api/system/backups/create");
                        pushToast("备份成功", "已完成 user.db 即时备份", "success");
                        const res = await apiGet<{ backup_dir: string; items: BackupItem[] }>("/api/system/backups");
                        setBackups(res.items || []);
                      }}
                    >
                      立即备份
                    </RhineButton>
                    <RhineButton size="compact" onClick={() => window.open("/api/system/backups/export", "_blank")}>
                      导出数据…
                    </RhineButton>
                    <RhineButton size="compact" onClick={() => void apiSend("POST", "/api/system/backups/open-dir")}>
                      打开备份目录
                    </RhineButton>
                  </div>
                </div>

                <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-1.5">
                  <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-md)" }}>
                    还原备份 ({backups.length})
                  </div>
                  {backups.length === 0 ? (
                    <div className="text-[var(--text-secondary)]">暂无历史备份</div>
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
                                title: "还原数据库备份",
                                message: `确定要将备份「${entry.name}」还原并覆盖当前 user.db 吗？此操作不可撤销。`,
                                confirmText: "确认还原",
                                danger: true,
                              });
                              if (!ok) return;
                              await apiSend("POST", "/api/system/backups/restore", { path: entry.path });
                              pushToast("还原成功", "请重启应用以刷新全部缓存", "warning");
                            }}
                          >
                            还原
                          </RhineButton>
                        </div>
                      );
                    })
                  )}
                </div>
              </div>

  );
};
