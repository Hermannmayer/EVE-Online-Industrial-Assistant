/** 估价表格的图标单元格：展示物品图标，并在已匹配行提供勾选框。 */

import React, { useState } from "react";
import { useTranslation } from "react-i18next";

export interface EstimateIconCellProps {
  typeId: number | null;
  matched: boolean;
  selected: boolean;
  onToggleSelect: () => void;
}

export function EstimateIconCell({ typeId, matched, selected, onToggleSelect }: EstimateIconCellProps) {
  const { t } = useTranslation();
  const [broken, setBroken] = useState(false);

  return (
    <div className="relative flex items-center justify-center w-full h-full group">
      {matched && typeId && !broken ? (
        <img
          src={`/api/icons/${typeId}.png`}
          alt=""
          className={`w-7 h-7 object-contain select-none ${selected ? "" : "opacity-40 grayscale"}`}
          onError={() => setBroken(true)}
        />
      ) : (
        <span
          className={`w-6 h-6 inline-flex items-center justify-center rounded-[2px] border text-[11px] font-mono ${
            matched
              ? "border-[var(--border)] text-[var(--text-secondary)] bg-[var(--bg-surface-light)]"
              : "border-[var(--accent-yellow)]/70 text-[var(--accent-yellow)] bg-[var(--accent-yellow)]/15"
          }`}
        >
          {matched ? "•" : "?"}
        </span>
      )}
      {matched && (
        <input
          type="checkbox"
          checked={selected}
          onChange={onToggleSelect}
          onClick={(e) => e.stopPropagation()}
          title={selected ? t("estimate.icon.deselectTitle") : t("estimate.icon.selectTitle")}
          className={`absolute left-0.5 top-0.5 w-3 h-3 accent-[var(--primary)] cursor-pointer transition-opacity ${
            selected ? "opacity-0 group-hover:opacity-100" : "opacity-100"
          }`}
        />
      )}
    </div>
  );
}
