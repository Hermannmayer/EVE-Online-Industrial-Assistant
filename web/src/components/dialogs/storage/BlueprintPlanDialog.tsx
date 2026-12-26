/**
 * 蓝图规划录入弹窗：选择活动类型并提交科研/制造/发明规划。
 */

import React, { useEffect, useMemo, useState } from "react";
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
  name: string;
  prob_mult: number;
  runs_mod: number;
  me_mod: number;
  te_mod: number;
}

const DECRYPTOR_OPTIONS: DecryptorOption[] = [
  { type_id: null, name: "不使用", prob_mult: 1.0, runs_mod: 0, me_mod: 0, te_mod: 0 },
  { type_id: 34201, name: "加速装置解码器", prob_mult: 1.2, runs_mod: 1, me_mod: 2, te_mod: 10 },
  { type_id: 34202, name: "获取装置解码器", prob_mult: 1.8, runs_mod: 4, me_mod: -1, te_mod: 4 },
  { type_id: 34203, name: "放大装置解码器", prob_mult: 0.6, runs_mod: 9, me_mod: -2, te_mod: 2 },
  { type_id: 34204, name: "等价装置解码器", prob_mult: 1.5, runs_mod: 3, me_mod: 1, te_mod: -2 },
  { type_id: 34205, name: "处理装置解码器", prob_mult: 1.1, runs_mod: 0, me_mod: 3, te_mod: 6 },
  { type_id: 34206, name: "对称装置解码器", prob_mult: 1.0, runs_mod: 2, me_mod: 1, te_mod: 8 },
  { type_id: 34207, name: "优化的获取装置解码器", prob_mult: 1.9, runs_mod: 2, me_mod: 1, te_mod: -2 },
  { type_id: 34208, name: "优化的放大装置解码器", prob_mult: 0.9, runs_mod: 7, me_mod: 2, te_mod: 0 },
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
    setError("");
    setOutTouched(false);
    if (hangarsProp && hangarsProp.length > 0) {
      setHangars(hangarsProp);
    } else {
      void apiGet<{ items?: HangarOption[] }>("/api/inventory/hangars")
        .then((res) => setHangars(res.items || []))
        .catch(() => {});
    }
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
      return "拷贝规划仅限蓝图原图 (BPO)，当前选中为拷贝蓝图 (BPC)。";
    }
    if ((activity === "research_material" || activity === "research_time") && !isBpo) {
      return "效率研究（ME/TE）仅限蓝图原图 (BPO)，当前选中为拷贝蓝图 (BPC)。";
    }
    if (activity === "invention" && isBpo) {
      return "发明规划仅限蓝图拷贝 (BPC)，当前选中为蓝图原图 (BPO)。";
    }
    return "";
  }, [blueprint, activity, isBpo]);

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
      setError("目标等级必须高于当前等级");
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
        notes: notes.trim() || `来自蓝图库：${bpName}`,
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
      pushToast("已创建规划", `${bpName} (${activity})`, "success");
      onCreated?.();
      onOpenChange(false);
    } catch (err) {
      setError(`创建规划失败：${String(err)}`);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title="蓝图规划录入"
      subtitle={
        blueprint
          ? `${String(blueprint.display_name ?? blueprint.zh_name ?? blueprint.name ?? "")} · ${isBpo ? "原图 BPO" : "拷贝 BPC"}`
          : ""
      }
      width={520}
      error={error}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton
            variant="primary"
            disabled={submitting || !blueprint || Boolean(restrictionMessage)}
            onClick={() => void submitPlan()}
          >
            {submitting ? "提交中..." : "加入工业规划"}
          </RhineButton>
        </>
      }
    >
      <div className="flex flex-col gap-3" style={{ fontSize: "var(--fs-base)" }}>
        <div className="flex items-center gap-2">
          <span className="text-[var(--text-secondary)] w-20 shrink-0 text-right">活动类型</span>
          <select
            value={activity}
            onChange={(e) => setActivity(e.target.value as BlueprintPlanActivity)}
            className="flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
          >
            <option value="copying">蓝图拷贝 (Copying · 仅 BPO)</option>
            <option value="invention">蓝图发明 (Invention · 仅 BPC)</option>
            <option value="research_material">材料效率研究 (ME · 仅 BPO)</option>
            <option value="research_time">时间效率研究 (TE · 仅 BPO)</option>
            <option value="manufacturing">直接制造 (Manufacturing)</option>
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
              label="产出份数"
              type="number"
              min={1}
              max={1000}
              value={copies}
              onChange={(e) => setCopies(Math.max(1, Number(e.target.value) || 1))}
              className="w-full text-right tabular-nums"
            />
            <RhineInput
              label="每份流程"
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
              <span className="text-[var(--text-secondary)] w-20 shrink-0 text-right">解码器</span>
              <select
                value={decryptorId ?? ""}
                onChange={(e) => setDecryptorId(e.target.value ? Number(e.target.value) : null)}
                className="flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
              >
                {DECRYPTOR_OPTIONS.map((d) => (
                  <option key={d.type_id ?? "none"} value={d.type_id ?? ""}>
                    {d.type_id === null
                      ? d.name
                      : `${d.name}（成功率 ×${d.prob_mult}，流程 ${d.runs_mod >= 0 ? "+" : ""}${d.runs_mod}，ME ${d.me_mod >= 0 ? "+" : ""}${d.me_mod}，TE ${d.te_mod >= 0 ? "+" : ""}${d.te_mod}）`}
                  </option>
                ))}
              </select>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <RhineInput
                label="尝试次数"
                type="number"
                min={1}
                max={10000}
                value={runs}
                onChange={(e) => setRuns(Math.max(1, Number(e.target.value) || 1))}
                className="w-full text-right tabular-nums"
              />
              <RhineInput
                label="并行作业"
                type="number"
                min={1}
                max={100}
                value={parallels}
                onChange={(e) => setParallels(Math.max(1, Number(e.target.value) || 1))}
                className="w-full text-right tabular-nums"
              />
            </div>
            <div className="text-[var(--text-secondary)] pl-22" style={{ fontSize: "var(--fs-xs)" }}>
              共需尝试 {runs * parallels} 次 · 解码器：{selectedDecryptor.name}
            </div>
          </>
        )}

        {(activity === "research_material" || activity === "research_time") && (
          <div className="grid grid-cols-2 gap-3">
            <RhineInput
              label={activity === "research_material" ? "当前 ME" : "当前 TE"}
              type="number"
              min={0}
              max={activity === "research_material" ? 10 : 20}
              step={activity === "research_material" ? 1 : 2}
              value={currentLevel}
              onChange={(e) => setCurrentLevel(Math.max(0, Number(e.target.value) || 0))}
              className="w-full text-right tabular-nums"
            />
            <RhineInput
              label={activity === "research_material" ? "目标 ME" : "目标 TE"}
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
              label="流程数"
              type="number"
              min={1}
              value={runs}
              onChange={(e) => setRuns(Math.max(1, Number(e.target.value) || 1))}
              className="w-full text-right tabular-nums"
            />
            <RhineInput
              label="并行数"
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
              <span className="text-[var(--text-secondary)] w-20 shrink-0 text-right">材料机库</span>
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
              <span className="text-[var(--text-secondary)] w-20 shrink-0 text-right">输出机库</span>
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
          <span className="text-[var(--text-secondary)] w-20 shrink-0 text-right">备注</span>
          <input
            type="text"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="可选备注信息..."
            className="flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
          />
        </div>
      </div>
    </RhineDialog>
  );
};
