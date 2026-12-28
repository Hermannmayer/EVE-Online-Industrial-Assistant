/** 编辑生产计划弹窗（PlanEditDialog）。 */

import React, { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend } from "../../../lib/api";
import { RhineDialog } from "../../ui/RhineDialog";
import { RhineButton, RhineInput } from "../../ui/RhineControls";
import { useSystemCharacters } from "../../../pages/industry/hooks/useSystemCharacters";
import { getHangarDisplayLabel, type HangarOption } from "../StorageDialogs";
import { DECRYPTOR_OPTIONS, RUNNING_STATUSES } from "./constants";
import type { IndustryPlanRow } from "./types";

interface PlanEditDialogProps {
  open: boolean;
  plan: IndustryPlanRow | null;
  onOpenChange: (open: boolean) => void;
  onSaved: () => void;
  onError?: (title: string, detail: string) => void;
  batchPlans?: IndustryPlanRow[];
}

export const PlanEditDialog: React.FC<PlanEditDialogProps> = ({
  open,
  plan,
  batchPlans,
  onOpenChange,
  onSaved,
  onError,
}) => {
  const { t } = useTranslation();
  const isBatch = Boolean(batchPlans && batchPlans.length > 1);
  const [batchFields, setBatchFields] = useState<Set<string>>(new Set());
  const [runs, setRuns] = useState("1");
  const [parallels, setParallels] = useState("1");
  const [meLevel, setMeLevel] = useState("0");
  const [teLevel, setTeLevel] = useState("0");
  const [charName, setCharName] = useState("");
  const [facility, setFacility] = useState("");
  const [matHangarId, setMatHangarId] = useState("");
  const [depositHangarId, setDepositHangarId] = useState("");
  const [materialsReady, setMaterialsReady] = useState(false);
  const [decryptorId, setDecryptorId] = useState("");
  const [successRatePct, setSuccessRatePct] = useState("");
  const [notes, setNotes] = useState("");
  const [hangars, setHangars] = useState<HangarOption[]>([]);
  const [saving, setSaving] = useState(false);
  const [depositManuallyEdited, setDepositManuallyEdited] = useState(false);
  const { names: systemCharacters } = useSystemCharacters(open);

  const isRunning = !isBatch && RUNNING_STATUSES.has(String(plan?.status ?? "").toLowerCase());
  const activityKey = String(plan?.activity ?? "").toLowerCase();
  const isInvention = !isBatch && activityKey === "invention";
  const isCopying = !isBatch && activityKey === "copying";
  const isResearchMe = !isBatch && activityKey === "researching_material_efficiency";
  const isResearchTe = !isBatch && activityKey === "researching_time_efficiency";
  const isSubItem = !isBatch && Number((plan as { indent?: number; child_level?: number } | null)?.indent ?? (plan as { child_level?: number } | null)?.child_level ?? 0) > 0;
  const anyBatchRunning = isBatch && Boolean(batchPlans?.some((bp) => RUNNING_STATUSES.has(String(bp.status ?? "").toLowerCase())));
  const isOrphanChar = Boolean(charName.trim()) && systemCharacters.length > 0 && !systemCharacters.includes(charName.trim());

  const toggleBatchField = (k: string) => {
    setBatchFields((prev) => {
      const next = new Set(prev);
      if (next.has(k)) next.delete(k);
      else next.add(k);
      return next;
    });
  };

  useEffect(() => {
    if (!open) return;
    setBatchFields(new Set());
    void apiGet<{ items?: HangarOption[] }>("/api/inventory/hangars")
      .then((r) => setHangars(Array.isArray(r.items) ? r.items : []))
      .catch(() => setHangars([]));
  }, [open]);

  useEffect(() => {
    if (!plan) return;
    setRuns(String(plan.runs ?? 1));
    setParallels(String(plan.parallels ?? 1));
    setMeLevel(String(plan.me_level ?? plan.me ?? 0));
    setTeLevel(String(plan.te_level ?? plan.te ?? 0));
    setCharName(String(plan.char_name ?? plan.character ?? ""));
    setFacility(String(plan.facility ?? ""));
    setMatHangarId(plan.mat_hangar_id ? String(plan.mat_hangar_id) : "");
    setDepositHangarId(plan.deposit_hangar_id ? String(plan.deposit_hangar_id) : "");
    setDepositManuallyEdited(false);
    setMaterialsReady(Boolean(plan.materials_ready));
    setDecryptorId(plan.decryptor_type_id ? String(plan.decryptor_type_id) : "");
    setSuccessRatePct(
      typeof plan.success_rate === "number" && plan.success_rate > 0
        ? (plan.success_rate <= 1 ? plan.success_rate * 100 : plan.success_rate).toFixed(1)
        : ""
    );
    setNotes(String(plan.notes ?? ""));
  }, [plan]);

  const handleSave = async () => {
    if (!plan) return;
    setSaving(true);
    try {
      if (isBatch && batchPlans) {
        const patch: Record<string, unknown> = {};
        if (batchFields.has("runs")) patch.runs = Math.max(1, Number(runs) || 1);
        if (batchFields.has("parallels")) patch.parallels = Math.max(1, Number(parallels) || 1);
        if (batchFields.has("me_level")) patch.me_level = Math.min(10, Math.max(0, Number(meLevel) || 0));
        if (batchFields.has("te_level")) patch.te_level = Math.min(20, Math.max(0, Number(teLevel) || 0));
        if (batchFields.has("char_name")) patch.char_name = charName.trim();
        if (batchFields.has("facility")) patch.facility = facility.trim();
        if (batchFields.has("mat_hangar_id")) patch.mat_hangar_id = matHangarId.trim() ? Number(matHangarId) : null;
        if (batchFields.has("deposit_hangar_id")) patch.deposit_hangar_id = depositHangarId.trim() ? Number(depositHangarId) : null;
        if (batchFields.has("notes")) patch.notes = notes.trim();
        if (Object.keys(patch).length === 0) {
          onOpenChange(false);
          return;
        }
        await Promise.all(
          batchPlans.map((bp) => apiSend("PATCH", `/api/industry/plans/${bp.id}`, patch))
        );
        onSaved();
        onOpenChange(false);
        return;
      }
      const payload: Record<string, unknown> = {
        deposit_hangar_id: depositHangarId.trim() ? Number(depositHangarId) : null,
        materials_ready: materialsReady,
        notes: notes.trim(),
      };
      if (!isRunning) {
        payload.runs = Math.max(1, Number(runs) || 1);
        payload.parallels = Math.max(1, Number(parallels) || 1);
        payload.me_level = Math.min(10, Math.max(0, Number(meLevel) || 0));
        payload.te_level = Math.min(20, Math.max(0, Number(teLevel) || 0));
        payload.char_name = charName.trim();
        payload.facility = facility.trim();
        payload.mat_hangar_id = matHangarId.trim() ? Number(matHangarId) : null;
        if (isInvention) {
          payload.decryptor_type_id = decryptorId ? Number(decryptorId) : null;
          if (successRatePct.trim()) {
            const raw = Number(successRatePct);
            if (Number.isFinite(raw) && raw >= 0) {
              payload.success_rate = Math.min(1, Math.max(0, raw / 100));
            }
          }
        }
      }
      await apiSend("PATCH", `/api/industry/plans/${plan.id}`, payload);
      onSaved();
      onOpenChange(false);
    } catch (err) {
      onError?.(t("dialogs.industry.planEdit.error.updateFailed"), String(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={
        isBatch
          ? t("dialogs.industry.planEdit.title.batch", { count: batchPlans?.length ?? 0 })
          : plan
          ? t("dialogs.industry.planEdit.title.withId", { id: plan.id })
          : t("dialogs.industry.planEdit.title.single")
      }
      subtitle={
        isBatch
          ? t("dialogs.industry.planEdit.subtitle.batch")
          : plan?.product_name ?? plan?.bp_name
      }
      width={560}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>{t("dialogs.industry.planEdit.cancel")}</RhineButton>
          <RhineButton
            variant="primary"
            disabled={saving || !plan || (isBatch && batchFields.size === 0)}
            onClick={() => void handleSave()}
          >
            {saving
              ? t("dialogs.industry.planEdit.saving")
              : isBatch
              ? t("dialogs.industry.planEdit.save.batch", { count: batchFields.size })
              : isRunning
              ? t("dialogs.industry.planEdit.save.running")
              : t("dialogs.industry.planEdit.save.full")}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        {isBatch && (
          <div className="px-2.5 py-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] flex flex-wrap gap-x-3 gap-y-1.5 text-[11px]">
            {(
              [
                ["runs", t("dialogs.industry.planEdit.field.runs")],
                ["parallels", t("dialogs.industry.planEdit.field.parallels")],
                ["me_level", "ME"],
                ["te_level", "TE"],
                ["char_name", t("dialogs.industry.planEdit.field.character")],
                ["facility", t("dialogs.industry.planEdit.field.facility")],
                ["mat_hangar_id", t("dialogs.industry.planEdit.field.matHangar")],
                ["deposit_hangar_id", t("dialogs.industry.planEdit.field.depositHangar")],
                ["notes", t("dialogs.industry.planEdit.field.notes")],
              ] as const
            )
              .filter(([k]) => !anyBatchRunning || k === "deposit_hangar_id" || k === "notes")
              .map(([k, lbl]) => (
              <label key={k} className="flex items-center gap-1 cursor-pointer text-[var(--text-primary)]">
                <input
                  type="checkbox"
                  checked={batchFields.has(k)}
                  onChange={() => toggleBatchField(k)}
                  className="accent-[var(--primary)]"
                />
                <span>{lbl}</span>
              </label>
            ))}
          </div>
        )}
        {isRunning && (
          <div className="px-2.5 py-2 bg-[var(--accent-yellow)]/10 border border-[var(--accent-yellow)]/40 rounded-[2px] text-[11px] text-[var(--accent-yellow)]">
            {t("dialogs.industry.planEdit.runningLock.prefix")}
            <b>{t("dialogs.industry.planEdit.runningLock.outputHangar")}</b>
            {t("dialogs.industry.planEdit.runningLock.separator1")}
            <b>{t("dialogs.industry.planEdit.runningLock.materialsReady")}</b>
            {t("dialogs.industry.planEdit.runningLock.separator2")}
            <b>{t("dialogs.industry.planEdit.runningLock.notes")}</b>
            {t("dialogs.industry.planEdit.runningLock.suffix")}
          </div>
        )}
        {isSubItem && (
          <div className="px-2.5 py-2 bg-[var(--accent-cyan)]/10 border border-[var(--accent-cyan)]/40 rounded-[2px] text-[11px] text-[var(--accent-cyan)]">
            {t("dialogs.industry.planEdit.subItemHint")}
          </div>
        )}
        <div className="grid grid-cols-2 gap-3">
          <RhineInput label={isCopying ? t("dialogs.industry.planEdit.label.copyRuns") : t("dialogs.industry.planEdit.field.runs")} type="number" min={1} disabled={isRunning} value={runs} onChange={(e) => setRuns(e.target.value)} className="w-full" />
          <RhineInput label={t("dialogs.industry.planEdit.field.parallels")} type="number" min={1} disabled={isRunning} value={parallels} onChange={(e) => setParallels(e.target.value)} className="w-full" />
          <RhineInput label={isResearchMe ? t("dialogs.industry.planEdit.label.targetMe") : "ME"} type="number" min={0} max={10} disabled={isRunning} value={meLevel} onChange={(e) => setMeLevel(e.target.value)} className="w-full" />
          <RhineInput label={isResearchTe ? t("dialogs.industry.planEdit.label.targetTe") : "TE"} type="number" min={0} max={20} disabled={isRunning} value={teLevel} onChange={(e) => setTeLevel(e.target.value)} className="w-full" />
          <label className="flex items-center gap-1.5 text-[var(--text-secondary)]">
            <span className="shrink-0">{t("dialogs.industry.planEdit.field.character")}</span>
            <select
              disabled={isRunning}
              value={charName}
              onChange={(e) => setCharName(e.target.value)}
              className={`flex-1 h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] disabled:opacity-45 ${
                isOrphanChar ? "text-[var(--accent-orange)]" : "text-[var(--text-primary)]"
              }`}
            >
              <option value="">{t("dialogs.industry.planEdit.option.unassignedChar")}</option>
              {isOrphanChar && (
                <option value={charName.trim()}>
                  {t("dialogs.industry.planEdit.option.orphanChar", { name: charName.trim() })}
                </option>
              )}
              {systemCharacters.map((name) => (
                <option key={name} value={name}>
                  {name}
                </option>
              ))}
            </select>
          </label>
          <RhineInput label={t("dialogs.industry.planEdit.field.facility")} disabled={isRunning} value={facility} onChange={(e) => setFacility(e.target.value)} className="w-full" />

          <label className="flex items-center gap-1.5 text-[var(--text-secondary)]">
            <span className="shrink-0">{t("dialogs.industry.planEdit.field.matHangar")}</span>
            <select
              disabled={isRunning}
              value={matHangarId}
              onChange={(e) => {
                const next = e.target.value;
                setMatHangarId(next);
                if (!depositManuallyEdited && !isBatch) {
                  setDepositHangarId(next);
                }
              }}
              className="flex-1 h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)] disabled:opacity-45"
            >
              <option value="">{t("dialogs.industry.planEdit.option.unspecified")}</option>
              {hangars.map((h) => (
                <option key={h.id} value={String(h.id)}>
                  {getHangarDisplayLabel(h)}
                </option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-1.5 text-[var(--text-secondary)]">
            <span className="shrink-0">{t("dialogs.industry.planEdit.label.depositHangar")}</span>
            <select
              value={depositHangarId}
              onChange={(e) => {
                setDepositManuallyEdited(true);
                setDepositHangarId(e.target.value);
              }}
              className="flex-1 h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
            >
              <option value="">{t("dialogs.industry.planEdit.option.inheritDefault")}</option>
              {hangars.map((h) => (
                <option key={h.id} value={String(h.id)}>
                  {getHangarDisplayLabel(h)}
                </option>
              ))}
            </select>
          </label>

          {isInvention && (
            <>
              <label className="flex items-center gap-1.5 text-[var(--text-secondary)]">
                <span className="shrink-0">{t("dialogs.industry.planEdit.label.decryptor")}</span>
                <select
                  disabled={isRunning}
                  value={decryptorId}
                  onChange={(e) => setDecryptorId(e.target.value)}
                  className="flex-1 h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)] disabled:opacity-45"
                >
                  {DECRYPTOR_OPTIONS.map((d) => (
                    <option key={String(d.type_id ?? "none")} value={String(d.type_id ?? "")}>
                      {d.name}
                    </option>
                  ))}
                </select>
              </label>
              <RhineInput
                label={t("dialogs.industry.planEdit.label.successRate")}
                type="number"
                min={0}
                max={100}
                step="0.1"
                placeholder={t("dialogs.industry.planEdit.placeholder.successRate")}
                disabled={isRunning}
                value={successRatePct}
                onChange={(e) => setSuccessRatePct(e.target.value)}
                className="w-full"
              />
            </>
          )}

          <div className="col-span-2">
            <RhineInput label={t("dialogs.industry.planEdit.field.notes")} value={notes} onChange={(e) => setNotes(e.target.value)} className="w-full" />
          </div>
        </div>
        <label className="flex items-center gap-2 text-[var(--text-primary)] cursor-pointer pt-1">
          <input
            type="checkbox"
            checked={materialsReady}
            onChange={(e) => setMaterialsReady(e.target.checked)}
            className="accent-[var(--primary)]"
          />
          <span>{t("dialogs.industry.planEdit.materialsReady")}</span>
        </label>
      </div>
    </RhineDialog>
  );
};
