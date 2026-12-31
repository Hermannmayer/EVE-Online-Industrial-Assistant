/**
 * 系统设置对话框「备份」分组面板。
 */

import React, { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { RhineButton, RhineSelect } from "../../ui/RhineControls";
import { apiFetch, apiGet, apiSend } from "../../../lib/api";
import { useShellStore } from "../../../stores/useShellStore";
import { formatBackupEntry } from "./helpers";
import type { BackupItem } from "./types";
import type { BackupSettingsController } from "./useBackupSettings";

interface StorageDbEntry {
  size_mb?: number;
  exists?: boolean;
  path?: string;
}

interface StorageSdeFile {
  name?: string;
  path?: string;
  size_mb?: number;
}

interface StorageStatsResp {
  databases?: Record<string, StorageDbEntry | number>;
  parquet?: { size_mb?: number; file_count?: number; path?: string } | number;
  market_db_mb?: number;
  reference_db_mb?: number;
  user_db_mb?: number;
  parquet_mb?: number;
  market_tables?: Array<{ table?: string; name?: string; rows?: number; row_count?: number }>;
  tables?: Record<string, number>;
  sde_files?: Array<StorageSdeFile | string>;
  cleanable_sde?: Array<StorageSdeFile | string>;
}

interface StorageCleanupResp {
  ok?: boolean;
  freed_mb?: number;
  deleted_files?: number;
  message?: string;
}

function readDbSizeMb(stats: StorageStatsResp | null, keys: string[], flatKey?: keyof StorageStatsResp): string {
  if (!stats) return "—";
  if (flatKey && typeof stats[flatKey] === "number") {
    return `${(stats[flatKey] as number).toFixed(1)} MB`;
  }
  const dbs = stats.databases || {};
  for (const k of keys) {
    const entry = dbs[k];
    if (typeof entry === "number") return `${entry.toFixed(1)} MB`;
    if (entry && typeof entry.size_mb === "number") return `${entry.size_mb.toFixed(1)} MB`;
  }
  return "—";
}

function readParquetMb(stats: StorageStatsResp | null): string {
  if (!stats) return "—";
  if (typeof stats.parquet_mb === "number") return `${stats.parquet_mb.toFixed(1)} MB`;
  if (typeof stats.parquet === "number") return `${stats.parquet.toFixed(1)} MB`;
  if (stats.parquet && typeof stats.parquet.size_mb === "number") {
    return `${stats.parquet.size_mb.toFixed(1)} MB`;
  }
  return "—";
}

function normalizeSdeList(stats: StorageStatsResp | null): StorageSdeFile[] {
  const raw = stats?.sde_files || stats?.cleanable_sde || [];
  return raw
    .map((item) => {
      if (typeof item === "string") return { name: item, path: item };
      return item;
    })
    .filter((item) => Boolean(item.path || item.name));
}

function normalizeMarketTables(stats: StorageStatsResp | null): Array<{ name: string; rows: number }> {
  if (!stats) return [];
  if (Array.isArray(stats.market_tables)) {
    return stats.market_tables
      .map((item) => ({
        name: String(item.table || item.name || ""),
        rows: Number(item.rows ?? item.row_count ?? 0),
      }))
      .filter((item) => Boolean(item.name));
  }
  if (stats.tables && typeof stats.tables === "object") {
    return Object.entries(stats.tables).map(([name, rows]) => ({ name, rows: Number(rows || 0) }));
  }
  return [];
}

export const BackupSettingsTab: React.FC<{ backup: BackupSettingsController }> = ({ backup }) => {
  const { t } = useTranslation();
  const { backupDir, autoBackup, backupKeep, saveBackupPolicy, backups, setBackups, pushToast } = backup;

  const [storageStats, setStorageStats] = useState<StorageStatsResp | null>(null);
  const [storageLoading, setStorageLoading] = useState(false);
  const [storageError, setStorageError] = useState("");
  const [selectedSde, setSelectedSde] = useState<string[]>([]);
  const [cleaning, setCleaning] = useState(false);
  const [lastFreedMsg, setLastFreedMsg] = useState("");

  const loadStorageStats = useCallback(async () => {
    setStorageLoading(true);
    setStorageError("");
    try {
      const res = await apiGet<StorageStatsResp>("/api/system/storage/stats");
      setStorageStats(res);
      const validPaths = new Set(normalizeSdeList(res).map((f) => f.path || f.name || ""));
      setSelectedSde((prev) => prev.filter((p) => validPaths.has(p)));
    } catch (err) {
      setStorageError(String(err));
    } finally {
      setStorageLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadStorageStats();
  }, [loadStorageStats]);

  const sdeFiles = normalizeSdeList(storageStats);
  const marketTables = normalizeMarketTables(storageStats);

  const toggleSdeFile = (key: string) => {
    setSelectedSde((prev) => (prev.includes(key) ? prev.filter((x) => x !== key) : [...prev, key]));
  };

  const handleCleanup = async () => {
    if (cleaning) return;
    setCleaning(true);
    setLastFreedMsg("");
    try {
      const res = await apiSend<StorageCleanupResp>("POST", "/api/system/storage/cleanup", {
        sde_files: selectedSde,
      });
      const freed = typeof res?.freed_mb === "number" ? res.freed_mb.toFixed(2) : "0.00";
      const msg = res?.message || t("dialogs.settings.backupSettings.freedMessage", { freed });
      setLastFreedMsg(msg);
      pushToast(t("dialogs.settings.backupSettings.cleanupDoneTitle"), msg, "success");
      setSelectedSde([]);
      await loadStorageStats();
    } catch (err) {
      pushToast(t("dialogs.settings.backupSettings.cleanupFailedTitle"), String(err), "error");
    } finally {
      setCleaning(false);
    }
  };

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
                      <RhineSelect
                        size="compact"
                        value={String(backupKeep)}
                        onChange={(val) => void saveBackupPolicy(autoBackup, Number(val))}
                        options={[3, 5, 10, 20].map((n) => ({
                          value: String(n),
                          label: t("dialogs.settings.backupSettings.keepCountValue", { n }),
                        }))}
                        className="w-24"
                      />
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
                          const resp = await apiFetch("/api/system/diagnostics/bundle");
                          if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
                          const blob = await resp.blob();
                          const disp = resp.headers.get("content-disposition") || "";
                          const match = disp.match(/filename="?([^"]+)"?/i);
                          const filename = match?.[1] || "eve-diag.zip";
                          const url = URL.createObjectURL(blob);
                          const anchor = document.createElement("a");
                          anchor.href = url;
                          anchor.download = filename;
                          document.body.appendChild(anchor);
                          anchor.click();
                          anchor.remove();
                          window.setTimeout(() => URL.revokeObjectURL(url), 1000);
                          pushToast(
                            t("dialogs.settings.backupSettings.exportDiagnosticBundleSuccess"),
                            filename,
                            "success"
                          );
                        } catch (err) {
                          pushToast(
                            t("dialogs.settings.backupSettings.exportDiagnosticBundleFailedTitle"),
                            String(err),
                            "error"
                          );
                        }
                      }}
                    >
                      {t("dialogs.settings.backupSettings.exportDiagnosticBundle")}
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
                  <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                    {t("dialogs.settings.backupSettings.exportDiagnosticBundleDesc")}
                  </div>
                </div>

                <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-md)" }}>
                      {t("dialogs.settings.backupSettings.storageTitle")}
                    </div>
                    <RhineButton size="compact" disabled={storageLoading} onClick={() => void loadStorageStats()}>
                      {storageLoading
                        ? t("dialogs.settings.backupSettings.refreshing")
                        : t("dialogs.settings.backupSettings.refresh")}
                    </RhineButton>
                  </div>

                  {storageError && (
                    <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                      {t("dialogs.settings.backupSettings.storageLoadFailed", { error: storageError })}
                    </div>
                  )}

                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[12px] tabular-nums">
                    <div className="p-2 rounded-[2px] bg-[var(--bg-surface-light)] border border-[var(--border)]">
                      <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>market.db</div>
                      <div className="font-semibold text-[var(--text-bright)]">
                        {readDbSizeMb(storageStats, ["market", "mkt"], "market_db_mb")}
                      </div>
                    </div>
                    <div className="p-2 rounded-[2px] bg-[var(--bg-surface-light)] border border-[var(--border)]">
                      <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>reference.db</div>
                      <div className="font-semibold text-[var(--text-bright)]">
                        {readDbSizeMb(storageStats, ["reference", "ref"], "reference_db_mb")}
                      </div>
                    </div>
                    <div className="p-2 rounded-[2px] bg-[var(--bg-surface-light)] border border-[var(--border)]">
                      <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>user.db</div>
                      <div className="font-semibold text-[var(--text-bright)]">
                        {readDbSizeMb(storageStats, ["user", "usr"], "user_db_mb")}
                      </div>
                    </div>
                    <div className="p-2 rounded-[2px] bg-[var(--bg-surface-light)] border border-[var(--border)]">
                      <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>Parquet</div>
                      <div className="font-semibold text-[var(--text-bright)]">{readParquetMb(storageStats)}</div>
                    </div>
                  </div>

                  {marketTables.length > 0 && (
                    <div className="space-y-1">
                      <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                        {t("dialogs.settings.backupSettings.marketTablesTitle")}
                      </div>
                      <div className="flex flex-wrap gap-2 text-[11px] tabular-nums">
                        {marketTables.map((tb) => (
                          <span
                            key={tb.name}
                            className="px-2 py-0.5 rounded-[2px] bg-[var(--bg-surface-light)] border border-[var(--border)] text-[var(--text-primary)]"
                          >
                            {t("dialogs.settings.backupSettings.rowCount", {
                              name: tb.name,
                              count: tb.rows.toLocaleString("zh-CN"),
                            })}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}

                  {sdeFiles.length > 0 && (
                    <div className="space-y-1.5">
                      <div className="flex items-center justify-between gap-2 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                        <span>{t("dialogs.settings.backupSettings.cleanableSdeTitle")}</span>
                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            onClick={() => setSelectedSde(sdeFiles.map((f) => f.path || f.name || ""))}
                            className="text-[var(--primary)] hover:underline cursor-pointer"
                          >
                            {t("dialogs.settings.backupSettings.selectAll")}
                          </button>
                          <button
                            type="button"
                            onClick={() => setSelectedSde([])}
                            className="hover:underline cursor-pointer"
                          >
                            {t("dialogs.settings.backupSettings.clearSelection")}
                          </button>
                        </div>
                      </div>
                      <div className="max-h-32 overflow-y-auto space-y-1 pr-1">
                        {sdeFiles.map((file) => {
                          const key = file.path || file.name || "";
                          const label = file.name || file.path || "";
                          return (
                            <label
                              key={key}
                              className="flex items-center justify-between gap-2 px-2 py-1 rounded-[2px] bg-[var(--bg-surface-light)] border border-[var(--border)] cursor-pointer text-[12px]"
                            >
                              <span className="flex items-center gap-2 min-w-0">
                                <input
                                  type="checkbox"
                                  checked={selectedSde.includes(key)}
                                  onChange={() => toggleSdeFile(key)}
                                  className="accent-[var(--primary)]"
                                />
                                <span className="truncate text-[var(--text-primary)]" title={file.path || label}>
                                  {label}
                                </span>
                              </span>
                              {typeof file.size_mb === "number" && (
                                <span className="shrink-0 text-[var(--text-secondary)] tabular-nums" style={{ fontSize: "var(--fs-xs)" }}>
                                  {file.size_mb.toFixed(1)} MB
                                </span>
                              )}
                            </label>
                          );
                        })}
                      </div>
                    </div>
                  )}

                  <div className="flex flex-wrap items-center gap-2 pt-0.5">
                    <RhineButton
                      variant="primary"
                      size="compact"
                      disabled={cleaning}
                      onClick={() => void handleCleanup()}
                    >
                      {cleaning
                        ? t("dialogs.settings.backupSettings.cleaning")
                        : t("dialogs.settings.backupSettings.cleanupButton")}
                    </RhineButton>
                    {lastFreedMsg && (
                      <span className="text-[var(--accent-green)] tabular-nums" style={{ fontSize: "var(--fs-sm)" }}>
                        {lastFreedMsg}
                      </span>
                    )}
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
                              try {
                                await apiSend("POST", "/api/system/backups/restore", { path: entry.path });
                                pushToast(
                                  t("dialogs.settings.backupSettings.restoreSuccessTitle"),
                                  t("dialogs.settings.backupSettings.restoreSuccessMessage"),
                                  "warning"
                                );
                              } catch (err) {
                                pushToast(
                                  t("dialogs.settings.backupSettings.restore"),
                                  String(err),
                                  "error"
                                );
                              }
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
