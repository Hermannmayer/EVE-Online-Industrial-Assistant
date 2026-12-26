/**
 * 仓库管理页顶栏：共享机库选择、刷新入口与管理机库按钮，以及机库/蓝图双 Tab。
 */

import React from "react";
import { useTranslation } from "react-i18next";
import { getHangarDisplayLabel, type HangarOption } from "../../../components/dialogs/StorageDialogs";
import { RhineButton } from "../../../components/ui/RhineControls";
import type { StorageTab } from "../types";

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

  return (
    <>
      {/* 共享机库选择器 */}
      <div className="shrink-0 flex items-center justify-between gap-2 flex-wrap">
        <div className="flex items-center gap-2">
          <span style={{ fontSize: "var(--fs-base)" }} className="text-[var(--text-primary)]">
            {t("storage.header.hangar")}
          </span>
          <select
            value={hangarId ?? ""}
            onChange={(e) => {
              if (e.target.value) onHangarChange(Number(e.target.value));
            }}
            style={{ fontSize: "var(--fs-base)" }}
            className="h-7 min-w-[240px] max-w-[360px] px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
          >
            {hangars.length === 0 && <option value="">{t("storage.header.noHangars")}</option>}
            {hangars.map((h) => (
              <option key={h.id} value={h.id}>
                {getHangarDisplayLabel(h)}
              </option>
            ))}
          </select>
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
