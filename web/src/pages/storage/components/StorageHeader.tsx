/**
 * 仓库管理页顶栏：共享机库选择、刷新入口与管理机库按钮，以及机库/蓝图双 Tab。
 */

import React, { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { getHangarDisplayLabel, type HangarOption } from "../../../components/dialogs/StorageDialogs";
import { parseEsiBinding, type HangarEsiBinding } from "../../../components/dialogs/config/hangarSchema";
import { RhineBadge, RhineButton, RhineSelect } from "../../../components/ui/RhineControls";
import { apiSend } from "../../../lib/api";
import { useShellStore } from "../../../stores/useShellStore";
import type { StorageTab } from "../types";

type HangarOptionWithBinding = HangarOption & {
  esi_binding?: HangarEsiBinding | string | null;
};

function formatBindingBadge(binding: HangarEsiBinding): string {
  const scopeLabel = binding.mode === "corp" ? "军团" : "个人";
  if (binding.mode === "corp" && binding.division_label) {
    return `${scopeLabel} · ${binding.division_label}`;
  }
  if (binding.mode === "corp" && binding.division) {
    return `${scopeLabel} · ${binding.division}`;
  }
  if (binding.location_name) {
    return `${scopeLabel} · ${binding.location_name}`;
  }
  if (binding.location_id) {
    return `${scopeLabel} · #${binding.location_id}`;
  }
  return `${scopeLabel} ESI`;
}

export interface StorageHeaderProps {
  hangars: HangarOption[];
  hangarId: number | null;
  activeTab: StorageTab;
  onHangarChange: (id: number) => void;
  onOpenHangarSettings: () => void;
  onRefresh: () => void;
  onTabChange: (tab: StorageTab) => void;
}

export const StorageHeader: React.FC<StorageHeaderProps> = ({
  hangars,
  hangarId,
  activeTab,
  onHangarChange,
  onOpenHangarSettings,
  onRefresh,
  onTabChange,
}) => {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const [syncingBinding, setSyncingBinding] = useState(false);

  const activeBinding = useMemo(() => {
    if (hangarId === null) return null;
    const hit = hangars.find((h) => h.id === hangarId) as HangarOptionWithBinding | undefined;
    if (!hit?.esi_binding) return null;
    const parsed = parseEsiBinding(hit.esi_binding);
    return parsed.mode === "manual" ? null : parsed;
  }, [hangars, hangarId]);

  const handleSyncBinding = async () => {
    if (hangarId === null || !activeBinding || syncingBinding) return;
    setSyncingBinding(true);
    try {
      const kind = activeTab === "blueprints" ? "blueprints" : "items";
      const res = await apiSend<{
        ok?: boolean;
        applied?: number;
        message?: string;
        error?: string;
      }>("POST", "/api/inventory/esi/sync-hangar", {
        hangar_id: hangarId,
        kind,
        mode: "full",
      });
      if (res.ok === false) {
        pushToast("按绑定同步失败", res.error || res.message || "ESI 同步未成功", "error");
        return;
      }
      pushToast(
        "已按绑定同步",
        res.message ||
          `同步${kind === "blueprints" ? "蓝图" : "物品"}完成${
            res.applied != null ? `（更新 ${res.applied} 项）` : ""
          }`,
        "success"
      );
      onRefresh();
    } catch (err) {
      pushToast("按绑定同步失败", String(err), "error");
    } finally {
      setSyncingBinding(false);
    }
  };

  return (
    <>
      {/* 共享机库选择器 */}
      <div className="shrink-0 flex items-center justify-between gap-2 flex-wrap">
        <div className="flex items-center gap-2 flex-wrap">
          <span style={{ fontSize: "var(--fs-base)" }} className="text-[var(--text-primary)]">
            {t("storage.header.hangar")}
          </span>
          <RhineSelect
            value={hangarId !== null ? String(hangarId) : ""}
            onChange={(val) => {
              if (val) onHangarChange(Number(val));
            }}
            options={hangars.map((h) => ({
              value: String(h.id),
              label: getHangarDisplayLabel(h),
            }))}
            placeholder={t("storage.header.noHangars")}
            ariaLabel={t("storage.header.hangar")}
            className="min-w-[240px] max-w-[360px]"
          />
          {activeBinding && (
            <>
              <RhineBadge tone={activeBinding.mode === "corp" ? "yellow" : "cyan"}>
                {formatBindingBadge(activeBinding)}
              </RhineBadge>
              <RhineButton
                size="compact"
                icon="arrows-clockwise"
                disabled={syncingBinding}
                onClick={() => void handleSyncBinding()}
              >
                {syncingBinding ? "同步中…" : "按绑定同步"}
              </RhineButton>
            </>
          )}
          <RhineButton size="compact" onClick={onOpenHangarSettings}>
            {t("storage.header.manageHangars")}
          </RhineButton>
        </div>

        <div className="flex items-center gap-1.5">
          <RhineButton size="compact" icon="arrows-clockwise" onClick={onRefresh}>
            {t("storage.header.refresh")}
          </RhineButton>
        </div>
      </div>

      {/* 靠左紧凑双 Tab */}
      <div className="shrink-0 flex items-center border-b border-[var(--border)]">
        <button
          type="button"
          onClick={() => onTabChange("items")}
          style={{ fontSize: "var(--fs-base)" }}
          className={`px-3.5 py-1.5 border-b-2 transition-colors ${
            activeTab === "items"
              ? "border-[var(--primary)] text-[var(--text-bright)] font-semibold bg-[var(--bg-surface)]"
              : "border-transparent text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
          }`}
        >
          {t("storage.header.tabItems")}
        </button>
        <button
          type="button"
          onClick={() => onTabChange("blueprints")}
          style={{ fontSize: "var(--fs-base)" }}
          className={`px-3.5 py-1.5 border-b-2 transition-colors ${
            activeTab === "blueprints"
              ? "border-[var(--primary)] text-[var(--text-bright)] font-semibold bg-[var(--bg-surface)]"
              : "border-transparent text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
          }`}
        >
          {t("storage.header.tabBlueprints")}
        </button>
      </div>
    </>
  );
};
