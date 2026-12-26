/** 经典 MER 面板的 5 张指数切换卡片。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { fmtNum } from "../../../../lib/api";
import { RhineBadge } from "../../../../components/ui/RhineControls";
import type { MerCard } from "../../types/legacyMer";
import { fmtPct, pctToneClass } from "./legacyMerFormat";

interface LegacyMerIndexCardsProps {
  cards: MerCard[];
  selectedKey: string;
  onSelect: (key: string) => void;
}

export const LegacyMerIndexCards: React.FC<LegacyMerIndexCardsProps> = ({ cards, selectedKey, onSelect }) => {
  const { t } = useTranslation();
  return (
    <div className="shrink-0 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5 gap-2">
      {cards.length === 0 ? (
        <div
          className="col-span-full py-6 text-center text-[var(--text-secondary)] bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]"
          style={{ fontSize: "var(--fs-base)" }}
        >
          {t("monitor.mer.emptyIndexData")}
        </div>
      ) : (
        cards.map((card) => {
          const picked = card.key.toLowerCase() === selectedKey.toLowerCase();
          return (
            <button
              key={card.key}
              type="button"
              onClick={() => onSelect(card.key)}
              className={`text-left rounded-[2px] p-2.5 border transition-all cursor-pointer flex flex-col gap-1 min-w-0 ${
                picked
                  ? "bg-[var(--bg-surface-light)] border-[var(--primary)] ring-1 ring-inset ring-[var(--primary)]"
                  : "bg-[var(--bg-surface)] border-[var(--border)] hover:bg-[var(--bg-hover)]"
              }`}
            >
              <div className="flex items-center justify-between gap-1">
                <span className="font-semibold text-[var(--text-bright)] truncate" style={{ fontSize: "var(--fs-base)" }}>
                  {card.label}
                </span>
                {picked && <RhineBadge tone="primary">{t("monitor.mer.current")}</RhineBadge>}
              </div>
              {card.subtitle && (
                <span className="text-[var(--text-secondary)] truncate" style={{ fontSize: "var(--fs-xs)" }}>
                  {card.subtitle}
                </span>
              )}
              <div className="text-[var(--text-bright)] font-bold tabular-nums" style={{ fontSize: "var(--fs-lg)" }}>
                {card.value !== null && card.value !== undefined ? fmtNum(card.value, 2) : "—"}
              </div>
              <div className="text-[var(--text-secondary)] tabular-nums" style={{ fontSize: "var(--fs-xs)" }}>
                {card.base_date || "—"} · {t("monitor.common.days", { days: card.days })}
              </div>
              <div className="grid grid-cols-4 gap-1 pt-1 border-t border-[var(--border)]/40 tabular-nums" style={{ fontSize: "var(--fs-xs)" }}>
                {[
                  { lbl: "1d", v: card.chg1 },
                  { lbl: "7d", v: card.chg7 },
                  { lbl: "30d", v: card.chg30 },
                  { lbl: "90d", v: card.chg90 },
                ].map((c) => (
                  <div key={c.lbl} className="text-right">
                    <div className="text-[var(--text-secondary)]">{c.lbl}</div>
                    <div className={`font-semibold ${pctToneClass(c.v)}`}>{fmtPct(c.v, 1)}</div>
                  </div>
                ))}
              </div>
            </button>
          );
        })
      )}
    </div>
  );
};
