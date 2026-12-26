/**
 * LauncherWindow 的 L1 工具条：筛选、窗口置顶、AI 启动顺序诊断与刷新。
 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineButton, WindowPinButton } from "../../../../components/ui/RhineControls";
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
  onTop,
  toggleOnTop,
  loadLauncher,
}) => {
  const { t } = useTranslation();
  return (
    <div className="flex items-center gap-2 px-1 h-8 border-b border-[var(--border)] shrink-0">
      <img src="/assets/app.png" alt="" className="w-4 h-4 object-contain shrink-0" draggable={false} />
      <select
        value={categoryFilter}
        onChange={(e) => setCategoryFilter(e.target.value)}
        className="h-6 w-28 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 text-[11px]"
      >
        {LAUNCHER_CATEGORIES.map((c) => (
          <option key={c.value} value={c.value}>
            {t(c.labelKey)}
          </option>
        ))}
      </select>
      <select
        value={charFilter}
        onChange={(e) => setCharFilter(e.target.value)}
        className="h-6 w-36 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 text-[11px]"
      >
        <option value="">{t("windows.launcher.toolbar.allCharacters")}</option>
        {occupancyRows.map((r) => (
          <option key={r.name} value={r.name}>
            {r.name}
          </option>
        ))}
      </select>
      <span className="text-[12px] text-[var(--text-secondary)] truncate flex-1">{filterSummary}</span>
      <WindowPinButton pinned={onTop} onToggle={() => void toggleOnTop()} />
      <RhineButton
        size="compact"
        icon="star"
        onClick={() =>
          dispatchAskAiFromToolWindow(
            `请对产线启动器当前视图做启动顺序诊断（类别筛选：${categoryFilter || "全部"}，人物筛选：${
              charFilter || "全部人物"
            }，产线占用摘要：${occupancySummary ?? "无"}），优先列出高时薪、可立即开工且不抢槽位的启动顺序。`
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
