/** 编辑生产计划弹窗（PlanEditDialog）。 */

import React, { useEffect, useState } from "react";
import { apiGet, apiSend } from "../../../lib/api";
import { RhineDialog } from "../../ui/RhineDialog";
import { RhineButton, RhineInput } from "../../ui/RhineControls";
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

  const isRunning = !isBatch && RUNNING_STATUSES.has(String(plan?.status ?? "").toLowerCase());
  const isInvention = !isBatch && String(plan?.activity ?? "").toLowerCase() === "invention";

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
      onError?.("更新计划失败", String(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={isBatch ? `批量编辑计划（共 ${batchPlans?.length ?? 0} 项）` : plan ? `编辑计划 #${plan.id}` : "编辑计划"}
      subtitle={
        isBatch
          ? "仅勾选的字段会被统一覆盖，未勾选字段保持各计划原值"
          : plan?.product_name ?? plan?.bp_name
      }
      width={560}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton
            variant="primary"
            disabled={saving || !plan || (isBatch && batchFields.size === 0)}
            onClick={() => void handleSave()}
          >
            {saving ? "保存中..." : isBatch ? `覆盖已勾选字段 (${batchFields.size})` : isRunning ? "保存允许字段" : "保存并重算"}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        {isBatch && (
          <div className="px-2.5 py-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] flex flex-wrap gap-x-3 gap-y-1.5 text-[11px]">
            {(
              [
                ["runs", "流程"],
                ["parallels", "并行"],
                ["me_level", "ME"],
                ["te_level", "TE"],
                ["char_name", "人物"],
                ["facility", "设施"],
                ["mat_hangar_id", "材料机库"],
                ["deposit_hangar_id", "产出机库"],
                ["notes", "备注"],
              ] as const
            ).map(([k, lbl]) => (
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
            该计划正在生产中，已锁定快照字段（流程/并行/ME/TE/人物/设施/材料库/解码器/成功率）。当前仅允许修改<b>产出入库机库</b>、<b>备料完成</b>与<b>备注</b>。
          </div>
        )}
        <div className="grid grid-cols-2 gap-3">
          <RhineInput label="流程" type="number" min={1} disabled={isRunning} value={runs} onChange={(e) => setRuns(e.target.value)} className="w-full" />
          <RhineInput label="并行" type="number" min={1} disabled={isRunning} value={parallels} onChange={(e) => setParallels(e.target.value)} className="w-full" />
          <RhineInput label="ME" type="number" min={0} max={10} disabled={isRunning} value={meLevel} onChange={(e) => setMeLevel(e.target.value)} className="w-full" />
          <RhineInput label="TE" type="number" min={0} max={20} disabled={isRunning} value={teLevel} onChange={(e) => setTeLevel(e.target.value)} className="w-full" />
          <RhineInput label="人物" disabled={isRunning} value={charName} onChange={(e) => setCharName(e.target.value)} className="w-full" />
          <RhineInput label="设施" disabled={isRunning} value={facility} onChange={(e) => setFacility(e.target.value)} className="w-full" />

          <label className="flex items-center gap-1.5 text-[var(--text-secondary)]">
            <span className="shrink-0">材料机库</span>
            <select
              disabled={isRunning}
              value={matHangarId}
              onChange={(e) => setMatHangarId(e.target.value)}
              className="flex-1 h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)] disabled:opacity-45"
            >
              <option value="">未指定</option>
              {hangars.map((h) => (
                <option key={h.id} value={String(h.id)}>
                  {getHangarDisplayLabel(h)}
                </option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-1.5 text-[var(--text-secondary)]">
            <span className="shrink-0">入库机库</span>
            <select
              value={depositHangarId}
              onChange={(e) => setDepositHangarId(e.target.value)}
              className="flex-1 h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
            >
              <option value="">沿用默认</option>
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
                <span className="shrink-0">解码器</span>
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
                label="成功率 %"
                type="number"
                min={0}
                max={100}
                step="0.1"
                placeholder="留空按解码器重算"
                disabled={isRunning}
                value={successRatePct}
                onChange={(e) => setSuccessRatePct(e.target.value)}
                className="w-full"
              />
            </>
          )}

          <div className="col-span-2">
            <RhineInput label="备注" value={notes} onChange={(e) => setNotes(e.target.value)} className="w-full" />
          </div>
        </div>
        <label className="flex items-center gap-2 text-[var(--text-primary)] cursor-pointer pt-1">
          <input
            type="checkbox"
            checked={materialsReady}
            onChange={(e) => setMaterialsReady(e.target.checked)}
            className="accent-[var(--primary)]"
          />
          <span>材料已备齐（materials_ready）</span>
        </label>
      </div>
    </RhineDialog>
  );
};
