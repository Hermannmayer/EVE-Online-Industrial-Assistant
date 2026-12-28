import { useEffect, useState } from "react";
/**
 * 可制造物品浏览器的三个弹窗：制造核算明细、制造材料明细、加入制造列表。
 */

import { useTranslation } from "react-i18next";
import { fmtNum } from "../../../lib/api";
import { RhineButton, RhineSelect } from "../../../components/ui/RhineControls";
import { RhineDialog } from "../../../components/ui/RhineDialog";
import { useTableVirtualizer } from "../../../components/table/useTableVirtualizer";
import { calcRunsForDuration, formatBreakdownText } from "./mfgModel";
import type {
  MfgAddPlanTarget,
  MfgBatchAddPlanTarget,
  MfgDurationRounding,
  MfgMaterialsTarget,
  MfgPlanMode,
  MfgRow,
} from "./types";

const DURATION_PRESETS = [12, 24, 48, 72, 168] as const;

function DurationModeControls({
  planMode,
  targetHours,
  rounding,
  disabled,
  onChangeMode,
  onChangeHours,
  onChangeRounding,
}: {
  planMode: MfgPlanMode;
  targetHours: number;
  rounding: MfgDurationRounding;
  disabled?: boolean;
  onChangeMode: (mode: MfgPlanMode) => void;
  onChangeHours: (hours: number) => void;
  onChangeRounding: (r: MfgDurationRounding) => void;
}) {
  const { t } = useTranslation();
  const [hoursDraft, setHoursDraft] = useState(String(targetHours));
  useEffect(() => {
    setHoursDraft(String(targetHours));
  }, [targetHours]);
  return (
    <div className="flex flex-col gap-2">
      <div className="inline-flex rounded-[3px] border border-[var(--border)] bg-[var(--bg-subtle)] p-0.5 self-start">
        {(["runs", "duration"] as const).map((m) => (
          <button
            key={m}
            type="button"
            disabled={disabled}
            onClick={() => onChangeMode(m)}
            className={`px-2.5 py-1 text-[11px] rounded-[2px] cursor-pointer transition-colors ${
              planMode === m
                ? "bg-[var(--bg-elevated)] text-[var(--text-bright)] font-semibold shadow-sm"
                : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            }`}
          >
            {m === "runs"
              ? t("windows.commerce.mfg.dialogs.planModeRuns")
              : t("windows.commerce.mfg.dialogs.planModeDuration")}
          </button>
        ))}
      </div>

      {planMode === "duration" && (
        <div className="flex flex-col gap-2 p-2 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)]/70">
          <div className="flex items-center gap-1.5 flex-wrap">
            {DURATION_PRESETS.map((h) => (
              <button
                key={h}
                type="button"
                disabled={disabled}
                onClick={() => onChangeHours(h)}
                className={`px-2 py-0.5 text-[11px] rounded-[2px] border cursor-pointer tabular-nums ${
                  targetHours === h
                    ? "border-[var(--primary)] bg-[var(--primary)]/15 text-[var(--text-bright)] font-semibold"
                    : "border-[var(--border)] bg-[var(--bg-surface-light)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                }`}
              >
                {h === 168 ? "7d (168h)" : `${h}h`}
              </button>
            ))}
          </div>
          <div className="grid grid-cols-2 gap-2">
            <label className="flex flex-col gap-1">
              <span className="text-[11px] text-[var(--text-secondary)]">
                {t("windows.commerce.mfg.dialogs.targetHoursLabel")}
              </span>
              <input
                type="number"
                min={0.5}
                max={720}
                step={0.5}
                disabled={disabled}
                value={hoursDraft}
                onChange={(e) => {
                  const raw = e.target.value;
                  setHoursDraft(raw);
                  const n = Number(raw);
                  if (raw.trim() !== "" && Number.isFinite(n) && n >= 0.5) {
                    onChangeHours(Math.min(720, n));
                  }
                }}
                onBlur={() => {
                  const n = Number(hoursDraft);
                  const clamped = Number.isFinite(n) && n >= 0.5 ? Math.min(720, n) : 24;
                  setHoursDraft(String(clamped));
                  onChangeHours(clamped);
                }}
                className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
              />
            </label>
            <label className="flex flex-col gap-1">
              <span className="text-[11px] text-[var(--text-secondary)]">
                {t("windows.commerce.mfg.dialogs.roundingLabel")}
              </span>
              <RhineSelect
                size="compact"
                disabled={disabled}
                value={rounding}
                onChange={(val) => onChangeRounding(val as MfgDurationRounding)}
                options={[
                  { value: "floor", label: t("windows.commerce.mfg.dialogs.roundingFloor") },
                  { value: "ceil", label: t("windows.commerce.mfg.dialogs.roundingCeil") },
                ]}
                className="w-full"
              />
            </label>
          </div>
        </div>
      )}
    </div>
  );
}

export interface MfgBreakdownDialogProps {
  target: MfgRow | null;
  onClose: () => void;
}

/** 展示单行制造核算明细文本。 */
export function MfgBreakdownDialog({ target, onClose }: MfgBreakdownDialogProps) {
  const { t } = useTranslation();
  return (
    <RhineDialog
      open={Boolean(target)}
      onOpenChange={(o) => {
        if (!o) onClose();
      }}
      title={t("windows.commerce.mfg.breakdown.title")}
      subtitle={target ? target.zh_name || target.en_name : ""}
      width={420}
      footer={
        <RhineButton variant="primary" onClick={onClose}>
          {t("windows.shell.close")}
        </RhineButton>
      }
    >
      {target && (
        <pre className="text-[12px] font-mono whitespace-pre-wrap leading-relaxed text-[var(--text-primary)] bg-[var(--bg-surface)] p-3 border border-[var(--border)] rounded-[2px]">
          {formatBreakdownText(target)}
        </pre>
      )}
    </RhineDialog>
  );
}

export interface MfgMaterialsDialogProps {
  target: MfgMaterialsTarget | null;
  bpMe: number;
  hub: string;
  onClose: () => void;
}

/** 展示物品制造材料清单（加载态 / 空态 / 四列表格）。 */
export function MfgMaterialsDialog({ target, bpMe, hub, onClose }: MfgMaterialsDialogProps) {
  const { t } = useTranslation();
  const mats = target?.mats ?? [];
  const { scrollRef, indices, topPad, bottomPad } = useTableVirtualizer(mats.length, { estimateSize: 28 });
  return (
    <RhineDialog
      open={Boolean(target)}
      onOpenChange={(o) => {
        if (!o) onClose();
      }}
      title={t("windows.commerce.mfg.dialogs.materialsTitle")}
      subtitle={target ? `${target.row.zh_name || target.row.en_name} (ME${bpMe} · ${hub})` : ""}
      width={620}
      footer={
        <RhineButton variant="primary" onClick={onClose}>
          {t("windows.shell.close")}
        </RhineButton>
      }
    >
      {target?.loading ? (
        <div className="py-8 text-center text-[12px] text-[var(--text-secondary)]">
          {t("windows.commerce.mfg.dialogs.loadingMaterials")}
        </div>
      ) : !target?.mats.length ? (
        <div className="py-8 text-center text-[12px] text-[var(--text-secondary)]">
          {t("windows.commerce.mfg.dialogs.noMaterials")}
        </div>
      ) : (
        <div ref={scrollRef} className="max-h-[56vh] overflow-auto border border-[var(--border)] rounded-[2px]">
          <table className="w-full text-[12px] border-collapse">
            <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[var(--text-secondary)] text-[11px]">
              <tr>
                <th className="p-1.5 text-left">{t("windows.common.column.material")}</th>
                <th className="p-1.5 text-right">{t("windows.common.column.quantity")}</th>
                <th className="p-1.5 text-right">{t("windows.commerce.mfg.dialogs.sellSubtotal")}</th>
                <th className="p-1.5 text-right">{t("windows.commerce.mfg.dialogs.buySubtotal")}</th>
              </tr>
            </thead>
            <tbody>
              {topPad > 0 && (
                <tr aria-hidden="true">
                  <td colSpan={4} style={{ height: topPad, padding: 0, border: 0 }} />
                </tr>
              )}
              {indices.map((idx) => {
                const m = mats[idx];
                return (
                  <tr key={m.type_id} className="border-t border-[var(--border)]/40">
                    <td className="p-1.5">{m.name}</td>
                    <td className="p-1.5 text-right tabular-nums">{fmtNum(m.quantity, 0)}</td>
                    <td className="p-1.5 text-right tabular-nums">{fmtNum(m.sell_total, 2)}</td>
                    <td className="p-1.5 text-right tabular-nums">{fmtNum(m.buy_total, 2)}</td>
                  </tr>
                );
              })}
              {bottomPad > 0 && (
                <tr aria-hidden="true">
                  <td colSpan={4} style={{ height: bottomPad, padding: 0, border: 0 }} />
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}
    </RhineDialog>
  );
}

export interface MfgAddPlanDialogProps {
  target: MfgAddPlanTarget | null;
  onChange: (target: MfgAddPlanTarget) => void;
  onClose: () => void;
  onSubmit: () => void;
}

/** 配置流程数或目标时长、并发线数与 ME/TE 后提交制造计划。 */
export function MfgAddPlanDialog({ target, onChange, onClose, onSubmit }: MfgAddPlanDialogProps) {
  const { t } = useTranslation();
  const planMode = target?.planMode ?? "runs";
  const targetHours = target?.targetHours ?? 24;
  const rounding = target?.rounding ?? "floor";
  const queryBpTe = target?.queryBpTe ?? target?.te ?? 0;
  const calc = target
    ? calcRunsForDuration(target.row.runs_per_day, targetHours, queryBpTe, target.te, rounding)
    : null;

  return (
    <RhineDialog
      open={Boolean(target)}
      onOpenChange={(o) => {
        if (!o) onClose();
      }}
      title={t("windows.commerce.mfg.menu.addPlan")}
      subtitle={target ? target.row.zh_name || target.row.en_name : ""}
      width={440}
      footer={
        <>
          <RhineButton onClick={onClose}>{t("windows.common.cancel")}</RhineButton>
          <RhineButton variant="primary" onClick={onSubmit}>
            {t("windows.commerce.mfg.dialogs.confirmAdd")}
          </RhineButton>
        </>
      }
    >
      {target && (
        <div className="flex flex-col gap-3 text-[12px]">
          <DurationModeControls
            planMode={planMode}
            targetHours={targetHours}
            rounding={rounding}
            onChangeMode={(m) => onChange({ ...target, planMode: m })}
            onChangeHours={(h) => onChange({ ...target, targetHours: h })}
            onChangeRounding={(r) => onChange({ ...target, rounding: r })}
          />
          {planMode === "duration" && calc && (
            <div className="px-2.5 py-1.5 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] text-[11px] flex items-center justify-between gap-2">
              <span className="truncate">{target.row.zh_name || target.row.en_name}</span>
              <span className="shrink-0 tabular-nums font-semibold">{calc.runs}</span>
              <span className={`shrink-0 tabular-nums ${calc.exceedsTarget ? "text-[var(--accent-orange)] font-semibold" : "text-[var(--text-secondary)]"}`}>
                {t("windows.commerce.mfg.dialogs.hoursUnit", { hours: calc.estHours.toFixed(1) })}
              </span>
            </div>
          )}
          {planMode === "duration" && calc?.exceedsTarget && (
            <div className="text-[11px] text-[var(--accent-orange)]">
              {t("windows.commerce.mfg.dialogs.exceedsTarget")}
            </div>
          )}
          <div className="grid grid-cols-2 gap-3">
            {planMode === "runs" && (
              <label className="flex flex-col gap-1">
                <span className="text-[var(--text-secondary)]">{t("windows.commerce.mfg.dialogs.runs")}</span>
                <input
                  type="number"
                  min={1}
                  value={target.runs}
                  onChange={(e) => onChange({ ...target, runs: Math.max(1, Number(e.target.value) || 1) })}
                  className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
                />
              </label>
            )}
            <label className="flex flex-col gap-1">
              <span className="text-[var(--text-secondary)]">{t("windows.commerce.mfg.dialogs.parallels")}</span>
              <input
                type="number"
                min={1}
                value={target.parallels}
                onChange={(e) => onChange({ ...target, parallels: Math.max(1, Number(e.target.value) || 1) })}
                className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
              />
            </label>
            <label className="flex flex-col gap-1">
              <span className="text-[var(--text-secondary)]">{t("windows.commerce.mfg.dialogs.me")}</span>
              <input
                type="number"
                min={0}
                max={10}
                value={target.me}
                onChange={(e) => onChange({ ...target, me: Math.max(0, Math.min(10, Number(e.target.value) || 0)) })}
                className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
              />
            </label>
            <label className="flex flex-col gap-1">
              <span className="text-[var(--text-secondary)]">{t("windows.commerce.mfg.dialogs.te")}</span>
              <input
                type="number"
                min={0}
                max={20}
                value={target.te}
                onChange={(e) => onChange({ ...target, te: Math.max(0, Math.min(20, Number(e.target.value) || 0)) })}
                className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
              />
            </label>
          </div>
        </div>
      )}
    </RhineDialog>
  );
}

export interface MfgBatchAddPlanDialogProps {
  target: MfgBatchAddPlanTarget | null;
  submitting: boolean;
  onChange: (target: MfgBatchAddPlanTarget) => void;
  onClose: () => void;
  onSubmit: () => void;
}

/** 批量配置流程数或目标时长、并发线数与 ME/TE 后提交多条制造计划。 */
export function MfgBatchAddPlanDialog({
  target,
  submitting,
  onChange,
  onClose,
  onSubmit,
}: MfgBatchAddPlanDialogProps) {
  const { t } = useTranslation();
  const planMode = target?.planMode ?? "runs";
  const targetHours = target?.targetHours ?? 24;
  const rounding = target?.rounding ?? "floor";
  const queryBpTe = target?.queryBpTe ?? target?.te ?? 0;
  const preview = target ? target.rows.slice(0, 6) : [];
  const durationRows = target
    ? target.rows.map((row) => ({
        row,
        calc: calcRunsForDuration(row.runs_per_day, targetHours, queryBpTe, target.te, rounding),
      }))
    : [];
  const hasExceed = durationRows.some((x) => x.calc.exceedsTarget);
  const {
    scrollRef: batchScrollRef,
    indices: batchIndices,
    topPad: batchTopPad,
    bottomPad: batchBottomPad,
  } = useTableVirtualizer(durationRows.length, { estimateSize: 26 });

  return (
    <RhineDialog
      open={Boolean(target)}
      onOpenChange={(o) => {
        if (!o && !submitting) onClose();
      }}
      title={t("windows.commerce.mfg.dialogs.batchAddTitle")}
      subtitle={target ? t("windows.commerce.mfg.dialogs.batchAddSubtitle", { count: target.rows.length }) : ""}
      width={500}
      footer={
        <>
          <RhineButton disabled={submitting} onClick={onClose}>
            {t("windows.common.cancel")}
          </RhineButton>
          <RhineButton variant="primary" disabled={submitting} onClick={onSubmit}>
            {submitting
              ? t("windows.commerce.mfg.dialogs.batchSubmitting")
              : t("windows.commerce.mfg.dialogs.confirmAdd")}
          </RhineButton>
        </>
      }
    >
      {target && (
        <div className="flex flex-col gap-3 text-[12px]">
          <DurationModeControls
            planMode={planMode}
            targetHours={targetHours}
            rounding={rounding}
            disabled={submitting}
            onChangeMode={(m) => onChange({ ...target, planMode: m })}
            onChangeHours={(h) => onChange({ ...target, targetHours: h })}
            onChangeRounding={(r) => onChange({ ...target, rounding: r })}
          />

          {planMode === "runs" ? (
            <div className="max-h-24 overflow-auto bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] px-2.5 py-1.5 text-[11px] text-[var(--text-secondary)]">
              {preview.map((r) => r.zh_name || r.en_name || String(r.type_id)).join("、")}
              {target.rows.length > preview.length && (
                <span className="ml-1 text-[var(--text-primary)]">
                  {t("windows.commerce.mfg.dialogs.batchAddMore", { count: target.rows.length })}
                </span>
              )}
            </div>
          ) : (
            <div className="flex flex-col gap-1">
              <div ref={batchScrollRef} className="max-h-40 overflow-auto bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
                <table className="w-full text-[11px] border-collapse">
                  <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[var(--text-secondary)]">
                    <tr>
                      <th className="px-2 py-1 text-left">{t("windows.commerce.mfg.dialogs.previewItem")}</th>
                      <th className="px-2 py-1 text-right">{t("windows.commerce.mfg.dialogs.previewRuns")}</th>
                      <th className="px-2 py-1 text-right">{t("windows.commerce.mfg.dialogs.previewHours")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {batchTopPad > 0 && (
                      <tr aria-hidden="true">
                        <td colSpan={3} style={{ height: batchTopPad, padding: 0, border: 0 }} />
                      </tr>
                    )}
                    {batchIndices.map((idx) => {
                      const { row, calc } = durationRows[idx];
                      return (
                        <tr
                          key={row.type_id}
                          className={`border-t border-[var(--border)]/40 ${
                            calc.exceedsTarget ? "bg-[var(--accent-orange)]/10" : ""
                          }`}
                        >
                          <td className="px-2 py-1 truncate max-w-[220px]">
                            {row.zh_name || row.en_name || String(row.type_id)}
                          </td>
                          <td className="px-2 py-1 text-right tabular-nums font-semibold">{calc.runs}</td>
                          <td
                            className={`px-2 py-1 text-right tabular-nums ${
                              calc.exceedsTarget ? "text-[var(--accent-orange)] font-semibold" : ""
                            }`}
                          >
                            {t("windows.commerce.mfg.dialogs.hoursUnit", { hours: calc.estHours.toFixed(1) })}
                          </td>
                        </tr>
                      );
                    })}
                    {batchBottomPad > 0 && (
                      <tr aria-hidden="true">
                        <td colSpan={3} style={{ height: batchBottomPad, padding: 0, border: 0 }} />
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
              {hasExceed && (
                <div className="text-[11px] text-[var(--accent-orange)]">
                  {t("windows.commerce.mfg.dialogs.exceedsTarget")}
                </div>
              )}
            </div>
          )}

          <div className="grid grid-cols-2 gap-3">
            {planMode === "runs" && (
              <label className="flex flex-col gap-1">
                <span className="text-[var(--text-secondary)]">{t("windows.commerce.mfg.dialogs.runs")}</span>
                <input
                  type="number"
                  min={1}
                  disabled={submitting}
                  value={target.runs}
                  onChange={(e) => onChange({ ...target, runs: Math.max(1, Number(e.target.value) || 1) })}
                  className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
                />
              </label>
            )}
            <label className="flex flex-col gap-1">
              <span className="text-[var(--text-secondary)]">{t("windows.commerce.mfg.dialogs.parallels")}</span>
              <input
                type="number"
                min={1}
                disabled={submitting}
                value={target.parallels}
                onChange={(e) => onChange({ ...target, parallels: Math.max(1, Number(e.target.value) || 1) })}
                className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
              />
            </label>
            <label className="flex flex-col gap-1">
              <span className="text-[var(--text-secondary)]">{t("windows.commerce.mfg.dialogs.me")}</span>
              <input
                type="number"
                min={0}
                max={10}
                disabled={submitting}
                value={target.me}
                onChange={(e) => onChange({ ...target, me: Math.max(0, Math.min(10, Number(e.target.value) || 0)) })}
                className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
              />
            </label>
            <label className="flex flex-col gap-1">
              <span className="text-[var(--text-secondary)]">{t("windows.commerce.mfg.dialogs.te")}</span>
              <input
                type="number"
                min={0}
                max={20}
                disabled={submitting}
                value={target.te}
                onChange={(e) => onChange({ ...target, te: Math.max(0, Math.min(20, Number(e.target.value) || 0)) })}
                className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
              />
            </label>
          </div>
        </div>
      )}
    </RhineDialog>
  );
}
