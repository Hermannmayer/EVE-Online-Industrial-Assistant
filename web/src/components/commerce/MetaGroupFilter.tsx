/**
 * Meta Group 品质多选筛选条（T1/T2/T3/势力/死亡/官员/故事线），供蹲站做市与跨区跑商复用。
 */

import React from "react";
import { useTranslation } from "react-i18next";

export const META_GROUP_OPTIONS = [
  { id: 1, key: "t1", fallback: "T1" },
  { id: 2, key: "t2", fallback: "T2" },
  { id: 14, key: "t3", fallback: "T3" },
  { id: 4, key: "faction", fallback: "势力" },
  { id: 6, key: "deadspace", fallback: "死亡" },
  { id: 5, key: "officer", fallback: "官员" },
  { id: 3, key: "storyline", fallback: "故事线" },
] as const;

export interface MetaGroupFilterProps {
  selectedIds: number[];
  onChange: (next: number[]) => void;
}

export const MetaGroupFilter: React.FC<MetaGroupFilterProps> = ({ selectedIds, onChange }) => {
  const { t } = useTranslation();

  const toggle = (id: number) => {
    if (selectedIds.includes(id)) {
      onChange(selectedIds.filter((x) => x !== id));
    } else {
      onChange([...selectedIds, id]);
    }
  };

  return (
    <div className="inline-flex items-center gap-1 flex-wrap">
      {META_GROUP_OPTIONS.map((opt) => {
        const active = selectedIds.includes(opt.id);
        return (
          <button
            key={opt.id}
            type="button"
            onClick={() => toggle(opt.id)}
            className={`px-2 py-0.5 text-[11px] rounded-[2px] border cursor-pointer transition-colors ${
              active
                ? "bg-[var(--primary)]/20 border-[var(--primary)] text-[var(--primary)] font-semibold"
                : "bg-[var(--bg-surface-light)] border-[var(--border)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            }`}
          >
            {t(`commerce.meta.${opt.key}`, { defaultValue: opt.fallback })}
          </button>
        );
      })}
      {selectedIds.length > 0 && (
        <button
          type="button"
          onClick={() => onChange([])}
          className="px-1.5 py-0.5 text-[11px] text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
        >
          {t("commerce.meta.clear", { defaultValue: "清除" })}
        </button>
      )}
    </div>
  );
};
