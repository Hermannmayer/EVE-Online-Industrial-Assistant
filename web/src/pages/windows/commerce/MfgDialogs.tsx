/**
 * 可制造物品浏览器的三个弹窗：制造核算明细、制造材料明细、加入制造列表。
 */

import { useTranslation } from "react-i18next";
import { fmtNum } from "../../../lib/api";
import { RhineButton } from "../../../components/ui/RhineControls";
import { RhineDialog } from "../../../components/ui/RhineDialog";
import { formatBreakdownText } from "./mfgModel";
import type { MfgAddPlanTarget, MfgBatchAddPlanTarget, MfgMaterialsTarget, MfgRow } from "./types";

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
        <table className="w-full text-[12px] border-collapse">
          <thead className="bg-[var(--bg-surface-light)] text-[var(--text-secondary)] text-[11px]">
            <tr>
              <th className="p-1.5 text-left">{t("windows.common.column.material")}</th>
              <th className="p-1.5 text-right">{t("windows.common.column.quantity")}</th>
              <th className="p-1.5 text-right">{t("windows.commerce.mfg.dialogs.sellSubtotal")}</th>
              <th className="p-1.5 text-right">{t("windows.commerce.mfg.dialogs.buySubtotal")}</th>
            </tr>
          </thead>
          <tbody>
            {target.mats.map((m) => (
              <tr key={m.type_id} className="border-t border-[var(--border)]/40">
                <td className="p-1.5">{m.name}</td>
                <td className="p-1.5 text-right tabular-nums">{fmtNum(m.quantity, 0)}</td>
                <td className="p-1.5 text-right tabular-nums">{fmtNum(m.sell_total, 2)}</td>
                <td className="p-1.5 text-right tabular-nums">{fmtNum(m.buy_total, 2)}</td>
              </tr>
            ))}
          </tbody>
        </table>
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

/** 配置流程数、并发线数与 ME/TE 后提交制造计划。 */
export function MfgAddPlanDialog({ target, onChange, onClose, onSubmit }: MfgAddPlanDialogProps) {
  const { t } = useTranslation();
  return (
    <RhineDialog
      open={Boolean(target)}
      onOpenChange={(o) => {
        if (!o) onClose();
      }}
      title={t("windows.commerce.mfg.menu.addPlan")}
      subtitle={target ? target.row.zh_name || target.row.en_name : ""}
      width={420}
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
        <div className="grid grid-cols-2 gap-3 text-[12px]">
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

/** 批量配置流程数、并发线数与 ME/TE 后提交多条制造计划。 */
export function MfgBatchAddPlanDialog({
  target,
  submitting,
  onChange,
  onClose,
  onSubmit,
}: MfgBatchAddPlanDialogProps) {
  const { t } = useTranslation();
  const preview = target ? target.rows.slice(0, 6) : [];
  return (
    <RhineDialog
      open={Boolean(target)}
      onOpenChange={(o) => {
        if (!o && !submitting) onClose();
      }}
      title={t("windows.commerce.mfg.dialogs.batchAddTitle")}
      subtitle={target ? t("windows.commerce.mfg.dialogs.batchAddSubtitle", { count: target.rows.length }) : ""}
      width={460}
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
          <div className="max-h-24 overflow-auto bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] px-2.5 py-1.5 text-[11px] text-[var(--text-secondary)]">
            {preview.map((r) => r.zh_name || r.en_name || String(r.type_id)).join("、")}
            {target.rows.length > preview.length && (
              <span className="ml-1 text-[var(--text-primary)]">
                {t("windows.commerce.mfg.dialogs.batchAddMore", { count: target.rows.length })}
              </span>
            )}
          </div>
          <div className="grid grid-cols-2 gap-3">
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
