/**
 * LauncherWindow 的 L1 工具条：筛选、窗口置顶、AI 启动顺序诊断与刷新。
 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineButton, RhineSelect } from "../../../../components/ui/RhineControls";
import { dispatchAskAiFromToolWindow } from "../../../../lib/desktop";
import type { OccupancyRow } from "../types";
import { LAUNCHER_CATEGORIES } from "./helpers";

export interface LauncherToolbarProps {
  categoryFilter: string;
  setCategoryFilter: React.Dispatch<React.SetStateAction<string>>;
  charFilter: string;
  setCharFilter: React.Dispatch<React.SetStateAction<string>>;
  occupancyRows: OccupancyRow[];
  occupancySummary?: string;
  filterSummary: string;
  onTop: boolean;
  toggleOnTop: () => Promise<void>;
  loadLauncher: (silent?: boolean) => void;
}

export const LauncherToolbar: React.FC<LauncherToolbarProps> = ({
  categoryFilter,
  setCategoryFilter,
  charFilter,
  setCharFilter,
  occupancyRows,
  occupancySummary,
  filterSummary,
  loadLauncher,
}) => {
  const { t } = useTranslation();
  return (
    <div className="flex flex-wrap items-center gap-x-2 gap-y-1 px-1 py-1 min-h-8 h-auto border-b border-[var(--border)] shrink-0">
      <img src="/assets/app.png" alt="" className="w-4 h-4 object-contain shrink-0" draggable={false} />
      <RhineSelect
        size="compact"
        value={categoryFilter}
        onChange={setCategoryFilter}
        options={LAUNCHER_CATEGORIES.map((c) => ({ value: c.value, label: t(c.labelKey) }))}
        className="w-28"
      />
      <RhineSelect
        size="compact"
        value={charFilter}
        onChange={setCharFilter}
        options={[
          { value: "", label: t("windows.launcher.toolbar.allCharacters") },
          ...occupancyRows.map((r) => ({ value: r.name, label: r.name })),
        ]}
        className="w-36"
      />
      <span className="text-[12px] text-[var(--text-secondary)] truncate flex-1 min-w-[100px]">{filterSummary}</span>
      <RhineButton
        size="compact"
        icon="star"
        onClick={() =>
          dispatchAskAiFromToolWindow(
            t("windows.launcher.toolbarAiPrompt", {
              category: categoryFilter || t("windows.launcher.allCategories"),
              char: charFilter || t("windows.launcher.allChars"),
              occupancy: occupancySummary ?? t("windows.launcher.none"),
            })
          )
        }
      >
        {t("windows.launcher.toolbar.aiDiagnose")}
      </RhineButton>
      <RhineButton size="compact" icon="arrows-clockwise" onClick={() => loadLauncher()}>
        {t("windows.shell.refresh")}
      </RhineButton>
    </div>
  );
};
