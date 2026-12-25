/**
 * 工业制造域弹窗集合：新增计划、编辑计划、下线完成、成本核算、汇总表、人物占用、部分启动、
 * 以及蓝图选择器、子项并行配置、机库原料覆盖率与蓝图研究费用估算弹窗。
 */

import React, { useEffect, useMemo, useRef, useState } from "react";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { copyToClipboard } from "../../lib/desktop";
import { RhineDialog } from "../ui/RhineDialog";
import { RhineBadge, RhineButton, RhineInput } from "../ui/RhineControls";
import { RhineContextMenu, type RhineMenuItem } from "../ui/RhineContextMenu";
import { getHangarDisplayLabel, type HangarOption } from "./StorageDialogs";
import {
  InventionOutcomeDialog,
  InventionOutcomeListDialog,
  type InventionListRow,
  type InventionOutcomeResult,
} from "./ExtendedDialogs";

export interface IndustryPlanRow {
  id: number;
  product_type_id?: number;
  blueprint_type_id?: number;
  product_name?: string;
  bp_name?: string;
  status?: string;
  category?: string;
  runs?: number;
  parallels?: number;
  me_level?: number;
  te_level?: number;
  me?: number;
  te?: number;
  char_name?: string;
  character?: string;
  facility?: string;
  mat_hub?: string;
  sell_hub?: string;
  mat_hangar_id?: number | null;
  deposit_hangar_id?: number | null;
  solar_system_id?: number | null;
  decryptor_type_id?: number | null;
  success_rate?: number | null;
  research_target_level?: number;
  current_level?: number;
  group_number?: number | null;
  sub_level?: number;
  profit?: number;
  margin?: number;
  margin_pct?: number;
  material_cost?: number;
  iskph?: number;
  calculated_time?: number;
  duration_sec?: number;
  notes?: string;
  activity?: string;
  shortfall_count?: number;
  remaining_sec?: number | null;
  remaining_text?: string;
  materials_ready?: number | boolean;
  output_hangar?: string;
}

const DECRYPTOR_OPTIONS: {
  type_id: number | null;
  name: string;
  prob_mult: number;
  me_mod: number;
  te_mod: number;
  runs_mod: number;
}[] = [
  { type_id: null, name: "不使用解码器", prob_mult: 1.0, me_mod: 0, te_mod: 0, runs_mod: 0 },
  { type_id: 34201, name: "加速装置解码器", prob_mult: 1.2, me_mod: 2, te_mod: 10, runs_mod: 1 },
  { type_id: 34202, name: "获取装置解码器", prob_mult: 1.8, me_mod: -1, te_mod: 4, runs_mod: 4 },
  { type_id: 34203, name: "放大装置解码器", prob_mult: 0.6, me_mod: -2, te_mod: 2, runs_mod: 9 },
  { type_id: 34204, name: "等价装置解码器", prob_mult: 1.5, me_mod: 1, te_mod: -2, runs_mod: 3 },
  { type_id: 34205, name: "处理装置解码器", prob_mult: 1.1, me_mod: 3, te_mod: 6, runs_mod: 0 },
  { type_id: 34206, name: "对称装置解码器", prob_mult: 1.0, me_mod: 1, te_mod: 8, runs_mod: 2 },
  { type_id: 34207, name: "优化的获取装置解码器", prob_mult: 1.9, me_mod: 1, te_mod: -2, runs_mod: 2 },
  { type_id: 34208, name: "优化的放大装置解码器", prob_mult: 0.9, me_mod: 2, te_mod: 0, runs_mod: 7 },
];

const ACTIVITY_LABELS: Record<string, string> = {
  manufacturing: "制造",
  reaction: "反应",
  copying: "拷贝",
  invention: "发明",
  research_material: "ME 研究",
  research_time: "TE 研究",
  researching_material_efficiency: "ME 研究",
  researching_time_efficiency: "TE 研究",
};

const RUNNING_STATUSES = new Set(["running", "in_progress"]);

function fmtDurationSec(sec: number): string {
  const total = Math.max(0, Math.round(sec));
  if (total === 0) return "0s";
  const d = Math.floor(total / 86400);
  const h = Math.floor((total % 86400) / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const parts: string[] = [];
  if (d > 0) parts.push(`${d}天`);
  if (h > 0) parts.push(`${h}时`);
  if (m > 0) parts.push(`${m}分`);
  if (s > 0 && d === 0) parts.push(`${s}秒`);
  return parts.join("");
}

function isResearchActivity(act: string): boolean {
  return (
    act === "copying" ||
    act === "invention" ||
    act === "research_material" ||
    act === "research_time" ||
    act === "researching_material_efficiency" ||
    act === "researching_time_efficiency"
  );
}

interface ResearchCostResp {
  blueprint_type_id: number;
  solar_system_id?: number | null;
  kind?: string | null;
  cost_per_run?: number;
  research?: Record<string, unknown> | null;
  activities?: Record<
    string,
    {
      base_time_sec?: number;
      estimated_time_sec?: number;
      max_production_limit?: number;
      from_level?: number;
      to_level?: number;
    }
  >;
}

/* ============================================================================
 * 1. 新增生产计划弹窗 (AddPlanDialog)
 * ========================================================================== */
interface AddPlanDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCreated: () => void;
  onError?: (title: string, detail: string) => void;
}

export const AddPlanDialog: React.FC<AddPlanDialogProps> = ({ open, onOpenChange, onCreated, onError }) => {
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
      setCostError("请先填写有效的正整数蓝图/产品 Type ID");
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
      onError?.("参数校验失败", "请填写有效的正整数物品/蓝图 type_id");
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
      onError?.("新增计划失败", String(err));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title="新增生产计划"
      subtitle="支持制造 / 反应 / 拷贝 / ME·TE 研究 / T2 发明"
      width={620}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton variant="primary" icon="plus" disabled={submitting} onClick={() => void handleSubmit()}>
            {submitting ? "提交中..." : "创建计划"}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        <div className="flex items-center gap-1.5 flex-wrap">
          {(
            [
              ["manufacturing", "制造"],
              ["reaction", "反应"],
              ["copying", "拷贝"],
              ["research_material", "ME 研究"],
              ["research_time", "TE 研究"],
              ["invention", "T2 发明"],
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
            label={isResearch ? "蓝图/产物 ID" : "产品 ID"}
            type="number"
            placeholder="如 587"
            value={productTypeId}
            onChange={(e) => setProductTypeId(e.target.value)}
            className="w-full"
          />
          <RhineInput
            label="蓝图 ID (可选)"
            type="number"
            placeholder="留空同左"
            value={blueprintTypeId}
            onChange={(e) => setBlueprintTypeId(e.target.value)}
            className="w-full"
          />
          <RhineInput
            label="名称"
            placeholder="留空自动查 SDE"
            value={productName}
            onChange={(e) => setProductName(e.target.value)}
            className="w-full"
          />
          <RhineInput
            label="执行人物"
            placeholder="可选"
            value={charName}
            onChange={(e) => setCharName(e.target.value)}
            className="w-full"
          />
          <RhineInput
            label={isInvention ? "发明尝试次数" : "流程 (Runs)"}
            type="number"
            min={1}
            value={runs}
            onChange={(e) => setRuns(e.target.value)}
            className="w-full"
          />
          <RhineInput
            label="并行线数"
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
                label="当前等级"
                type="number"
                min={0}
                max={activity === "research_material" ? 9 : 19}
                value={currentLevel}
                onChange={(e) => setCurrentLevel(e.target.value)}
                className="w-full"
              />
              <RhineInput
                label={`目标等级 (≤${activity === "research_material" ? 10 : 20})`}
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
                  <span className="shrink-0">解码器</span>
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
                  label="基础成功率 %"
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
                <RhineBadge tone="primary">预期成功率 {effectiveSuccessPct.toFixed(1)}%</RhineBadge>
                <RhineBadge tone="cyan">
                  ME {selectedDecryptor.me_mod >= 0 ? `+${selectedDecryptor.me_mod}` : selectedDecryptor.me_mod} / TE{" "}
                  {selectedDecryptor.te_mod >= 0 ? `+${selectedDecryptor.te_mod}` : selectedDecryptor.te_mod}
                </RhineBadge>
                <RhineBadge tone="green">流程修正 +{selectedDecryptor.runs_mod}</RhineBadge>
              </div>
            </div>
          )}

          <label className="flex items-center gap-2 text-[12px] text-[var(--text-secondary)]">
            <span className="shrink-0">材料机库</span>
            <select
              value={matHangarId}
              onChange={(e) => setMatHangarId(e.target.value)}
              className="flex-1 h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
            >
              <option value="">默认</option>
              {hangars.map((h) => (
                <option key={h.id} value={String(h.id)}>
                  {getHangarDisplayLabel(h)}
                </option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-2 text-[12px] text-[var(--text-secondary)]">
            <span className="shrink-0">入库机库</span>
            <select
              value={depositHangarId}
              onChange={(e) => setDepositHangarId(e.target.value)}
              className="flex-1 h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
            >
              <option value="">默认</option>
              {hangars.map((h) => (
                <option key={h.id} value={String(h.id)}>
                  {getHangarDisplayLabel(h)}
                </option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-2 text-[12px] text-[var(--text-secondary)]">
            <span className="shrink-0">贸易枢纽</span>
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
            label="作业设施"
            placeholder="可选（留空自动回填）"
            value={facility}
            onChange={(e) => setFacility(e.target.value)}
            className="w-full"
          />
          <div className="col-span-2">
            <RhineInput
              label="备注"
              placeholder="可选生产说明"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              className="w-full"
            />
          </div>
        </div>

        {/* 研究费用估算预览 */}
        <div className="p-2.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[11px] text-[var(--text-secondary)]">研究 / 拷贝系统费用估算预览</span>
            <RhineButton size="compact" disabled={costLoading} onClick={() => void handleEstimateCost()}>
              {costLoading ? "估算中..." : "估算费用与工时"}
            </RhineButton>
          </div>
          {costError && <div className="text-[11px] text-[var(--accent-red)]">{costError}</div>}
          {costPreview && (
            <div className="text-[11px] text-[var(--text-primary)] flex items-center gap-3 flex-wrap">
              <span>
                单流程估算费：<b className="font-mono text-[var(--primary)]">{fmtIsk(Number(costPreview.cost_per_run ?? 0), 2)} ISK</b>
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

/* ============================================================================
 * 2. 编辑生产计划弹窗 (PlanEditDialog — 运行中快照保护 + 发明解码器 + materials_ready)
 * ========================================================================== */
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

/* ============================================================================
 * 3. 下线完成确认弹窗 (CompletePlansDialog — preflight + 逐行机库 + 发明回填 + complete-batch)
 * ========================================================================== */
interface PreflightPlanItem {
  plan_id: number;
  name: string;
  status: string;
  activity: string;
  deposit_hangar_id?: number | null;
  bp_short?: string | null;
  needs_invention_outcome?: boolean;
  invention?: {
    plan_id?: number;
    planId?: number;
    name?: string;
    product_name?: string;
    attempts?: number;
    decryptor?: string;
    runs_per_bpc?: number;
    runsPerBpc?: number;
    default_successes?: number;
    defaultSuccesses?: number;
  } | null;
}

interface PreflightResp {
  plans?: PreflightPlanItem[];
  count?: number;
  shortfalls?: { plan_id: number; name: string; reason: string }[];
  has_bp_short?: boolean;
  inventions?: Record<string, unknown>[];
  has_pending_inventions?: boolean;
  hangars?: HangarOption[];
  default_deposit_hangar_id?: number | null;
}

interface CompletePlansDialogProps {
  open: boolean;
  plans: IndustryPlanRow[];
  onOpenChange: (open: boolean) => void;
  onCompleted: (summary: string) => void;
  onError?: (title: string, detail: string) => void;
}

export const CompletePlansDialog: React.FC<CompletePlansDialogProps> = ({
  open,
  plans,
  onOpenChange,
  onCompleted,
  onError,
}) => {
  const [loading, setLoading] = useState(false);
  const [preflight, setPreflight] = useState<PreflightResp | null>(null);
  const [rowHangars, setRowHangars] = useState<Record<number, number | "">>({});
  const [allowBpShort, setAllowBpShort] = useState(false);
  const [outcomes, setOutcomes] = useState<Record<number, InventionOutcomeResult>>({});
  const [outcomeListOpen, setOutcomeListOpen] = useState(false);
  const [outcomeSingleOpen, setOutcomeSingleOpen] = useState(false);
  const [pendingSubmitAfterOutcome, setPendingSubmitAfterOutcome] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const onErrorRef = useRef(onError);
  onErrorRef.current = onError;
  const planIdsKey = plans.map((p) => p.id).join(",");

  useEffect(() => {
    if (!open || !planIdsKey) return;
    setLoading(true);
    setAllowBpShort(false);
    setOutcomes({});
    setPendingSubmitAfterOutcome(false);
    void apiSend<PreflightResp>("POST", "/api/industry/plans/complete-preflight", {
      plan_ids: planIdsKey.split(",").map(Number),
    })
      .then((res) => {
        setPreflight(res);
        const defHid = res.default_deposit_hangar_id ?? "";
        const map: Record<number, number | ""> = {};
        for (const item of res.plans ?? []) {
          map[item.plan_id] = item.deposit_hangar_id ?? defHid;
        }
        setRowHangars(map);
      })
      .catch((err) => {
        onErrorRef.current?.("下线预检失败", String(err));
        setPreflight(null);
      })
      .finally(() => setLoading(false));
  }, [open, planIdsKey]);

  const preflightItems = preflight?.plans ?? [];
  const hangars = preflight?.hangars ?? [];
  const shortfalls = preflight?.shortfalls ?? [];

  const inventionListRows: InventionListRow[] = useMemo(() => {
    const rows: InventionListRow[] = [];
    for (const item of preflightItems) {
      if (!item.needs_invention_outcome) continue;
      const inv = item.invention;
      const matchedPlan = plans.find((p) => p.id === item.plan_id);
      const fallbackAttempts = Math.max(
        1,
        Number(matchedPlan?.runs ?? 1) * Math.max(1, Number(matchedPlan?.parallels ?? 1))
      );
      rows.push({
        planId: item.plan_id,
        name: String(inv?.name ?? inv?.product_name ?? item.name),
        attempts: Math.max(1, Number(inv?.attempts ?? fallbackAttempts)),
        decryptor: inv?.decryptor ? String(inv.decryptor) : undefined,
        runsPerBpc: Math.max(1, Number(inv?.runs_per_bpc ?? inv?.runsPerBpc ?? 1)),
        defaultSuccesses:
          inv?.default_successes ?? inv?.defaultSuccesses ?? undefined,
      });
    }
    return rows;
  }, [preflightItems, plans]);

  const singleInvPlan = useMemo(() => {
    if (inventionListRows.length !== 1) return null;
    const row = inventionListRows[0];
    const p = plans.find((x) => x.id === row.planId);
    return {
      id: row.planId,
      product_name: row.name,
      runs: row.attempts,
      parallels: 1,
      me: p?.me_level ?? p?.me ?? 2,
      te: p?.te_level ?? p?.te ?? 4,
    };
  }, [inventionListRows, plans]);

  const missingOutcomeCount = inventionListRows.filter((r) => !(r.planId in outcomes)).length;

  const submitBatch = async (finalOutcomes: Record<number, InventionOutcomeResult>) => {
    if (plans.length === 0) return;
    setSubmitting(true);
    try {
      const items = (preflightItems.length > 0 ? preflightItems : plans.map((p) => ({ plan_id: p.id }))).map((it) => ({
        plan_id: it.plan_id,
        deposit_hangar_id: rowHangars[it.plan_id] ? Number(rowHangars[it.plan_id]) : null,
      }));
      const outcomesPayload: Record<string, { actual_bpc_count: number; actual_output_runs: number }> = {};
      for (const [k, v] of Object.entries(finalOutcomes)) {
        outcomesPayload[String(k)] = {
          actual_bpc_count: v.actualBpcCount,
          actual_output_runs: v.actualOutputRuns,
        };
      }
      const res = await apiSend<{
        ok?: boolean;
        completed?: number;
        deposited?: number;
        failed?: unknown[];
        notices?: string[];
      }>("POST", "/api/industry/plans/complete-batch", {
        items,
        default_deposit_hangar_id: preflight?.default_deposit_hangar_id ?? undefined,
        allow_bp_short: allowBpShort,
        outcomes: outcomesPayload,
      });
      if (Array.isArray(res.failed) && res.failed.length > 0) {
        onError?.(
          "部分计划下线失败",
          res.failed.map((f) => (typeof f === "string" ? f : JSON.stringify(f))).join(" | ")
        );
      }
      const msg = `已完成 ${Number(res.completed ?? 0)}/${plans.length} 条计划，入库 ${Number(res.deposited ?? 0)} 项`;
      onCompleted(msg);
      onOpenChange(false);
    } catch (err) {
      onError?.("批量下线失败", String(err));
    } finally {
      setSubmitting(false);
    }
  };

  const handleConfirm = () => {
    if (inventionListRows.length > 0 && missingOutcomeCount > 0) {
      setPendingSubmitAfterOutcome(true);
      if (inventionListRows.length === 1) setOutcomeSingleOpen(true);
      else setOutcomeListOpen(true);
      return;
    }
    void submitBatch(outcomes);
  };

  const setAllHangars = (hid: number | "") => {
    setRowHangars((prev) => {
      const next: Record<number, number | ""> = { ...prev };
      for (const it of preflightItems) next[it.plan_id] = hid;
      return next;
    });
  };

  return (
    <>
      <RhineDialog
        open={open}
        onOpenChange={onOpenChange}
        title="下线完成确认"
        subtitle={`共 ${plans.length} 条计划 · 已接入预检与逐行入库`}
        width={740}
        footer={
          <div className="flex items-center justify-between w-full gap-2 flex-wrap">
            <div className="flex items-center gap-2">
              {inventionListRows.length > 0 && (
                <RhineButton
                  size="compact"
                  onClick={() => {
                    setPendingSubmitAfterOutcome(false);
                    if (inventionListRows.length === 1) setOutcomeSingleOpen(true);
                    else setOutcomeListOpen(true);
                  }}
                >
                  {missingOutcomeCount > 0
                    ? `回填发明结果 (${missingOutcomeCount} 条待填)`
                    : "修改发明回填结果"}
                </RhineButton>
              )}
            </div>
            <div className="flex items-center gap-2">
              <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
              <RhineButton
                variant="primary"
                disabled={submitting || loading || plans.length === 0}
                onClick={handleConfirm}
              >
                {submitting ? "下线中..." : missingOutcomeCount > 0 ? "回填发明并下线" : "确认下线入库"}
              </RhineButton>
            </div>
          </div>
        }
      >
        <div className="space-y-3 text-[12px]">
          {loading ? (
            <div className="py-10 text-center text-[var(--text-secondary)]">正在执行下线预检（蓝图缺口 / 待回填发明）...</div>
          ) : (
            <>
              {preflight?.has_bp_short && (
                <div className="p-2.5 bg-[var(--accent-red)]/10 border border-[var(--accent-red)]/40 rounded-[2px] space-y-1 text-[11px] text-[var(--accent-red)]">
                  <div className="font-semibold">检测到 {shortfalls.length} 条计划存在蓝图流程缺口：</div>
                  <div className="max-h-20 overflow-auto space-y-0.5">
                    {shortfalls.map((s) => (
                      <div key={s.plan_id}>
                        #{s.plan_id} {s.name}：{s.reason}
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <div className="max-h-60 overflow-auto border border-[var(--border)] rounded-[2px]">
                <table className="w-full text-left border-collapse text-[12px]">
                  <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[var(--text-secondary)] border-b border-[var(--border)]">
                    <tr>
                      <th className="px-2.5 py-1.5">计划</th>
                      <th className="px-2 py-1.5 w-20">活动</th>
                      <th className="px-2 py-1.5 w-36">预检状态</th>
                      <th className="px-2 py-1.5 w-52">产出入库机库</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border)]/50">
                    {(preflightItems.length > 0
                      ? preflightItems
                      : plans.map((p) => ({
                          plan_id: p.id,
                          name: p.product_name ?? p.bp_name ?? `#${p.id}`,
                          status: p.status ?? "",
                          activity: p.activity ?? "manufacturing",
                          deposit_hangar_id: p.deposit_hangar_id ?? null,
                          bp_short: null,
                          needs_invention_outcome: false,
                        }))
                    ).map((it) => {
                      const invFilled = outcomes[it.plan_id];
                      return (
                        <tr key={it.plan_id} className="hover:bg-[var(--bg-hover)]/30">
                          <td className="px-2.5 py-1.5 text-[var(--text-primary)] truncate max-w-[220px]" title={it.name}>
                            #{it.plan_id} {it.name}
                          </td>
                          <td className="px-2 py-1.5 text-[var(--text-secondary)]">
                            {ACTIVITY_LABELS[it.activity] ?? it.activity}
                          </td>
                          <td className="px-2 py-1.5">
                            <div className="flex items-center gap-1 flex-wrap">
                              {it.bp_short ? <RhineBadge tone="red">缺蓝图</RhineBadge> : <RhineBadge tone="green">就绪</RhineBadge>}
                              {it.needs_invention_outcome && (
                                <RhineBadge tone={invFilled ? "cyan" : "yellow"}>
                                  {invFilled ? `已填 ${invFilled.actualBpcCount}张` : "待填发明"}
                                </RhineBadge>
                              )}
                            </div>
                          </td>
                          <td className="px-2 py-1.5">
                            <select
                              value={rowHangars[it.plan_id] ?? ""}
                              onChange={(e) =>
                                setRowHangars((prev) => ({
                                  ...prev,
                                  [it.plan_id]: e.target.value ? Number(e.target.value) : "",
                                }))
                              }
                              className="w-full h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
                            >
                              <option value="">默认入库机库</option>
                              {hangars.map((h) => (
                                <option key={h.id} value={h.id}>
                                  {getHangarDisplayLabel(h)}
                                </option>
                              ))}
                            </select>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              {hangars.length > 0 && (
                <div className="flex items-center gap-2 text-[var(--text-secondary)]">
                  <span className="shrink-0">统一设为：</span>
                  <select
                    defaultValue=""
                    onChange={(e) => {
                      if (!e.target.value) return;
                      setAllHangars(Number(e.target.value));
                    }}
                    className="h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
                  >
                    <option value="">选择机库以批量覆盖全部行...</option>
                    {hangars.map((h) => (
                      <option key={h.id} value={h.id}>
                        {getHangarDisplayLabel(h)}
                      </option>
                    ))}
                  </select>
                </div>
              )}

              <label className="flex items-center gap-2 text-[var(--text-secondary)] cursor-pointer">
                <input
                  type="checkbox"
                  checked={allowBpShort}
                  onChange={(e) => setAllowBpShort(e.target.checked)}
                  className="accent-[var(--primary)]"
                />
                允许 BPC 流程缺口强行完成（缺口记入审计列）
              </label>
            </>
          )}
        </div>
      </RhineDialog>

      <InventionOutcomeDialog
        open={outcomeSingleOpen}
        plan={singleInvPlan}
        deferSubmit={true}
        onOpenChange={setOutcomeSingleOpen}
        onError={(m) => onError?.("发明回填错误", m)}
        onCompleted={(res) => {
          if (!res) return;
          const next = { ...outcomes, [res.planId]: res };
          setOutcomes(next);
          if (pendingSubmitAfterOutcome) {
            setPendingSubmitAfterOutcome(false);
            void submitBatch(next);
          }
        }}
      />

      <InventionOutcomeListDialog
        open={outcomeListOpen}
        rows={inventionListRows}
        onOpenChange={setOutcomeListOpen}
        onConfirm={(results) => {
          const next = { ...outcomes };
          for (const r of results) next[r.planId] = r;
          setOutcomes(next);
          if (pendingSubmitAfterOutcome) {
            setPendingSubmitAfterOutcome(false);
            void submitBatch(next);
          }
        }}
      />
    </>
  );
};

/* ============================================================================
 * 4. 成本核算详情弹窗 (CostBreakdownDialog)
 * ========================================================================== */
interface CostMaterialRow {
  type_id?: number;
  name?: string;
  type_name?: string;
  base_qty?: number;
  reduction_pct?: number;
  total_qty?: number;
  quantity?: number;
  qty?: number;
  unit_price?: number;
  price?: number;
  make_cost?: number | null;
  subtotal?: number;
  cost?: number;
  total?: number;
}

interface CostBreakdownDto {
  plan_id: number;
  product_name?: string;
  activity?: string;
  is_science?: boolean;
  is_cost_only?: boolean;
  total_cost?: number;
  unit_research_cost?: number;
  breakdown?: Record<string, unknown>;
  runs?: number;
  parallels?: number;
  total_mult?: number;
  material_cost?: number;
  profit?: number;
  margin?: number;
  market_margin?: number;
  isk_per_hour?: number;
  hours?: number;
  score?: number;
  daily_output?: number;
  materials?: CostMaterialRow[];
  metrics?: Record<string, unknown>;
}

interface CostBreakdownDialogProps {
  open: boolean;
  planId: number | null;
  onOpenChange: (open: boolean) => void;
}

export const CostBreakdownDialog: React.FC<CostBreakdownDialogProps> = ({ open, planId, onOpenChange }) => {
  const [data, setData] = useState<CostBreakdownDto | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open || !planId) return;
    setLoading(true);
    setError("");
    void apiGet<CostBreakdownDto>(`/api/industry/plans/${planId}/cost-breakdown`)
      .then((res) => setData(res))
      .catch((err) => setError(String(err)))
      .finally(() => setLoading(false));
  }, [open, planId]);

  const materials: CostMaterialRow[] = Array.isArray(data?.materials)
    ? data.materials
    : Array.isArray(data?.metrics?.materials)
    ? (data.metrics.materials as CostMaterialRow[])
    : [];

  const isSci = Boolean(data?.is_science);
  const isInvention = data?.activity === "invention";
  const bd = (data?.breakdown ?? {}) as Record<string, unknown>;
  const sciMatCost = Number(bd.material_cost ?? data?.material_cost ?? 0);
  const sciFee = Number(bd.installation_fee ?? 0);
  const sciTotal = Number(data?.total_cost ?? bd.total_cost ?? sciMatCost + sciFee);
  const sciUnit = Number(data?.unit_research_cost ?? bd.unit_research_cost ?? 0);
  const sciRate = Number(bd.success_rate ?? 0);
  const sciExpRuns = Number(bd.expected_runs ?? 0);
  const sciTimePerJob = Number(bd.time_per_job ?? 0);
  const sciTotalTime = Number(bd.total_time ?? 0);
  const sciDownstreamAvail = Boolean(bd.downstream_available);
  const sciDownstreamMargin = Number(bd.expected_margin_pct ?? data?.margin ?? 0);
  const sciDownstreamName = String(bd.downstream_product_name ?? "");
  const sciOutMe = Number(bd.output_me ?? 2);
  const sciOutTe = Number(bd.output_te ?? 4);
  const sciDecryptor = String(bd.decryptor ?? "");
  const sciSkills = String(bd.skills ?? "");

  return (
    <RhineDialog open={open} onOpenChange={onOpenChange} title={`成本核算详情 #${planId ?? ""}`} subtitle={data?.product_name} width={760}>
      {loading ? (
        <div className="py-10 text-center text-[12px] text-[var(--text-secondary)]">正在核算成本明细...</div>
      ) : error ? (
        <div className="py-6 text-[12px] text-[var(--accent-red)]">{error}</div>
      ) : data ? (
        <div className="space-y-3 text-[12px]">
          {isSci && isInvention ? (
            <>
              <div className="grid grid-cols-4 gap-2">
                <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                  <div className="text-[11px] text-[var(--text-secondary)]">总投入成本</div>
                  <div className="text-[14px] font-semibold text-[var(--text-bright)]">{fmtIsk(sciTotal)}</div>
                  <div className="text-[10px] text-[var(--text-secondary)]">材料 {fmtIsk(sciMatCost)} + 费 {fmtIsk(sciFee)}</div>
                </div>
                <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                  <div className="text-[11px] text-[var(--text-secondary)]">单流程发明费</div>
                  <div className="text-[14px] font-semibold text-[var(--primary)]">{fmtIsk(sciUnit)}</div>
                  <div className="text-[10px] text-[var(--text-secondary)]">期望产出 {sciExpRuns.toFixed(1)} 流程</div>
                </div>
                <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                  <div className="text-[11px] text-[var(--text-secondary)]">成功率 & 产物 ME/TE</div>
                  <div className="text-[14px] font-semibold text-[var(--accent-cyan)]">
                    {(sciRate * 100).toFixed(1)}% · {sciOutMe}/{sciOutTe}
                  </div>
                  <div className="text-[10px] text-[var(--text-secondary)]">{sciDecryptor || "不使用解码器"}</div>
                </div>
                <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                  <div className="text-[11px] text-[var(--text-secondary)]">下游 T2 预期利润率</div>
                  <div
                    className={`text-[14px] font-semibold ${
                      !sciDownstreamAvail
                        ? "text-[var(--text-secondary)]"
                        : sciDownstreamMargin >= 0
                        ? "text-[var(--accent-green)]"
                        : "text-[var(--accent-red)]"
                    }`}
                  >
                    {sciDownstreamAvail ? `${sciDownstreamMargin.toFixed(1)}%` : "—"}
                  </div>
                  <div className="text-[10px] text-[var(--text-secondary)] truncate">{sciDownstreamName || "含发明分摊"}</div>
                </div>
              </div>
              <div className="flex items-center gap-3 text-[11px] text-[var(--text-secondary)] flex-wrap px-2 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
                <span>基础概率: {((Number(bd.base_probability ?? 0)) * 100).toFixed(1)}%</span>
                {sciSkills && <span>技能: {sciSkills}</span>}
                <span>单次时长: {fmtDurationSec(sciTimePerJob)}</span>
                <span>总工期: {fmtDurationSec(sciTotalTime)}</span>
                <span>单张流程: {fmtNum(Number(bd.runs_per_bpc ?? 1))}</span>
                <span>尝试次数: {fmtNum(Number(bd.attempts ?? 0))}</span>
              </div>
            </>
          ) : isSci ? (
            <>
              <div className="grid grid-cols-4 gap-2">
                <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                  <div className="text-[11px] text-[var(--text-secondary)]">材料成本</div>
                  <div className="text-[14px] font-semibold text-[var(--text-bright)]">{fmtIsk(sciMatCost)}</div>
                </div>
                <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                  <div className="text-[11px] text-[var(--text-secondary)]">系统安装费</div>
                  <div className="text-[14px] font-semibold text-[var(--text-bright)]">{fmtIsk(sciFee)}</div>
                </div>
                <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                  <div className="text-[11px] text-[var(--text-secondary)]">总投入成本</div>
                  <div className="text-[14px] font-semibold text-[var(--primary)]">{fmtIsk(sciTotal)}</div>
                </div>
                <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                  <div className="text-[11px] text-[var(--text-secondary)]">
                    {data.activity === "copying" ? "单流程拷贝费" : "单级研究费"}
                  </div>
                  <div className="text-[14px] font-semibold text-[var(--accent-cyan)]">{fmtIsk(sciUnit)}</div>
                </div>
              </div>
              <div className="flex items-center gap-3 text-[11px] text-[var(--text-secondary)] flex-wrap px-2 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
                <span>活动: {ACTIVITY_LABELS[data.activity ?? ""] ?? data.activity}</span>
                <span>单次时长: {fmtDurationSec(sciTimePerJob)}</span>
                <span>总工期: {fmtDurationSec(sciTotalTime)}</span>
                <span>SCI: {(Number(bd.sci ?? 0) * 100).toFixed(2)}%</span>
                <span className="text-[var(--accent-yellow)]">前置/升值成本作业，不直接产生市场销售收入</span>
              </div>
            </>
          ) : (
            <div className="grid grid-cols-4 gap-2">
              <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                <div className="text-[11px] text-[var(--text-secondary)]">材料成本</div>
                <div className="text-[14px] font-semibold text-[var(--text-bright)]">{fmtIsk(data.material_cost)}</div>
              </div>
              <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                <div className="text-[11px] text-[var(--text-secondary)]">预估利润</div>
                <div className={`text-[14px] font-semibold ${(data.profit ?? 0) >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}`}>
                  {fmtIsk(data.profit)}
                </div>
              </div>
              <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                <div className="text-[11px] text-[var(--text-secondary)]">利润率 / 市价</div>
                <div className="text-[14px] font-semibold text-[var(--accent-cyan)]">
                  {Number(data.margin ?? 0).toFixed(1)}% / {Number(data.market_margin ?? 0).toFixed(1)}%
                </div>
              </div>
              <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                <div className="text-[11px] text-[var(--text-secondary)]">ISK / 小时</div>
                <div className="text-[14px] font-semibold text-[var(--accent-yellow)]">{fmtIsk(data.isk_per_hour)}</div>
              </div>
            </div>
          )}

          <div className="flex items-center gap-3 text-[11px] text-[var(--text-secondary)] flex-wrap">
            <span>流程: {fmtNum(data.runs)}</span>
            <span>并行: {fmtNum(data.parallels)}</span>
            <span>总倍率: {fmtNum(data.total_mult)}</span>
            <span>工时: {Number(data.hours ?? 0).toFixed(2)}h</span>
            <span>日产: {fmtNum(data.daily_output)}</span>
            <span>评分: {Number(data.score ?? 0).toFixed(2)}</span>
          </div>

          {materials.length > 0 && (
            <div className="border border-[var(--border)] rounded-[2px] overflow-auto max-h-[52vh]">
              <table className="w-full text-left border-collapse">
                <thead className="sticky top-0 bg-[var(--bg-surface)] text-[11px] text-[var(--text-secondary)]">
                  <tr>
                    <th className="px-2 py-1.5 border-b border-[var(--border)]">材料</th>
                    <th className="px-2 py-1.5 border-b border-[var(--border)] text-right">基准</th>
                    <th className="px-2 py-1.5 border-b border-[var(--border)] text-right">降幅</th>
                    <th className="px-2 py-1.5 border-b border-[var(--border)] text-right">需求总量</th>
                    <th className="px-2 py-1.5 border-b border-[var(--border)] text-right">单价</th>
                    <th className="px-2 py-1.5 border-b border-[var(--border)] text-right">自制成本/件</th>
                    <th className="px-2 py-1.5 border-b border-[var(--border)] text-right">小计</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)]/50">
                  {materials.map((m, i) => (
                    <tr key={i} className="hover:bg-[var(--bg-hover)]/40">
                      <td className="px-2 py-1">{String(m.name ?? m.type_name ?? m.type_id ?? "—")}</td>
                      <td className="px-2 py-1 text-right font-mono text-[var(--text-secondary)]">
                        {m.base_qty != null ? fmtNum(Number(m.base_qty)) : "—"}
                      </td>
                      <td className="px-2 py-1 text-right font-mono text-[var(--accent-cyan)]">
                        {m.reduction_pct != null ? `-${Number(m.reduction_pct).toFixed(1)}%` : "—"}
                      </td>
                      <td className="px-2 py-1 text-right font-mono">
                        {fmtNum(Number(m.total_qty ?? m.quantity ?? m.qty ?? 0))}
                      </td>
                      <td className="px-2 py-1 text-right font-mono">{fmtIsk(Number(m.unit_price ?? m.price ?? 0))}</td>
                      <td className="px-2 py-1 text-right font-mono text-[var(--text-secondary)]">
                        {m.make_cost != null ? fmtIsk(Number(m.make_cost)) : "—"}
                      </td>
                      <td className="px-2 py-1 text-right font-mono">
                        {fmtIsk(Number(m.subtotal ?? m.cost ?? m.total ?? 0))}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      ) : null}
    </RhineDialog>
  );
};

/* ============================================================================
 * 5. 四类汇总表弹窗 (SummaryTableDialog)
 * ========================================================================== */
interface SummaryTableDialogProps {
  open: boolean;
  kind: "blueprints" | "materials" | "outputs" | null;
  onOpenChange: (open: boolean) => void;
}

const SUMMARY_TITLES: Record<string, string> = {
  blueprints: "蓝图需求汇总",
  materials: "活跃填料汇总",
  outputs: "产出价值汇总",
};

export const SummaryTableDialog: React.FC<SummaryTableDialogProps> = ({ open, kind, onOpenChange }) => {
  const [items, setItems] = useState<Record<string, unknown>[]>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!open || !kind) return;
    setLoading(true);
    void apiGet<{ items?: Record<string, unknown>[] }>(`/api/industry/summary/${kind}`)
      .then((res) => setItems(res.items ?? []))
      .catch(() => setItems([]))
      .finally(() => setLoading(false));
  }, [open, kind]);

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={kind ? SUMMARY_TITLES[kind] : "汇总表"}
      subtitle={`共 ${items.length} 条`}
      width={820}
    >
      {loading ? (
        <div className="py-10 text-center text-[12px] text-[var(--text-secondary)]">加载汇总数据中...</div>
      ) : items.length === 0 ? (
        <div className="py-10 text-center text-[12px] text-[var(--text-secondary)]">暂无汇总记录</div>
      ) : (
        <div className="border border-[var(--border)] rounded-[2px] overflow-auto max-h-[60vh]">
          <table className="w-full text-[12px] border-collapse">
            <thead className="sticky top-0 bg-[var(--bg-surface)] text-[11px] text-[var(--text-secondary)]">
              {kind === "blueprints" ? (
                <tr>
                  <th className="px-2.5 py-1.5 text-left border-b border-[var(--border)]">蓝图</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">需求流程</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">拥有 BPO / BPC</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">可用流程</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">最高 ME/TE</th>
                  <th className="px-2.5 py-1.5 text-left border-b border-[var(--border)]">来源</th>
                </tr>
              ) : kind === "materials" ? (
                <tr>
                  <th className="px-2.5 py-1.5 text-left border-b border-[var(--border)]">材料</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">需求</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">库存</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">缺口</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">单价</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">缺口估值</th>
                </tr>
              ) : (
                <tr>
                  <th className="px-2.5 py-1.5 text-left border-b border-[var(--border)]">产品</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">总产出</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">产出估值</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">预估利润</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">利润率</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">溢出 / 状态</th>
                </tr>
              )}
            </thead>
            <tbody className="divide-y divide-[var(--border)]/50">
              {items.map((r, i) =>
                kind === "blueprints" ? (
                  <tr key={i} className="hover:bg-[var(--bg-hover)]/40">
                    <td className="px-2.5 py-1.5">{String(r.name ?? r.blueprint_type_id ?? "—")}</td>
                    <td className="px-2.5 py-1.5 text-right font-mono">{fmtNum(Number(r.needed_runs ?? 0))}</td>
                    <td className="px-2.5 py-1.5 text-right font-mono">
                      {fmtNum(Number(r.bpo_count ?? 0))} / {fmtNum(Number(r.bpc_count ?? 0))}
                    </td>
                    <td className="px-2.5 py-1.5 text-right font-mono">
                      {String(r.available_runs_text ?? fmtNum(Number(r.total_runs ?? r.bpc_runs ?? 0)))}
                    </td>
                    <td className="px-2.5 py-1.5 text-right font-mono text-[var(--text-secondary)]">
                      {Number(r.best_me ?? 0)} / {Number(r.best_te ?? 0)}
                    </td>
                    <td className="px-2.5 py-1.5 text-[var(--text-secondary)] truncate max-w-[160px]">
                      {String(r.source || "—")}
                    </td>
                  </tr>
                ) : kind === "materials" ? (
                  <tr key={i} className="hover:bg-[var(--bg-hover)]/40">
                    <td className="px-2.5 py-1.5">{String(r.name ?? r.type_id ?? "—")}</td>
                    <td className="px-2.5 py-1.5 text-right font-mono">{fmtNum(Number(r.needed ?? 0))}</td>
                    <td className="px-2.5 py-1.5 text-right font-mono">{fmtNum(Number(r.in_stock ?? 0))}</td>
                    <td className={`px-2.5 py-1.5 text-right font-mono ${Number(r.missing ?? 0) > 0 ? "text-[var(--accent-red)]" : "text-[var(--accent-green)]"}`}>
                      {fmtNum(Number(r.missing ?? 0))}
                    </td>
                    <td className="px-2.5 py-1.5 text-right font-mono">{fmtIsk(Number(r.unit_price ?? 0))}</td>
                    <td className="px-2.5 py-1.5 text-right font-mono">{fmtIsk(Number(r.missing_cost ?? 0))}</td>
                  </tr>
                ) : (
                  <tr key={i} className="hover:bg-[var(--bg-hover)]/40">
                    <td className="px-2.5 py-1.5">{String(r.plan_name ?? r.product_name ?? r.name ?? "—")}</td>
                    <td className="px-2.5 py-1.5 text-right font-mono">{fmtNum(Number(r.total_qty ?? r.total_output ?? r.output_qty ?? 0))}</td>
                    <td className="px-2.5 py-1.5 text-right font-mono">{fmtIsk(Number(r.plan_value ?? r.material_cost ?? 0))}</td>
                    <td className="px-2.5 py-1.5 text-right font-mono">{fmtIsk(Number(r.profit ?? 0))}</td>
                    <td className={`px-2.5 py-1.5 text-right font-mono ${Number(r.margin_pct ?? r.margin ?? 0) >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}`}>
                      {Number(r.margin_pct ?? r.margin ?? 0).toFixed(1)}%
                    </td>
                    <td className="px-2.5 py-1.5 text-right">{String(r.overflow_text || r.status || "—")}</td>
                  </tr>
                )
              )}
            </tbody>
          </table>
        </div>
      )}
    </RhineDialog>
  );
};

/* ============================================================================
 * 6. 人物产线占用总览 (CharUsageDialog)
 * ========================================================================== */
interface OccupancyRow {
  name: string;
  statusText: string;
  statusToken: string;
  lines: { line: string; label: string; active: number; max: number; cap: number }[];
}

interface CharUsageDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export const CharUsageDialog: React.FC<CharUsageDialogProps> = ({ open, onOpenChange }) => {
  const [summary, setSummary] = useState("");
  const [rows, setRows] = useState<OccupancyRow[]>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!open) return;
    setLoading(true);
    void apiGet<{ summary?: string; rows?: OccupancyRow[] }>("/api/industry/summary/char_usage")
      .then((res) => {
        setSummary(res.summary ?? "");
        setRows(res.rows ?? []);
      })
      .catch(() => setRows([]))
      .finally(() => setLoading(false));
  }, [open]);

  return (
    <RhineDialog open={open} onOpenChange={onOpenChange} title="人物产线占用总览" subtitle={summary} width={660}>
      {loading ? (
        <div className="py-10 text-center text-[12px] text-[var(--text-secondary)]">计算占用快照中...</div>
      ) : rows.length === 0 ? (
        <div className="py-10 text-center text-[12px] text-[var(--text-secondary)]">暂无人物产线配置</div>
      ) : (
        <div className="space-y-2.5">
          {rows.map((r) => (
            <div key={r.name} className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-[12px] font-semibold text-[var(--text-bright)]">{r.name}</span>
                <RhineBadge tone={r.statusToken === "ACCENT_RED" ? "red" : r.statusToken === "ACCENT_GREEN" ? "green" : "primary"}>
                  {r.statusText}
                </RhineBadge>
              </div>
              <div className="grid grid-cols-3 gap-2 text-[11px]">
                {r.lines.map((ln) => {
                  const pct = ln.max > 0 ? Math.min(100, (ln.active / ln.max) * 100) : 0;
                  return (
                    <div key={ln.line} className="space-y-1">
                      <div className="flex justify-between text-[var(--text-secondary)]">
                        <span>{ln.label}</span>
                        <span>
                          {ln.active}/{ln.max}
                        </span>
                      </div>
                      <div className="h-2 bg-[var(--bg-dark)] border border-[var(--border)]/60 rounded-[1px] overflow-hidden">
                        <div
                          className={`h-full ${ln.active > ln.max ? "bg-[var(--accent-red)]" : "bg-[var(--primary)]"}`}
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      )}
    </RhineDialog>
  );
};

/* ============================================================================
 * 7. 部分启动弹窗 (PartialStartDialog)
 * ========================================================================== */
interface PartialStartDialogProps {
  open: boolean;
  plan: IndustryPlanRow | null;
  onOpenChange: (open: boolean) => void;
  onStarted: () => void;
  onError?: (title: string, detail: string) => void;
}

export const PartialStartDialog: React.FC<PartialStartDialogProps> = ({
  open,
  plan,
  onOpenChange,
  onStarted,
  onError,
}) => {
  const maxLines = Math.max(1, (plan?.parallels ?? 2) - 1);
  const [lines, setLines] = useState("1");
  const [charName, setCharName] = useState("");
  const [allowShort, setAllowShort] = useState(false);
  const [allowBpShort, setAllowBpShort] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (!plan) return;
    setLines("1");
    setCharName(String(plan.char_name ?? plan.character ?? ""));
    setAllowShort(false);
    setAllowBpShort(false);
  }, [plan]);

  const handleConfirm = async () => {
    if (!plan) return;
    const n = Number(lines);
    if (!Number.isInteger(n) || n < 1 || n > maxLines) {
      onError?.("参数无效", `线数必须在 1 到 ${maxLines} 之间`);
      return;
    }
    setSubmitting(true);
    try {
      const res = await apiSend<{ ok?: boolean; message?: string }>("POST", `/api/industry/plans/${plan.id}/status`, {
        action: "partial_start",
        lines: n,
        char_name: charName.trim() || undefined,
        allow_short: allowShort,
        allow_bp_short: allowBpShort,
      });
      if (!res.ok) {
        onError?.("部分启动失败", res.message || "未知错误");
      } else {
        onStarted();
        onOpenChange(false);
      }
    } catch (err) {
      onError?.("部分启动失败", String(err));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={plan ? `部分启动 #${plan.id}` : "部分启动"}
      subtitle={plan ? `${plan.product_name ?? ""}（当前并行 ${plan.parallels ?? 1} 线）` : undefined}
      width={460}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton variant="primary" disabled={submitting} onClick={() => void handleConfirm()}>
            {submitting ? "拆分启动中..." : "拆分并启动"}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        <RhineInput
          label={`本次启动线数 (1 ~ ${maxLines})`}
          type="number"
          min={1}
          max={maxLines}
          value={lines}
          onChange={(e) => setLines(e.target.value)}
          className="w-28"
        />
        <RhineInput label="执行人物" value={charName} onChange={(e) => setCharName(e.target.value)} className="w-full" />
        <div className="flex flex-col gap-1.5 text-[var(--text-secondary)]">
          <label className="flex items-center gap-2 cursor-pointer">
            <input type="checkbox" checked={allowShort} onChange={(e) => setAllowShort(e.target.checked)} className="accent-[var(--primary)]" />
            <span>允许材料缺口强行启动</span>
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input type="checkbox" checked={allowBpShort} onChange={(e) => setAllowBpShort(e.target.checked)} className="accent-[var(--primary)]" />
            <span>允许蓝图缺口强行启动</span>
          </label>
        </div>
      </div>
    </RhineDialog>
  );
};

/* ============================================================================
 * 8. 蓝图绑定选择器弹窗 (BlueprintPickerDialog) — GET/PUT /plans/{id}/blueprints
 * ========================================================================== */
interface BlueprintPickerOption {
  id: number;
  is_bpo: boolean;
  type_label: string;
  me_level: number;
  te_level: number;
  available_runs: number | null;
  available_runs_text: string;
  hangar_id?: number | null;
  hangar_name: string;
  bound: boolean;
  occupied: boolean;
  disabled: boolean;
  runs_short: boolean;
  status: string;
  status_token: string;
}

interface BlueprintPickerData {
  plan_id: number;
  activity?: string;
  blueprint_type_id?: number | null;
  name?: string;
  is_blueprint?: boolean;
  kind_label?: string;
  need: number;
  runs: number;
  bound_ids: number[];
  capacity: number;
  empty_hint?: string;
  can_invent?: boolean;
  t1_blueprint_type_id?: number | null;
  t1_blueprint_name?: string;
  options: BlueprintPickerOption[];
}

export const BlueprintPickerDialog: React.FC<{
  open: boolean;
  planId: number | null;
  planName?: string;
  onOpenChange: (o: boolean) => void;
  onSaved: () => void;
  onError: (msg: string) => void;
  onCreatePrereq?: (req: {
    mode: "invention" | "copying";
    typeId: number;
    name: string;
    runs: number;
    parallels: number;
  }) => void;
}> = ({ open, planId, planName, onOpenChange, onSaved, onError, onCreatePrereq }) => {
  const [data, setData] = useState<BlueprintPickerData | null>(null);
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [optMenu, setOptMenu] = useState<{ x: number; y: number; opt: BlueprintPickerOption } | null>(null);

  const onBpErrorRef = useRef(onError);
  onBpErrorRef.current = onError;

  useEffect(() => {
    if (!open || !planId) return;
    setLoading(true);
    setError("");
    void apiGet<BlueprintPickerData>(`/api/industry/plans/${planId}/blueprints`)
      .then((res) => {
        setData(res);
        setSelectedIds(new Set(res.bound_ids ?? []));
      })
      .catch((err) => {
        setData(null);
        setError(String(err));
        onBpErrorRef.current(String(err));
      })
      .finally(() => setLoading(false));
  }, [open, planId]);

  const need = data?.need ?? 1;
  const options = data?.options ?? [];

  const toggleOption = (opt: BlueprintPickerOption, checked: boolean) => {
    if (opt.disabled) return;
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (checked) {
        if (next.size >= need) {
          setError(`最多只需绑定 ${need} 张${data?.kind_label ?? "蓝图"}（可先取消一张再选）`);
          return prev;
        }
        next.add(opt.id);
      } else {
        next.delete(opt.id);
      }
      setError("");
      return next;
    });
  };

  const handleSave = async () => {
    if (!planId) return;
    setSaving(true);
    setError("");
    try {
      await apiSend("PUT", `/api/industry/plans/${planId}/blueprints`, {
        blueprint_ids: Array.from(selectedIds),
      });
      onSaved();
      onOpenChange(false);
    } catch (err) {
      const msg = String(err);
      setError(msg);
      onError(msg);
    } finally {
      setSaving(false);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title="绑定库存蓝图"
      subtitle={planId ? `#${planId} ${planName ?? data?.name ?? ""}` : undefined}
      width={720}
      error={error}
      footer={
        <div className="flex items-center justify-between w-full gap-2">
          <span className="text-[11px] text-[var(--text-secondary)]">
            已勾选 <b className="text-[var(--text-bright)]">{selectedIds.size}</b> / {need} 张
          </span>
          <div className="flex items-center gap-2">
            <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
            <RhineButton
              variant="primary"
              disabled={saving || loading || !planId || (data?.is_blueprint === false)}
              onClick={() => void handleSave()}
            >
              {saving ? "保存中..." : "完成"}
            </RhineButton>
          </div>
        </div>
      }
    >
      <div className="space-y-3 text-[12px]">
        {loading ? (
          <div className="py-10 text-center text-[var(--text-secondary)]">正在读取库存蓝图与占用锁...</div>
        ) : !data ? (
          <div className="py-10 text-center text-[var(--text-secondary)]">未能加载蓝图选项</div>
        ) : (
          <>
            <div className="px-2.5 py-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] text-[var(--text-secondary)] flex items-center justify-between gap-2 flex-wrap">
              <span>
                需要绑定 <b className="text-[var(--text-bright)]">{data.need}</b> 张「{data.name || "—"}」{data.kind_label ?? "蓝图"}（单线 {fmtNum(data.runs)} 流程）
              </span>
              <div className="flex items-center gap-1.5 flex-wrap">
                {onCreatePrereq && data.can_invent && data.blueprint_type_id && (
                  <RhineButton
                    size="compact"
                    variant="primary"
                    onClick={() => {
                      const needTotal = Math.max(1, Number(data.need ?? 1) * Number(data.runs ?? 1));
                      onOpenChange(false);
                      onCreatePrereq({
                        mode: "invention",
                        typeId: Number(data.blueprint_type_id),
                        name: data.name || planName || "",
                        runs: needTotal,
                        parallels: 1,
                      });
                    }}
                  >
                    一键生成前置发明
                  </RhineButton>
                )}
                {onCreatePrereq &&
                  data.is_blueprint !== false &&
                  (data.activity === "invention" || (data.activity === "manufacturing" && !data.can_invent)) &&
                  (data.t1_blueprint_type_id || data.blueprint_type_id) && (
                    <RhineButton
                      size="compact"
                      onClick={() => {
                        const targetBp = Number(data.t1_blueprint_type_id || data.blueprint_type_id);
                        const targetName = data.t1_blueprint_name || data.name || planName || "";
                        onOpenChange(false);
                        onCreatePrereq({
                          mode: "copying",
                          typeId: targetBp,
                          name: targetName,
                          runs: Math.max(1, Number(data.runs ?? 1)),
                          parallels: Math.max(1, Number(data.need ?? 1)),
                        });
                      }}
                    >
                      一键生成前置拷贝
                    </RhineButton>
                  )}
                {selectedIds.size > 0 && (
                  <RhineButton size="compact" onClick={() => setSelectedIds(new Set())}>
                    清空选择
                  </RhineButton>
                )}
              </div>
            </div>

            {data.empty_hint ? (
              <div className="py-8 px-4 text-center text-[var(--accent-yellow)] border border-dashed border-[var(--border)] rounded-[2px]">
                {data.empty_hint}
              </div>
            ) : (
              <div className="max-h-[52vh] overflow-auto border border-[var(--border)] rounded-[2px]">
                <table className="w-full text-left border-collapse text-[12px]">
                  <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[var(--text-secondary)] border-b border-[var(--border)]">
                    <tr>
                      <th className="px-2 py-1.5 text-center w-10">选</th>
                      <th className="px-2 py-1.5 w-16">类型</th>
                      <th className="px-2 py-1.5 text-center w-14">ME</th>
                      <th className="px-2 py-1.5 text-center w-14">TE</th>
                      <th className="px-2 py-1.5 text-right w-24">可用流程</th>
                      <th className="px-2 py-1.5 w-36">机库</th>
                      <th className="px-2 py-1.5">状态</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border)]/40">
                    {options.map((opt) => {
                      const isChecked = selectedIds.has(opt.id);
                      return (
                        <tr
                          key={opt.id}
                          onContextMenu={(ev) => {
                            ev.preventDefault();
                            setOptMenu({ x: ev.clientX, y: ev.clientY, opt });
                          }}
                          className={
                            opt.disabled
                              ? "opacity-55 bg-[var(--bg-surface)]/50"
                              : "hover:bg-[var(--bg-hover)]/40 cursor-pointer"
                          }
                          onClick={() => !opt.disabled && toggleOption(opt, !isChecked)}
                        >
                          <td className="px-2 py-1.5 text-center" onClick={(e) => e.stopPropagation()}>
                            <input
                              type="checkbox"
                              checked={isChecked}
                              disabled={opt.disabled}
                              onChange={(e) => toggleOption(opt, e.target.checked)}
                              className="accent-[var(--primary)]"
                            />
                          </td>
                          <td className="px-2 py-1.5">{opt.type_label}</td>
                          <td className="px-2 py-1.5 text-center font-mono">{opt.me_level}</td>
                          <td className="px-2 py-1.5 text-center font-mono">{opt.te_level}</td>
                          <td className="px-2 py-1.5 text-right font-mono">{opt.available_runs_text}</td>
                          <td className="px-2 py-1.5 truncate max-w-[140px]" title={opt.hangar_name}>
                            {opt.hangar_name || "—"}
                          </td>
                          <td className="px-2 py-1.5">
                            {opt.occupied ? (
                              <RhineBadge tone="neutral">{opt.status || "占用中"}</RhineBadge>
                            ) : opt.runs_short ? (
                              <RhineBadge tone="yellow">{opt.status || "流程不足"}</RhineBadge>
                            ) : (
                              <RhineBadge tone="green">{opt.status || "可用"}</RhineBadge>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}
      </div>

      <RhineContextMenu
        open={Boolean(optMenu)}
        x={optMenu?.x ?? 0}
        y={optMenu?.y ?? 0}
        onClose={() => setOptMenu(null)}
        items={
          optMenu
            ? (() => {
                const o = optMenu.opt;
                const checked = selectedIds.has(o.id);
                return [
                  {
                    key: "toggle",
                    label: checked ? "取消绑定选中" : "选中此蓝图",
                    icon: "check",
                    checked,
                    disabled: o.disabled,
                    onClick: () => toggleOption(o, !checked),
                  },
                  { key: "div-1", divider: true },
                  {
                    key: "copy-summary",
                    label: "复制类型与等级摘要",
                    icon: "copy",
                    onClick: () =>
                      void copyToClipboard(
                        `${o.type_label} ME${o.me_level}/TE${o.te_level} 可用:${o.available_runs_text} (${o.hangar_name || "—"})`
                      ),
                  },
                  {
                    key: "copy-id",
                    label: `复制蓝图 ID (${o.id})`,
                    icon: "copy",
                    onClick: () => void copyToClipboard(String(o.id)),
                  },
                  {
                    key: "copy-hangar",
                    label: "复制机库名称",
                    icon: "warehouse",
                    disabled: !o.hangar_name,
                    onClick: () => void copyToClipboard(o.hangar_name),
                  },
                ] satisfies RhineMenuItem[];
              })()
            : []
        }
      />
    </RhineDialog>
  );
};

/* ============================================================================
 * 9. 子项并行配置弹窗 (ChildParallelDialog) — POST /plans/{id}/child-parallel/preview|apply
 * ========================================================================== */
interface ChildParallelRow {
  plan_id: number;
  product_type_id: number;
  name: string;
  duration: string;
  demand: number;
  available: number;
  net_demand: number;
  per_run: number;
  parallels: number;
  runs: number;
  output: number;
  locked: boolean;
  short: boolean;
  check: string;
  check_token: string;
}

interface ChildParallelResp {
  plan_id?: number;
  rows?: ChildParallelRow[];
  can_accept?: boolean;
  count?: number;
  updated?: number;
  skipped_locked?: number[];
}

export const ChildParallelDialog: React.FC<{
  open: boolean;
  planId: number | null;
  planIds?: number[];
  planName?: string;
  onOpenChange: (o: boolean) => void;
  onSaved: () => void;
  onError: (msg: string) => void;
}> = ({ open, planId, planIds, planName, onOpenChange, onSaved, onError }) => {
  const [rows, setRows] = useState<ChildParallelRow[]>([]);
  const [canAccept, setCanAccept] = useState(true);
  const [overrides, setOverrides] = useState<Record<number, number>>({});
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);

  const loadPreview = async (pid: number, ov: Record<number, number>) => {
    setLoading(true);
    try {
      const res = await apiSend<ChildParallelResp>("POST", `/api/industry/plans/${pid}/child-parallel/preview`, {
        plan_ids: planIds && planIds.length > 0 ? planIds : [pid],
        overrides: Object.entries(ov).map(([k, v]) => ({ plan_id: Number(k), parallels: v })),
      });
      setRows(Array.isArray(res.rows) ? res.rows : []);
      setCanAccept(res.can_accept !== false);
    } catch (err) {
      onError(String(err));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!open || !planId) return;
    setOverrides({});
    void loadPreview(planId, {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, planId]);

  const handleParChange = (childId: number, val: number) => {
    if (!planId) return;
    const clamped = Math.max(1, Math.min(1000, Math.floor(val) || 1));
    const next = { ...overrides, [childId]: clamped };
    setOverrides(next);
    void loadPreview(planId, next);
  };

  const handleSave = async () => {
    if (!planId || !canAccept) return;
    setSaving(true);
    try {
      await apiSend<ChildParallelResp>("POST", `/api/industry/plans/${planId}/child-parallel/apply`, {
        plan_ids: planIds && planIds.length > 0 ? planIds : [planId],
        updates: rows
          .filter((r) => !r.locked)
          .map((r) => ({ plan_id: r.plan_id, parallels: overrides[r.plan_id] ?? r.parallels })),
      });
      onSaved();
      onOpenChange(false);
    } catch (err) {
      onError(String(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title="子项并行配置"
      subtitle={planId ? `#${planId} ${planName ?? ""}` : undefined}
      width={840}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton
            variant="primary"
            disabled={saving || loading || !canAccept || rows.length === 0}
            onClick={() => void handleSave()}
          >
            {saving ? "保存中..." : "保存"}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        <div className="text-[11px] text-[var(--text-secondary)]">
          只需调整「并行产线数」，系统会自动重算单线流程以覆盖母项净缺口；在产子项锁定只读，不满足母项需求时禁止保存。
        </div>
        {rows.length === 0 && !loading ? (
          <div className="py-10 text-center text-[var(--text-secondary)] border border-dashed border-[var(--border)] rounded-[2px]">
            当前计划没有关联的子项产线
          </div>
        ) : (
          <div className="max-h-[52vh] overflow-auto border border-[var(--border)] rounded-[2px]">
            <table className="w-full text-left border-collapse text-[12px]">
              <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[var(--text-secondary)] border-b border-[var(--border)]">
                <tr>
                  <th className="px-2 py-1.5">子项</th>
                  <th className="px-2 py-1.5 text-right w-20">总需求</th>
                  <th className="px-2 py-1.5 text-right w-20">总产出</th>
                  <th className="px-2 py-1.5 text-center w-24">并行数</th>
                  <th className="px-2 py-1.5 text-right w-20">单线流程</th>
                  <th className="px-2 py-1.5">校核 / 状态</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]/40">
                {rows.map((r) => (
                  <tr key={r.plan_id} className={r.locked ? "bg-[var(--bg-surface)]/70" : "hover:bg-[var(--bg-hover)]/40"}>
                    <td className="px-2 py-1.5 text-[var(--text-bright)]">
                      {r.name}
                      {r.duration && <span className="ml-1 text-[10px] text-[var(--text-secondary)]">({r.duration})</span>}
                    </td>
                    <td className="px-2 py-1.5 text-right font-mono">{fmtNum(r.demand)}</td>
                    <td className="px-2 py-1.5 text-right font-mono">{fmtNum(r.output)}</td>
                    <td className="px-2 py-1.5 text-center">
                      <input
                        type="number"
                        min={1}
                        max={1000}
                        disabled={r.locked}
                        value={overrides[r.plan_id] ?? r.parallels}
                        onChange={(e) => handleParChange(r.plan_id, Number(e.target.value))}
                        className="w-20 h-6 px-1.5 text-right font-mono bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] disabled:opacity-45"
                      />
                    </td>
                    <td className="px-2 py-1.5 text-right font-mono text-[var(--text-secondary)]">{fmtNum(r.runs)}</td>
                    <td
                      className={`px-2 py-1.5 text-[11px] ${
                        r.check_token === "ACCENT_RED" ? "text-[var(--accent-red)]" : "text-[var(--accent-green)]"
                      }`}
                    >
                      {r.check}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </RhineDialog>
  );
};

/* ============================================================================
 * 10. 机库原料覆盖率弹窗 (MaterialCoverageDialog) — GET /hangars/{id}/material-coverage
 * ========================================================================== */
interface MaterialCoverageItem {
  type_id?: number;
  name?: string;
  need?: number;
  owned?: number;
  missing?: number;
}

interface MaterialCoverageResp {
  hangar_id: number;
  hangar_name?: string;
  plans_summary?: string;
  items?: MaterialCoverageItem[];
  missing_kind?: number;
  missing_total?: number;
  coverage_pct?: number;
}

export const MaterialCoverageDialog: React.FC<{
  open: boolean;
  hangarId: number | null;
  hangarName?: string;
  onOpenChange: (o: boolean) => void;
  onError?: (msg: string) => void;
}> = ({ open, hangarId, hangarName, onOpenChange, onError }) => {
  const [data, setData] = useState<MaterialCoverageResp | null>(null);
  const [loading, setLoading] = useState(false);

  const onCovErrorRef = useRef(onError);
  onCovErrorRef.current = onError;

  useEffect(() => {
    if (!open || !hangarId) return;
    setLoading(true);
    void apiGet<MaterialCoverageResp>(`/api/industry/hangars/${hangarId}/material-coverage`)
      .then((res) => setData(res))
      .catch((err) => {
        setData(null);
        onCovErrorRef.current?.(String(err));
      })
      .finally(() => setLoading(false));
  }, [open, hangarId]);

  const pct = Math.min(100, Math.max(0, Number(data?.coverage_pct ?? 100)));
  const items = data?.items ?? [];

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title="机库原料覆盖率"
      subtitle={data?.hangar_name || hangarName || (hangarId ? `机库 #${hangarId}` : undefined)}
      width={720}
      footer={
        <RhineButton variant="primary" onClick={() => onOpenChange(false)}>
          关闭
        </RhineButton>
      }
    >
      {loading ? (
        <div className="py-10 text-center text-[12px] text-[var(--text-secondary)]">正在核算原料覆盖率...</div>
      ) : !data ? (
        <div className="py-10 text-center text-[12px] text-[var(--text-secondary)]">暂无覆盖率数据</div>
      ) : (
        <div className="space-y-3 text-[12px]">
          <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[var(--text-secondary)]">{data.plans_summary || "关联计划 0 条"}</span>
              <RhineBadge tone={pct >= 100 ? "green" : pct >= 60 ? "yellow" : "red"}>
                覆盖率 {pct.toFixed(1)}%
              </RhineBadge>
            </div>
            <div className="h-2 bg-[var(--bg-dark)] border border-[var(--border)]/60 rounded-[1px] overflow-hidden">
              <div
                className={`h-full ${pct >= 100 ? "bg-[var(--accent-green)]" : pct >= 60 ? "bg-[var(--accent-yellow)]" : "bg-[var(--accent-red)]"}`}
                style={{ width: `${pct}%` }}
              />
            </div>
            <div className="text-[11px] text-[var(--text-secondary)]">
              缺失种类：<b className={Number(data.missing_kind ?? 0) > 0 ? "text-[var(--accent-red)]" : "text-[var(--accent-green)]"}>{fmtNum(data.missing_kind)}</b> 种 ·
              缺失总数：<b className="font-mono text-[var(--text-bright)]">{fmtNum(data.missing_total)}</b> 单位
            </div>
          </div>

          {items.length === 0 ? (
            <div className="py-8 text-center text-[var(--text-secondary)] border border-dashed border-[var(--border)] rounded-[2px]">
              当前机库没有关联活跃生产计划所需的原料条目
            </div>
          ) : (
            <div className="max-h-[52vh] overflow-auto border border-[var(--border)] rounded-[2px]">
              <table className="w-full text-left border-collapse text-[12px]">
                <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[var(--text-secondary)] border-b border-[var(--border)]">
                  <tr>
                    <th className="px-2.5 py-1.5">原料</th>
                    <th className="px-2.5 py-1.5 text-right w-24">需求</th>
                    <th className="px-2.5 py-1.5 text-right w-24">机库拥有</th>
                    <th className="px-2.5 py-1.5 text-right w-24">缺口</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)]/40">
                  {items.map((it, idx) => {
                    const missing = Number(it.missing ?? 0);
                    return (
                      <tr key={it.type_id ?? idx} className="hover:bg-[var(--bg-hover)]/40">
                        <td className="px-2.5 py-1.5 text-[var(--text-bright)]">{it.name || `#${it.type_id}`}</td>
                        <td className="px-2.5 py-1.5 text-right font-mono">{fmtNum(it.need)}</td>
                        <td className="px-2.5 py-1.5 text-right font-mono text-[var(--accent-green)]">{fmtNum(it.owned)}</td>
                        <td className={`px-2.5 py-1.5 text-right font-mono ${missing > 0 ? "text-[var(--accent-red)] font-semibold" : "text-[var(--text-secondary)]"}`}>
                          {missing > 0 ? fmtNum(missing) : "已备足"}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </RhineDialog>
  );
};

/* ============================================================================
 * 11. 蓝图研究/拷贝/发明费用估算弹窗 (ResearchCostDialog) — GET /blueprints/{bp_id}/research-cost
 * ========================================================================== */
export const ResearchCostDialog: React.FC<{
  open: boolean;
  blueprintTypeId: number | null;
  blueprintName?: string;
  onOpenChange: (o: boolean) => void;
  onError?: (msg: string) => void;
}> = ({ open, blueprintTypeId, blueprintName, onOpenChange, onError }) => {
  const [charName, setCharName] = useState("");
  const [currentLevel, setCurrentLevel] = useState("0");
  const [targetLevel, setTargetLevel] = useState("10");
  const [data, setData] = useState<ResearchCostResp | null>(null);
  const [loading, setLoading] = useState(false);

  const loadCost = async (bpId: number, cName: string, cur: string, tgt: string) => {
    setLoading(true);
    try {
      const qs = new URLSearchParams();
      if (cName.trim()) qs.set("char_name", cName.trim());
      qs.set("current_level", String(Math.max(0, Math.min(19, Number(cur) || 0))));
      qs.set("target_level", String(Math.max(1, Math.min(20, Number(tgt) || 10))));
      const res = await apiGet<ResearchCostResp>(`/api/industry/blueprints/${bpId}/research-cost?${qs.toString()}`);
      setData(res);
    } catch (err) {
      setData(null);
      onError?.(String(err));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!open || !blueprintTypeId) return;
    void loadCost(blueprintTypeId, charName, currentLevel, targetLevel);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, blueprintTypeId]);

  const activities = data?.activities ? Object.entries(data.activities) : [];

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title="蓝图研究费用估算"
      subtitle={blueprintName || (blueprintTypeId ? `蓝图 #${blueprintTypeId}` : undefined)}
      width={620}
      footer={
        <RhineButton variant="primary" onClick={() => onOpenChange(false)}>
          关闭
        </RhineButton>
      }
    >
      <div className="space-y-3 text-[12px]">
        <div className="flex items-end gap-2.5 flex-wrap">
          <RhineInput label="人物" placeholder="可选" value={charName} onChange={(e) => setCharName(e.target.value)} className="w-28" />
          <RhineInput label="当前级" type="number" min={0} max={19} value={currentLevel} onChange={(e) => setCurrentLevel(e.target.value)} className="w-16" />
          <RhineInput label="目标级" type="number" min={1} max={20} value={targetLevel} onChange={(e) => setTargetLevel(e.target.value)} className="w-16" />
          <RhineButton
            disabled={loading || !blueprintTypeId}
            onClick={() => blueprintTypeId && void loadCost(blueprintTypeId, charName, currentLevel, targetLevel)}
          >
            {loading ? "计算中..." : "重新估算"}
          </RhineButton>
        </div>

        {loading ? (
          <div className="py-10 text-center text-[var(--text-secondary)]">正在估算研究系统费用与耗时...</div>
        ) : !data ? (
          <div className="py-8 text-center text-[var(--text-secondary)]">暂无该蓝图的研究/拷贝数据</div>
        ) : (
          <>
            <div className="grid grid-cols-2 gap-2.5">
              <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                <div className="text-[11px] text-[var(--text-secondary)]">估算单流程系统费用</div>
                <div className="text-[15px] font-semibold font-mono text-[var(--primary)]">
                  {fmtIsk(Number(data.cost_per_run ?? 0), 2)} ISK
                </div>
              </div>
              <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                <div className="text-[11px] text-[var(--text-secondary)]">费用类别 / 星系</div>
                <div className="text-[14px] font-semibold text-[var(--text-bright)]">
                  {data.kind ? ACTIVITY_LABELS[data.kind] ?? data.kind : "默认"}{" "}
                  <span className="text-[11px] font-normal text-[var(--text-secondary)]">
                    {data.solar_system_id ? `#${data.solar_system_id}` : ""}
                  </span>
                </div>
              </div>
            </div>

            {activities.length > 0 && (
              <div className="border border-[var(--border)] rounded-[2px] overflow-hidden">
                <table className="w-full text-left border-collapse text-[12px]">
                  <thead className="bg-[var(--bg-surface-light)] text-[var(--text-secondary)] border-b border-[var(--border)]">
                    <tr>
                      <th className="px-2.5 py-1.5">活动</th>
                      <th className="px-2.5 py-1.5 text-right">基础耗时</th>
                      <th className="px-2.5 py-1.5 text-right">预估耗时</th>
                      <th className="px-2.5 py-1.5 text-right">最大流程上限</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border)]/40">
                    {activities.map(([actKey, info]) => (
                      <tr key={actKey} className="hover:bg-[var(--bg-hover)]/40">
                        <td className="px-2.5 py-1.5 text-[var(--text-bright)]">
                          {ACTIVITY_LABELS[actKey] ?? actKey}
                          {info.from_level != null && info.to_level != null && (
                            <span className="ml-1.5 text-[10px] text-[var(--text-secondary)]">
                              ({info.from_level}→{info.to_level})
                            </span>
                          )}
                        </td>
                        <td className="px-2.5 py-1.5 text-right font-mono text-[var(--text-secondary)]">
                          {fmtDurationSec(Number(info.base_time_sec ?? 0))}
                        </td>
                        <td className="px-2.5 py-1.5 text-right font-mono text-[var(--accent-cyan)]">
                          {fmtDurationSec(Number(info.estimated_time_sec ?? info.base_time_sec ?? 0))}
                        </td>
                        <td className="px-2.5 py-1.5 text-right font-mono">
                          {Number(info.max_production_limit ?? 0) > 0 ? fmtNum(info.max_production_limit) : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}
      </div>
    </RhineDialog>
  );
};
