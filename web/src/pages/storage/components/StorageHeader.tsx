/**
 * 仓库管理页顶栏：共享机库选择、刷新入口与管理机库按钮，以及机库/蓝图双 Tab。
 */

import React, { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { getHangarDisplayLabel, type HangarOption } from "../../../components/dialogs/StorageDialogs";
import { parseEsiBinding, type HangarEsiBinding } from "../../../components/dialogs/config/hangarSchema";
import { buildGroupedHangarSelectOptions } from "../../../components/dialogs/config/hangarTree";
import { RhineBadge, RhineButton, RhineSelect, RhineTabs } from "../../../components/ui/RhineControls";
import { apiSend } from "../../../lib/api";
import { useShellStore } from "../../../stores/useShellStore";
import type { StorageTab } from "../types";

type HangarOptionWithBinding = HangarOption & {
  esi_binding?: HangarEsiBinding | string | null;
};

function formatBindingBadge(binding: HangarEsiBinding, scopeCorp: string, scopePersonal: string): string {
  const scopeLabel = binding.mode === "corp" ? scopeCorp : scopePersonal;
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

  const selectedHangar = useMemo(
    () => (hangarId !== null ? hangars.find((h) => h.id === hangarId) ?? null : null),
    [hangars, hangarId]
  );

  const hangarOptions = useMemo(
    () =>
      buildGroupedHangarSelectOptions(hangars as HangarOptionWithBinding[], {
        unboundGroupLabel: t("storage.header.unboundGroup"),
        modeCorpLabel: t("storage.header.scopeCorp"),
        modePersonalLabel: t("storage.header.scopePersonal"),
        modeManualLabel: t("storage.header.scopeManual"),
      }),
    [hangars, t]
  );

  const activeBinding = useMemo(() => {
    if (!selectedHangar) return null;
    const hit = selectedHangar as HangarOptionWithBinding;
    if (!hit?.esi_binding) return null;
    const parsed = parseEsiBinding(hit.esi_binding);
    return parsed.mode === "manual" ? null : parsed;
  }, [selectedHangar]);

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
        pushToast(t("storage.header.bindingSyncFailed"), res.error || res.message || t("storage.header.esiSyncFailed"), "error");
        return;
      }
      pushToast(
        t("storage.header.bindingSyncOk"),
        res.message ||
          t("storage.header.bindingSyncDone", {
            kind: kind === "blueprints" ? t("storage.header.kindBlueprints") : t("storage.header.kindItems"),
            suffix: res.applied != null ? t("storage.header.bindingSyncUpdated", { count: res.applied }) : "",
          }),
        "success"
      );
      onRefresh();
    } catch (err) {
      pushToast(t("storage.header.bindingSyncFailed"), String(err), "error");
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
            options={hangarOptions}
            searchable={hangars.length >= 6}
            triggerLabel={selectedHangar ? getHangarDisplayLabel(selectedHangar) : undefined}
            placeholder={t("storage.header.noHangars")}
            ariaLabel={t("storage.header.hangar")}
            className="min-w-[240px] max-w-[360px]"
          />
          {activeBinding && (
            <>
              <RhineBadge tone={activeBinding.mode === "corp" ? "yellow" : "cyan"}>
                {formatBindingBadge(activeBinding, t("storage.header.scopeCorp"), t("storage.header.scopePersonal"))}
              </RhineBadge>
              <RhineButton
                size="compact"
                icon="arrows-clockwise"
                disabled={syncingBinding}
                onClick={() => void handleSyncBinding()}
              >
                {syncingBinding ? t("storage.header.syncing") : t("storage.header.syncByBinding")}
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

      {/* 通栏等宽双 Tab */}
      <RhineTabs
        variant="page"
        value={activeTab}
        onChange={onTabChange}
        items={[
          { key: "items", label: t("storage.header.tabItems") },
          { key: "blueprints", label: t("storage.header.tabBlueprints") },
          { key: "bpo_npc", label: t("storage.header.tabBpoNpc") },
        ]}
      />
    </>
  );
};
