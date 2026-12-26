/** 新增生产计划弹窗（AddPlanDialog）。 */

import React, { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend, fmtIsk } from "../../../lib/api";
import { RhineDialog } from "../../ui/RhineDialog";
import { RhineBadge, RhineButton, RhineInput } from "../../ui/RhineControls";
import { getHangarDisplayLabel, type HangarOption } from "../StorageDialogs";
import { ACTIVITY_LABELS, DECRYPTOR_OPTIONS } from "./constants";
import { fmtDurationSec, isResearchActivity } from "./helpers";
import type { ResearchCostResp } from "./types";

interface AddPlanDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCreated: () => void;
  onError?: (title: string, detail: string) => void;
}

export const AddPlanDialog: React.FC<AddPlanDialogProps> = ({ open, onOpenChange, onCreated, onError }) => {
  const { t } = useTranslation();
  const [activity, setActivity] = useState<string>("manufacturing");
  const [productTypeId, setProductTypeId] = useState("");
  const [blueprintTypeId, setBlueprintTypeId] = useState("");
  const [productName, setProductName] = useState("");
  const [runs, setRuns] = useState("1");
  const [parallels, setParallels] = useState("1");
  const [meLevel, setMeLevel] = useState("10");
  const [teLevel, setTeLevel] = useState("20");
  const [currentLevel, setCurrentLevel] = useState("0");
  const [targetLevel, setTargetLevel] = useState("10");
  const [decryptorId, setDecryptorId] = useState<string>("");
  const [baseRatePct, setBaseRatePct] = useState("34");
  const [charName, setCharName] = useState("");
  const [facility, setFacility] = useState("");
  const [matHub, setMatHub] = useState("Jita");
  const [sellHub, setSellHub] = useState("Jita");
  const [matHangarId, setMatHangarId] = useState("");
  const [depositHangarId, setDepositHangarId] = useState("");
  const [notes, setNotes] = useState("");
  const [hangars, setHangars] = useState<HangarOption[]>([]);
  const [costPreview, setCostPreview] = useState<ResearchCostResp | null>(null);
  const [costLoading, setCostLoading] = useState(false);
  const [costError, setCostError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (!open) return;
    setCostPreview(null);
    setCostError("");
    void apiGet<{ items?: HangarOption[] }>("/api/inventory/hangars")
      .then((r) => setHangars(Array.isArray(r.items) ? r.items : []))
      .catch(() => setHangars([]));
  }, [open]);

  const isResearch = isResearchActivity(activity);
  const isEffResearch = activity === "research_material" || activity === "research_time";
  const isInvention = activity === "invention";

  const selectedDecryptor = useMemo(
    () => DECRYPTOR_OPTIONS.find((d) => String(d.type_id ?? "") === decryptorId) ?? DECRYPTOR_OPTIONS[0],
    [decryptorId]
  );

  const effectiveSuccessPct = useMemo(() => {
    const base = Math.max(0.1, Math.min(100, Number(baseRatePct) || 34));
    return Math.min(100, Math.max(0.1, base * selectedDecryptor.prob_mult));
  }, [baseRatePct, selectedDecryptor]);

  const handleEstimateCost = async () => {
    const bpId = Number(blueprintTypeId || productTypeId);
    if (!Number.isInteger(bpId) || bpId <= 0) {
      setCostError(t("dialogs.industry.addPlan.error.invalidBpId"));
      return;
    }
    setCostLoading(true);
    setCostError("");
    try {
      const qs = new URLSearchParams();
      if (charName.trim()) qs.set("char_name", charName.trim());
      if (isEffResearch) {
        const maxLvl = activity === "research_material" ? 10 : 20;
        qs.set("current_level", String(Math.max(0, Math.min(maxLvl - 1, Number(currentLevel) || 0))));
        qs.set("target_level", String(Math.max(1, Math.min(maxLvl, Number(targetLevel) || maxLvl))));
      }
      const res = await apiGet<ResearchCostResp>(
        `/api/industry/blueprints/${bpId}/research-cost${qs.toString() ? `?${qs.toString()}` : ""}`
      );
      setCostPreview(res);
    } catch (err) {
      setCostPreview(null);
      setCostError(String(err));
    } finally {
      setCostLoading(false);
    }
  };

  const handleSubmit = async () => {
    const tid = Number(productTypeId || blueprintTypeId);
    if (!Number.isInteger(tid) || tid <= 0) {
      onError?.(
        t("dialogs.industry.addPlan.error.validationFailedTitle"),
        t("dialogs.industry.addPlan.error.invalidItemId")
      );
      return;
    }
    const bpTid = Number(blueprintTypeId);
    const maxLvl = activity === "research_material" ? 10 : 20;
    setSubmitting(true);
    try {
      await apiSend("POST", "/api/industry/plans", {
        product_type_id: tid,
        blueprint_type_id: Number.isInteger(bpTid) && bpTid > 0 ? bpTid : isResearch ? tid : undefined,
        product_name: productName.trim(),
        activity,
        runs: Math.max(1, Number(runs) || 1),
        parallels: Math.max(1, Number(parallels) || 1),
        me_level: Math.min(10, Math.max(0, Number(meLevel) || 0)),
        te_level: Math.min(20, Math.max(0, Number(teLevel) || 0)),
        char_name: charName.trim(),
        facility: facility.trim(),
        mat_hub: matHub,
        sell_hub: sellHub,
        mat_hangar_id: matHangarId ? Number(matHangarId) : null,
        deposit_hangar_id: depositHangarId ? Number(depositHangarId) : null,
        decryptor_type_id: isInvention ? selectedDecryptor.type_id : null,
        success_rate: isInvention ? Math.min(1, Math.max(0.001, effectiveSuccessPct / 100)) : null,
        current_level: isEffResearch ? Math.max(0, Math.min(maxLvl - 1, Number(currentLevel) || 0)) : 0,
        research_target_level: isEffResearch ? Math.max(1, Math.min(maxLvl, Number(targetLevel) || maxLvl)) : 0,
        notes: notes.trim(),
      });
      onCreated();
      onOpenChange(false);
      setProductTypeId("");
      setBlueprintTypeId("");
      setProductName("");
      setNotes("");
      setCostPreview(null);
    } catch (err) {
      onError?.(t("dialogs.industry.addPlan.error.createFailedTitle"), String(err));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("dialogs.industry.addPlan.title")}
      subtitle={t("dialogs.industry.addPlan.subtitle")}
      width={620}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>{t("dialogs.industry.addPlan.cancel")}</RhineButton>
          <RhineButton variant="primary" icon="plus" disabled={submitting} onClick={() => void handleSubmit()}>
            {submitting ? t("dialogs.industry.addPlan.submitting") : t("dialogs.industry.addPlan.create")}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        <div className="flex items-center gap-1.5 flex-wrap">
          {(
            [
              ["manufacturing", t("dialogs.industry.addPlan.activity.manufacturing")],
              ["reaction", t("dialogs.industry.addPlan.activity.reaction")],
              ["copying", t("dialogs.industry.addPlan.activity.copying")],
              ["research_material", t("dialogs.industry.addPlan.activity.researchMaterial")],
              ["research_time", t("dialogs.industry.addPlan.activity.researchTime")],
              ["invention", t("dialogs.industry.addPlan.activity.inventionT2")],
            ] as const
          ).map(([actKey, label]) => (
            <RhineButton
              key={actKey}
              size="compact"
              variant={activity === actKey ? "primary" : "default"}
              onClick={() => {
                setActivity(actKey);
                setCostPreview(null);
                setCostError("");
                if (actKey === "research_material") setTargetLevel("10");
                if (actKey === "research_time") setTargetLevel("20");
              }}
            >
              {label}
            </RhineButton>
          ))}
        </div>

        <div className="grid grid-cols-2 gap-3">
          <RhineInput
            label={
              isResearch
                ? t("dialogs.industry.addPlan.label.blueprintOrProductId")
                : t("dialogs.industry.addPlan.label.productId")
            }
            type="number"
            placeholder={t("dialogs.industry.addPlan.placeholder.productIdExample")}
            value={productTypeId}
            onChange={(e) => setProductTypeId(e.target.value)}
            className="w-full"
          />
          <RhineInput
            label={t("dialogs.industry.addPlan.label.blueprintIdOptional")}
            type="number"
            placeholder={t("dialogs.industry.addPlan.placeholder.blueprintId")}
            value={blueprintTypeId}
            onChange={(e) => setBlueprintTypeId(e.target.value)}
            className="w-full"
          />
          <RhineInput
            label={t("dialogs.industry.addPlan.label.name")}
            placeholder={t("dialogs.industry.addPlan.placeholder.name")}
            value={productName}
            onChange={(e) => setProductName(e.target.value)}
            className="w-full"
          />
          <RhineInput
            label={t("dialogs.industry.addPlan.label.character")}
            placeholder={t("dialogs.industry.addPlan.placeholder.optional")}
            value={charName}
            onChange={(e) => setCharName(e.target.value)}
            className="w-full"
          />
          <RhineInput
            label={
              isInvention
                ? t("dialogs.industry.addPlan.label.inventionAttempts")
                : t("dialogs.industry.addPlan.label.runs")
            }
            type="number"
            min={1}
            value={runs}
            onChange={(e) => setRuns(e.target.value)}
            className="w-full"
          />
          <RhineInput
            label={t("dialogs.industry.addPlan.label.parallelLines")}
            type="number"
            min={1}
            value={parallels}
            onChange={(e) => setParallels(e.target.value)}
            className="w-full"
          />

          {!isResearch && (
            <>
              <RhineInput
                label="ME (0-10)"
                type="number"
                min={0}
                max={10}
                value={meLevel}
                onChange={(e) => setMeLevel(e.target.value)}
                className="w-full"
              />
              <RhineInput
                label="TE (0-20)"
                type="number"
                min={0}
                max={20}
                value={teLevel}
                onChange={(e) => setTeLevel(e.target.value)}
                className="w-full"
              />
            </>
          )}

          {isEffResearch && (
            <>
              <RhineInput
                label={t("dialogs.industry.addPlan.label.currentLevel")}
                type="number"
                min={0}
                max={activity === "research_material" ? 9 : 19}
                value={currentLevel}
                onChange={(e) => setCurrentLevel(e.target.value)}
                className="w-full"
              />
              <RhineInput
                label={t("dialogs.industry.addPlan.label.targetLevelMax", {
                  max: activity === "research_material" ? 10 : 20,
                })}
                type="number"
                min={1}
                max={activity === "research_material" ? 10 : 20}
                value={targetLevel}
                onChange={(e) => setTargetLevel(e.target.value)}
                className="w-full"
              />
            </>
          )}

          {isInvention && (
            <div className="col-span-2 p-2.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2">
              <div className="grid grid-cols-2 gap-2.5">
                <label className="flex items-center gap-1.5 text-[12px] text-[var(--text-secondary)]">
                  <span className="shrink-0">{t("dialogs.industry.addPlan.label.decryptor")}</span>
                  <select
                    value={decryptorId}
                    onChange={(e) => setDecryptorId(e.target.value)}
                    className="flex-1 h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
                  >
                    {DECRYPTOR_OPTIONS.map((d) => (
                      <option key={String(d.type_id ?? "none")} value={String(d.type_id ?? "")}>
                        {d.name}
                      </option>
                    ))}
                  </select>
                </label>
                <RhineInput
                  label={t("dialogs.industry.addPlan.label.baseSuccessRate")}
                  type="number"
                  min={0.1}
                  max={100}
                  step="0.5"
                  value={baseRatePct}
                  onChange={(e) => setBaseRatePct(e.target.value)}
                  className="w-full"
                />
              </div>
              <div className="flex items-center gap-2 flex-wrap text-[11px]">
                <RhineBadge tone="primary">
                  {t("dialogs.industry.addPlan.badge.expectedSuccess", { pct: effectiveSuccessPct.toFixed(1) })}
                </RhineBadge>
                <RhineBadge tone="cyan">
                  ME {selectedDecryptor.me_mod >= 0 ? `+${selectedDecryptor.me_mod}` : selectedDecryptor.me_mod} / TE{" "}
                  {selectedDecryptor.te_mod >= 0 ? `+${selectedDecryptor.te_mod}` : selectedDecryptor.te_mod}
                </RhineBadge>
                <RhineBadge tone="green">
                  {t("dialogs.industry.addPlan.badge.runBonus", { runs: selectedDecryptor.runs_mod })}
                </RhineBadge>
              </div>
            </div>
          )}

          <label className="flex items-center gap-2 text-[12px] text-[var(--text-secondary)]">
            <span className="shrink-0">{t("dialogs.industry.addPlan.label.materialHangar")}</span>
            <select
              value={matHangarId}
              onChange={(e) => setMatHangarId(e.target.value)}
              className="flex-1 h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
            >
              <option value="">{t("dialogs.industry.addPlan.option.default")}</option>
              {hangars.map((h) => (
                <option key={h.id} value={String(h.id)}>
                  {getHangarDisplayLabel(h)}
                </option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-2 text-[12px] text-[var(--text-secondary)]">
            <span className="shrink-0">{t("dialogs.industry.addPlan.label.depositHangar")}</span>
            <select
              value={depositHangarId}
              onChange={(e) => setDepositHangarId(e.target.value)}
              className="flex-1 h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
            >
              <option value="">{t("dialogs.industry.addPlan.option.default")}</option>
              {hangars.map((h) => (
                <option key={h.id} value={String(h.id)}>
                  {getHangarDisplayLabel(h)}
                </option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-2 text-[12px] text-[var(--text-secondary)]">
            <span className="shrink-0">{t("dialogs.industry.addPlan.label.tradeHub")}</span>
            <select
              value={matHub}
              onChange={(e) => {
                setMatHub(e.target.value);
                setSellHub(e.target.value);
              }}
              className="flex-1 h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
            >
              {["Jita", "Amarr", "Dodixie", "Rens", "Hek"].map((h) => (
                <option key={h} value={h}>
                  {h}
                </option>
              ))}
            </select>
          </label>
          <RhineInput
            label={t("dialogs.industry.addPlan.label.facility")}
            placeholder={t("dialogs.industry.addPlan.placeholder.facility")}
            value={facility}
            onChange={(e) => setFacility(e.target.value)}
            className="w-full"
          />
          <div className="col-span-2">
            <RhineInput
              label={t("dialogs.industry.addPlan.label.notes")}
              placeholder={t("dialogs.industry.addPlan.placeholder.notes")}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              className="w-full"
            />
          </div>
        </div>

        {/* 研究费用估算预览 */}
        <div className="p-2.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[11px] text-[var(--text-secondary)]">
              {t("dialogs.industry.addPlan.section.costPreview")}
            </span>
            <RhineButton size="compact" disabled={costLoading} onClick={() => void handleEstimateCost()}>
              {costLoading
                ? t("dialogs.industry.addPlan.action.estimating")
                : t("dialogs.industry.addPlan.action.estimateCost")}
            </RhineButton>
          </div>
          {costError && <div className="text-[11px] text-[var(--accent-red)]">{costError}</div>}
          {costPreview && (
            <div className="text-[11px] text-[var(--text-primary)] flex items-center gap-3 flex-wrap">
              <span>
                {t("dialogs.industry.addPlan.cost.perRunLabel")}
                <b className="font-mono text-[var(--primary)]">
                  {fmtIsk(Number(costPreview.cost_per_run ?? 0), 2)} ISK
                </b>
              </span>
              {costPreview.activities &&
                Object.entries(costPreview.activities).map(([k, v]) => (
                  <span key={k} className="text-[var(--text-secondary)]">
                    {ACTIVITY_LABELS[k] ?? k}: <b className="text-[var(--text-bright)]">{fmtDurationSec(Number(v.estimated_time_sec ?? v.base_time_sec ?? 0))}</b>
                  </span>
                ))}
            </div>
          )}
        </div>
      </div>
    </RhineDialog>
  );
};
