/** 看板左栏，展示产线容量汇总、按角色区分的产线槽位与状态。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineBadge, RhineCard } from "../../../components/ui/RhineControls";
import { tokenToCssColor } from "../format";
import type { DashboardResp } from "../types";

export interface OccupancyPanelProps {
  dashboard: DashboardResp | null;
}

export const OccupancyPanel: React.FC<OccupancyPanelProps> = ({ dashboard }) => {
  const { t } = useTranslation();
  const occBlocks = dashboard?.occupancy?.by_char ?? [];
  const summaryText = dashboard?.occupancy?.summary || t("query.occupancy.loading");

  return (
    <RhineCard title={t("query.occupancy.title")} className="h-full mr-1" rhineFrame>
      <div className="flex flex-col h-full p-2 gap-1.5 min-h-0">
        <div className="flex items-center justify-between gap-1.5 shrink-0">
          <span className="text-[11px] text-[var(--text-secondary)] truncate" title={summaryText}>
            {summaryText}
          </span>
          <RhineBadge tone={dashboard?.parquet_ready ? "green" : "yellow"}>
            {dashboard?.parquet_ready ? "Parquet" : "SQLite"}
          </RhineBadge>
        </div>

        <div className="flex-1 min-h-0 overflow-auto space-y-2 pr-0.5">
          {occBlocks.length === 0 ? (
            <div className="py-6 text-center text-[11px] text-[var(--text-secondary)]">
              {t("query.occupancy.empty")}
            </div>
          ) : (
            occBlocks.map((block) => (
              <div key={block.name} className="pb-1.5 border-b border-[var(--border)]/60 space-y-1">
                <div className="flex items-center justify-between gap-1">
                  <span
                    className="text-[12px] font-semibold text-[var(--text-primary)] truncate"
                    title={block.name}
                  >
                    {block.name}
                  </span>
                  <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-[2px] bg-[var(--bg-surface-light)] text-[10px] text-[var(--text-primary)] shrink-0">
                    <span
                      className="w-[3px] h-3 rounded-[1px]"
                      style={{ background: tokenToCssColor(block.statusToken) }}
                    />
                    {block.statusText}
                  </span>
                </div>

                {block.lines.map((line) => {
                  const lineColor = tokenToCssColor(line.color_token);
                  const readyText =
                    line.readyN > 0
                      ? t("query.occupancy.readyToDeliver", { count: line.readyN })
                      : "";
                  return (
                    <div
                      key={line.key}
                      title={line.detailText}
                      className="grid grid-cols-[7px_28px_1fr_36px_48px] items-center gap-1 text-[11px] h-[18px]"
                    >
                      <span
                        className="w-[7px] h-[7px] rounded-full"
                        style={{ background: lineColor }}
                      />
                      <span
                        className="text-[var(--text-primary)] truncate"
                        title={line.detailText || line.label}
                      >
                        {line.label}
                      </span>
                      <div className="h-[9px] bg-[var(--bg-hover)]/55 rounded-[2px] flex overflow-hidden gap-[1px]">
                        {(line.slots || []).map((slot) => {
                          let bg = "transparent";
                          if (slot.state === "ready") bg = "var(--accent-orange)";
                          else if (slot.state === "active") bg = lineColor;
                          else if (slot.state === "overflow") bg = "var(--accent-red)";
                          return (
                            <span
                              key={slot.index}
                              className="flex-1 h-full"
                              style={{ background: bg }}
                            />
                          );
                        })}
                      </div>
                      <span
                        className={`text-right tabular-nums ${
                          line.active > line.max ? "text-[var(--accent-red)] font-semibold" : "text-[var(--text-secondary)]"
                        }`}
                      >
                        {line.active}/{line.max}
                      </span>
                      <span
                        className="text-right text-[10px] text-[var(--accent-orange)] tabular-nums truncate"
                        title={readyText || undefined}
                      >
                        {readyText}
                      </span>
                    </div>
                  );
                })}
              </div>
            ))
          )}
        </div>
      </div>
    </RhineCard>
  );
};
