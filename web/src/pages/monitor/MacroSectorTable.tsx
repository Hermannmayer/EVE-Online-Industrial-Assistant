/**
 * Macro sector yield matrix table sub-component (8 sortable columns with virtualized rows).
 */

import React from "react";
import { useTranslation } from "react-i18next";
import { fmtIsk, fmtNum } from "../../lib/api";
import { RhineBadge, RhineCard } from "../../components/ui/RhineControls";
import {
  type MacroSectorRow,
  type SectorSortKey,
  chgToneClass,
  fmtPct,
  heatBgStyle,
  sectorSignal,
} from "./macroMatrixUtils";

interface MacroSectorTableProps {
  sectors: MacroSectorRow[];
  activeSectorKey: string | null;
  sortBy: SectorSortKey;
  sortArrow: (key: SectorSortKey) => string;
  onToggleSort: (key: SectorSortKey) => void;
  onSelectSector: (key: string) => void;
  sectorScrollRef: React.RefObject<HTMLDivElement | null>;
  sectorIndices: number[];
  sectorPadTop: number;
  sectorPadBottom: number;
}

export const MacroSectorTable: React.FC<MacroSectorTableProps> = ({
  sectors,
  activeSectorKey,
  sortBy,
  sortArrow,
  onToggleSort,
  onSelectSector,
  sectorScrollRef,
  sectorIndices,
  sectorPadTop,
  sectorPadBottom,
}) => {
  const { t } = useTranslation();

  return (
    <RhineCard
      title={t("monitor.macro.matrixTitle")}
      extra={
        <span className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
          {t("monitor.macro.matrixHint")}
        </span>
      }
      className="shrink-0"
    >
      <div ref={sectorScrollRef} className="w-full max-h-[320px] overflow-auto">
        <table className="w-full border-collapse tabular-nums" style={{ fontSize: "var(--fs-base)" }}>
          <thead>
            <tr
              className="bg-[var(--bg-surface-light)] border-b border-[var(--header-border)] text-[var(--text-secondary)]"
              style={{ fontSize: "var(--fs-sm)" }}
            >
              <th
                className={`text-left px-3 py-1.5 cursor-pointer select-none hover:text-[var(--text-bright)] ${
                  sortBy === "name" ? "text-[var(--primary)] font-semibold" : ""
                }`}
                onClick={() => onToggleSort("name")}
              >
                {t("monitor.macro.colSector")}
                {sortArrow("name")}
              </th>
              <th
                className={`text-right px-2 py-1.5 w-[76px] cursor-pointer select-none hover:text-[var(--text-bright)] ${
                  sortBy === "item_count" ? "text-[var(--primary)] font-semibold" : ""
                }`}
                onClick={() => onToggleSort("item_count")}
              >
                {t("monitor.macro.colMembers")}
                {sortArrow("item_count")}
              </th>
              <th
                className={`text-center px-2 py-1.5 w-[96px] cursor-pointer select-none hover:text-[var(--text-bright)] ${
                  sortBy === "chg_1d" ? "text-[var(--primary)] font-semibold" : ""
                }`}
                onClick={() => onToggleSort("chg_1d")}
              >
                {t("monitor.macro.colChg1dPct")}
                {sortArrow("chg_1d")}
              </th>
              <th
                className={`text-center px-2 py-1.5 w-[96px] cursor-pointer select-none hover:text-[var(--text-bright)] ${
                  sortBy === "chg_7d" ? "text-[var(--primary)] font-semibold" : ""
                }`}
                onClick={() => onToggleSort("chg_7d")}
              >
                {t("monitor.common.chg7dPct")}
                {sortArrow("chg_7d")}
              </th>
              <th
                className={`text-center px-2 py-1.5 w-[96px] cursor-pointer select-none hover:text-[var(--text-bright)] ${
                  sortBy === "chg_30d" ? "text-[var(--primary)] font-semibold" : ""
                }`}
                onClick={() => onToggleSort("chg_30d")}
              >
                {t("monitor.macro.colChg30dPct")}
                {sortArrow("chg_30d")}
              </th>
              <th
                className={`text-center px-2 py-1.5 w-[96px] cursor-pointer select-none hover:text-[var(--text-bright)] ${
                  sortBy === "chg_90d" ? "text-[var(--primary)] font-semibold" : ""
                }`}
                onClick={() => onToggleSort("chg_90d")}
              >
                {t("monitor.macro.colChg90dPct")}
                {sortArrow("chg_90d")}
              </th>
              <th
                className={`text-right px-3 py-1.5 w-[138px] cursor-pointer select-none hover:text-[var(--text-bright)] ${
                  sortBy === "daily_isk_30d" ? "text-[var(--primary)] font-semibold" : ""
                }`}
                onClick={() => onToggleSort("daily_isk_30d")}
              >
                {t("monitor.macro.colAvgDaily30d")}
                {sortArrow("daily_isk_30d")}
              </th>
              <th className="text-center px-2 py-1.5 w-[96px]">{t("monitor.macro.colStatusSignal")}</th>
            </tr>
          </thead>
          <tbody>
            {sectors.length === 0 ? (
              <tr>
                <td colSpan={8} className="py-8 text-center text-[var(--text-secondary)]">
                  {t("monitor.macro.empty")}
                </td>
              </tr>
            ) : (
              <>
                {sectorPadTop > 0 && (
                  <tr>
                    <td colSpan={8} style={{ height: sectorPadTop, padding: 0, border: 0 }} />
                  </tr>
                )}
                {sectorIndices.map((idx) => {
                  const sec = sectors[idx]!;
                  const isSelected = activeSectorKey === sec.key;
                  const sig = sectorSignal(sec, t);
                  return (
                    <tr
                      key={sec.key}
                      onClick={() => onSelectSector(sec.key)}
                      className={`border-b border-[var(--border)]/35 cursor-pointer transition-colors ${
                        isSelected
                          ? "bg-[var(--bg-surface-light)] ring-1 ring-inset ring-[var(--primary)]"
                          : idx % 2 === 1
                          ? "bg-[var(--row-stripe-bg)] hover:bg-[var(--row-hover-bg)]"
                          : "hover:bg-[var(--row-hover-bg)]"
                      }`}
                    >
                      <td className="px-3 py-1.5 font-semibold text-[var(--text-bright)]">
                        <span className="inline-flex items-center gap-1.5">
                          <span
                            className={`inline-block w-1.5 h-3 rounded-[1px] ${
                              isSelected ? "bg-[var(--primary)]" : "bg-transparent"
                            }`}
                          />
                          {sec.name}
                        </span>
                      </td>
                      <td className="px-2 py-1.5 text-right text-[var(--text-secondary)]">
                        {fmtNum(sec.item_count)}
                      </td>
                      {(["chg_1d", "chg_7d", "chg_30d", "chg_90d"] as const).map((field) => {
                        const val = sec[field];
                        return (
                          <td key={field} className="px-1.5 py-1 text-center">
                            <span
                              style={{ ...heatBgStyle(val), fontSize: "var(--fs-sm)" }}
                              className={`inline-flex items-center justify-center w-[76px] h-[22px] rounded-[3px] border font-semibold ${chgToneClass(
                                val
                              )}`}
                            >
                              {fmtPct(val)}
                            </span>
                          </td>
                        );
                      })}
                      <td className="px-3 py-1.5 text-right text-[var(--text-primary)]">
                        {fmtIsk(sec.daily_isk_30d, 1)}
                      </td>
                      <td className="px-2 py-1.5 text-center">
                        <RhineBadge tone={sig.tone}>{sig.label}</RhineBadge>
                      </td>
                    </tr>
                  );
                })}
                {sectorPadBottom > 0 && (
                  <tr>
                    <td colSpan={8} style={{ height: sectorPadBottom, padding: 0, border: 0 }} />
                  </tr>
                )}
              </>
            )}
          </tbody>
        </table>
      </div>
    </RhineCard>
  );
};
