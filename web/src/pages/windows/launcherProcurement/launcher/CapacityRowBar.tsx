/**
 * LauncherWindow 的单角色产线占用条，按全角色槽位比例渲染方块。
 */

import React from "react";
import { useTranslation } from "react-i18next";
import type { OccupancyRow } from "../types";
import { LINE_COLORS, statusTokenToColor } from "./helpers";

export const CapacityRowBar: React.FC<{ row: OccupancyRow; slotTotal: number }> = ({ row, slotTotal }) => {
  const { t } = useTranslation();
  const safeTotal = Math.max(1, slotTotal || row.slotTotal || row.lines.reduce((a, l) => a + Math.max(l.cap, l.max, 0), 0) || 1);
  return (
    <div className="flex items-center gap-2 px-2 h-8 bg-[var(--bg-surface)] border border-[var(--border)]/70 rounded-[2px] text-[12px]">
      <span className="w-20 shrink-0 font-semibold text-[var(--text-primary)] truncate" title={row.name}>
        {row.name}
      </span>
      <div className="flex-1 min-w-0 flex items-center gap-2">
        {row.lines.map((ln) => {
          const cap = Math.max(ln.cap || 0, ln.max || 0, 1);
          const color = ln.color || LINE_COLORS[ln.line] || "var(--primary)";
          const weightPct = (cap / safeTotal) * 100;
          return (
            <div
              key={ln.line}
              className="flex items-center gap-1.5 min-w-0"
              style={{ flex: `${weightPct} 1 0%` }}
              title={t("windows.launcher.occupancy.rowTitle", {
                label: ln.label,
                active: ln.active,
                max: ln.max,
              })}
            >
              <span className="text-[11px] text-[var(--text-secondary)] shrink-0">{ln.label}</span>
              <div className="flex-1 min-w-0 flex items-center gap-[3px]">
                {Array.from({ length: cap }, (_, i) => {
                  const reachable = i < ln.max;
                  if (!reachable) {
                    return <span key={i} className="flex-1 h-3.5 opacity-0 pointer-events-none" />;
                  }
                  const used = i < ln.active;
                  return (
                    <span
                      key={i}
                      className="flex-1 h-3.5 rounded-[2px] min-w-[4px]"
                      style={
                        used
                          ? {
                              background: `linear-gradient(180deg, color-mix(in srgb, ${color} 100%, #fff 25%), color-mix(in srgb, ${color} 85%, #000 15%))`,
                              border: `1px solid color-mix(in srgb, ${color} 75%, #000 25%)`,
                            }
                          : { backgroundColor: "var(--bg-hover)" }
                      }
                    />
                  );
                })}
              </div>
            </div>
          );
        })}
      </div>
      <div className="relative shrink-0 h-[22px] px-2.5 pl-3 rounded-[3px] bg-[var(--bg-surface-light)] flex items-center justify-center text-[11px] text-[var(--text-primary)] whitespace-nowrap">
        <span
          className="absolute left-[3px] top-[5px] bottom-[5px] w-[3px] rounded-[1px]"
          style={{ backgroundColor: statusTokenToColor(row.statusToken) }}
        />
        {row.statusText}
      </div>
    </div>
  );
};
