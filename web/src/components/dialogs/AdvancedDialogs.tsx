/**
 * 高阶业务弹窗集合（对照 ui_qml/qml/dialogs/ 补齐）：
 * 1) ResearchCopyInventionDialog（ME/TE 研究、蓝图拷贝、T2 发明 + 解码器预设）
 * 2) ParallelSplitDialog（批量/子计划并行拆线）
 * 3) ParentDecomposeDialog（父级 BOM 拆解生成子制造计划）
 * 4) CompareItemsDialog（多物品横向对比矩阵）
 * 5) ScoreParamsDialog（市场脉动与监控评分权重参数）
 */

import React, { useEffect, useMemo, useRef, useState } from "react";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { copyToClipboard } from "../../lib/desktop";
import { TRADE_HUBS } from "../../theme/tokens";
import { RhineBadge, RhineButton, RhineInput, RhineSearchField } from "../ui/RhineControls";
import { RhineContextMenu, type RhineMenuItem } from "../ui/RhineContextMenu";
import { RhineDialog } from "../ui/RhineDialog";

export interface SimplePlanRow {
  id: number;
  product_type_id?: number;
  product_name?: string;
  blueprint_name?: string;
  runs?: number;
  parallels?: number;
  category?: string;
  me?: number;
  te?: number;
  executor?: string;
  facility?: string;
  status?: string;
}

interface SuggestItem {
  type_id: number;
  zh_name?: string;
  en_name?: string;
  name?: string;
  blueprint_type_id?: number;
  bp_zh_name?: string;
  bp_en_name?: string;
}

interface HangarSelectItem {
  id: number;
  name?: string;
  owner_name?: string;
  solar_system_name?: string;
  solar_system_id?: number;
}

interface ResearchOutcomeOption {
  blueprint_type_id: number;
  name: string;
  base_probability: number;
}

interface DecryptorCompareRow {
  decryptor_type_id: number | null;
  decryptor_name: string;
  prob_mult: number;
  runs_mod: number;
  me_mod: number;
  te_mod: number;
  success_rate: number;
  base_probability: number;
  runs_per_bpc: number;
  base_runs: number;
  output_me: number;
  output_te: number;
  attempts: number;
  expected_runs: number;
  expected_bpc: number;
  material_cost: number;
  fee: number;
  total_cost: number;
  bpc_unit_cost: number;
  time_per_job: number;
  total_time: number;
  downstream_available: boolean;
  downstream_product_name: string;
  downstream_revenue_per_run: number;
  downstream_mfg_cost_per_run: number;
  expected_net_profit_per_run: number;
  expected_total_profit: number;
  expected_margin_pct: number;
  sci: number;
  recommended: boolean;
}

interface OwnedBlueprintBrief {
  id: number;
  is_bpo: boolean;
  me_level: number;
  te_level: number;
  runs: number;
  quantity: number;
  hangar_id?: number | null;
}

interface ResearchPreviewResp {
  ok: boolean;
  activity: string;
  message?: string;
  t1_blueprint_type_id?: number;
  t1_blueprint_name?: string;
  selected_blueprint_type_id?: number;
  selected_blueprint_name?: string;
  outcomes?: ResearchOutcomeOption[];
  solar_system_id?: number;
  facility_name?: string;
  mat_hangar_id?: number | null;
  skill_note?: string;
  time_skills?: Record<string, number>;
  owned_bpos?: OwnedBlueprintBrief[];
  owned_bpcs?: OwnedBlueprintBrief[];
  owned_t1_bpc_runs?: number;
  max_production_limit?: number;
  max_level?: number;
  current_level?: number;
  target_level?: number;
  copies?: number;
  runs_per_copy?: number;
  total_copy_runs?: number;
  material_cost?: number;
  fee?: number;
  total_cost?: number;
  unit_research_cost?: number;
  per_copy_cost?: number;
  time_per_job?: number;
  total_time?: number;
  sci?: number;
  structure_time_mod?: number;
  structure_cost_mult?: number;
  decryptor_comparison?: DecryptorCompareRow[];
}

function fmtDurShort(sec?: number | null): string {
  const s = Math.max(0, Math.floor(Number(sec || 0)));
  if (s <= 0) return "0m";
  const d = Math.floor(s / 86400);
  const h = Math.floor((s % 86400) / 3600);
  const m = Math.floor((s % 3600) / 60);
  if (d > 0) return `${d}d ${h}h ${m}m`;
  if (h > 0) return `${h}h ${m}m`;
  return `${Math.max(1, m)}m`;
}

/* ============================================================================
 * 1. 研究 / 拷贝 / 发明 高阶排产弹窗（真实 SDE + 技能 + 解码器横向对比）
 * ========================================================================== */
export const ResearchCopyInventionDialog: React.FC<{
  open: boolean;
  onOpenChange: (o: boolean) => void;
  onCreated: () => void;
  onError: (msg: string) => void;
  initialMode?: "research_material" | "research_time" | "copying" | "invention";
  initialTypeId?: number | null;
  initialName?: string;
  initialRuns?: number;
  initialParallels?: number;
}> = ({
  open,
  onOpenChange,
  onCreated,
  onError,
  initialMode,
  initialTypeId,
  initialName,
  initialRuns,
  initialParallels,
}) => {
  const [mode, setMode] = useState<"research_material" | "research_time" | "copying" | "invention">("invention");
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<SuggestItem[]>([]);
  const [selected, setSelected] = useState<SuggestItem | null>(null);
  const [targetBpId, setTargetBpId] = useState<number | null>(null);
  const [runs, setRuns] = useState(10);
  const [parallels, setParallels] = useState(1);
  const [currentLevel, setCurrentLevel] = useState(0);
  const [targetLevel, setTargetLevel] = useState(10);
  const [decryptorTypeId, setDecryptorTypeId] = useState<number | null>(null);
  const [charNames, setCharNames] = useState<string[]>([]);
  const [hangars, setHangars] = useState<HangarSelectItem[]>([]);
  const [executor, setExecutor] = useState("");
  const [hangarId, setHangarId] = useState<number | "">("");
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const [preview, setPreview] = useState<ResearchPreviewResp | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [autoPickedRec, setAutoPickedRec] = useState(false);

  useEffect(() => {
    if (!open) return;
    void apiGet<{ names?: string[] }>("/api/system/characters")
      .then((r) => {
        const list = Array.isArray(r.names) ? r.names : [];
        setCharNames(list);
      })
      .catch(() => setCharNames([]));
    void apiGet<{ items?: HangarSelectItem[] }>("/api/inventory/hangars")
      .then((r) => {
        const list = Array.isArray(r.items) ? r.items : [];
        setHangars(list);
      })
      .catch(() => setHangars([]));

    const nextMode = initialMode ?? "invention";
    setMode(nextMode);
    setTargetBpId(null);
    setAutoPickedRec(false);
    setPreview(null);
    setHits([]);
    setNote("");
    if (initialTypeId && initialTypeId > 0) {
      setSelected({ type_id: initialTypeId, name: initialName || `#${initialTypeId}` });
      setQuery(initialName || `#${initialTypeId}`);
      setRuns(Math.max(1, initialRuns ?? (nextMode === "invention" ? 10 : 1)));
      setParallels(Math.max(1, initialParallels ?? 1));
    } else {
      setSelected(null);
      setQuery("");
      setRuns(nextMode === "invention" ? 10 : 1);
      setParallels(1);
    }
    if (nextMode === "research_material") {
      setCurrentLevel(0);
      setTargetLevel(10);
    } else if (nextMode === "research_time") {
      setCurrentLevel(0);
      setTargetLevel(20);
    }
  }, [open, initialMode, initialTypeId, initialName, initialRuns, initialParallels]);

  const activeTypeId = selected?.blueprint_type_id || selected?.type_id || 0;

  useEffect(() => {
    if (!open || !activeTypeId) {
      setPreview(null);
      return;
    }
    let cancelled = false;
    setPreviewLoading(true);
    const qs = new URLSearchParams({
      type_id: String(activeTypeId),
      activity: mode,
      runs: String(Math.max(1, runs)),
      parallels: String(mode === "research_material" || mode === "research_time" ? 1 : Math.max(1, parallels)),
      current_level: String(Math.max(0, currentLevel)),
      target_level: String(Math.max(1, targetLevel)),
    });
    if (executor.trim()) qs.set("char_name", executor.trim());
    if (hangarId !== "") qs.set("mat_hangar_id", String(hangarId));
    if (mode === "invention" && targetBpId) qs.set("target_bp_id", String(targetBpId));

    void apiGet<ResearchPreviewResp>(`/api/industry/research/preview?${qs.toString()}`)
      .then((res) => {
        if (cancelled) return;
        setPreview(res);
        if (res.ok && mode === "invention" && Array.isArray(res.decryptor_comparison) && res.decryptor_comparison.length > 0 && !autoPickedRec) {
          const rec = res.decryptor_comparison.find((d) => d.recommended);
          if (rec) {
            setDecryptorTypeId(rec.decryptor_type_id);
            setAutoPickedRec(true);
          }
        }
        if (res.ok && (mode === "research_material" || mode === "research_time") && res.owned_bpos && res.owned_bpos.length > 0) {
          const best = res.owned_bpos[0];
          const bpoCur = mode === "research_material" ? best.me_level : best.te_level;
          const cap = mode === "research_material" ? 10 : 20;
          if (currentLevel === 0 && bpoCur > 0 && bpoCur < cap) {
            setCurrentLevel(bpoCur);
          }
        }
      })
      .catch(() => {
        if (!cancelled) setPreview(null);
      })
      .finally(() => {
        if (!cancelled) setPreviewLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, activeTypeId, mode, executor, hangarId, runs, parallels, currentLevel, targetLevel, targetBpId, autoPickedRec]);

  const selectedDecRow = useMemo(() => {
    const list = preview?.decryptor_comparison ?? [];
    return list.find((d) => d.decryptor_type_id === decryptorTypeId) ?? list[0] ?? null;
  }, [preview, decryptorTypeId]);

  const selectedHangar = useMemo(
    () => hangars.find((h) => h.id === hangarId) ?? null,
    [hangars, hangarId]
  );

  const isResearchEff = mode === "research_material" || mode === "research_time";
  const maxEff = mode === "research_material" ? 10 : 20;

  const handleSubmit = async () => {
    if (!selected || !activeTypeId) {
      onError("请先搜索并选择目标蓝图或产品");
      return;
    }
    const finalBpId =
      preview?.ok && preview.selected_blueprint_type_id
        ? preview.selected_blueprint_type_id
        : activeTypeId;
    const finalName =
      preview?.ok && preview.selected_blueprint_name
        ? preview.selected_blueprint_name
        : selected.bp_zh_name || selected.zh_name || selected.name || selected.en_name || String(finalBpId);

    setSaving(true);
    try {
      const modeLabel =
        mode === "research_material"
          ? `ME研究 ${currentLevel}→${targetLevel}`
          : mode === "research_time"
          ? `TE研究 ${currentLevel}→${targetLevel}`
          : mode === "copying"
          ? `蓝图拷贝 ${parallels}×${runs}`
          : `T2发明(${selectedDecRow?.decryptor_name ?? "无解码器"}, ${((selectedDecRow?.success_rate ?? 0) * 100).toFixed(1)}%)`;
      const finalNote = note.trim() ? `${modeLabel} · ${note.trim()}` : modeLabel;

      await apiSend("POST", "/api/industry/plans", {
        product_type_id: finalBpId,
        blueprint_type_id: finalBpId,
        product_name: finalName,
        activity: mode,
        runs: isResearchEff ? Math.max(1, Math.min(maxEff, targetLevel)) : Math.max(1, Math.floor(runs)),
        parallels: isResearchEff ? 1 : Math.max(1, Math.floor(parallels)),
        me_level: mode === "research_material" ? currentLevel : 0,
        te_level: mode === "research_time" ? currentLevel : 0,
        decryptor_type_id: mode === "invention" ? decryptorTypeId : null,
        success_rate: null,
        research_target_level: isResearchEff ? Math.max(1, Math.min(maxEff, targetLevel)) : 0,
        char_name: executor.trim(),
        mat_hangar_id: hangarId !== "" ? Number(hangarId) : null,
        solar_system_id: preview?.solar_system_id ?? selectedHangar?.solar_system_id ?? null,
        facility: selectedHangar?.name || preview?.facility_name || "",
        notes: finalNote,
      });
      onCreated();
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
      title="研究 / 拷贝 / T2 发明排产"
      subtitle="按 SDE 真实概率、角色技能与建筑加成计算"
      width={860}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton
            variant="primary"
            disabled={saving || !selected || (mode === "invention" && preview !== null && !preview.ok)}
            onClick={() => void handleSubmit()}
          >
            {saving ? "提交中..." : "加入生产计划"}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        {/* 模式切换 */}
        <div className="flex items-center gap-1.5 flex-wrap">
          {(
            [
              ["invention", "T2 发明 (Invention)"],
              ["copying", "蓝图拷贝 (Copying)"],
              ["research_material", "材料效率研究 (ME)"],
              ["research_time", "时间效率研究 (TE)"],
            ] as const
          ).map(([k, label]) => (
            <RhineButton
              key={k}
              variant={mode === k ? "primary" : "default"}
              onClick={() => {
                setMode(k);
                setTargetBpId(null);
                setAutoPickedRec(false);
                if (k === "research_material") {
                  setCurrentLevel(0);
                  setTargetLevel(10);
                } else if (k === "research_time") {
                  setCurrentLevel(0);
                  setTargetLevel(20);
                } else if (k === "invention" && runs < 1) {
                  setRuns(10);
                }
              }}
            >
              {label}
            </RhineButton>
          ))}
        </div>

        {/* 物品检索 + 角色/机库 */}
        <div className="grid grid-cols-1 md:grid-cols-12 gap-2.5">
          <div className="md:col-span-6 relative">
            <div className="text-[11px] text-[var(--text-secondary)] mb-1">
              {mode === "invention" ? "目标物品 / T1 蓝图 / T2 蓝图" : "目标蓝图 / 成品"}
            </div>
            <RhineSearchField
              value={query}
              onChange={setQuery}
              onDebouncedChange={async (q) => {
                if (!q.trim()) {
                  setHits([]);
                  return;
                }
                try {
                  const res = await apiGet<SuggestItem[]>(
                    `/api/industry/blueprints/suggest?q=${encodeURIComponent(q.trim())}&limit=12`
                  );
                  setHits(Array.isArray(res) ? res : []);
                } catch {
                  setHits([]);
                }
              }}
              placeholder="输入成品名、蓝图名或 Type ID..."
              className="w-full"
            />
            {hits.length > 0 && (
              <div className="absolute left-0 right-0 top-full mt-1 z-30 max-h-52 overflow-auto bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-xl">
                {hits.map((it) => {
                  const displayName = it.zh_name || it.name || it.en_name || String(it.type_id);
                  const bpLabel = it.bp_zh_name || it.bp_en_name || "";
                  return (
                    <button
                      key={`${it.type_id}-${it.blueprint_type_id ?? 0}`}
                      type="button"
                      onClick={() => {
                        setSelected(it);
                        setTargetBpId(null);
                        setAutoPickedRec(false);
                        setQuery(displayName);
                        setHits([]);
                      }}
                      className="w-full text-left px-2.5 py-1.5 hover:bg-[var(--bg-hover)] flex items-center justify-between gap-2 text-[12px] cursor-pointer"
                    >
                      <span className="text-[var(--text-bright)] truncate">
                        {displayName}
                        {bpLabel && <span className="ml-1.5 text-[10px] text-[var(--text-secondary)]">({bpLabel})</span>}
                      </span>
                      <span className="text-[11px] font-mono text-[var(--text-secondary)] shrink-0">#{it.blueprint_type_id ?? it.type_id}</span>
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          <label className="md:col-span-3 flex flex-col gap-1">
            <span className="text-[11px] text-[var(--text-secondary)]">执行角色（带入真实技能）</span>
            <select
              value={executor}
              onChange={(e) => setExecutor(e.target.value)}
              className="h-8 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[12px] text-[var(--text-primary)]"
            >
              <option value="">默认 / 0级技能</option>
              {charNames.map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </label>

          <label className="md:col-span-3 flex flex-col gap-1">
            <span className="text-[11px] text-[var(--text-secondary)]">科研机库 / 星系 SCI</span>
            <select
              value={hangarId}
              onChange={(e) => setHangarId(e.target.value ? Number(e.target.value) : "")}
              className="h-8 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[12px] text-[var(--text-primary)]"
            >
              <option value="">默认科研机库 (Jita 兜底)</option>
              {hangars.map((h) => (
                <option key={h.id} value={h.id}>
                  {h.name || `机库 #${h.id}`} {h.solar_system_name ? `(${h.solar_system_name})` : ""}
                </option>
              ))}
            </select>
          </label>
        </div>

        {/* 发明多产物选择 */}
        {mode === "invention" && preview?.ok && (preview.outcomes?.length ?? 0) > 1 && (
          <div className="flex items-center gap-2 flex-wrap px-2.5 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
            <span className="text-[11px] text-[var(--text-secondary)]">来源 T1：{preview.t1_blueprint_name} → 选择 T2 产物：</span>
            <select
              value={preview.selected_blueprint_type_id ?? ""}
              onChange={(e) => {
                setTargetBpId(Number(e.target.value));
                setAutoPickedRec(false);
              }}
              className="h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[12px] text-[var(--text-primary)]"
            >
              {(preview.outcomes ?? []).map((o) => (
                <option key={o.blueprint_type_id} value={o.blueprint_type_id}>
                  {o.name}（基础 {(o.base_probability * 100).toFixed(1)}%）
                </option>
              ))}
            </select>
          </div>
        )}

        {/* 模式专属参数 */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 items-end">
          {mode === "invention" && (
            <>
              <RhineInput
                label="每线尝试次数 (runs)"
                type="number"
                min={1}
                value={runs}
                onChange={(e) => setRuns(Math.max(1, Number(e.target.value) || 1))}
              />
              <RhineInput
                label="并行产线数 (parallels)"
                type="number"
                min={1}
                max={50}
                value={parallels}
                onChange={(e) => setParallels(Math.min(50, Math.max(1, Number(e.target.value) || 1)))}
              />
              <div className="col-span-2 px-2.5 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] text-[11px] text-[var(--text-secondary)]">
                总尝试 <b className="text-[var(--text-bright)]">{runs * parallels}</b> 次
                {preview?.ok && (
                  <>
                    {" · "}仓库 T1 BPC 剩{" "}
                    <b
                      className={
                        (preview.owned_t1_bpc_runs ?? 0) >= runs * parallels
                          ? "text-[var(--accent-green)]"
                          : "text-[var(--accent-yellow)]"
                      }
                    >
                      {fmtNum(preview.owned_t1_bpc_runs ?? 0)}
                    </b>{" "}
                    流程
                  </>
                )}
              </div>
            </>
          )}
          {mode === "copying" && (
            <>
              <RhineInput
                label="拷贝份数 (parallels)"
                type="number"
                min={1}
                max={50}
                value={parallels}
                onChange={(e) => setParallels(Math.min(50, Math.max(1, Number(e.target.value) || 1)))}
              />
              <div className="flex items-end gap-1.5">
                <RhineInput
                  label="每份授权流程 (runs)"
                  type="number"
                  min={1}
                  max={preview?.max_production_limit || 10000}
                  value={runs}
                  onChange={(e) => setRuns(Math.max(1, Number(e.target.value) || 1))}
                  className="flex-1"
                />
                {preview?.max_production_limit ? (
                  <RhineButton
                    size="compact"
                    className="h-8"
                    onClick={() => setRuns(preview.max_production_limit!)}
                    title="填入最大拷贝流程上限"
                  >
                    满流程({preview.max_production_limit})
                  </RhineButton>
                ) : null}
              </div>
              <div className="col-span-2 px-2.5 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] text-[11px] text-[var(--text-secondary)]">
                总产出授权 <b className="text-[var(--text-bright)]">{fmtNum(runs * parallels)}</b> 流程
                {preview?.owned_bpos?.length ? (
                  <>
                    {" · "}仓库有 <b className="text-[var(--accent-green)]">{preview.owned_bpos.length}</b> 张 BPO
                  </>
                ) : (
                  <span className="text-[var(--accent-yellow)]"> · 仓库未检测到 BPO</span>
                )}
              </div>
            </>
          )}
          {isResearchEff && (
            <>
              <RhineInput
                label={`当前 ${mode === "research_material" ? "ME" : "TE"} 等级`}
                type="number"
                min={0}
                max={maxEff - 1}
                value={currentLevel}
                onChange={(e) => setCurrentLevel(Math.min(maxEff - 1, Math.max(0, Number(e.target.value) || 0)))}
              />
              <RhineInput
                label={`目标等级 (≤${maxEff})`}
                type="number"
                min={1}
                max={maxEff}
                value={targetLevel}
                onChange={(e) => setTargetLevel(Math.min(maxEff, Math.max(1, Number(e.target.value) || maxEff)))}
              />
              <div className="col-span-2 px-2.5 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] text-[11px] text-[var(--text-secondary)]">
                单张原本串行研究（并行固定 1）
                {preview?.owned_bpos?.length ? (
                  <>
                    {" · "}库存最高 BPO:{" "}
                    <b className="text-[var(--accent-green)]">
                      ME{preview.owned_bpos[0].me_level}/TE{preview.owned_bpos[0].te_level}
                    </b>
                  </>
                ) : null}
              </div>
            </>
          )}
        </div>

        {/* 预览主体 */}
        {previewLoading ? (
          <div className="py-6 text-center text-[var(--text-secondary)] border border-dashed border-[var(--border)] rounded-[2px]">
            正在按 SDE 与角色技能测算预期成功率、时长与解码器收益...
          </div>
        ) : preview && !preview.ok ? (
          <div className="py-4 px-3 text-[var(--accent-yellow)] border border-dashed border-[var(--border)] rounded-[2px]">
            {preview.message || "无法解析该物品的科研配方"}
          </div>
        ) : preview?.ok && mode === "invention" ? (
          <div className="space-y-2">
            {/* 摘要条 */}
            <div className="flex items-center gap-2.5 flex-wrap px-2.5 py-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] text-[11px]">
              <RhineBadge tone="primary">
                成功率 {((selectedDecRow?.success_rate ?? 0) * 100).toFixed(1)}%
              </RhineBadge>
              <RhineBadge tone="cyan">
                产物 ME{selectedDecRow?.output_me ?? 2} / TE{selectedDecRow?.output_te ?? 4} · {selectedDecRow?.runs_per_bpc ?? 1}流/张
              </RhineBadge>
              <RhineBadge tone="green">
                期望产出 {(selectedDecRow?.expected_runs ?? 0).toFixed(1)} 流程（{(selectedDecRow?.expected_bpc ?? 0).toFixed(1)} 张）
              </RhineBadge>
              <span className="text-[var(--text-secondary)]">
                单次时长 <b className="text-[var(--text-bright)]">{fmtDurShort(selectedDecRow?.time_per_job)}</b> · 总工期{" "}
                <b className="text-[var(--text-bright)]">{fmtDurShort(selectedDecRow?.total_time)}</b>
              </span>
              {preview.skill_note && <span className="text-[var(--text-secondary)]">技能: {preview.skill_note}</span>}
              <span className="text-[var(--text-secondary)]">SCI {((preview.sci ?? 0) * 100).toFixed(2)}%</span>
            </div>

            {/* 9 行解码器横向利润对比表 */}
            <div className="max-h-56 overflow-auto border border-[var(--border)] rounded-[2px]">
              <table className="w-full text-left border-collapse text-[11px]">
                <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[var(--text-secondary)] border-b border-[var(--border)]">
                  <tr>
                    <th className="px-2 py-1.5">解码器方案（点击选用）</th>
                    <th className="px-2 py-1.5 text-right">成功率</th>
                    <th className="px-2 py-1.5 text-center">ME/TE</th>
                    <th className="px-2 py-1.5 text-right">流/张</th>
                    <th className="px-2 py-1.5 text-right">总投入</th>
                    <th className="px-2 py-1.5 text-right">单流发明费</th>
                    <th className="px-2 py-1.5 text-right">下游预期利润/流</th>
                    <th className="px-2 py-1.5 text-right">预期利润率</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)]/40">
                  {(preview.decryptor_comparison ?? []).map((row) => {
                    const active = row.decryptor_type_id === decryptorTypeId;
                    return (
                      <tr
                        key={String(row.decryptor_type_id ?? "none")}
                        onClick={() => setDecryptorTypeId(row.decryptor_type_id)}
                        className={`cursor-pointer transition-colors ${
                          active ? "bg-[var(--primary)]/18" : "hover:bg-[var(--bg-hover)]/45"
                        }`}
                      >
                        <td className="px-2 py-1 text-[var(--text-bright)]">
                          {row.decryptor_name}
                          {row.recommended && (
                            <span className="ml-1.5 px-1 py-0 text-[10px] rounded-[2px] bg-[var(--accent-green)]/20 text-[var(--accent-green)]">
                              推荐
                            </span>
                          )}
                        </td>
                        <td className="px-2 py-1 text-right font-mono">{(row.success_rate * 100).toFixed(1)}%</td>
                        <td className="px-2 py-1 text-center font-mono text-[var(--text-secondary)]">
                          {row.output_me}/{row.output_te}
                        </td>
                        <td className="px-2 py-1 text-right font-mono">{row.runs_per_bpc}</td>
                        <td className="px-2 py-1 text-right font-mono">{fmtIsk(row.total_cost)}</td>
                        <td className="px-2 py-1 text-right font-mono text-[var(--accent-cyan)]">{fmtIsk(row.bpc_unit_cost)}</td>
                        <td
                          className={`px-2 py-1 text-right font-mono ${
                            !row.downstream_available
                              ? "text-[var(--text-secondary)]"
                              : row.expected_net_profit_per_run >= 0
                              ? "text-[var(--accent-green)]"
                              : "text-[var(--accent-red)]"
                          }`}
                        >
                          {row.downstream_available ? fmtIsk(row.expected_net_profit_per_run) : "—"}
                        </td>
                        <td
                          className={`px-2 py-1 text-right font-mono font-semibold ${
                            !row.downstream_available
                              ? "text-[var(--text-secondary)]"
                              : row.expected_margin_pct >= 0
                              ? "text-[var(--accent-green)]"
                              : "text-[var(--accent-red)]"
                          }`}
                        >
                          {row.downstream_available ? `${row.expected_margin_pct.toFixed(1)}%` : "—"}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        ) : preview?.ok ? (
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 px-2.5 py-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
            <div>
              <div className="text-[10px] text-[var(--text-secondary)]">总投入（材料+安装费）</div>
              <div className="text-[13px] font-semibold font-mono text-[var(--text-bright)]">{fmtIsk(preview.total_cost ?? 0)}</div>
              <div className="text-[10px] text-[var(--text-secondary)]">SCI {((preview.sci ?? 0) * 100).toFixed(2)}%</div>
            </div>
            <div>
              <div className="text-[10px] text-[var(--text-secondary)]">
                {mode === "copying" ? "单流程拷贝费" : "单级研究费"}
              </div>
              <div className="text-[13px] font-semibold font-mono text-[var(--accent-cyan)]">
                {fmtIsk(preview.unit_research_cost ?? 0)}
              </div>
              {mode === "copying" && (
                <div className="text-[10px] text-[var(--text-secondary)]">单份 {fmtIsk(preview.per_copy_cost ?? 0)}</div>
              )}
            </div>
            <div>
              <div className="text-[10px] text-[var(--text-secondary)]">预期单次 / 总时长</div>
              <div className="text-[13px] font-semibold font-mono text-[var(--primary)]">
                {fmtDurShort(preview.total_time)}
              </div>
              <div className="text-[10px] text-[var(--text-secondary)]">单次 {fmtDurShort(preview.time_per_job)}</div>
            </div>
            <div>
              <div className="text-[10px] text-[var(--text-secondary)]">建筑时间修正</div>
              <div className="text-[13px] font-semibold font-mono text-[var(--text-bright)]">
                ×{Number(preview.structure_time_mod ?? 1).toFixed(2)}
              </div>
              <div className="text-[10px] text-[var(--text-secondary)]">
                {mode === "copying"
                  ? `科学原理 L${preview.time_skills?.["科学原理"] ?? 0}`
                  : mode === "research_material"
                  ? `冶金学 L${preview.time_skills?.["冶金学"] ?? 0}`
                  : `研究概论 L${preview.time_skills?.["研究概论"] ?? 0}`}
              </div>
            </div>
          </div>
        ) : null}

        <RhineInput label="备注（可选）" value={note} onChange={(e) => setNote(e.target.value)} placeholder="附加说明..." />
      </div>
    </RhineDialog>
  );
};

/* ============================================================================
 * 2. 批量并行拆线弹窗 (MassParallel / ChildParallel)
 * ========================================================================== */
export const ParallelSplitDialog: React.FC<{
  open: boolean;
  plans: SimplePlanRow[];
  onOpenChange: (o: boolean) => void;
  onApplied: () => void;
  onError: (msg: string) => void;
}> = ({ open, plans, onOpenChange, onApplied, onError }) => {
  const [parallels, setParallels] = useState(2);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (open && plans.length === 1) {
      setParallels(Math.max(1, Number(plans[0].parallels ?? 1)));
    }
  }, [open, plans]);

  const apply = async () => {
    setSaving(true);
    try {
      for (const p of plans) {
        await apiSend("PATCH", `/api/industry/plans/${p.id}`, {
          parallels: Math.min(20, Math.max(1, Math.floor(parallels))),
        });
      }
      onApplied();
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
      title="批量设置并行产线"
      subtitle={`已选 ${plans.length} 条计划`}
      width={620}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton variant="primary" disabled={saving || plans.length === 0} onClick={() => void apply()}>
            {saving ? "应用中..." : `应用到 ${plans.length} 条计划`}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        <div className="flex items-end gap-3">
          <RhineInput
            label="目标并行产线数 (1~20)"
            type="number"
            min={1}
            max={20}
            value={parallels}
            onChange={(e) => setParallels(Math.min(20, Math.max(1, Number(e.target.value) || 1)))}
            className="w-44"
          />
          <div className="flex items-center gap-1 pb-0.5">
            {[1, 2, 4, 6, 8, 10].map((n) => (
              <RhineButton key={n} variant={parallels === n ? "primary" : "default"} onClick={() => setParallels(n)}>
                ×{n}
              </RhineButton>
            ))}
          </div>
        </div>
        <div className="max-h-56 overflow-auto border border-[var(--border)] rounded-[2px]">
          <table className="w-full text-left border-collapse text-[11px]">
            <thead className="bg-[var(--bg-surface)] text-[var(--text-secondary)] border-b border-[var(--border)]">
              <tr>
                <th className="px-2 py-1.5">计划</th>
                <th className="px-2 py-1.5 text-right">总流程</th>
                <th className="px-2 py-1.5 text-right">原并行</th>
                <th className="px-2 py-1.5 text-right">新并行 / 单线流程</th>
              </tr>
            </thead>
            <tbody>
              {plans.map((p) => {
                const totalRuns = Math.max(1, Number(p.runs ?? 1));
                const perLine = Math.ceil(totalRuns / Math.max(1, parallels));
                return (
                  <tr key={p.id} className="border-b border-[var(--border)]/40">
                    <td className="px-2 py-1.5 text-[var(--text-bright)]">{p.product_name || p.blueprint_name || `#${p.id}`}</td>
                    <td className="px-2 py-1.5 text-right font-mono">{totalRuns}</td>
                    <td className="px-2 py-1.5 text-right font-mono text-[var(--text-secondary)]">{p.parallels ?? 1}</td>
                    <td className="px-2 py-1.5 text-right font-mono text-[var(--primary)]">
                      {parallels} 线 (约 {perLine}/线)
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </RhineDialog>
  );
};

/* ============================================================================
 * 3. 父级 BOM 拆解弹窗 (ParentDecomposeDialog)
 * ========================================================================== */
interface BomMat {
  type_id: number;
  name?: string;
  zh_name?: string;
  quantity?: number;
  qty?: number;
  jita_sell?: number;
}

export const ParentDecomposeDialog: React.FC<{
  open: boolean;
  plan: SimplePlanRow | null;
  onOpenChange: (o: boolean) => void;
  onCreated: () => void;
  onError: (msg: string) => void;
}> = ({ open, plan, onOpenChange, onCreated, onError }) => {
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [materials, setMaterials] = useState<BomMat[]>([]);
  const [checked, setChecked] = useState<Record<number, boolean>>({});
  const [me, setMe] = useState(10);
  const [te, setTe] = useState(20);

  const onErrorRef = useRef(onError);
  onErrorRef.current = onError;

  useEffect(() => {
    if (!open || !plan?.product_type_id) return;
    setLoading(true);
    void apiGet<{ bom_materials?: BomMat[] }>(`/api/query/item/${plan.product_type_id}`)
      .then((res) => {
        const mats = Array.isArray(res.bom_materials) ? res.bom_materials : [];
        setMaterials(mats);
        const init: Record<number, boolean> = {};
        mats.forEach((m) => {
          init[m.type_id] = true;
        });
        setChecked(init);
      })
      .catch((e) => onErrorRef.current(String(e)))
      .finally(() => setLoading(false));
  }, [open, plan?.product_type_id]);

  const parentRuns = Math.max(1, Number(plan?.runs ?? 1));
  const selectedMats = materials.filter((m) => checked[m.type_id]);

  const handleDecompose = async () => {
    if (!plan || selectedMats.length === 0) return;
    setSaving(true);
    try {
      for (const m of selectedMats) {
        const unitQty = Math.max(1, Number(m.quantity ?? m.qty ?? 1));
        await apiSend("POST", "/api/industry/plans", {
          product_type_id: m.type_id,
          product_name: m.zh_name || m.name || String(m.type_id),
          activity: "manufacturing",
          runs: unitQty * parentRuns,
          parallels: 1,
          me_level: me,
          te_level: te,
          char_name: plan.executor ?? "",
          facility: plan.facility ?? "",
          notes: `由 #${plan.id} ${plan.product_name ?? ""} 拆解`,
        });
      }
      onCreated();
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
      title="父级 BOM 拆解排产"
      subtitle={plan ? `${plan.product_name ?? ""} × ${parentRuns} 流程` : ""}
      width={700}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton variant="primary" disabled={saving || selectedMats.length === 0} onClick={() => void handleDecompose()}>
            {saving ? "生成中..." : `生成 ${selectedMats.length} 条子制造计划`}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        <div className="flex items-center justify-between gap-3 flex-wrap">
          <span className="text-[var(--text-secondary)]">勾选需要自产的子组件，将按父计划总流程数自动换算子制造流程：</span>
          <div className="flex items-center gap-2">
            <RhineInput label="子计划 ME" type="number" min={0} max={10} value={me} onChange={(e) => setMe(Number(e.target.value) || 0)} className="w-24" />
            <RhineInput label="子计划 TE" type="number" min={0} max={20} value={te} onChange={(e) => setTe(Number(e.target.value) || 0)} className="w-24" />
          </div>
        </div>
        {loading ? (
          <div className="py-10 text-center text-[var(--text-secondary)]">正在读取蓝图 BOM 结构...</div>
        ) : materials.length === 0 ? (
          <div className="py-10 text-center text-[var(--text-secondary)]">当前产物无底层制造 BOM 材料记录</div>
        ) : (
          <div className="max-h-[52vh] overflow-auto border border-[var(--border)] rounded-[2px]">
            <table className="w-full text-left border-collapse text-[12px]">
              <thead className="bg-[var(--bg-surface)] text-[var(--text-secondary)] border-b border-[var(--border)]">
                <tr>
                  <th className="px-2 py-1.5 w-8">选</th>
                  <th className="px-2 py-1.5">组件名称</th>
                  <th className="px-2 py-1.5 text-right">单流程用量</th>
                  <th className="px-2 py-1.5 text-right">总需求量</th>
                </tr>
              </thead>
              <tbody>
                {materials.map((m) => {
                  const unitQty = Math.max(1, Number(m.quantity ?? m.qty ?? 1));
                  return (
                    <tr key={m.type_id} className="border-b border-[var(--border)]/40 hover:bg-[var(--bg-hover)]/40">
                      <td className="px-2 py-1.5">
                        <input
                          type="checkbox"
                          checked={!!checked[m.type_id]}
                          onChange={(e) => setChecked((prev) => ({ ...prev, [m.type_id]: e.target.checked }))}
                          className="accent-[var(--primary)]"
                        />
                      </td>
                      <td className="px-2 py-1.5 text-[var(--text-bright)]">
                        {m.zh_name || m.name || `#${m.type_id}`}
                        <span className="ml-1.5 text-[10px] font-mono text-[var(--text-secondary)]">#{m.type_id}</span>
                      </td>
                      <td className="px-2 py-1.5 text-right font-mono">{fmtNum(unitQty)}</td>
                      <td className="px-2 py-1.5 text-right font-mono text-[var(--primary)]">{fmtNum(unitQty * parentRuns)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </RhineDialog>
  );
};

/* ============================================================================
 * 4. 多物品 3 模式横向对比弹窗 (CompareItemsDialog) — 对接 POST /api/query/compare
 * ========================================================================== */
export type CompareMode = "manufacturing" | "trade" | "reaction";

export interface CompareInputItem {
  type_id: number;
  name?: string;
}

interface CompareColumn {
  title: string;
  width: number;
  key: string;
}

interface CompareResultRow {
  type_id: number;
  name: string;
  icon_url?: string;
  status?: string;
  [key: string]: unknown;
}

interface CompareResponse {
  mode: CompareMode;
  hub: string;
  columns: CompareColumn[];
  rows: CompareResultRow[];
  valid_count: number;
  best: CompareResultRow | null;
  csv_headers?: string[];
  csv_rows?: string[][];
  csv_text?: string;
}

const COMPARE_MODE_LABELS: { key: CompareMode; label: string }[] = [
  { key: "manufacturing", label: "制造" },
  { key: "trade", label: "贸易" },
  { key: "reaction", label: "反应" },
];

const COMPARE_STATUS_TEXT: Record<string, string> = {
  no_blueprint: "无蓝图",
  no_price: "无价格",
  no_materials: "无材料",
  no_depth: "市场无买单",
};

function formatCompareCell(key: string, value: unknown): string {
  if (value === null || value === undefined || value === "") return key === "status" ? "正常" : "—";
  if (key === "status") return COMPARE_STATUS_TEXT[String(value)] ?? String(value);
  if (key === "name") return String(value);
  if (typeof value === "number") {
    if (key === "margin") return `${value.toFixed(2)}%`;
    if (key === "score" || key === "runs_per_day") return value.toFixed(2);
    return fmtIsk(value, 2);
  }
  return String(value);
}

export const CompareItemsDialog: React.FC<{
  open: boolean;
  onOpenChange: (o: boolean) => void;
  initialItems?: CompareInputItem[];
  initialMode?: CompareMode;
  defaultHub?: string;
}> = ({ open, onOpenChange, initialItems, initialMode = "manufacturing", defaultHub = "Jita" }) => {
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<SuggestItem[]>([]);
  const [items, setItems] = useState<CompareInputItem[]>([]);
  const [mode, setMode] = useState<CompareMode>(initialMode);
  const [hub, setHub] = useState<string>(defaultHub);
  const [buyHub, setBuyHub] = useState<string>(defaultHub);
  const [sellHub, setSellHub] = useState<string>(defaultHub);
  const [buySide, setBuySide] = useState<"buy" | "sell">("sell");
  const [sellSide, setSellSide] = useState<"buy" | "sell">("sell");
  const [characters, setCharacters] = useState<string[]>([]);
  const [charName, setCharName] = useState<string>("");
  const [me, setMe] = useState<number>(0);
  const [te, setTe] = useState<number>(0);
  const [tax, setTax] = useState<number>(0);
  const [comparing, setComparing] = useState(false);
  const [error, setError] = useState("");
  const [statusText, setStatusText] = useState("");
  const [result, setResult] = useState<CompareResponse | null>(null);
  const [rowMenu, setRowMenu] = useState<{ x: number; y: number; row: CompareResultRow } | null>(null);

  useEffect(() => {
    if (!open) return;
    setMode(initialMode);
    setHub(defaultHub || "Jita");
    setBuyHub(defaultHub || "Jita");
    setSellHub(defaultHub || "Jita");
    setError("");
    setStatusText("");
    if (initialItems && initialItems.length > 0) {
      setItems(initialItems);
    }
    void apiGet<{ names?: string[] }>("/api/system/characters")
      .then((res) => {
        const names = Array.isArray(res.names) ? res.names : [];
        setCharacters(names);
        setCharName((prev) => (prev && names.includes(prev) ? prev : names[0] ?? ""));
      })
      .catch(() => {
        setCharacters([]);
      });
  }, [open, initialItems, initialMode, defaultHub]);

  const addItem = (hit: SuggestItem) => {
    if (items.some((x) => x.type_id === hit.type_id)) {
      setQuery("");
      setHits([]);
      return;
    }
    const name = hit.zh_name || hit.name || hit.en_name || `#${hit.type_id}`;
    setItems((prev) => [...prev, { type_id: hit.type_id, name }]);
    setQuery("");
    setHits([]);
  };

  const runCompare = async () => {
    if (items.length === 0) return;
    setComparing(true);
    setError("");
    setStatusText("正在计算对比结果...");
    try {
      const res = await apiSend<CompareResponse>("POST", "/api/query/compare", {
        items,
        mode,
        hub,
        buy_hub: mode === "trade" ? buyHub : hub,
        sell_hub: mode === "trade" ? sellHub : hub,
        buy_side: buySide,
        sell_side: sellSide,
        char_name: charName,
        me,
        te,
        tax,
      });
      setResult(res);
      const bestText = res.best ? ` · 最优项：${res.best.name}` : "";
      setStatusText(`对比完成：共 ${res.rows.length} 项（有效 ${res.valid_count} 项）${bestText}`);
    } catch (err) {
      setResult(null);
      setError(`对比计算失败：${String(err)}`);
      setStatusText("");
    } finally {
      setComparing(false);
    }
  };

  const handleDownloadCsv = () => {
    const csvText = result?.csv_text;
    if (!csvText) return;
    const blob = new Blob([`\uFEFF${csvText}`], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `compare_${mode}_${hub}.csv`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
    setStatusText("已导出 CSV 文件");
  };

  const handleCopyCsv = async () => {
    const csvText = result?.csv_text;
    if (!csvText) return;
    await copyToClipboard(csvText);
    setStatusText("已复制全部 CSV 数据到剪贴板");
  };

  const bestId = result?.best?.type_id ?? null;

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title="多物品批量对比"
      subtitle="支持制造 / 贸易 / 反应 3 模式横向对比并高亮最优项"
      width={900}
      height={640}
      error={error}
      footer={
        <div className="flex items-center justify-between w-full gap-2 flex-wrap">
          <span className="text-[var(--text-secondary)] truncate" style={{ fontSize: "var(--fs-sm)" }}>
            {statusText || `已添加 ${items.length} 项物品`}
          </span>
          <div className="flex items-center gap-2">
            <RhineButton
              size="compact"
              disabled={!result?.csv_text}
              onClick={() => void handleCopyCsv()}
            >
              复制 CSV
            </RhineButton>
            <RhineButton
              size="compact"
              disabled={!result?.csv_text}
              onClick={handleDownloadCsv}
            >
              导出 CSV
            </RhineButton>
            <RhineButton onClick={() => onOpenChange(false)}>关闭</RhineButton>
          </div>
        </div>
      }
    >
      <div className="flex flex-col h-full gap-3" style={{ fontSize: "var(--fs-base)" }}>
        {/* 1. 搜索添加 */}
        <div className="flex items-center gap-2">
          <div className="relative flex-1">
            <RhineSearchField
              value={query}
              onChange={setQuery}
              onDebouncedChange={async (q) => {
                if (!q.trim()) {
                  setHits([]);
                  return;
                }
                try {
                  const res = await apiGet<SuggestItem[]>(`/api/query/suggest?q=${encodeURIComponent(q.trim())}&limit=12`);
                  setHits(Array.isArray(res) ? res : []);
                } catch {
                  setHits([]);
                }
              }}
              onSubmit={() => {
                if (hits.length > 0) addItem(hits[0]);
              }}
              placeholder="搜索物品名称或 Type ID 加入对比..."
              className="w-full"
            />
            {hits.length > 0 && (
              <div className="absolute left-0 right-0 top-full mt-1 z-30 max-h-48 overflow-auto bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-xl">
                {hits.map((h) => (
                  <button
                    key={h.type_id}
                    type="button"
                    onClick={() => addItem(h)}
                    className="w-full text-left px-2.5 py-1.5 hover:bg-[var(--bg-hover)] flex items-center justify-between gap-2 cursor-pointer"
                  >
                    <span className="truncate text-[var(--text-bright)]">{h.zh_name || h.name || h.en_name}</span>
                    <span className="font-mono text-[var(--text-secondary)] shrink-0" style={{ fontSize: "var(--fs-xs)" }}>
                      #{h.type_id}
                    </span>
                  </button>
                ))}
              </div>
            )}
          </div>
          <RhineButton
            variant="primary"
            disabled={hits.length === 0}
            onClick={() => {
              if (hits.length > 0) addItem(hits[0]);
            }}
          >
            添加
          </RhineButton>
          <RhineButton
            disabled={items.length === 0}
            onClick={() => {
              setItems([]);
              setResult(null);
              setStatusText("");
            }}
          >
            清空
          </RhineButton>
        </div>

        {/* 2. 已添加列表 */}
        {items.length > 0 && (
          <div className="flex flex-wrap gap-1.5 p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] max-h-24 overflow-auto">
            {items.map((it, idx) => (
              <span
                key={it.type_id}
                className="inline-flex items-center gap-1 px-2 py-0.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
                style={{ fontSize: "var(--fs-sm)" }}
              >
                <span className="text-[var(--text-secondary)]">{idx + 1}.</span>
                <span className="truncate max-w-[160px]">{it.name || `#${it.type_id}`}</span>
                <button
                  type="button"
                  onClick={() => setItems((prev) => prev.filter((x) => x.type_id !== it.type_id))}
                  className="ml-0.5 text-[var(--text-secondary)] hover:text-[var(--accent-red)] cursor-pointer"
                  aria-label="移除"
                >
                  ×
                </button>
              </span>
            ))}
          </div>
        )}

        {/* 3. 参数行 */}
        <div className="flex items-center gap-2 flex-wrap p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
          <div className="inline-flex border border-[var(--border)] rounded-[2px] overflow-hidden">
            {COMPARE_MODE_LABELS.map((m) => (
              <button
                key={m.key}
                type="button"
                onClick={() => {
                  setMode(m.key);
                  setResult(null);
                }}
                className={`px-2.5 py-1 cursor-pointer transition-colors ${
                  mode === m.key
                    ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-medium"
                    : "bg-[var(--bg-surface-light)] text-[var(--text-secondary)] hover:text-[var(--text-bright)]"
                }`}
                style={{ fontSize: "var(--fs-sm)" }}
              >
                {m.label}
              </button>
            ))}
          </div>

          {mode === "trade" ? (
            <>
              <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                <span>买入</span>
                <select
                  value={buyHub}
                  onChange={(e) => setBuyHub(e.target.value)}
                  className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-1 text-[var(--text-primary)]"
                >
                  {TRADE_HUBS.map((h) => (
                    <option key={h.name} value={h.name}>{h.name}</option>
                  ))}
                </select>
                <select
                  value={buySide}
                  onChange={(e) => setBuySide(e.target.value === "buy" ? "buy" : "sell")}
                  className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-1 text-[var(--text-primary)]"
                >
                  <option value="sell">卖单价</option>
                  <option value="buy">买单价</option>
                </select>
              </label>
              <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                <span>卖出</span>
                <select
                  value={sellHub}
                  onChange={(e) => setSellHub(e.target.value)}
                  className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-1 text-[var(--text-primary)]"
                >
                  {TRADE_HUBS.map((h) => (
                    <option key={h.name} value={h.name}>{h.name}</option>
                  ))}
                </select>
                <select
                  value={sellSide}
                  onChange={(e) => setSellSide(e.target.value === "buy" ? "buy" : "sell")}
                  className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-1 text-[var(--text-primary)]"
                >
                  <option value="sell">卖单价</option>
                  <option value="buy">买单价</option>
                </select>
              </label>
            </>
          ) : (
            <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
              <span>区域</span>
              <select
                value={hub}
                onChange={(e) => setHub(e.target.value)}
                className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-1 text-[var(--text-primary)]"
              >
                {TRADE_HUBS.map((h) => (
                  <option key={h.name} value={h.name}>{h.label}</option>
                ))}
              </select>
            </label>
          )}

          <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
            <span>角色</span>
            <select
              value={charName}
              onChange={(e) => setCharName(e.target.value)}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-1 text-[var(--text-primary)] max-w-[140px]"
            >
              <option value="">（默认/无）</option>
              {characters.map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
          </label>

          {mode === "manufacturing" && (
            <>
              <RhineInput
                label="ME"
                type="number"
                min={0}
                max={10}
                value={me}
                onChange={(e) => setMe(Math.min(10, Math.max(0, Number(e.target.value) || 0)))}
                className="w-14"
              />
              <RhineInput
                label="TE"
                type="number"
                min={0}
                max={20}
                value={te}
                onChange={(e) => setTe(Math.min(20, Math.max(0, Number(e.target.value) || 0)))}
                className="w-14"
              />
            </>
          )}

          <RhineInput
            label="税%"
            type="number"
            step="0.1"
            min={0}
            max={100}
            value={tax}
            onChange={(e) => setTax(Math.min(100, Math.max(0, Number(e.target.value) || 0)))}
            className="w-16"
          />

          <div className="ml-auto">
            <RhineButton
              variant="primary"
              disabled={items.length === 0 || comparing}
              onClick={() => void runCompare()}
            >
              {comparing ? "计算中..." : "开始对比"}
            </RhineButton>
          </div>
        </div>

        {/* 4. 对比结果表 */}
        <div className="flex-1 min-h-0 overflow-auto border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)]">
          {!result ? (
            <div className="h-full flex items-center justify-center text-[var(--text-secondary)] p-8">
              {items.length === 0 ? "在上方搜索栏添加物品后点击「开始对比」" : "点击「开始对比」生成横向对比矩阵"}
            </div>
          ) : (
            <table className="w-full text-left border-collapse">
              <thead className="sticky top-0 bg-[var(--bg-surface-light)] border-b border-[var(--border)]" style={{ fontSize: "var(--fs-sm)" }}>
                <tr>
                  {result.columns.map((col) => (
                    <th
                      key={col.key}
                      className={`px-2.5 py-2 text-[var(--text-secondary)] font-semibold whitespace-nowrap ${
                        col.key === "name" ? "text-left min-w-[180px]" : "text-right"
                      }`}
                    >
                      {col.title}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {result.rows.map((row, idx) => {
                  const isBest = bestId !== null && row.type_id === bestId && !row.status;
                  return (
                    <tr
                      key={row.type_id}
                      onContextMenu={(ev) => {
                        ev.preventDefault();
                        setRowMenu({ x: ev.clientX, y: ev.clientY, row });
                      }}
                      className={`border-b border-[var(--border)]/40 hover:bg-[var(--row-hover-bg)] ${
                        isBest
                          ? "bg-[var(--accent-green)]/12"
                          : idx % 2 === 1
                          ? "bg-[var(--row-stripe-bg)]"
                          : ""
                      }`}
                    >
                      {result.columns.map((col) => {
                        const rawVal = row[col.key];
                        if (col.key === "name") {
                          return (
                            <td key={col.key} className="px-2.5 py-1.5">
                              <div className="flex items-center gap-2 min-w-0">
                                <img
                                  src={row.icon_url || `/api/icons/${row.type_id}.png`}
                                  alt=""
                                  className="w-5 h-5 shrink-0 object-contain"
                                  onError={(e) => {
                                    (e.currentTarget as HTMLImageElement).style.visibility = "hidden";
                                  }}
                                />
                                <span className="truncate text-[var(--text-bright)] font-medium">{row.name}</span>
                                {isBest && <RhineBadge tone="green">最优</RhineBadge>}
                              </div>
                            </td>
                          );
                        }
                        const isProfitCol = col.key === "profit" || col.key === "gross_profit" || col.key === "margin";
                        const numVal = typeof rawVal === "number" ? rawVal : null;
                        const colorCls = isProfitCol && numVal !== null
                          ? numVal > 0
                            ? "text-[var(--accent-green)]"
                            : numVal < 0
                            ? "text-[var(--accent-red)]"
                            : "text-[var(--text-primary)]"
                          : col.key === "status" && rawVal
                          ? "text-[var(--accent-yellow)]"
                          : "text-[var(--text-primary)]";
                        return (
                          <td
                            key={col.key}
                            className={`px-2.5 py-1.5 text-right font-mono tabular-nums whitespace-nowrap ${colorCls}`}
                          >
                            {formatCompareCell(col.key, rawVal)}
                          </td>
                        );
                      })}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </div>
      </div>

      <RhineContextMenu
        open={Boolean(rowMenu)}
        x={rowMenu?.x ?? 0}
        y={rowMenu?.y ?? 0}
        onClose={() => setRowMenu(null)}
        items={
          rowMenu
            ? ([
                {
                  key: "copy-name",
                  label: `复制名称「${rowMenu.row.name.length > 14 ? `${rowMenu.row.name.slice(0, 14)}…` : rowMenu.row.name}」`,
                  icon: "copy",
                  onClick: () => {
                    void copyToClipboard(rowMenu.row.name);
                    setStatusText(`已复制名称：${rowMenu.row.name}`);
                  },
                },
                {
                  key: "copy-id",
                  label: `复制 Type ID (${rowMenu.row.type_id})`,
                  icon: "copy",
                  onClick: () => {
                    void copyToClipboard(String(rowMenu.row.type_id));
                    setStatusText(`已复制 Type ID：${rowMenu.row.type_id}`);
                  },
                },
                {
                  key: "copy-row",
                  label: "复制本行数据 (TSV)",
                  icon: "file-text",
                  disabled: !result,
                  onClick: () => {
                    if (!result) return;
                    const line = result.columns
                      .map((c) => formatCompareCell(c.key, rowMenu.row[c.key]))
                      .join("\t");
                    void copyToClipboard(line);
                    setStatusText(`已复制行数据：${rowMenu.row.name}`);
                  },
                },
                { key: "div-1", divider: true },
                {
                  key: "remove",
                  label: "从对比列表移除",
                  icon: "trash",
                  danger: true,
                  onClick: () => {
                    const tid = rowMenu.row.type_id;
                    setItems((prev) => prev.filter((x) => x.type_id !== tid));
                    setResult((prev) =>
                      prev ? { ...prev, rows: prev.rows.filter((r) => r.type_id !== tid) } : null
                    );
                    setStatusText(`已移除：${rowMenu.row.name}`);
                  },
                },
              ] satisfies RhineMenuItem[])
            : []
        }
      />
    </RhineDialog>
  );
};

/* ============================================================================
 * 5. 可制造清单评分参数弹窗 (ScoreParamsDialog) — 对接 query.py ScoreParams
 * ========================================================================== */
export interface MfgScoreParams {
  hub: string;
  char_name: string;
  tax: number;
  bp_me: number;
  bp_te: number;
  price_type_mat: "sell" | "buy" | string;
  price_type_prod: "sell" | "buy" | string;
  system_id: number | null;
}

interface SystemHit {
  solar_system_id: number;
  name: string;
  security?: number;
}

const DEFAULT_MFG_SCORE_PARAMS: MfgScoreParams = {
  hub: "Jita",
  char_name: "",
  tax: 0,
  bp_me: 0,
  bp_te: 0,
  price_type_mat: "sell",
  price_type_prod: "sell",
  system_id: null,
};

export const ScoreParamsDialog: React.FC<{
  open: boolean;
  onOpenChange: (o: boolean) => void;
  onSaved: (params?: MfgScoreParams) => void;
  initialParams?: Partial<MfgScoreParams>;
  title?: string;
}> = ({ open, onOpenChange, onSaved, initialParams, title = "评分参数设置" }) => {
  const [params, setParams] = useState<MfgScoreParams>(DEFAULT_MFG_SCORE_PARAMS);
  const [characters, setCharacters] = useState<string[]>([]);
  const [sysQuery, setSysQuery] = useState("");
  const [sysHits, setSysHits] = useState<SystemHit[]>([]);
  const [sysLabel, setSysLabel] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open) return;
    setError("");
    setSysQuery("");
    setSysHits([]);
    void Promise.all([
      apiGet<{ names?: string[] }>("/api/system/characters").catch(() => ({ names: [] })),
      apiGet<Record<string, unknown>>("/api/system/settings").catch(() => ({} as Record<string, unknown>)),
    ]).then(([charsRes, settings]) => {
      const names = Array.isArray(charsRes.names) ? charsRes.names : [];
      setCharacters(names);
      const saved = (settings.mfg_score_params ?? {}) as Partial<MfgScoreParams>;
      const merged: MfgScoreParams = {
        ...DEFAULT_MFG_SCORE_PARAMS,
        ...saved,
        ...(initialParams ?? {}),
      };
      setParams(merged);
      setSysLabel(merged.system_id ? `星系 ID #${merged.system_id}` : "默认（按机库星系）");
    });
  }, [open, initialParams]);

  const handleSystemSearch = async (q: string) => {
    const kw = q.trim();
    if (!kw) {
      setSysHits([]);
      return;
    }
    try {
      const res = await apiGet<SystemHit[]>(`/api/system/search/systems?q=${encodeURIComponent(kw)}&limit=20`);
      setSysHits(Array.isArray(res) ? res : []);
    } catch {
      setSysHits([]);
    }
  };

  const handleSave = async () => {
    setSaving(true);
    setError("");
    try {
      await apiSend("PATCH", "/api/system/settings", { mfg_score_params: params });
      onSaved(params);
      onOpenChange(false);
    } catch (err) {
      setError(`保存评分参数失败：${String(err)}`);
    } finally {
      setSaving(false);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={title}
      subtitle="配置枢纽、人物、税率、蓝图 ME/TE、价格源与制造星系"
      width={600}
      error={error}
      footer={
        <>
          <RhineButton
            onClick={() => {
              setParams(DEFAULT_MFG_SCORE_PARAMS);
              setSysLabel("默认（按机库星系）");
            }}
          >
            恢复默认
          </RhineButton>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton variant="primary" disabled={saving} onClick={() => void handleSave()}>
            {saving ? "保存中..." : "确定"}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3" style={{ fontSize: "var(--fs-base)" }}>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <label className="flex flex-col gap-1 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
            <span>贸易中心（枢纽）</span>
            <select
              value={params.hub}
              onChange={(e) => setParams((p) => ({ ...p, hub: e.target.value }))}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1.5 text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
              style={{ fontSize: "var(--fs-base)" }}
            >
              {TRADE_HUBS.map((h) => (
                <option key={h.name} value={h.name}>{h.label}</option>
              ))}
            </select>
          </label>

          <label className="flex flex-col gap-1 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
            <span>人物配置</span>
            <select
              value={params.char_name}
              onChange={(e) => setParams((p) => ({ ...p, char_name: e.target.value }))}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1.5 text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
              style={{ fontSize: "var(--fs-base)" }}
            >
              <option value="">（默认/无技能加成）</option>
              {characters.map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
          </label>
        </div>

        <div className="grid grid-cols-3 gap-3">
          <RhineInput
            label="设施税(%)"
            type="number"
            step="0.1"
            min={0}
            max={100}
            value={params.tax}
            onChange={(e) => setParams((p) => ({ ...p, tax: Math.min(100, Math.max(0, Number(e.target.value) || 0)) }))}
            className="w-full"
          />
          <RhineInput
            label="蓝图 ME"
            type="number"
            min={0}
            max={10}
            value={params.bp_me}
            onChange={(e) => setParams((p) => ({ ...p, bp_me: Math.min(10, Math.max(0, Number(e.target.value) || 0)) }))}
            className="w-full"
          />
          <RhineInput
            label="蓝图 TE"
            type="number"
            min={0}
            max={20}
            value={params.bp_te}
            onChange={(e) => setParams((p) => ({ ...p, bp_te: Math.min(20, Math.max(0, Number(e.target.value) || 0)) }))}
            className="w-full"
          />
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1 border-t border-[var(--border)]/60">
          <label className="flex flex-col gap-1 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
            <span>材料价格源</span>
            <select
              value={params.price_type_mat}
              onChange={(e) => setParams((p) => ({ ...p, price_type_mat: e.target.value }))}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1.5 text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
              style={{ fontSize: "var(--fs-base)" }}
            >
              <option value="sell">最低卖价 (sell)</option>
              <option value="buy">最高买价 (buy)</option>
            </select>
          </label>
          <label className="flex flex-col gap-1 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
            <span>成品价格源</span>
            <select
              value={params.price_type_prod}
              onChange={(e) => setParams((p) => ({ ...p, price_type_prod: e.target.value }))}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1.5 text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
              style={{ fontSize: "var(--fs-base)" }}
            >
              <option value="sell">最低卖价 (sell)</option>
              <option value="buy">最高买价 (buy)</option>
            </select>
          </label>
        </div>

        <div className="space-y-1.5 pt-1 border-t border-[var(--border)]/60">
          <div className="flex items-center justify-between text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
            <span>制造星系：{sysLabel}</span>
            {params.system_id !== null && (
              <RhineButton
                size="compact"
                onClick={() => {
                  setParams((p) => ({ ...p, system_id: null }));
                  setSysLabel("默认（按机库星系）");
                }}
              >
                清除
              </RhineButton>
            )}
          </div>
          <div className="relative">
            <RhineSearchField
              value={sysQuery}
              onChange={setSysQuery}
              onDebouncedChange={(q) => void handleSystemSearch(q)}
              placeholder="搜索星系名称覆盖制造系统成本指数..."
              className="w-full"
            />
            {sysHits.length > 0 && (
              <div className="absolute left-0 right-0 top-full mt-1 z-30 max-h-40 overflow-auto bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-xl">
                {sysHits.map((s) => (
                  <button
                    key={s.solar_system_id}
                    type="button"
                    onClick={() => {
                      setParams((p) => ({ ...p, system_id: s.solar_system_id }));
                      setSysLabel(`${s.name} (#${s.solar_system_id})`);
                      setSysQuery("");
                      setSysHits([]);
                    }}
                    className="w-full text-left px-2.5 py-1.5 hover:bg-[var(--bg-hover)] flex items-center justify-between cursor-pointer"
                  >
                    <span className="text-[var(--text-bright)]">{s.name}</span>
                    <span className="font-mono text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                      {typeof s.security === "number" ? s.security.toFixed(1) : ""} · #{s.solar_system_id}
                    </span>
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </RhineDialog>
  );
};

/* ============================================================================
 * 6. 母项递归拆解弹窗 (DecomposeDialog — 对接 /decompose/preview|apply)
 * ========================================================================== */
interface DecomposePreviewItem {
  product_type_id: number;
  name?: string;
  group_number?: number;
  sub_level?: number;
  demand?: number;
  runs?: number;
  parallels?: number;
  me_level?: number;
  te_level?: number;
  profit?: number | null;
  duration_sec?: number | null;
  market_unit_price?: number | null;
  self_unit_cost?: number | null;
  save_amount?: number | null;
  activity?: string;
}

interface DecomposePreviewResp {
  plan_id: number;
  group_number?: number;
  is_empty?: boolean;
  items?: DecomposePreviewItem[];
  count?: number;
}

interface DecomposeApplyResp {
  ok?: boolean;
  plan_id?: number;
  group_number?: number;
  created?: number;
  updated?: number;
  deleted?: number;
  removed?: number;
}

type DecomposeSortKey =
  | "sub_level"
  | "name"
  | "demand"
  | "runs"
  | "me_level"
  | "duration_sec"
  | "save_amount"
  | "profit";

export const DecomposeDialog: React.FC<{
  open: boolean;
  plan?: SimplePlanRow | null;
  plans?: SimplePlanRow[];
  onOpenChange: (o: boolean) => void;
  onApplied: (summary: string) => void;
  onError: (msg: string) => void;
}> = ({ open, plan, plans, onOpenChange, onApplied, onError }) => {
  const effectivePlans = useMemo(() => {
    if (plans && plans.length > 0) return plans;
    return plan ? [plan] : [];
  }, [plans, plan]);
  const isBatch = effectivePlans.length > 1;
  const primaryPlan = effectivePlans[0] ?? null;
  const planIdsKey = effectivePlans.map((p) => p.id).join(",");

  const onErrorRef = useRef(onError);
  onErrorRef.current = onError;
  const effectivePlansRef = useRef(effectivePlans);
  effectivePlansRef.current = effectivePlans;

  const [loading, setLoading] = useState(false);
  const [applying, setApplying] = useState(false);
  const [groupNumber, setGroupNumber] = useState<number>(0);
  const [items, setItems] = useState<DecomposePreviewItem[]>([]);
  const [removedIds, setRemovedIds] = useState<Set<number>>(new Set());
  const [selectedRows, setSelectedRows] = useState<Set<number>>(new Set());
  const [blacklistIds, setBlacklistIds] = useState<number[]>([]);
  const [autoExcludedCount, setAutoExcludedCount] = useState(0);
  const [savingBlacklist, setSavingBlacklist] = useState(false);
  const [searchText, setSearchText] = useState("");
  const [sortKey, setSortKey] = useState<DecomposeSortKey>("save_amount");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("asc");

  useEffect(() => {
    if (!open || !planIdsKey) return;
    const currentPlans = effectivePlansRef.current;
    const batchMode = currentPlans.length > 1;
    const first = currentPlans[0];
    if (!first) return;
    setLoading(true);
    setRemovedIds(new Set());
    setSelectedRows(new Set());
    setAutoExcludedCount(0);
    setSearchText("");
    const previewReq = batchMode
      ? apiSend<DecomposePreviewResp>("POST", "/api/industry/plans/decompose-batch/preview", {
          plan_ids: currentPlans.map((p) => p.id),
        })
      : apiSend<DecomposePreviewResp>("POST", `/api/industry/plans/${first.id}/decompose/preview`, {});
    const settingsReq = apiGet<Record<string, unknown>>("/api/system/settings").catch(
      () => ({} as Record<string, unknown>)
    );
    void Promise.all([previewReq, settingsReq])
      .then(([res, settings]) => {
        const list = Array.isArray(res.items) ? res.items : [];
        const rawBl = settings?.decompose_outsource_blacklist;
        const bl = Array.isArray(rawBl)
          ? Array.from(new Set(rawBl.map((x) => Number(x)).filter((n) => Number.isInteger(n) && n > 0)))
          : [];
        const blSet = new Set(bl);
        const autoRemoved = new Set<number>();
        for (const it of list) {
          if (blSet.has(it.product_type_id)) autoRemoved.add(it.product_type_id);
        }
        setBlacklistIds(bl);
        setGroupNumber(Number(res.group_number ?? 0));
        setItems(list);
        setRemovedIds(autoRemoved);
        setAutoExcludedCount(autoRemoved.size);
      })
      .catch((err) => {
        setItems([]);
        onErrorRef.current(String(err));
      })
      .finally(() => setLoading(false));
  }, [open, planIdsKey]);

  const blacklistSet = useMemo(() => new Set(blacklistIds), [blacklistIds]);
  const newBlacklistCandidates = useMemo(
    () => Array.from(removedIds).filter((id) => !blacklistSet.has(id)),
    [removedIds, blacklistSet]
  );

  const persistBlacklist = async (nextIds: number[], restoreFromRemoved?: Set<number>) => {
    setSavingBlacklist(true);
    try {
      const normalized = Array.from(new Set(nextIds.filter((n) => Number.isInteger(n) && n > 0)));
      await apiSend("PATCH", "/api/system/settings", {
        decompose_outsource_blacklist: normalized,
      });
      setBlacklistIds(normalized);
      if (restoreFromRemoved && restoreFromRemoved.size > 0) {
        setRemovedIds((prev) => {
          const next = new Set(prev);
          restoreFromRemoved.forEach((id) => next.delete(id));
          return next;
        });
        setAutoExcludedCount(0);
      }
    } catch (err) {
      onErrorRef.current(`保存外购黑名单失败: ${String(err)}`);
    } finally {
      setSavingBlacklist(false);
    }
  };

  const visibleItems = useMemo(
    () => items.filter((it) => !removedIds.has(it.product_type_id)),
    [items, removedIds]
  );

  const losingIds = useMemo(
    () =>
      visibleItems
        .filter((it) => (it.save_amount != null && it.save_amount < 0) || (it.profit != null && it.profit < 0))
        .map((it) => it.product_type_id),
    [visibleItems]
  );

  const nonPositiveSaveIds = useMemo(
    () =>
      visibleItems
        .filter((it) => it.save_amount == null || it.save_amount <= 0)
        .map((it) => it.product_type_id),
    [visibleItems]
  );

  const totalSaveAmount = useMemo(() => {
    let sum = 0;
    let hasAny = false;
    for (const it of visibleItems) {
      if (it.save_amount != null && Number.isFinite(it.save_amount)) {
        sum += it.save_amount;
        hasAny = true;
      }
    }
    return hasAny ? sum : null;
  }, [visibleItems]);

  const displayItems = useMemo(() => {
    const kw = searchText.trim().toLowerCase();
    const filtered = kw
      ? visibleItems.filter(
          (it) =>
            String(it.name ?? "").toLowerCase().includes(kw) || String(it.product_type_id).includes(kw)
        )
      : visibleItems;

    const getVal = (it: DecomposePreviewItem): number | string | null => {
      switch (sortKey) {
        case "name":
          return String(it.name ?? `#${it.product_type_id}`);
        case "sub_level":
          return Number(it.sub_level ?? 0);
        case "demand":
          return Number(it.demand ?? 0);
        case "runs":
          return Number(it.runs ?? 1) * Number(it.parallels ?? 1);
        case "me_level":
          return Number(it.me_level ?? 0);
        case "duration_sec":
          return it.duration_sec == null ? null : Number(it.duration_sec);
        case "save_amount":
          return it.save_amount == null ? null : Number(it.save_amount);
        case "profit":
          return it.profit == null ? null : Number(it.profit);
      }
    };

    const dir = sortDir === "asc" ? 1 : -1;
    return [...filtered].sort((a, b) => {
      const va = getVal(a);
      const vb = getVal(b);
      if (va == null && vb == null) return 0;
      if (va == null) return 1;
      if (vb == null) return -1;
      if (typeof va === "string" && typeof vb === "string") {
        return va.localeCompare(vb, "zh-CN") * dir;
      }
      return (Number(va) - Number(vb)) * dir;
    });
  }, [visibleItems, searchText, sortKey, sortDir]);

  const toggleSort = (key: DecomposeSortKey) => {
    if (sortKey === key) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortKey(key);
      setSortDir(key === "name" || key === "sub_level" || key === "save_amount" ? "asc" : "desc");
    }
  };

  const sortIndicator = (key: DecomposeSortKey) =>
    sortKey === key ? (
      <span className="ml-0.5 text-[10px] text-[var(--primary)]">{sortDir === "asc" ? "▲" : "▼"}</span>
    ) : null;

  const allDisplayedSelected =
    displayItems.length > 0 && displayItems.every((it) => selectedRows.has(it.product_type_id));

  const removeTypes = (typeIds: number[]) => {
    if (typeIds.length === 0) return;
    setRemovedIds((prev) => {
      const next = new Set(prev);
      typeIds.forEach((t) => next.add(t));
      return next;
    });
    setSelectedRows((prev) => {
      const next = new Set(prev);
      typeIds.forEach((t) => next.delete(t));
      return next;
    });
  };

  const handleApply = async () => {
    if (effectivePlans.length === 0) return;
    setApplying(true);
    try {
      const res = isBatch
        ? await apiSend<DecomposeApplyResp>("POST", "/api/industry/plans/decompose-batch/apply", {
            plan_ids: effectivePlans.map((p) => p.id),
            removed_type_ids: Array.from(removedIds),
          })
        : await apiSend<DecomposeApplyResp>("POST", `/api/industry/plans/${primaryPlan!.id}/decompose/apply`, {
            group_number: groupNumber > 0 ? groupNumber : undefined,
            removed_type_ids: Array.from(removedIds),
          });
      const summary = isBatch
        ? `批量拆解完成（${effectivePlans.length} 个母项）：新增 ${res.created ?? 0}，更新 ${res.updated ?? 0}，清理 ${res.deleted ?? 0}，移除改外购 ${res.removed ?? 0}`
        : `拆解完成（组 #${res.group_number ?? groupNumber}）：新增 ${res.created ?? 0}，更新 ${res.updated ?? 0}，清理 ${res.deleted ?? 0}，移除改外购 ${res.removed ?? 0}`;
      onApplied(summary);
      onOpenChange(false);
    } catch (err) {
      onErrorRef.current(String(err));
    } finally {
      setApplying(false);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={isBatch ? `母项拆解预览（共 ${effectivePlans.length} 个母项）` : "母项拆解预览"}
      subtitle={
        isBatch
          ? effectivePlans.map((p) => p.product_name || `#${p.id}`).slice(0, 4).join("、") +
            (effectivePlans.length > 4 ? ` 等 ${effectivePlans.length} 项` : "")
          : primaryPlan
          ? `#${primaryPlan.id} ${primaryPlan.product_name ?? ""}（组 #${groupNumber || "自动"}）`
          : undefined
      }
      width={1060}
      height="78vh"
      minWidth={680}
      minHeight={360}
      bodyClassName="flex-1 min-h-0 flex flex-col p-4 overflow-hidden"
      footer={
        <div className="flex items-center justify-between w-full gap-2 flex-wrap">
          <div className="flex items-center gap-2 flex-wrap">
            {removedIds.size > 0 && (
              <RhineButton size="compact" onClick={() => setRemovedIds(new Set())}>
                恢复已移除 ({removedIds.size})
              </RhineButton>
            )}
            {newBlacklistCandidates.length > 0 && (
              <RhineButton
                size="compact"
                disabled={savingBlacklist}
                onClick={() => void persistBlacklist([...blacklistIds, ...newBlacklistCandidates])}
              >
                加入默认外购黑名单 (+{newBlacklistCandidates.length})
              </RhineButton>
            )}
            {blacklistIds.length > 0 && (
              <RhineButton
                size="compact"
                disabled={savingBlacklist}
                onClick={() => void persistBlacklist([], blacklistSet)}
              >
                清空外购黑名单 ({blacklistIds.length})
              </RhineButton>
            )}
            {selectedRows.size > 0 && (
              <RhineButton
                size="compact"
                variant="danger"
                onClick={() => removeTypes(Array.from(selectedRows))}
              >
                移除选中项 ({selectedRows.size})
              </RhineButton>
            )}
          </div>
          <div className="flex items-center gap-2">
            <RhineButton onClick={() => onOpenChange(false)}>
              {visibleItems.length === 0 ? "关闭" : "取消"}
            </RhineButton>
            {items.length > 0 && (
              <RhineButton variant="primary" disabled={applying || effectivePlans.length === 0} onClick={() => void handleApply()}>
                {applying ? "拆解落库中..." : "确认拆解"}
              </RhineButton>
            )}
          </div>
        </div>
      }
    >
      <div className="h-full flex flex-col gap-2.5 text-[12px]">
        {loading ? (
          <div className="py-10 text-center text-[var(--text-secondary)]">正在递归解析蓝图依赖并估算子项利润...</div>
        ) : items.length === 0 ? (
          <div className="py-10 text-center text-[var(--text-secondary)] border border-dashed border-[var(--border)] rounded-[2px]">
            当前计划没有可内造拆解的制造/反应子组件。
          </div>
        ) : (
          <>
            <div className="flex items-center justify-between gap-2 text-[var(--text-secondary)] flex-wrap shrink-0">
              <div className="flex items-center gap-3 flex-wrap">
                <span>
                  保留内造 <b className="text-[var(--text-bright)]">{visibleItems.length}</b> 项
                  {removedIds.size > 0 && (
                    <> · 本轮移除改外购 <b className="text-[var(--accent-yellow)]">{removedIds.size}</b> 项</>
                  )}
                  {autoExcludedCount > 0 && (
                    <>（含外购黑名单自动排除 {autoExcludedCount} 项）</>
                  )}
                </span>
                {totalSaveAmount != null && (
                  <span>
                    预计自制总省钱{" "}
                    <b
                      className={`font-mono ${
                        totalSaveAmount >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"
                      }`}
                    >
                      {totalSaveAmount > 0 ? `+${fmtIsk(totalSaveAmount)}` : fmtIsk(totalSaveAmount)}
                    </b>
                  </span>
                )}
              </div>
              <div className="flex items-center gap-2 flex-wrap">
                <div className="w-44">
                  <RhineSearchField
                    value={searchText}
                    onChange={setSearchText}
                    placeholder="筛选组件名..."
                  />
                </div>
                {losingIds.length > 0 && (
                  <RhineButton
                    size="compact"
                    variant="danger"
                    onClick={() => removeTypes(losingIds)}
                  >
                    一键移除制造亏欠项 ({losingIds.length})
                  </RhineButton>
                )}
                {nonPositiveSaveIds.length > 0 && (
                  <RhineButton
                    size="compact"
                    onClick={() => removeTypes(nonPositiveSaveIds)}
                  >
                    仅保留自制省钱项
                  </RhineButton>
                )}
              </div>
            </div>
            <div className="flex-1 min-h-0 overflow-auto border border-[var(--border)] rounded-[2px]">
              <table className="w-full text-left border-collapse text-[12px]">
                <thead className="sticky top-0 z-10 bg-[var(--bg-surface-light)] text-[var(--text-secondary)] border-b border-[var(--border)] select-none">
                  <tr>
                    <th className="px-2 py-1.5 w-9 text-center">
                      <input
                        type="checkbox"
                        checked={allDisplayedSelected}
                        onChange={(e) => {
                          setSelectedRows((prev) => {
                            const next = new Set(prev);
                            if (e.target.checked) {
                              displayItems.forEach((it) => next.add(it.product_type_id));
                            } else {
                              displayItems.forEach((it) => next.delete(it.product_type_id));
                            }
                            return next;
                          });
                        }}
                        className="accent-[var(--primary)]"
                        title="全选/取消全选当前列表"
                      />
                    </th>
                    <th
                      className="px-2 py-1.5 cursor-pointer hover:text-[var(--text-bright)] whitespace-nowrap"
                      onClick={() => toggleSort("name")}
                    >
                      组件{sortIndicator("name")}
                    </th>
                    <th
                      className="px-2 py-1.5 text-center cursor-pointer hover:text-[var(--text-bright)] whitespace-nowrap w-14"
                      onClick={() => toggleSort("sub_level")}
                    >
                      层级{sortIndicator("sub_level")}
                    </th>
                    <th
                      className="px-2 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)] whitespace-nowrap w-22"
                      onClick={() => toggleSort("demand")}
                    >
                      需求{sortIndicator("demand")}
                    </th>
                    <th
                      className="px-2 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)] whitespace-nowrap w-28"
                      onClick={() => toggleSort("runs")}
                    >
                      流程 × 并行{sortIndicator("runs")}
                    </th>
                    <th
                      className="px-2 py-1.5 text-center cursor-pointer hover:text-[var(--text-bright)] whitespace-nowrap w-18"
                      onClick={() => toggleSort("me_level")}
                    >
                      ME/TE{sortIndicator("me_level")}
                    </th>
                    <th
                      className="px-2 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)] whitespace-nowrap w-26"
                      onClick={() => toggleSort("duration_sec")}
                    >
                      预计工时{sortIndicator("duration_sec")}
                    </th>
                    <th
                      className="px-2 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)] whitespace-nowrap w-28"
                      onClick={() => toggleSort("save_amount")}
                    >
                      自制省钱{sortIndicator("save_amount")}
                    </th>
                    <th
                      className="px-2 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)] whitespace-nowrap w-28"
                      onClick={() => toggleSort("profit")}
                    >
                      预估利润{sortIndicator("profit")}
                    </th>
                    <th className="px-2 py-1.5 text-center whitespace-nowrap w-18">操作</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)]/40">
                  {displayItems.map((it) => {
                    const tid = it.product_type_id;
                    const profit = it.profit;
                    const save = it.save_amount;
                    const isLoss = (save != null && save < 0) || (profit != null && profit < 0);
                    return (
                      <tr
                        key={tid}
                        className={`hover:bg-[var(--bg-hover)]/40 ${isLoss ? "bg-[var(--accent-red)]/[0.04]" : ""}`}
                      >
                        <td className="px-2 py-1.5 text-center">
                          <input
                            type="checkbox"
                            checked={selectedRows.has(tid)}
                            onChange={(e) =>
                              setSelectedRows((prev) => {
                                const next = new Set(prev);
                                if (e.target.checked) next.add(tid);
                                else next.delete(tid);
                                return next;
                              })
                            }
                            className="accent-[var(--primary)]"
                          />
                        </td>
                        <td className="px-2 py-1.5 text-[var(--text-bright)]">{it.name || `#${tid}`}</td>
                        <td className="px-2 py-1.5 text-center font-mono text-[11px] text-[var(--text-secondary)] whitespace-nowrap">
                          L{it.sub_level ?? 1}
                        </td>
                        <td className="px-2 py-1.5 text-right font-mono whitespace-nowrap">
                          {fmtNum(Number(it.demand ?? 0))}
                        </td>
                        <td className="px-2 py-1.5 text-right font-mono whitespace-nowrap">
                          {fmtNum(Number(it.runs ?? 1))} × {fmtNum(Number(it.parallels ?? 1))}
                        </td>
                        <td className="px-2 py-1.5 text-center font-mono text-[var(--text-secondary)] whitespace-nowrap">
                          {it.me_level ?? 0}/{it.te_level ?? 0}
                        </td>
                        <td className="px-2 py-1.5 text-right font-mono text-[var(--text-secondary)] whitespace-nowrap">
                          {it.duration_sec ? fmtDurShort(it.duration_sec) : "—"}
                        </td>
                        <td
                          title={
                            it.market_unit_price != null && it.self_unit_cost != null
                              ? `直买 ${fmtIsk(it.market_unit_price)}/件 vs 自制 ${fmtIsk(it.self_unit_cost)}/件`
                              : ""
                          }
                          className={`px-2 py-1.5 text-right font-mono whitespace-nowrap ${
                            save == null
                              ? "text-[var(--text-secondary)]"
                              : save > 0
                              ? "text-[var(--accent-green)]"
                              : "text-[var(--accent-red)]"
                          }`}
                        >
                          {save == null ? "—" : save > 0 ? `+${fmtIsk(save)}` : fmtIsk(save)}
                        </td>
                        <td
                          className={`px-2 py-1.5 text-right font-mono whitespace-nowrap ${
                            profit == null
                              ? "text-[var(--text-secondary)]"
                              : profit >= 0
                              ? "text-[var(--accent-green)]"
                              : "text-[var(--accent-red)]"
                          }`}
                        >
                          {profit == null ? "—" : fmtIsk(profit)}
                        </td>
                        <td className="px-2 py-1.5 text-center whitespace-nowrap">
                          <RhineButton size="compact" onClick={() => removeTypes([tid])}>
                            移除
                          </RhineButton>
                        </td>
                      </tr>
                    );
                  })}
                  {displayItems.length === 0 && (
                    <tr>
                      <td colSpan={10} className="py-8 text-center text-[var(--text-secondary)]">
                        当前筛选条件下无匹配组件
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>
    </RhineDialog>
  );
};

/* ============================================================================
 * 7. 批量大规模产线并行弹窗 (MassParallelDialog — 对接 /mass-parallel/preview|apply)
 * ========================================================================== */
interface MassParallelRow {
  plan_id: number;
  product_type_id: number;
  name: string;
  is_child?: boolean;
  demand: number;
  available: number;
  net_demand: number;
  current_parallels: number;
  current_runs: number;
  current_output: number;
  before_sec?: number;
  after_sec?: number;
  parallels: number;
  runs: number;
  output: number;
  bp_avail?: number;
  bp_short?: boolean;
  max_production_limit?: number;
  char_name?: string;
  locked: boolean;
  short: boolean;
  check: string;
  check_token: string;
}

interface MassParallelResp {
  ok?: boolean;
  mode?: "lines" | "days" | "duration";
  param?: number;
  scope?: "all" | "children" | "mothers";
  any_short?: boolean;
  locked_ids?: number[];
  before_max_sec?: number;
  after_max_sec?: number;
  total_lines_used?: number;
  char_total_slots?: number;
  char_running_slots?: number;
  char_free_slots?: number;
  bp_short_count?: number;
  rows?: MassParallelRow[];
  updated?: number;
  skipped_locked?: number[];
}

function fmtMassDur(sec: number | undefined): string {
  if (!sec || sec <= 0) return "—";
  const d = Math.floor(sec / 86400);
  const h = Math.floor((sec % 86400) / 3600);
  const m = Math.floor((sec % 3600) / 60);
  if (d >= 365) return `${(d / 30).toFixed(1)}月`;
  if (d > 0) return `${d}d${h}h`;
  if (h > 0) return `${h}h${m}m`;
  return `${Math.max(1, m)}m`;
}

export const MassParallelDialog: React.FC<{
  open: boolean;
  planIds: number[];
  onOpenChange: (o: boolean) => void;
  onApplied: (summary: string) => void;
  onError: (msg: string) => void;
}> = ({ open, planIds, onOpenChange, onApplied, onError }) => {
  const [scope, setScope] = useState<"all" | "children" | "mothers">("all");
  const [mode, setMode] = useState<"lines" | "days">("lines");
  const [param, setParam] = useState<number>(20);
  const [respectBlueprints, setRespectBlueprints] = useState<boolean>(false);
  const [autoBind, setAutoBind] = useState<boolean>(true);
  const [autoAssignChars, setAutoAssignChars] = useState<boolean>(true);
  const [overrides, setOverrides] = useState<Record<string, number>>({});
  const [rows, setRows] = useState<MassParallelRow[]>([]);
  const [hasPreview, setHasPreview] = useState(false);
  const [anyShort, setAnyShort] = useState(false);
  const [lockedIds, setLockedIds] = useState<number[]>([]);
  const [summary, setSummary] = useState<{
    beforeMax: number;
    afterMax: number;
    totalLines: number;
    charSlots: number;
    charFreeSlots: number;
    bpShort: number;
  }>({ beforeMax: 0, afterMax: 0, totalLines: 0, charSlots: 11, charFreeSlots: 11, bpShort: 0 });
  const [loading, setLoading] = useState(false);
  const [applying, setApplying] = useState(false);

  useEffect(() => {
    if (!open) return;
    setRows([]);
    setOverrides({});
    setHasPreview(false);
    setAnyShort(false);
    setLockedIds([]);
  }, [open, planIds]);

  const computePreview = async (nextOverrides?: Record<string, number>, nextMode?: "lines" | "days", nextParam?: number) => {
    const effMode = nextMode ?? mode;
    const effParam = nextParam ?? param;
    const effOverrides = nextOverrides ?? overrides;
    setLoading(true);
    try {
      const res = await apiSend<MassParallelResp>("POST", "/api/industry/plans/mass-parallel/preview", {
        plan_ids: planIds,
        scope,
        mode: effMode,
        param: Math.max(1, Math.min(effMode === "lines" ? 1000 : 3650, Math.floor(effParam) || 1)),
        respect_blueprints: respectBlueprints,
        auto_bind: autoBind,
        overrides: effOverrides,
      });
      setRows(Array.isArray(res.rows) ? res.rows : []);
      setAnyShort(Boolean(res.any_short));
      setLockedIds(Array.isArray(res.locked_ids) ? res.locked_ids : []);
      setSummary({
        beforeMax: Number(res.before_max_sec ?? 0),
        afterMax: Number(res.after_max_sec ?? 0),
        totalLines: Number(res.total_lines_used ?? 0),
        charSlots: Number(res.char_total_slots ?? 11),
        charFreeSlots: Number(res.char_free_slots ?? res.char_total_slots ?? 11),
        bpShort: Number(res.bp_short_count ?? 0),
      });
      setHasPreview(true);
    } catch (err) {
      onError(String(err));
    } finally {
      setLoading(false);
    }
  };

  const handleModeChange = (next: "lines" | "days") => {
    setMode(next);
    setParam(next === "lines" ? Math.max(10, summary.charSlots) : 7);
    setOverrides({});
    setHasPreview(false);
  };

  const handleApply = async () => {
    if (!hasPreview) return;
    setApplying(true);
    try {
      const res = await apiSend<MassParallelResp>("POST", "/api/industry/plans/mass-parallel/apply", {
        plan_ids: planIds,
        scope,
        mode,
        param: Math.max(1, Math.min(mode === "lines" ? 1000 : 3650, Math.floor(param) || 1)),
        respect_blueprints: respectBlueprints,
        auto_bind: autoBind,
        auto_assign_chars: autoAssignChars,
        overrides,
      });
      const skipped = Array.isArray(res.skipped_locked) ? res.skipped_locked.length : 0;
      const msg = skipped > 0
        ? `已排程 ${res.updated ?? 0} 条计划（跳过 ${skipped} 条在产锁定行）`
        : `已排程 ${res.updated ?? 0} 条计划，最长工期 ${fmtMassDur(res.after_max_sec)}`;
      onApplied(msg);
      onOpenChange(false);
    } catch (err) {
      onError(String(err));
    } finally {
      setApplying(false);
    }
  };

  const handleOverrideRow = (r: MassParallelRow, nextP: number) => {
    const safeP = Math.max(1, Math.min(1000, Math.floor(nextP) || 1));
    const totalRuns = Math.max(1, r.current_parallels * r.current_runs);
    const unitSec = r.before_sec && r.current_runs > 0 ? r.before_sec / r.current_runs : 60;
    const nextRuns = Math.max(1, Math.ceil(totalRuns / safeP));
    const nextAfterSec = Math.max(1, Math.round(nextRuns * unitSec));
    setOverrides((prev) => ({ ...prev, [String(r.plan_id)]: safeP }));
    setRows((prev) => {
      const updated = prev.map((item) => {
        if (item.plan_id !== r.plan_id) return item;
        const bpAvail = item.bp_avail ?? 0;
        const bpShort = bpAvail >= 0 && bpAvail < safeP;
        return {
          ...item,
          parallels: safeP,
          runs: nextRuns,
          after_sec: nextAfterSec,
          bp_short: bpShort,
          check: bpShort ? `缺 ${safeP - bpAvail} 张蓝图` : "已微调",
          check_token: bpShort ? "ACCENT_YELLOW" : "ACCENT_GREEN",
        };
      });
      setSummary((s) => ({
        ...s,
        afterMax: updated.reduce((m, x) => Math.max(m, x.after_sec ?? 0), 0),
        totalLines: updated.reduce((sum, x) => sum + x.parallels, 0),
        bpShort: updated.filter((x) => x.bp_short).length,
      }));
      return updated;
    });
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title="大规模产线排程与并行（最短工期最优）"
      subtitle={`关联 ${planIds.length} 条选定计划 · 优先将槽位分配给旗舰/长周期瓶颈组件`}
      width={980}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton
            variant="primary"
            disabled={applying || !hasPreview || rows.length === 0}
            onClick={() => void handleApply()}
          >
            {applying ? "应用中..." : `确认应用${autoBind ? "并绑图" : ""}`}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        <div className="flex items-center gap-2.5 flex-wrap">
          <label className="flex items-center gap-1.5">
            <span className="text-[var(--text-secondary)]">范围：</span>
            <select
              value={scope}
              onChange={(e) => {
                setScope(e.target.value as "all" | "children" | "mothers");
                setHasPreview(false);
              }}
              className="h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
            >
              <option value="all">母项 + 子项（整批压工期）</option>
              <option value="children">仅关联子项</option>
              <option value="mothers">仅选定母项</option>
            </select>
          </label>
          <label className="flex items-center gap-1.5">
            <span className="text-[var(--text-secondary)]">模式：</span>
            <select
              value={mode}
              onChange={(e) => handleModeChange(e.target.value as "lines" | "days")}
              className="h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
            >
              <option value="lines">按总产线槽位（Makespan 最优）</option>
              <option value="days">按目标完成天数反推</option>
            </select>
          </label>
          <RhineInput
            label="参数"
            type="number"
            min={1}
            max={mode === "lines" ? 1000 : 3650}
            value={param}
            onChange={(e) => {
              setParam(Math.max(1, Number(e.target.value) || 1));
              setOverrides({});
              setHasPreview(false);
            }}
            className="w-20"
          />
          <span className="text-[var(--text-secondary)]">{mode === "lines" ? "条槽位" : "天"}</span>
          <RhineButton variant="primary" disabled={loading} onClick={() => void computePreview()}>
            {loading ? "计算中..." : "计算最优排程"}
          </RhineButton>
        </div>

        <div className="flex items-center justify-between gap-2 flex-wrap text-[11px]">
          <div className="flex items-center gap-1 flex-wrap">
            <span className="text-[var(--text-secondary)]">快捷预设：</span>
            {mode === "lines" ? (
              <>
                {[summary.charFreeSlots, summary.charSlots, 10, 20, 30, 50]
                  .filter((v, i, arr) => v > 0 && arr.indexOf(v) === i)
                  .map((n) => (
                    <RhineButton
                      key={n}
                      size="compact"
                      onClick={() => {
                        setParam(n);
                        setOverrides({});
                        void computePreview({}, "lines", n);
                      }}
                    >
                      {n === summary.charFreeSlots && summary.charFreeSlots !== summary.charSlots
                        ? `空闲槽位 (${n})`
                        : n === summary.charSlots
                        ? `角色总槽位 (${n})`
                        : `${n}线`}
                    </RhineButton>
                  ))}
              </>
            ) : (
              [1, 3, 7, 14, 30, 90].map((d) => (
                <RhineButton
                  key={d}
                  size="compact"
                  onClick={() => {
                    setParam(d);
                    setOverrides({});
                    void computePreview({}, "days", d);
                  }}
                >
                  ≤{d}天
                </RhineButton>
              ))
            )}
          </div>
          <div className="flex items-center gap-3">
            <label className="flex items-center gap-1 cursor-pointer">
              <input
                type="checkbox"
                checked={respectBlueprints}
                onChange={(e) => {
                  setRespectBlueprints(e.target.checked);
                  setHasPreview(false);
                }}
              />
              <span>受库存蓝图上限约束</span>
            </label>
            <label className="flex items-center gap-1 cursor-pointer">
              <input
                type="checkbox"
                checked={autoBind}
                onChange={(e) => setAutoBind(e.target.checked)}
              />
              <span>应用后自动绑图</span>
            </label>
            <label className="flex items-center gap-1 cursor-pointer">
              <input
                type="checkbox"
                checked={autoAssignChars}
                onChange={(e) => setAutoAssignChars(e.target.checked)}
              />
              <span>自动分角色</span>
            </label>
          </div>
        </div>

        {hasPreview && (
          <div className="grid grid-cols-3 gap-2">
            <div className="px-3 py-2 border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface-light)]">
              <div className="text-[10px] text-[var(--text-secondary)]">最长单线工期（整批交付瓶颈）</div>
              <div className="text-[14px] font-semibold tabular-nums mt-0.5">
                <span className="text-[var(--text-secondary)]">{fmtMassDur(summary.beforeMax)}</span>
                {" → "}
                <span className={summary.afterMax < summary.beforeMax ? "text-[var(--accent-green)]" : "text-[var(--text-primary)]"}>
                  {fmtMassDur(summary.afterMax)}
                </span>
              </div>
            </div>
            <div className="px-3 py-2 border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface-light)]">
              <div className="text-[10px] text-[var(--text-secondary)]">总占用产线槽位</div>
              <div className="text-[14px] font-semibold tabular-nums mt-0.5">
                {summary.totalLines} 线
                <span className="text-[11px] font-normal text-[var(--text-secondary)] ml-1.5">
                  (角色估算 {summary.charSlots} 槽)
                </span>
              </div>
            </div>
            <div className="px-3 py-2 border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface-light)]">
              <div className="text-[10px] text-[var(--text-secondary)]">蓝图缺口 / 在产锁定</div>
              <div className="text-[14px] font-semibold tabular-nums mt-0.5">
                <span className={summary.bpShort > 0 ? "text-[var(--accent-red)]" : "text-[var(--accent-green)]"}>
                  缺图 {summary.bpShort} 项
                </span>
                {lockedIds.length > 0 && (
                  <span className="text-[11px] font-normal text-[var(--accent-yellow)] ml-2">
                    锁定 {lockedIds.length} 行
                  </span>
                )}
              </div>
            </div>
          </div>
        )}

        {anyShort && (
          <div className="px-2.5 py-1.5 bg-[var(--accent-yellow)]/10 border border-[var(--accent-yellow)]/40 rounded-[2px] text-[11px] text-[var(--accent-yellow)]">
            部分子项调整后仍不满足母项需求，请在确认应用前核实。
          </div>
        )}

        {!hasPreview ? (
          <div className="py-12 text-center text-[var(--text-secondary)] border border-dashed border-[var(--border)] rounded-[2px]">
            选好范围、模式与参数后点「计算最优排程」（或点上方快捷预设）查看工期对比
          </div>
        ) : rows.length === 0 ? (
          <div className="py-10 text-center text-[var(--text-secondary)] border border-dashed border-[var(--border)] rounded-[2px]">
            当前选定范围没有可排程的计划
          </div>
        ) : (
          <div className="max-h-[48vh] overflow-auto border border-[var(--border)] rounded-[2px]">
            <table className="w-full text-left border-collapse text-[11px]">
              <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[var(--text-secondary)] border-b border-[var(--border)]">
                <tr>
                  <th className="px-2 py-1.5">计划</th>
                  <th className="px-2 py-1.5 text-right">净缺口</th>
                  <th className="px-2 py-1.5 text-right">并行 原→新（可微调）</th>
                  <th className="px-2 py-1.5 text-right">流程 原→新</th>
                  <th className="px-2 py-1.5 text-right">工期 原→新</th>
                  <th className="px-2 py-1.5 text-right">库存蓝图</th>
                  <th className="px-2 py-1.5">状态</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]/40">
                {rows.map((r) => {
                  const statusCls =
                    r.check_token === "ACCENT_RED"
                      ? "text-[var(--accent-red)]"
                      : r.check_token === "ACCENT_YELLOW"
                      ? "text-[var(--accent-yellow)]"
                      : "text-[var(--accent-green)]";
                  return (
                    <tr key={r.plan_id} className={r.locked ? "bg-[var(--bg-surface)]/70" : "hover:bg-[var(--bg-hover)]/40"}>
                      <td className="px-2 py-1.5 text-[var(--text-bright)]">
                        <RhineBadge tone={r.is_child ? "cyan" : "primary"} className="mr-1.5">
                          {r.is_child ? "子" : "母"}
                        </RhineBadge>
                        {r.name}
                        {r.max_production_limit && r.max_production_limit > 0 && r.bp_avail !== -1 ? (
                          <span className="ml-1 text-[10px] text-[var(--text-secondary)]">上限{r.max_production_limit}</span>
                        ) : null}
                        {r.char_name ? (
                          <span className="ml-1 text-[10px] text-[var(--accent-cyan)]">{r.char_name}</span>
                        ) : null}
                        {r.locked && <RhineBadge tone="yellow" className="ml-1.5">在产只读</RhineBadge>}
                      </td>
                      <td className="px-2 py-1.5 text-right font-mono">{fmtNum(r.net_demand)}</td>
                      <td className="px-2 py-1.5 text-right font-mono whitespace-nowrap">
                        <span className="text-[var(--text-secondary)]">{r.current_parallels}</span>
                        {" → "}
                        {r.locked ? (
                          <span className="text-[var(--text-secondary)]">{r.parallels}</span>
                        ) : (
                          <input
                            type="number"
                            min={1}
                            max={1000}
                            value={r.parallels}
                            onChange={(e) => handleOverrideRow(r, Number(e.target.value))}
                            className="w-12 h-5 px-1 text-right font-mono text-[11px] bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] text-[var(--primary)] font-semibold"
                          />
                        )}
                      </td>
                      <td className="px-2 py-1.5 text-right font-mono whitespace-nowrap">
                        <span className="text-[var(--text-secondary)]">{r.current_runs}</span>
                        {" → "}
                        <span className={r.locked ? "text-[var(--text-secondary)]" : "text-[var(--text-bright)]"}>
                          {r.runs}
                        </span>
                      </td>
                      <td className="px-2 py-1.5 text-right font-mono whitespace-nowrap">
                        <span className="text-[var(--text-secondary)]">{fmtMassDur(r.before_sec)}</span>
                        {" → "}
                        <span className={(r.after_sec ?? 0) < (r.before_sec ?? 0) ? "text-[var(--accent-green)] font-semibold" : ""}>
                          {fmtMassDur(r.after_sec)}
                        </span>
                      </td>
                      <td className="px-2 py-1.5 text-right font-mono whitespace-nowrap">
                        {r.bp_avail === -1 ? (
                          <span className="text-[var(--accent-green)]">原图无限</span>
                        ) : (
                          <span className={r.bp_short ? "text-[var(--accent-red)] font-semibold" : "text-[var(--text-secondary)]"}>
                            {r.bp_avail ?? 0} 张
                          </span>
                        )}
                      </td>
                      <td className={`px-2 py-1.5 ${statusCls}`}>{r.check}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </RhineDialog>
  );
};
