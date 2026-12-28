/**
 * 蓝图规划录入弹窗：选择活动类型并提交科研/制造/发明规划。
 */

import React, { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend } from "../../../lib/api";
import { RhineDialog } from "../../ui/RhineDialog";
import { RhineButton, RhineInput } from "../../ui/RhineControls";
import { useShellStore } from "../../../stores/useShellStore";
import {
  getHangarDisplayLabel,
  type BlueprintPlanActivity,
  type HangarOption,
} from "./types";

interface DecryptorOption {
  type_id: number | null;
  nameKey: string;
  prob_mult: number;
  runs_mod: number;
  me_mod: number;
  te_mod: number;
}

const DECRYPTOR_OPTIONS: DecryptorOption[] = [
  { type_id: null, nameKey: "dialogs.storage.blueprintPlan.decryptors.none", prob_mult: 1.0, runs_mod: 0, me_mod: 0, te_mod: 0 },
  { type_id: 34201, nameKey: "dialogs.storage.blueprintPlan.decryptors.accelerant", prob_mult: 1.2, runs_mod: 1, me_mod: 2, te_mod: 10 },
  { type_id: 34202, nameKey: "dialogs.storage.blueprintPlan.decryptors.attainment", prob_mult: 1.8, runs_mod: 4, me_mod: -1, te_mod: 4 },
  { type_id: 34203, nameKey: "dialogs.storage.blueprintPlan.decryptors.augmentation", prob_mult: 0.6, runs_mod: 9, me_mod: -2, te_mod: 2 },
  { type_id: 34204, nameKey: "dialogs.storage.blueprintPlan.decryptors.parity", prob_mult: 1.5, runs_mod: 3, me_mod: 1, te_mod: -2 },
  { type_id: 34205, nameKey: "dialogs.storage.blueprintPlan.decryptors.process", prob_mult: 1.1, runs_mod: 0, me_mod: 3, te_mod: 6 },
  { type_id: 34206, nameKey: "dialogs.storage.blueprintPlan.decryptors.symmetry", prob_mult: 1.0, runs_mod: 2, me_mod: 1, te_mod: 8 },
  { type_id: 34207, nameKey: "dialogs.storage.blueprintPlan.decryptors.optimizedAttainment", prob_mult: 1.9, runs_mod: 2, me_mod: 1, te_mod: -2 },
  { type_id: 34208, nameKey: "dialogs.storage.blueprintPlan.decryptors.optimizedAugmentation", prob_mult: 0.9, runs_mod: 7, me_mod: 2, te_mod: 0 },
];

interface BlueprintPlanDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  blueprint: Record<string, unknown> | null;
  initialActivity?: BlueprintPlanActivity;
  hangars?: HangarOption[];
  onCreated?: () => void;
}

function isBlueprintBpo(bp: Record<string, unknown> | null): boolean {
  if (!bp) return true;
  if (bp.is_bpo !== undefined) return Boolean(bp.is_bpo);
  if (bp.is_copy !== undefined) return !Boolean(bp.is_copy);
  return true;
}

export const BlueprintPlanDialog: React.FC<BlueprintPlanDialogProps> = ({
  open,
  onOpenChange,
  blueprint,
  initialActivity,
  hangars: hangarsProp,
  onCreated,
}) => {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const [activity, setActivity] = useState<BlueprintPlanActivity>("copying");
  const [copies, setCopies] = useState(1);
  const [runsPerCopy, setRunsPerCopy] = useState(1);
  const [runs, setRuns] = useState(1);
  const [parallels, setParallels] = useState(1);
  const [currentLevel, setCurrentLevel] = useState(0);
  const [targetLevel, setTargetLevel] = useState(10);
  const [decryptorId, setDecryptorId] = useState<number | null>(null);
  const [hangars, setHangars] = useState<HangarOption[]>(hangarsProp || []);
  const [matHangarId, setMatHangarId] = useState<number>(0);
  const [outHangarId, setOutHangarId] = useState<number>(0);
  const [outTouched, setOutTouched] = useState(false);
  const [notes, setNotes] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  const isBpo = useMemo(() => isBlueprintBpo(blueprint), [blueprint]);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    setError("");
    setOutTouched(false);
    if (hangarsProp && hangarsProp.length > 0) {
      setHangars(hangarsProp);
    } else {
      void apiGet<{ items?: HangarOption[] }>("/api/inventory/hangars")
        .then((res) => {
          if (!cancelled) setHangars(res.items || []);
        })
        .catch(() => {});
    }
    return () => {
      cancelled = true;
    };
  }, [open, hangarsProp]);

  useEffect(() => {
    if (!open || !blueprint) return;
    const bpo = isBlueprintBpo(blueprint);
    const defaultAct: BlueprintPlanActivity = initialActivity ?? (bpo ? "copying" : "invention");
    setActivity(defaultAct);
    setCopies(1);
    setRunsPerCopy(Math.max(1, Number(blueprint.max_production_limit ?? blueprint.runs ?? 1)));
    setRuns(Math.max(1, bpo ? 1 : Number(blueprint.runs ?? 1)));
    setParallels(1);
    setDecryptorId(null);
    const curMe = Number(blueprint.me_level ?? blueprint.me ?? 0);
    const curTe = Number(blueprint.te_level ?? blueprint.te ?? 0);
    if (defaultAct === "research_time") {
      setCurrentLevel(curTe);
      setTargetLevel(Math.min(20, Math.max(curTe + 2, 20)));
    } else {
      setCurrentLevel(curMe);
      setTargetLevel(Math.min(10, Math.max(curMe + 1, 10)));
    }
    const hid = Number(blueprint.hangar_id ?? hangarsProp?.[0]?.id ?? 0);
    setMatHangarId(hid);
    setOutHangarId(hid);
    setNotes("");
  }, [open, blueprint, initialActivity, hangarsProp]);

  useEffect(() => {
    if (!blueprint) return;
    if (activity === "research_material") {
      const cur = Number(blueprint.me_level ?? blueprint.me ?? 0);
      setCurrentLevel(cur);
      setTargetLevel(Math.min(10, Math.max(cur + 1, 10)));
    } else if (activity === "research_time") {
      const cur = Number(blueprint.te_level ?? blueprint.te ?? 0);
      setCurrentLevel(cur);
      setTargetLevel(Math.min(20, Math.max(cur + 2, 20)));
    }
  }, [activity, blueprint]);

  const restrictionMessage = useMemo(() => {
    if (!blueprint) return "";
    if (activity === "copying" && !isBpo) {
      return t("dialogs.storage.blueprintPlan.restrictionCopyBpoOnly");
    }
    if ((activity === "research_material" || activity === "research_time") && !isBpo) {
      return t("dialogs.storage.blueprintPlan.restrictionResearchBpoOnly");
    }
    if (activity === "invention" && isBpo) {
      return t("dialogs.storage.blueprintPlan.restrictionInventionBpcOnly");
    }
    return "";
  }, [blueprint, activity, isBpo, t]);

  const selectedDecryptor = useMemo(
    () => DECRYPTOR_OPTIONS.find((d) => d.type_id === decryptorId) || DECRYPTOR_OPTIONS[0],
    [decryptorId]
  );

  const submitPlan = async () => {
    if (!blueprint || restrictionMessage) return;
    if (
      (activity === "research_material" || activity === "research_time") &&
      targetLevel <= currentLevel
    ) {
      setError(t("dialogs.storage.blueprintPlan.targetMustBeHigher"));
      return;
    }
    setSubmitting(true);
    setError("");
    try {
      const bpTypeId = Number(blueprint.blueprint_type_id ?? blueprint.type_id ?? 0);
      const bpName = String(blueprint.display_name ?? blueprint.zh_name ?? blueprint.name ?? bpTypeId);
      const payload: Record<string, unknown> = {
        blueprint_id: Number(blueprint.id ?? 0) || undefined,
        blueprint_type_id: bpTypeId,
        product_type_id: Number(blueprint.product_type_id ?? bpTypeId),
        product_name: String(blueprint.product_name ?? bpName),
        activity,
        parallels: Math.max(1, parallels),
        hangar_id: outHangarId || undefined,
        mat_hangar_id: matHangarId || undefined,
        out_hangar_id: outHangarId || undefined,
        notes: notes.trim() || t("dialogs.storage.blueprintPlan.defaultNote", { name: bpName }),
      };

      if (activity === "copying") {
        payload.copies = Math.max(1, copies);
        payload.runs = Math.max(1, runsPerCopy);
        payload.runs_per_copy = Math.max(1, runsPerCopy);
      } else if (activity === "invention") {
        payload.runs = Math.max(1, runs);
        payload.attempts = Math.max(1, runs);
        payload.decryptor_type_id = decryptorId;
      } else if (activity === "research_material") {
        payload.runs = 1;
        payload.current_level = currentLevel;
        payload.target_level = targetLevel;
        payload.me_level = targetLevel;
        payload.research_kind = "me";
      } else if (activity === "research_time") {
        payload.runs = 1;
        payload.current_level = currentLevel;
        payload.target_level = targetLevel;
        payload.te_level = targetLevel;
        payload.research_kind = "te";
      } else {
        payload.runs = Math.max(1, runs);
        payload.me_level = Number(blueprint.me_level ?? blueprint.me ?? 0);
        payload.te_level = Number(blueprint.te_level ?? blueprint.te ?? 0);
      }

      await apiSend("POST", "/api/industry/plans", payload);
      pushToast(t("dialogs.storage.blueprintPlan.created"), `${bpName} (${activity})`, "success");
      onCreated?.();
      onOpenChange(false);
    } catch (err) {
      setError(t("dialogs.storage.blueprintPlan.createFailed", { error: String(err) }));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("dialogs.storage.blueprintPlan.title")}
      subtitle={
        blueprint
          ? t("dialogs.storage.blueprintPlan.subtitle", {
              name: String(blueprint.display_name ?? blueprint.zh_name ?? blueprint.name ?? ""),
              type: isBpo
                ? t("dialogs.storage.blueprintPlan.bpoOriginal")
                : t("dialogs.storage.blueprintPlan.bpcCopy"),
            })
          : ""
      }
      width={520}
      error={error}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>
            {t("dialogs.storage.blueprintPlan.cancel")}
          </RhineButton>
          <RhineButton
            variant="primary"
            disabled={submitting || !blueprint || Boolean(restrictionMessage)}
            onClick={() => void submitPlan()}
          >
            {submitting
              ? t("dialogs.storage.blueprintPlan.submitting")
              : t("dialogs.storage.blueprintPlan.addPlan")}
          </RhineButton>
        </>
      }
    >
      <div className="flex flex-col gap-3" style={{ fontSize: "var(--fs-base)" }}>
        <div className="flex items-center gap-2">
          <span className="text-[var(--text-secondary)] w-20 shrink-0 text-right">
            {t("dialogs.storage.blueprintPlan.activityType")}
          </span>
          <select
            value={activity}
            onChange={(e) => setActivity(e.target.value as BlueprintPlanActivity)}
            className="flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
          >
            <option value="copying">{t("dialogs.storage.blueprintPlan.activityCopying")}</option>
            <option value="invention">{t("dialogs.storage.blueprintPlan.activityInvention")}</option>
            <option value="research_material">
              {t("dialogs.storage.blueprintPlan.activityResearchMaterial")}
            </option>
            <option value="research_time">{t("dialogs.storage.blueprintPlan.activityResearchTime")}</option>
            <option value="manufacturing">
              {t("dialogs.storage.blueprintPlan.activityManufacturing")}
            </option>
          </select>
        </div>

        {restrictionMessage && (
          <div
            className="px-2.5 py-2 rounded-[2px] border border-[var(--accent-yellow)]/60 bg-[var(--accent-yellow)]/10 text-[var(--accent-yellow)]"
            style={{ fontSize: "var(--fs-sm)" }}
          >
            {restrictionMessage}
          </div>
        )}

        {activity === "copying" && (
          <div className="grid grid-cols-2 gap-3">
            <RhineInput
              label={t("dialogs.storage.blueprintPlan.copies")}
              type="number"
              min={1}
              max={1000}
              value={copies}
              onChange={(e) => setCopies(Math.max(1, Number(e.target.value) || 1))}
              className="w-full text-right tabular-nums"
            />
            <RhineInput
              label={t("dialogs.storage.blueprintPlan.runsPerCopy")}
              type="number"
              min={1}
              max={10000}
              value={runsPerCopy}
              onChange={(e) => setRunsPerCopy(Math.max(1, Number(e.target.value) || 1))}
              className="w-full text-right tabular-nums"
            />
          </div>
        )}

        {activity === "invention" && (
          <>
            <div className="flex items-center gap-2">
              <span className="text-[var(--text-secondary)] w-20 shrink-0 text-right">
                {t("dialogs.storage.blueprintPlan.decryptor")}
              </span>
              <select
                value={decryptorId ?? ""}
                onChange={(e) => setDecryptorId(e.target.value ? Number(e.target.value) : null)}
                className="flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
              >
                {DECRYPTOR_OPTIONS.map((d) => (
                  <option key={d.type_id ?? "none"} value={d.type_id ?? ""}>
                    {d.type_id === null
                      ? t(d.nameKey)
                      : t("dialogs.storage.blueprintPlan.decryptorOption", {
                          name: t(d.nameKey),
                          probability: d.prob_mult,
                          runs: `${d.runs_mod >= 0 ? "+" : ""}${d.runs_mod}`,
                          me: `${d.me_mod >= 0 ? "+" : ""}${d.me_mod}`,
                          te: `${d.te_mod >= 0 ? "+" : ""}${d.te_mod}`,
                        })}
                  </option>
                ))}
              </select>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <RhineInput
                label={t("dialogs.storage.blueprintPlan.attempts")}
                type="number"
                min={1}
                max={10000}
                value={runs}
                onChange={(e) => setRuns(Math.max(1, Number(e.target.value) || 1))}
                className="w-full text-right tabular-nums"
              />
              <RhineInput
                label={t("dialogs.storage.blueprintPlan.parallelJobs")}
                type="number"
                min={1}
                max={100}
                value={parallels}
                onChange={(e) => setParallels(Math.max(1, Number(e.target.value) || 1))}
                className="w-full text-right tabular-nums"
              />
            </div>
            <div className="text-[var(--text-secondary)] pl-22" style={{ fontSize: "var(--fs-xs)" }}>
              {t("dialogs.storage.blueprintPlan.attemptSummary", {
                count: runs * parallels,
                decryptor: t(selectedDecryptor.nameKey),
              })}
            </div>
          </>
        )}

        {(activity === "research_material" || activity === "research_time") && (
          <div className="grid grid-cols-2 gap-3">
            <RhineInput
              label={
                activity === "research_material"
                  ? t("dialogs.storage.blueprintPlan.currentMe")
                  : t("dialogs.storage.blueprintPlan.currentTe")
              }
              type="number"
              min={0}
              max={activity === "research_material" ? 10 : 20}
              step={activity === "research_material" ? 1 : 2}
              value={currentLevel}
              onChange={(e) => setCurrentLevel(Math.max(0, Math.min(activity === "research_material" ? 10 : 20, Math.floor(Number(e.target.value) || 0))))}
              className="w-full text-right tabular-nums"
            />
            <RhineInput
              label={
                activity === "research_material"
                  ? t("dialogs.storage.blueprintPlan.targetMe")
                  : t("dialogs.storage.blueprintPlan.targetTe")
              }
              type="number"
              min={activity === "research_material" ? 1 : 2}
              max={activity === "research_material" ? 10 : 20}
              step={activity === "research_material" ? 1 : 2}
              value={targetLevel}
              onChange={(e) =>
                setTargetLevel(
                  Math.min(activity === "research_material" ? 10 : 20, Math.max(0, Number(e.target.value) || 0))
                )
              }
              className="w-full text-right tabular-nums"
            />
          </div>
        )}

        {activity === "manufacturing" && (
          <div className="grid grid-cols-2 gap-3">
            <RhineInput
              label={t("dialogs.storage.blueprintPlan.runs")}
              type="number"
              min={1}
              value={runs}
              onChange={(e) => setRuns(Math.max(1, Number(e.target.value) || 1))}
              className="w-full text-right tabular-nums"
            />
            <RhineInput
              label={t("dialogs.storage.blueprintPlan.parallels")}
              type="number"
              min={1}
              value={parallels}
              onChange={(e) => setParallels(Math.max(1, Number(e.target.value) || 1))}
              className="w-full text-right tabular-nums"
            />
          </div>
        )}

        {hangars.length > 0 && (
          <div className="space-y-2 pt-1 border-t border-[var(--border)]/60">
            <div className="flex items-center gap-2">
              <span className="text-[var(--text-secondary)] w-20 shrink-0 text-right">
                {t("dialogs.storage.blueprintPlan.materialHangar")}
              </span>
              <select
                value={matHangarId}
                onChange={(e) => {
                  const v = Number(e.target.value);
                  setMatHangarId(v);
                  if (!outTouched) setOutHangarId(v);
                }}
                className="flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
              >
                {hangars.map((h) => (
                  <option key={h.id} value={h.id}>
                    {getHangarDisplayLabel(h)}
                  </option>
                ))}
              </select>
            </div>
            <div className="flex items-center gap-2">
              <span className="text-[var(--text-secondary)] w-20 shrink-0 text-right">
                {t("dialogs.storage.blueprintPlan.outputHangar")}
              </span>
              <select
                value={outHangarId}
                onChange={(e) => {
                  setOutTouched(true);
                  setOutHangarId(Number(e.target.value));
                }}
                className="flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
              >
                {hangars.map((h) => (
                  <option key={h.id} value={h.id}>
                    {getHangarDisplayLabel(h)}
                  </option>
                ))}
              </select>
            </div>
          </div>
        )}

        <div className="flex items-center gap-2">
          <span className="text-[var(--text-secondary)] w-20 shrink-0 text-right">
            {t("dialogs.storage.blueprintPlan.notes")}
          </span>
          <input
            type="text"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder={t("dialogs.storage.blueprintPlan.notesPlaceholder")}
            className="flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
          />
        </div>
      </div>
    </RhineDialog>
  );
};
