/** 真实 BOM 依赖甘特图视图：日期刻度、当前时间线、条形行与时间粒度滑块。 */

import React, { useMemo, useRef } from "react";
import { useTranslation } from "react-i18next";
import { RhineButton } from "../../../components/ui/RhineControls";
import { GANTT_BAR_COLORS, STATUS_LABELS } from "../constants";
import { fmtMmDd } from "../helpers";
import type { GanttResponse } from "../types";

export interface GanttViewProps {
  ganttData: GanttResponse;
  ganttPxPerHour: number;
  onPxPerHourChange: (value: number) => void;
  onReload: () => void;
}

export const GanttView: React.FC<GanttViewProps> = ({ ganttData, ganttPxPerHour, onPxPerHourChange, onReload }) => {
  const { t } = useTranslation();
  const ganttScrollRef = useRef<HTMLDivElement>(null);
  const ganttLabelW = 200;
  const ganttRowH = 32;
  const ganttHeaderH = 40;
  const ganttEndLabelW = 92;
  const ganttMaxHours = Math.max(24, Number(ganttData.max_hours || ganttData.total_hours || 48));
  const ganttAxisWidth = Math.max(480, ganttMaxHours * ganttPxPerHour);
  const ganttContentW = ganttLabelW + ganttAxisWidth + 10 + ganttEndLabelW;
  const ganttPxH = ganttMaxHours > 0 ? ganttAxisWidth / ganttMaxHours : ganttPxPerHour;
  const ganttTicks = useMemo(() => {
    const out: number[] = [];
    for (let h = 0; h <= ganttMaxHours; h += 24) out.push(h);
    return out;
  }, [ganttMaxHours]);

  const nowOffsetHours = useMemo(() => {
    const diff = (Date.now() - ganttData.axis_start_ms) / 3600000;
    return diff >= 0 && diff <= ganttMaxHours ? diff : null;
  }, [ganttData.axis_start_ms, ganttMaxHours]);

  const scrollToNow = () => {
    if (!ganttScrollRef.current) return;
    const target = nowOffsetHours !== null ? Math.max(0, nowOffsetHours * ganttPxH - 120) : 0;
    ganttScrollRef.current.scrollTo({ left: target, behavior: "smooth" });
  };

  return (
    <div className="flex flex-col flex-1 min-h-0">
      <div ref={ganttScrollRef} className="flex-1 min-h-0 overflow-auto relative bg-[var(--bg-surface)]">
        {ganttData.rows.length === 0 ? (
          <div className="flex items-center justify-center h-full text-[12px] text-[var(--text-secondary)]">
            {t("industry.gantt.empty")}
          </div>
        ) : (
          <div
            className="relative"
            style={{
              width: ganttContentW,
              height: ganttHeaderH + ganttData.rows.length * ganttRowH + 16,
            }}
          >
            {/* 表头日期刻度 (MM-dd) */}
            <div
              className="sticky top-0 z-10 flex items-end border-b border-[var(--border)] bg-[var(--bg-surface)]"
              style={{ height: ganttHeaderH }}
            >
              <div
                className="sticky left-0 z-20 h-full px-2 flex items-center text-[11px] font-medium text-[var(--text-secondary)] bg-[var(--bg-surface)] border-r border-[var(--border)]"
                style={{ width: ganttLabelW }}
              >
                {t("industry.gantt.productDependency")}
              </div>
              <div className="relative flex-1 h-full">
                {ganttTicks.map((h) => (
                  <span
                    key={h}
                    style={{ left: h * ganttPxH }}
                    className={`absolute bottom-1.5 text-[10px] font-mono text-[var(--text-secondary)] whitespace-nowrap ${
                      h === 0 ? "translate-x-0" : "-translate-x-1/2"
                    }`}
                  >
                    {fmtMmDd(ganttData.axis_start_ms + h * 3600000)}
                  </span>
                ))}
              </div>
            </div>

            {/* 垂直日期辅助线 */}
            {ganttTicks.map((h) => (
              <div
                key={`line-${h}`}
                style={{
                  left: ganttLabelW + h * ganttPxH,
                  top: ganttHeaderH,
                  height: ganttData.rows.length * ganttRowH + 8,
                }}
                className="absolute w-px bg-[var(--border)]/60 pointer-events-none"
              />
            ))}

            {/* 当前时间线 */}
            {nowOffsetHours !== null && (
              <div
                style={{
                  left: ganttLabelW + nowOffsetHours * ganttPxH,
                  top: ganttHeaderH,
                  height: ganttData.rows.length * ganttRowH + 8,
                }}
                className="absolute w-0.5 bg-[var(--accent-red)]/80 pointer-events-none z-10"
                title={t("industry.gantt.now")}
              />
            )}

            {/* 甘特条形行 */}
            {ganttData.rows.map((r, idx) => {
              const startH = Number(r.start_hours ?? r.start ?? 0);
              const durH = Number(r.duration_hours ?? r.duration ?? 0);
              const startX = startH * ganttPxH;
              const barW = Math.max(durH * ganttPxH, 4);
              const barColor =
                r.status === "ready"
                  ? "var(--accent-green)"
                  : r.status === "running" || r.status === "in_progress"
                  ? "var(--primary)"
                  : r.category === "research" || r.category === "invention" || r.category === "copying"
                  ? "var(--accent-cyan)"
                  : r.category === "reaction"
                  ? "var(--accent-purple)"
                  : GANTT_BAR_COLORS[idx % GANTT_BAR_COLORS.length];
              const endLabel = r.end_text || r.endText || "";
              const indentPx = Number(r.indent || 0) * 12;
              return (
                <div
                  key={`${r.plan_id ?? r.planId}-${idx}`}
                  style={{ height: ganttRowH }}
                  className="flex items-center border-b border-[var(--border)]/50 hover:bg-[var(--row-hover-bg)]"
                >
                  <div
                    className="sticky left-0 z-[5] h-full flex items-center px-2 bg-[var(--bg-surface)] border-r border-[var(--border)]/60 truncate text-[12px]"
                    style={{ width: ganttLabelW, paddingLeft: 8 + indentPx }}
                    title={`${r.name} (${r.activity_label})`}
                  >
                    {r.indent > 0 && <span className="text-[var(--text-secondary)] mr-1 text-[10px]">└</span>}
                    <span className="truncate" title={r.product_name || r.name}>
                      {r.product_name || r.name}
                    </span>
                  </div>
                  <div className="relative flex-1 h-full">
                    <div
                      style={{
                        left: startX,
                        width: barW,
                        backgroundColor: barColor,
                        top: 4,
                        height: ganttRowH - 8,
                      }}
                      className="absolute rounded-[1px] flex items-center justify-center text-[11px] text-[var(--text-on-primary)] font-medium overflow-hidden whitespace-nowrap"
                      title={t("industry.gantt.barTitle", {
                        name: r.name,
                        activity: r.activity_label || r.category,
                        status: STATUS_LABELS[r.status] ? t(STATUS_LABELS[r.status]) : r.status,
                        start: startH.toFixed(1),
                        duration: durH.toFixed(1),
                        end: endLabel,
                      })}
                    >
                      {barW > 40 ? `${Math.round(durH)}h` : ""}
                    </div>
                    <span
                      style={{ left: startX + barW + 6, top: 4, height: ganttRowH - 8 }}
                      className="absolute flex items-center text-[10px] font-mono text-[var(--text-primary)] whitespace-nowrap"
                    >
                      {endLabel}
                    </span>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
      {/* 底部时间粒度滑块 */}
      <div className="flex items-center gap-3 px-3 h-8 border-t border-[var(--border)] bg-[var(--bg-dark)] shrink-0 text-[11px] text-[var(--text-secondary)]">
        <span>{t("industry.gantt.granularity")}</span>
        <input
          type="range"
          min={4}
          max={60}
          step={1}
          value={ganttPxPerHour}
          onChange={(e) => onPxPerHourChange(Number(e.target.value))}
          className="flex-1 accent-[var(--primary)]"
        />
        <span className="whitespace-nowrap shrink-0 text-right tabular-nums font-mono">
          {t("industry.gantt.hourScale", { px: ganttPxPerHour })}
        </span>
        <RhineButton size="compact" onClick={scrollToNow}>
          {t("industry.gantt.locateNow")}
        </RhineButton>
        <RhineButton size="compact" icon="arrows-clockwise" onClick={onReload}>
          {t("industry.gantt.refresh")}
        </RhineButton>
      </div>
    </div>
  );
};
