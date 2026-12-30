/**
 * 安全 Markdown 更新公告视图：主区渲染版本核心更新内容，次要安装/校验说明默认折叠在底部。
 */

import React from "react";
import i18n from "../../i18n";
import { splitReleaseNotes } from "../../lib/releaseNotes";
import { SafeMarkdown } from "../ai/chat/SafeMarkdown";

export interface ReleaseNotesViewProps {
  notes?: string | null;
  maxHeightClass?: string;
}

export const ReleaseNotesView: React.FC<ReleaseNotesViewProps> = ({
  notes,
  maxHeightClass = "max-h-48",
}) => {
  const { mainMarkdown, secondaryMarkdown } = splitReleaseNotes(notes);
  if (!mainMarkdown && !secondaryMarkdown) return null;

  return (
    <div
      className={`space-y-2 overflow-y-auto pr-1 text-[var(--text-secondary)] ${maxHeightClass}`}
      style={{ fontSize: "var(--fs-sm)" }}
    >
      {mainMarkdown && <SafeMarkdown text={mainMarkdown} />}
      {secondaryMarkdown && (
        <details className="pt-1 border-t border-[var(--border)]/60">
          <summary
            className="cursor-pointer select-none text-[var(--text-secondary)] hover:text-[var(--text-bright)]"
            style={{ fontSize: "var(--fs-xs)" }}
          >
            {i18n.t("common.shell.updateSecondaryNotesTitle")}
          </summary>
          <div className="mt-1.5 pl-1 opacity-90">
            <SafeMarkdown text={secondaryMarkdown} />
          </div>
        </details>
      )}
    </div>
  );
};
