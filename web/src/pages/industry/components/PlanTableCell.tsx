/** 工业计划表单个单元格的展示逻辑：按 20 列元数据渲染勾选、状态、编辑态与利润徽章。 */

import React, { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";
import { fmtNum } from "../../../lib/api";
import { isImeEnter } from "../../../lib/ime";
import { ItemIcon, RhineIcon } from "../../../components/ui/RhineIcon";
import { RhineSelect } from "../../../components/ui/RhineControls";
import type { CategoryIconMeta } from "../constants";
import { fmtDhms, isDoneStatus, isReadyStatus, isRunningStatus } from "../helpers";
import type {
  BlueprintCellInfo,
  ChildCounts,
  ExtendedPlanRow,
  PlanColumnDef,
  StatusDisplay,
  TableMode,
} from "../types";
import { RunningCountdownCell } from "./RunningCountdownCell";
import { renderCostCell, renderMakeCostCell, renderMarketMarginCell, renderPersonalMarginCell, renderProfitCell } from "./PlanFinancialCells";

export interface PlanTableRowMeta {
  isSyn: boolean;
  isSelected: boolean;
  st: string;
  catKey: string;
  catMeta: CategoryIconMeta;
  gid: number;
  indent: number;
  canFold: boolean;
  isCollapsed: boolean;
  bpInfo: BlueprintCellInfo;
  stInfo: StatusDisplay;
}

export interface PlanTableCellProps {
  p: ExtendedPlanRow;
  col: PlanColumnDef;
  tableMode: TableMode;
  rowMeta: PlanTableRowMeta;
  childCounts: ChildCounts;
  isEditing: boolean;
  editValue: string;
  onToggleGroup: (gid: number) => void;
  onToggleMaterialsReady: (p: ExtendedPlanRow) => void;
  onStartEdit: (planId: number, col: number, value: string) => void;
  onEditChange: (value: string) => void;
  onEditCommit: () => void;
  onEditCancel: () => void;
  onComplete: (p: ExtendedPlanRow) => void;
  onOpenBlueprintInline: (id: number) => void;
  onOpenBpAudit: (p: ExtendedPlanRow) => void;
  onOpenWorkbench: (id: number) => void;
  systemCharacters?: string[];
  onPatchPlan?: (planId: number, patch: Record<string, unknown>) => Promise<unknown> | unknown;
}

const PlanTableCellInner: React.FC<PlanTableCellProps> = ({
  p,
  col,
  tableMode,
  rowMeta,
  childCounts,
  isEditing,
  editValue,
  onToggleGroup,
  onToggleMaterialsReady,
  onStartEdit,
  onEditChange,
  onEditCommit,
  onEditCancel,
  onComplete,
  onOpenBlueprintInline,
  onOpenBpAudit,
  onOpenWorkbench,
  systemCharacters = [],
  onPatchPlan,
}) => {
  const { t } = useTranslation();
  const committingRef = useRef(false);
  const cancelRef = useRef(false);

  useEffect(() => {
    if (isEditing) {
      committingRef.current = false;
      cancelRef.current = false;
    }
  }, [isEditing]);

  const safeCommit = () => {
    if (cancelRef.current || committingRef.current) return;
    committingRef.current = true;
    void onEditCommit();
  };

  const safeCancel = () => {
    cancelRef.current = true;
    onEditCancel();
  };
  const { isSyn, isSelected, st, catKey, catMeta, gid, indent, canFold, isCollapsed, bpInfo, stInfo } = rowMeta;
  const alignCls =
    col.align === "right" ? "text-right" : col.align === "center" ? "text-center" : "text-left";
  const isEditingThis = isEditing;

  let content: React.ReactNode = null;
  let cellTitle: string | undefined;

  switch (col.index) {
    case 0: // ☐ 备料勾选
      content = isSyn ? null : (
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            onToggleMaterialsReady(p);
          }}
          className="w-7 h-7 mx-auto flex items-center justify-center cursor-pointer group/chk"
          title={
            p.materials_ready
              ? t("industry.cell.materialsReadyOn")
              : t("industry.cell.materialsReadyOff")
          }
        >
          <span
            className={`w-4 h-4 rounded-[2px] flex items-center justify-center transition-colors ${
              p.materials_ready
                ? "bg-[var(--primary)] text-[var(--text-on-primary)]"
                : "border border-[var(--text-secondary)] group-hover/chk:border-[var(--primary)]"
            }`}
          >
            {p.materials_ready ? <RhineIcon name="check" size={11} /> : null}
          </span>
        </button>
      );
      break;
    case 1: // 类别
      content = (
        <span
          className="inline-flex items-center justify-center"
          style={{ color: catMeta.color }}
          title={p.activity_label || catKey}
        >
          <RhineIcon name={catMeta.icon} size={15} color={catMeta.color} />
        </span>
      );
      break;
    case 2: { // 图标
      const iconTid = p.icon_type_id || p.product_type_id;
      content =
        isSyn || !iconTid ? null : (
          <ItemIcon typeId={iconTid} size={24} className="mx-auto" />
        );
      break;
    }
    case 3: { // 产品（含折叠、类别色点、图标、流程、工序徽章与缩进）
      const displayName = isSyn
        ? t("industry.cell.sharedComponent", { count: childCounts.shared })
        : p.product_name || `ID:${p.product_type_id ?? ""}`;
      const iconTid = p.icon_type_id || p.product_type_id;
      const childCnt = !isSyn && gid > 0 && indent === 0 ? (childCounts.byGroup[gid] || 0) : 0;
      cellTitle = p.notes
        ? t("industry.cell.notesTooltip", { name: displayName, notes: p.notes })
        : displayName;
      content = (
        <div
          className="flex items-center gap-1.5 min-w-0"
          style={{ paddingLeft: indent * 14 }}
        >
          {isSelected && (
            <span className="w-0.5 h-5 bg-[var(--primary)] -ml-1.5 shrink-0" />
          )}
          {canFold ? (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                onToggleGroup(gid);
              }}
              className="p-0.5 text-[var(--text-secondary)] hover:text-[var(--primary)] cursor-pointer shrink-0"
            >
              <RhineIcon name={isCollapsed ? "caret-right" : "caret-down"} size={13} />
            </button>
          ) : indent > 0 ? (
            <span className="text-[var(--text-secondary)] text-[10px] shrink-0">└</span>
          ) : (
            <span className="w-[17px] shrink-0" aria-hidden="true" />
          )}
          {tableMode !== "full" && !isSyn && iconTid ? (
            <ItemIcon typeId={iconTid} size={20} className="shrink-0" />
          ) : null}
          {tableMode !== "full" && !isSyn && (
            <span
              className="w-1.5 h-1.5 rounded-full shrink-0"
              style={{ backgroundColor: catMeta.color }}
              title={p.activity_label || catKey}
            />
          )}
          <span
            className={`truncate ${isSyn ? "font-semibold text-[var(--accent-cyan)]" : indent === 0 ? "font-medium text-[var(--text-primary)]" : ""}`}
            title={cellTitle}
          >
            {displayName}
          </span>
          {tableMode !== "full" && childCnt > 0 && (
            <span className="px-1 py-px rounded-[2px] text-[var(--fs-xs)] bg-[var(--bg-surface-light)] border border-[var(--border)] text-[var(--text-secondary)] shrink-0">
              {t("industry.cell.stepCount", { count: childCnt })}
            </span>
          )}
          {tableMode !== "full" && p.notes ? (
            <span
              className="text-[var(--fs-xs)] text-[var(--accent-yellow)] shrink-0"
              title={t("industry.cell.notesBadgeTip", { notes: p.notes })}
            >
              ●
            </span>
          ) : null}
        </div>
      );
      break;
    }
    case 4: // 备注（可双击编辑）
      cellTitle = p.notes || "";
      content = isEditingThis ? (
        <input
          autoFocus
          value={editValue}
          onChange={(e) => onEditChange(e.target.value)}
          onBlur={safeCommit}
          onKeyDown={(e) => {
            if (isImeEnter(e)) return;
            if (e.key === "Enter") {
              e.preventDefault();
              safeCommit();
            }
            if (e.key === "Escape") {
              e.preventDefault();
              safeCancel();
            }
          }}
          onClick={(e) => e.stopPropagation()}
          className="w-full px-1 py-0.5 bg-[var(--bg-dark)] border border-[var(--primary)] rounded-[2px] text-[12px] outline-none"
        />
      ) : (
        <span
          onDoubleClick={(e) => {
            if (isSyn || isDoneStatus(st)) return;
            e.stopPropagation();
            onStartEdit(p.id, 4, p.notes || "");
          }}
          className="block truncate cursor-text"
          title={p.notes || undefined}
        >
          {p.notes || ""}
        </span>
      );
      break;
    case 5: // 组号
      content = isSyn ? t("industry.cell.shared") : String(gid);
      break;
    case 6: // 子级
      content = isSyn ? "" : String(indent);
      break;
    case 7: // 状态（ready 态显示可点击橙色按钮）
      cellTitle = stInfo.tip || stInfo.text;
      if (isSyn) {
        content = null;
      } else if (isReadyStatus(st)) {
        content = (
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              onComplete(p);
            }}
            className="px-2.5 min-h-[24px] whitespace-nowrap text-[11px] rounded-[var(--radius-control)] bg-[var(--primary)]/16 border border-[var(--primary)]/45 text-[var(--primary)] font-semibold hover:bg-[var(--primary)]/25 cursor-pointer"
            title={cellTitle}
          >
            {t("industry.status.ready")}
          </button>
        );
      } else if (
        tableMode === "compact" &&
        st === "pending" &&
        (bpInfo.shortBy > 0 || Number(p.bp_missing_runs ?? 0) > 0)
      ) {
        const missRuns = Number(p.bp_missing_runs ?? 0);
        const chShort = Number(p.children_bp_short_count ?? 0);
        cellTitle = t("industry.cell.bpShortTitle", {
          status: stInfo.text,
          detail:
            missRuns > 0
              ? t("industry.cell.totalRunsShort", { count: missRuns })
            : bpInfo.tip || bpInfo.text,
        });
        const bpShortLabel =
          t("industry.cell.missingBlueprint") +
          (bpInfo.shortBy > 0 && missRuns > 0
            ? ` · ${t("industry.blueprint.shortBy", { count: bpInfo.shortBy })}(${t("industry.blueprint.runsCount", { count: missRuns })})`
            : bpInfo.shortBy > 0
            ? ` · ${t("industry.blueprint.shortBy", { count: bpInfo.shortBy })}`
            : missRuns > 0
            ? ` · ${t("industry.cell.shortRuns", { count: missRuns })}`
            : "");
        content = (
          <div className="flex items-center justify-center gap-1 flex-wrap">
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                onOpenBlueprintInline(p.id);
              }}
              className="truncate text-[var(--accent-red)] font-medium hover:underline cursor-pointer"
              title={bpShortLabel}
            >
              {bpShortLabel}
            </button>
            {chShort > 0 && (
              <button
                type="button"
                title={(p.children_bp_short_details ?? []).join("\n") || t("industry.cell.viewMissingChildrenTip")}
                onClick={(e) => {
                  e.stopPropagation();
                  onOpenBpAudit(p);
                }}
                className="px-1 py-px text-[10px] rounded-[2px] bg-[var(--accent-red)]/15 text-[var(--accent-red)] border border-[var(--accent-red)]/40 hover:bg-[var(--accent-red)]/25 cursor-pointer shrink-0"
              >
                {t("industry.cell.childrenShort", { count: chShort })}
              </button>
            )}
          </div>
        );
      } else {
        const tone = stInfo.isShort
          ? "text-[var(--accent-red)] font-medium"
          : stInfo.isWaiting
          ? "text-[var(--accent-yellow)]"
          : isRunningStatus(st)
          ? "text-[var(--accent-cyan)]"
          : isDoneStatus(st)
          ? "text-[var(--text-secondary)]"
          : "text-[var(--text-primary)]";
        const chShort = Number(p.children_bp_short_count ?? 0);
        content =
          chShort > 0 ? (
            <div className="flex items-center justify-center gap-1 min-w-0">
              <span className={`truncate ${tone}`} title={stInfo.tip || stInfo.text}>
                {stInfo.text}
              </span>
              <button
                type="button"
                title={(p.children_bp_short_details ?? []).join("\n") || t("industry.cell.viewMissingChildrenTip")}
                onClick={(e) => {
                  e.stopPropagation();
                  onOpenBpAudit(p);
                }}
                className="px-1 py-px text-[10px] leading-tight rounded-[2px] bg-[var(--accent-red)]/15 text-[var(--accent-red)] border border-[var(--accent-red)]/40 hover:bg-[var(--accent-red)]/25 cursor-pointer shrink-0"
              >
                {t("industry.cell.childrenMissingBp", { count: chShort })}
              </button>
            </div>
          ) : (
            <span className={`truncate block ${tone}`} title={stInfo.tip || stInfo.text}>
              {stInfo.text}
            </span>
          );
      }
      break;
    case 8: { // 人物（下拉直选系统已配置人物）
      if (isSyn) {
        content = "";
        break;
      }
      const curChar = String(p.char_name || "").trim();
      const isOrphan = Boolean(curChar) && systemCharacters.length > 0 && !systemCharacters.includes(curChar);
      cellTitle = isOrphan
        ? t("industry.cell.orphanCharTag", { name: curChar })
        : curChar || t("industry.cell.unassignedChar");
      if (isDoneStatus(st) || isRunningStatus(st) || !onPatchPlan) {
        content = (
          <span
            className={`block truncate ${isOrphan ? "text-[var(--accent-orange)]" : ""}`}
            title={cellTitle}
          >
            {cellTitle}
          </span>
        );
        break;
      }
      content = (
        <RhineSelect
          size="xs"
          stopPropagation
          value={curChar}
          title={cellTitle}
          onChange={(val) => {
            void onPatchPlan(p.id, { char_name: val });
          }}
          options={[
            { value: "", label: t("industry.cell.unassignedChar") },
            ...(isOrphan
              ? [{ value: curChar, label: t("industry.cell.orphanCharTag", { name: curChar }) }]
              : []),
            ...systemCharacters.map((name) => ({ value: name, label: name })),
          ]}
          className={`w-full ${isOrphan ? "[&_button]:text-[var(--accent-orange)]" : ""}`}
        />
      );
      break;
    }
    case 9: { // 流程 / 排布（点击打开工作台调整并行线数与单线流程）
      if (isSyn) {
        content = "";
        break;
      }
      const runsLabel = t("industry.common.linesRuns", { lines: p.parallels ?? 1, runs: p.runs ?? 0 });
      cellTitle = runsLabel;
      content = (
        <button
          type="button"
          title={`${runsLabel} · ${t("industry.cell.scheduleTip")}`}
          onClick={(e) => {
            e.stopPropagation();
            onOpenWorkbench(p.id);
          }}
          className="tabular-nums whitespace-nowrap hover:text-[var(--primary)] hover:underline cursor-pointer"
        >
          {runsLabel}
        </button>
      );
      break;
    }
    case 10: // 蓝图（点击展开内联蓝图托盘）
      if (!isSyn) {
        const missRuns = Number(p.bp_missing_runs ?? 0);
        const isShortBp = bpInfo.shortBy > 0 || missRuns > 0;
        const label =
          missRuns > 0
            ? `${bpInfo.text} ${t("industry.blueprint.missingRunsSuffix", { count: missRuns })}`
            : bpInfo.text;
        cellTitle =
          missRuns > 0
            ? t("industry.blueprint.totalRunsShortTip", { tip: bpInfo.tip || "", count: missRuns })
            : bpInfo.tip;
        content = (
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              onOpenBlueprintInline(p.id);
            }}
            className={`block w-full text-left truncate hover:underline cursor-pointer ${
              isShortBp
                ? "text-[var(--accent-red)]"
                : bpInfo.shortBy === 0
                ? "text-[var(--accent-green)]"
                : "text-[var(--text-primary)]"
            }`}
            title={cellTitle || label}
          >
            {label}
          </button>
        );
      }
      break;
    case 11: { // 时长（运行中动态倒计时）
      if (isSyn) break;
      const actKey = String(p.activity ?? "");
      const isSciRow =
        actKey === "invention" ||
        actKey === "copying" ||
        actKey === "researching_material_efficiency" ||
        actKey === "researching_time_efficiency";
      if (isSciRow) {
        const tipParts: string[] = [];
        if (p.time_per_job) {
          tipParts.push(t("industry.cell.timePerJob", { time: fmtDhms(Number(p.time_per_job)) }));
        }
        tipParts.push(t("industry.cell.parallelLines", { count: p.parallels ?? 1 }));
        tipParts.push(
          t("industry.cell.totalDuration", {
            duration: fmtDhms(Number(p.calculated_time ?? p.duration_sec ?? 0)),
          })
        );
        if (actKey === "invention" && p.success_rate != null) {
          tipParts.push(
            t("industry.cell.successRate", { rate: (Number(p.success_rate) * 100).toFixed(1) })
          );
          if (p.expected_runs != null) {
            tipParts.push(
              t("industry.cell.expectedRuns", { runs: Number(p.expected_runs).toFixed(1) })
            );
          }
        }
        cellTitle = tipParts.join(" · ");
      }
      let durationLabel: string;
      if (isRunningStatus(st)) {
        if (p.remaining_sec !== null && p.remaining_sec !== undefined) {
          durationLabel = t("industry.countdown.remaining", { time: fmtDhms(Number(p.remaining_sec)) });
          content = (
            <RunningCountdownCell
              initialSec={Number(p.remaining_sec)}
              extraTip={isSciRow ? cellTitle : undefined}
            />
          );
        } else {
          durationLabel = fmtDhms(Number(p.calculated_time ?? p.duration_sec ?? 0));
          content = durationLabel;
        }
      } else if (isReadyStatus(st)) {
        durationLabel = t("industry.status.ready");
        content = <span className="text-[var(--accent-orange)]">{durationLabel}</span>;
      } else if (isDoneStatus(st)) {
        durationLabel = t("industry.status.completed");
        content = <span className="text-[var(--text-secondary)]">{durationLabel}</span>;
      } else {
        durationLabel = fmtDhms(Number(p.calculated_time ?? p.duration_sec ?? 0));
        content = <span className="tabular-nums">{durationLabel}</span>;
      }
      if (isSciRow) {
        cellTitle = cellTitle?.includes(durationLabel)
          ? cellTitle
          : cellTitle
          ? `${durationLabel} · ${cellTitle}`
          : durationLabel;
      } else {
        cellTitle = durationLabel;
      }
      break;
    }
    case 12: // 产能
      content = isSyn ? "" : fmtNum(Number(p.daily_output ?? 0), 2);
      break;
    case 13: // 设施（可双击编辑）
      cellTitle = p.facility || "";
      content = isEditingThis ? (
        <input
          autoFocus
          value={editValue}
          onChange={(e) => onEditChange(e.target.value)}
          onBlur={safeCommit}
          onKeyDown={(e) => {
            if (isImeEnter(e)) return;
            if (e.key === "Enter") {
              e.preventDefault();
              safeCommit();
            }
            if (e.key === "Escape") {
              e.preventDefault();
              safeCancel();
            }
          }}
          onClick={(e) => e.stopPropagation()}
          className="w-full px-1 py-0.5 bg-[var(--bg-dark)] border border-[var(--primary)] rounded-[2px] text-[12px] outline-none text-right"
        />
      ) : (
        <span
          onDoubleClick={(e) => {
            if (isSyn || isDoneStatus(st)) return;
            e.stopPropagation();
            onStartEdit(p.id, 13, p.facility || "");
          }}
          className="block truncate cursor-text"
          title={p.facility || undefined}
        >
          {isSyn ? "" : p.facility || "-"}
        </span>
      );
      break;
    case 14: // 输出
      cellTitle = isSyn ? undefined : p.output_hangar || "-";
      content = isSyn ? "" : p.output_hangar || "-";
      break;
    case 15: { // 成本（科研行显示总投入）
      if (isSyn) break;
      const r = renderCostCell(p, tableMode);
      cellTitle = r.cellTitle;
      content = r.content;
      break;
    }
    case 16: { // 自制成本/件（科研行显示单流程/单级成本）
      if (isSyn) break;
      const r = renderMakeCostCell(p);
      cellTitle = r.cellTitle;
      content = r.content;
      break;
    }
    case 17: { // 利润
      if (isSyn) break;
      const r = renderProfitCell(p, tableMode, indent);
      cellTitle = r.cellTitle;
      content = r.content;
      break;
    }
    case 18: { // 市场利润率%
      if (isSyn) break;
      const r = renderMarketMarginCell(p);
      cellTitle = r.cellTitle;
      content = r.content;
      break;
    }
    case 19: { // 个人利润率%
      if (isSyn) break;
      const r = renderPersonalMarginCell(p);
      cellTitle = r.cellTitle;
      content = r.content;
      break;
    }
    default:
      break;
  }

  return (
    <td
      title={cellTitle}
      className={`px-1.5 border-r border-[var(--border)]/40 truncate tabular-nums ${alignCls}`}
    >
      {content}
    </td>
  );
};

export const PlanTableCell = React.memo(PlanTableCellInner);
