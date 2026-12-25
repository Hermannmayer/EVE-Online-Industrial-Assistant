/**
 * 补齐剩余 6 组细粒度 QML 业务弹窗：
 * 1) InventionOutcomeDialog（T2 发明结果结算与 BPC 入库）
 * 2) BlueprintImportReviewDialog（蓝图剪贴板导入审核与差异对比）
 * 3) StartableFillDialog（按库存一键填充可开工流程）
 * 4) PlanMaterialsDialog（单计划材料缺口与采购复制）
 * 5) MarketAdviceDialog（结构化市场/关注/LP 规则建议）
 * 6) InitWizardDialog（首次启动分步初始化引导向导）
 */

import React, { useEffect, useMemo, useRef, useState } from "react";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { closeToolWindow, copyToClipboard, readFromClipboard } from "../../lib/desktop";
import { TRADE_HUBS } from "../../theme/tokens";
import { RhineBadge, RhineButton, RhineInput, RhineSearchField } from "../ui/RhineControls";
import { RhineDialog } from "../ui/RhineDialog";
import { StandaloneToolWindowShell } from "../../pages/windows/StandaloneToolWindowShell";
import { useShellStore } from "../../stores/useShellStore";
import type { SimplePlanRow } from "./AdvancedDialogs";
import {
  BlueprintImportChangeDialog,
  getHangarDisplayLabel,
  type BlueprintImportChangeItem,
  type HangarOption,
} from "./StorageDialogs";

type HangarRow = HangarOption;

/* ============================================================================
 * 1. T2 发明结果结算弹窗 (InventionOutcomeDialog — 单条版)
 * ========================================================================== */
export interface InventionOutcomeResult {
  planId: number;
  successes: number;
  runsPerBpc: number;
  actualBpcCount: number;
  actualOutputRuns: number;
}

export const InventionOutcomeDialog: React.FC<{
  open: boolean;
  plan: SimplePlanRow | null;
  onOpenChange: (o: boolean) => void;
  onCompleted: (result?: InventionOutcomeResult) => void;
  onError: (msg: string) => void;
  /** 若提供，则只回传回填结果而不直接调用后端 complete 接口（供 CompletePlansDialog 联动） */
  deferSubmit?: boolean;
}> = ({ open, plan, onOpenChange, onCompleted, onError, deferSubmit = false }) => {
  const [hangars, setHangars] = useState<HangarRow[]>([]);
  const [hangarId, setHangarId] = useState<number>(1);
  const [successes, setSuccesses] = useState<number>(1);
  const [runsPerBpc, setRunsPerBpc] = useState<number>(1);
  const [expectedRate, setExpectedRate] = useState<number>(0.34);
  const [me, setMe] = useState<number>(2);
  const [te, setTe] = useState<number>(4);
  const [costPerRun, setCostPerRun] = useState<number>(0);
  const [markComplete, setMarkComplete] = useState<boolean>(true);
  const [createMfgPlan, setCreateMfgPlan] = useState<boolean>(false);
  const [downstreamProdId, setDownstreamProdId] = useState<number>(0);
  const [downstreamProdName, setDownstreamProdName] = useState<string>("");
  const [saving, setSaving] = useState(false);

  const attempts = Math.max(1, Number(plan?.runs ?? 1) * Math.max(1, Number(plan?.parallels ?? 1)));

  useEffect(() => {
    if (!open) return;
    if (!deferSubmit) {
      void apiGet<{ items?: HangarRow[] }>("/api/inventory/hangars").then((r) => {
        const list = Array.isArray(r.items) ? r.items : [];
        setHangars(list);
        if (list.length > 0) setHangarId(list[0].id);
      });
    }
    if (plan) {
      setExpectedRate(0.34);
      setSuccesses(Math.min(attempts, Math.max(1, Math.round(attempts * 0.34))));
      setRunsPerBpc(1);
      setMe(Number(plan.me ?? 2));
      setTe(Number(plan.te ?? 4));
      setCostPerRun(0);
      setCreateMfgPlan(false);
      setDownstreamProdId(0);
      setDownstreamProdName("");
      if (!deferSubmit) {
        void apiGet<{
          unit_research_cost?: number;
          breakdown?: Record<string, unknown>;
        }>(`/api/industry/plans/${plan.id}/cost-breakdown`)
          .then((res) => {
            const bd = (res.breakdown ?? {}) as Record<string, unknown>;
            const realRate = Number(bd.success_rate ?? 0);
            const realRunsPer = Number(bd.runs_per_bpc ?? 0);
            const realMe = bd.output_me !== undefined ? Number(bd.output_me) : Number(plan.me ?? 2);
            const realTe = bd.output_te !== undefined ? Number(bd.output_te) : Number(plan.te ?? 4);
            const realCost = Number(res.unit_research_cost ?? bd.bpc_unit_cost ?? 0);
            if (realRate > 0) {
              setExpectedRate(realRate);
              setSuccesses(Math.min(attempts, Math.max(0, Math.round(attempts * realRate))));
            }
            if (realRunsPer > 0) setRunsPerBpc(realRunsPer);
            setMe(Math.min(10, Math.max(0, realMe)));
            setTe(Math.min(20, Math.max(0, realTe)));
            if (realCost > 0) setCostPerRun(Math.round(realCost));
            setDownstreamProdId(Number(bd.downstream_product_type_id ?? 0));
            setDownstreamProdName(String(bd.downstream_product_name ?? ""));
          })
          .catch(() => undefined);
      }
    }
  }, [open, plan, deferSubmit, attempts]);

  const actualRuns = successes * runsPerBpc;
  const expected = attempts * expectedRate;
  const hintText =
    successes === 0
      ? "成功 0 条：材料与输入蓝图流程已被消耗，本次不入库 BPC 产物。"
      : Math.abs(successes - expected) > Math.max(2, attempts * 0.3)
      ? `实际成功 ${successes} 条与参考期望 (${expected.toFixed(1)} 条，成功率 ${(expectedRate * 100).toFixed(1)}%) 差距较大，请核对游戏内结果。`
      : `参考期望 ${(expectedRate * 100).toFixed(1)}% ≈ ${expected.toFixed(1)} 条；按游戏里实际成功的产线条数填写。`;

  const handleSubmit = async () => {
    if (!plan) return;
    const resObj: InventionOutcomeResult = {
      planId: plan.id,
      successes,
      runsPerBpc,
      actualBpcCount: successes,
      actualOutputRuns: actualRuns,
    };
    if (deferSubmit) {
      onCompleted(resObj);
      onOpenChange(false);
      return;
    }
    setSaving(true);
    try {
      if (successes > 0 && plan.product_type_id) {
        await apiSend("POST", "/api/inventory/blueprints", {
          hangar_id: hangarId,
          blueprint_type_id: plan.product_type_id,
          is_bpo: false,
          me_level: me,
          te_level: te,
          runs: Math.max(1, runsPerBpc),
          quantity: successes,
          cost_per_run: Math.max(0, costPerRun),
          notes: `T2 发明结算 (#${plan.id})`,
        });
      }
      if (markComplete) {
        await apiSend("POST", `/api/industry/plans/${plan.id}/status`, {
          action: "complete",
          actual_output_runs: actualRuns,
          actual_bpc_count: successes,
        });
      }
      if (createMfgPlan && successes > 0 && downstreamProdId > 0) {
        await apiSend("POST", "/api/industry/plans", {
          product_type_id: downstreamProdId,
          product_name: downstreamProdName || String(downstreamProdId),
          blueprint_type_id: plan.product_type_id,
          activity: "manufacturing",
          runs: Math.max(1, runsPerBpc),
          parallels: Math.max(1, successes),
          me_level: me,
          te_level: te,
          notes: `由发明计划 #${plan.id} 产出创建`,
        });
      }
      onCompleted(resObj);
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
      title="发明结果回填"
      subtitle={plan ? `${plan.product_name ?? plan.blueprint_name ?? `#${plan.id}`} · 总尝试 ${attempts} 次` : ""}
      width={580}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton variant="default" onClick={() => setSuccesses(0)}>
            发明失败
          </RhineButton>
          <RhineButton variant="primary" disabled={saving || !plan} onClick={() => void handleSubmit()}>
            {saving ? "结算中..." : "确认并完成"}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        <div className="p-2.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] flex items-center justify-between gap-2 flex-wrap">
          <span className="text-[var(--text-secondary)]">实际成功率 / 产出流程</span>
          <RhineBadge tone={successes > 0 ? "green" : "yellow"}>
            {((successes / attempts) * 100).toFixed(1)}% · = {actualRuns} 流程
          </RhineBadge>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
          <RhineInput
            label={`成功产线数 (0~${attempts})`}
            type="number"
            min={0}
            max={attempts}
            value={successes}
            onChange={(e) => setSuccesses(Math.min(attempts, Math.max(0, Number(e.target.value) || 0)))}
            className="w-24"
          />
          <RhineInput
            label="单份 BPC 流程"
            type="number"
            min={1}
            value={runsPerBpc}
            onChange={(e) => setRunsPerBpc(Math.max(1, Number(e.target.value) || 1))}
            className="w-24"
          />
          {!deferSubmit && (
            <>
              <RhineInput
                label="产物 ME (0~10)"
                type="number"
                min={0}
                max={10}
                value={me}
                onChange={(e) => setMe(Math.min(10, Math.max(0, Number(e.target.value) || 0)))}
                className="w-20"
              />
              <RhineInput
                label="产物 TE (0~20)"
                type="number"
                min={0}
                max={20}
                value={te}
                onChange={(e) => setTe(Math.min(20, Math.max(0, Number(e.target.value) || 0)))}
                className="w-20"
              />
              <RhineInput
                label="单流程分摊成本"
                type="number"
                min={0}
                value={costPerRun}
                onChange={(e) => setCostPerRun(Math.max(0, Number(e.target.value) || 0))}
                className="w-28"
              />
              <label className="flex items-center gap-2 text-[12px]">
                <span className="text-[var(--text-secondary)] shrink-0">入库机库</span>
                <select
                  value={hangarId}
                  onChange={(e) => setHangarId(Number(e.target.value))}
                  className="flex-1 h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
                >
                  {hangars.map((h) => (
                    <option key={h.id} value={h.id}>
                      {getHangarDisplayLabel(h)}
                    </option>
                  ))}
                </select>
              </label>
            </>
          )}
        </div>

        <div className="text-[11px] text-[var(--accent-yellow)]">{hintText}</div>

        {!deferSubmit && (
          <div className="space-y-1.5 pt-1">
            <label className="flex items-center gap-2 text-[12px] cursor-pointer">
              <input
                type="checkbox"
                checked={markComplete}
                onChange={(e) => setMarkComplete(e.target.checked)}
                className="accent-[var(--primary)]"
              />
              <span className="text-[var(--text-primary)]">同时将该发明计划标记为「已完成」</span>
            </label>
            {successes > 0 && downstreamProdId > 0 && (
              <label className="flex items-center gap-2 text-[12px] cursor-pointer">
                <input
                  type="checkbox"
                  checked={createMfgPlan}
                  onChange={(e) => setCreateMfgPlan(e.target.checked)}
                  className="accent-[var(--accent-green)]"
                />
                <span className="text-[var(--accent-green)]">
                  结算后立即新建「{downstreamProdName}」T2 制造计划（{successes}X{runsPerBpc}，ME{me}/TE{te}）
                </span>
              </label>
            )}
          </div>
        )}
      </div>
    </RhineDialog>
  );
};

/* ============================================================================
 * 1b. 发明结果回填（列表版，批量下线用 — 1:1 复刻 InventionOutcomeListDialog.qml）
 * ========================================================================== */
export interface InventionListRow {
  planId: number;
  name: string;
  attempts: number;
  decryptor?: string;
  runsPerBpc: number;
  defaultSuccesses?: number;
}

export const InventionOutcomeListDialog: React.FC<{
  open: boolean;
  rows: InventionListRow[];
  onOpenChange: (o: boolean) => void;
  onConfirm: (results: InventionOutcomeResult[]) => void;
}> = ({ open, rows, onOpenChange, onConfirm }) => {
  const [successMap, setSuccessMap] = useState<Record<number, number>>({});

  useEffect(() => {
    if (!open) return;
    const init: Record<number, number> = {};
    for (const r of rows) {
      init[r.planId] = Math.min(r.attempts, Math.max(0, r.defaultSuccesses ?? Math.round(r.attempts * 0.34)));
    }
    setSuccessMap(init);
  }, [open, rows]);

  const totalBpc = useMemo(
    () => rows.reduce((s, r) => s + (successMap[r.planId] ?? 0), 0),
    [rows, successMap]
  );
  const totalRuns = useMemo(
    () => rows.reduce((s, r) => s + (successMap[r.planId] ?? 0) * Math.max(1, r.runsPerBpc), 0),
    [rows, successMap]
  );

  const handleConfirm = () => {
    onConfirm(
      rows.map((r) => {
        const sc = Math.min(r.attempts, Math.max(0, successMap[r.planId] ?? 0));
        return {
          planId: r.planId,
          successes: sc,
          runsPerBpc: Math.max(1, r.runsPerBpc),
          actualBpcCount: sc,
          actualOutputRuns: sc * Math.max(1, r.runsPerBpc),
        };
      })
    );
    onOpenChange(false);
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title="发明结果回填（批量）"
      subtitle={`共 ${rows.length} 条发明计划`}
      width={780}
      footer={
        <div className="flex items-center justify-between w-full gap-2">
          <RhineButton
            onClick={() => {
              const zeros: Record<number, number> = {};
              for (const r of rows) zeros[r.planId] = 0;
              setSuccessMap(zeros);
            }}
            title="把本批所有行的成功数一次置 0（材料与输入蓝图流程已被消耗，这是游戏事实）"
          >
            全部发明失败
          </RhineButton>
          <div className="flex items-center gap-3">
            <span className="text-[12px] text-[var(--text-secondary)] tabular-nums">
              合计 <b className="text-[var(--text-bright)]">{totalBpc}</b> 张 BPC /{" "}
              <b className="text-[var(--primary)]">{totalRuns}</b> 流程
            </span>
            <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
            <RhineButton variant="primary" onClick={handleConfirm}>
              确认并完成
            </RhineButton>
          </div>
        </div>
      }
    >
      <div className="space-y-2.5 text-[12px]">
        <div className={totalBpc > 0 ? "text-[var(--text-secondary)]" : "text-[var(--accent-yellow)]"}>
          按游戏里实际成功的产线条数填写（上限 = 本计划总尝试次数 runs × 并行）；失败行的材料与输入蓝图流程不会退还。
        </div>
        <div className="border border-[var(--border)] rounded-[2px] overflow-auto max-h-[55vh]">
          <table className="w-full border-collapse text-left">
            <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[11px] text-[var(--text-primary)]">
              <tr>
                <th className="px-2.5 py-1.5 border-b border-[var(--border)]">产物</th>
                <th className="px-2 py-1.5 border-b border-[var(--border)] text-right">总尝试</th>
                <th className="px-2 py-1.5 border-b border-[var(--border)]">解码器</th>
                <th className="px-2 py-1.5 border-b border-[var(--border)] text-right">单次成功</th>
                <th className="px-2 py-1.5 border-b border-[var(--border)] text-center">成功产线数</th>
                <th className="px-2 py-1.5 border-b border-[var(--border)] text-right">实际流程数</th>
                <th className="px-2 py-1.5 border-b border-[var(--border)] text-center">操作</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)]/50">
              {rows.map((r, i) => {
                const sc = successMap[r.planId] ?? 0;
                const per = Math.max(1, r.runsPerBpc);
                return (
                  <tr key={r.planId} className={i % 2 === 0 ? "bg-[var(--bg-surface)]" : "bg-[var(--bg-dark)]"}>
                    <td className="px-2.5 py-1.5 text-[var(--text-primary)] truncate max-w-[190px]">{r.name}</td>
                    <td className="px-2 py-1.5 text-right font-mono text-[var(--text-secondary)]">{r.attempts}</td>
                    <td className="px-2 py-1.5 text-[var(--text-secondary)] truncate max-w-[120px]">{r.decryptor || "无"}</td>
                    <td className="px-2 py-1.5 text-right font-mono text-[var(--text-secondary)]">{per} 流程</td>
                    <td className="px-2 py-1.5 text-center">
                      <input
                        type="number"
                        min={0}
                        max={r.attempts}
                        value={sc}
                        onChange={(e) =>
                          setSuccessMap((prev) => ({
                            ...prev,
                            [r.planId]: Math.min(r.attempts, Math.max(0, Number(e.target.value) || 0)),
                          }))
                        }
                        className="w-20 h-6 px-1.5 text-right font-mono bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
                      />
                    </td>
                    <td
                      className={`px-2 py-1.5 text-right font-mono ${
                        sc > 0 ? "text-[var(--text-bright)]" : "text-[var(--text-secondary)]"
                      }`}
                    >
                      = {sc * per} 流程
                    </td>
                    <td className="px-2 py-1.5 text-center">
                      <RhineButton
                        size="compact"
                        onClick={() => setSuccessMap((prev) => ({ ...prev, [r.planId]: 0 }))}
                      >
                        发明失败
                      </RhineButton>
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
 * 2. 蓝图剪贴板导入审核与差异对比弹窗 (BlueprintImportReviewDialog)
 * ========================================================================== */
interface BpExistingRow {
  id: number;
  runs: number;
  quantity: number;
  notes?: string;
  occupied?: boolean;
}

interface BpPreviewRow {
  blueprint_type_id: number;
  type_id: number;
  name: string;
  is_bpo: boolean;
  me?: number;
  te?: number;
  me_level: number;
  te_level: number;
  runs: number;
  clip_runs?: number[];
  existing_rows?: BpExistingRow[];
  qty?: number;
  quantity: number;
  existing_id?: number | null;
  existing_qty: number;
  target_qty: number;
  delta: number;
  occupied_count: number;
  pending_occupied_count?: number;
  blocked: boolean;
  selected: boolean;
  checked: boolean;
  diff_status: "new" | "update" | "delete" | "same";
}

interface BpPreviewResponse {
  hangar_id?: number;
  mode?: string;
  items?: BpPreviewRow[];
  filtered_materials?: number;
  unresolved_count?: number;
  unmatched?: string[];
}

interface BpApplyResponse {
  ok?: boolean;
  added?: number;
  removed?: number;
  blocked?: number;
  applied?: number;
  changes?: BlueprintImportChangeItem[];
}

type BpImportMode = "full" | "incremental" | "overwrite";

function normalizeBpMode(mode: BpImportMode): "full" | "incremental" {
  return mode === "incremental" ? "incremental" : "full";
}

export const BlueprintImportReviewDialog: React.FC<{
  open: boolean;
  hangars: HangarRow[];
  defaultHangarId?: number;
  onOpenChange: (o: boolean) => void;
  onApplied: (count: number) => void;
  onError: (msg: string) => void;
}> = ({ open, hangars, defaultHangarId, onOpenChange, onApplied, onError }) => {
  const [text, setText] = useState("");
  const [hangarId, setHangarId] = useState<number>(defaultHangarId ?? 1);
  const [mode, setMode] = useState<BpImportMode>("full");
  const [rows, setRows] = useState<BpPreviewRow[]>([]);
  const [filteredMaterials, setFilteredMaterials] = useState(0);
  const [unresolvedCount, setUnresolvedCount] = useState(0);
  const [unmatched, setUnmatched] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);
  const [applying, setApplying] = useState(false);
  const [changeOpen, setChangeOpen] = useState(false);
  const [changes, setChanges] = useState<BlueprintImportChangeItem[]>([]);
  const [changeStatus, setChangeStatus] = useState("");

  const wasOpenRef = useRef(false);

  useEffect(() => {
    if (!open) {
      wasOpenRef.current = false;
      return;
    }
    if (wasOpenRef.current) return;
    wasOpenRef.current = true;

    const targetHangarId = defaultHangarId ?? hangars[0]?.id ?? 1;
    setHangarId(targetHangarId);
    setRows([]);
    setFilteredMaterials(0);
    setUnresolvedCount(0);
    setUnmatched([]);

    let cancelled = false;
    void (async () => {
      const clip = await readFromClipboard();
      if (cancelled) return;
      if (clip.trim()) {
        setText(clip);
        await handlePreview(clip, mode, targetHangarId);
      } else {
        setText("");
      }
    })();

    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, defaultHangarId, hangars]);

  const effectiveMode = normalizeBpMode(mode);

  const handlePreview = async (overrideText?: string, overrideMode?: BpImportMode, overrideHangarId?: number) => {
    const payloadText = overrideText ?? text;
    if (!payloadText.trim()) return;
    const reqMode = normalizeBpMode(overrideMode ?? mode);
    const reqHangarId = overrideHangarId ?? hangarId;
    setLoading(true);
    try {
      const res = await apiSend<BpPreviewResponse>(
        "POST",
        "/api/inventory/blueprints/import-preview",
        { text: payloadText, hangar_id: reqHangarId, mode: reqMode }
      );
      const list = Array.isArray(res.items) ? res.items : [];
      setRows(
        list.map((r) => {
          const isChecked = r.selected ?? r.checked ?? true;
          const bpid = Number(r.blueprint_type_id ?? r.type_id ?? 0);
          const meVal = Number(r.me_level ?? r.me ?? 0);
          const teVal = Number(r.te_level ?? r.te ?? 0);
          const clipQty = Number(r.quantity ?? r.qty ?? (Array.isArray(r.clip_runs) ? r.clip_runs.length : 0));
          const exQty = Number(r.existing_qty ?? 0);
          const targetQty = Number(r.target_qty ?? (reqMode === "incremental" ? exQty + clipQty : clipQty));
          const deltaVal = Number(r.delta ?? targetQty - exQty);
          const occ = Number(r.occupied_count ?? 0);
          const pendingOcc = Number(r.pending_occupied_count ?? 0);
          return {
            ...r,
            blueprint_type_id: bpid,
            type_id: bpid,
            me: meVal,
            te: teVal,
            me_level: meVal,
            te_level: teVal,
            quantity: clipQty,
            qty: clipQty,
            existing_qty: exQty,
            target_qty: targetQty,
            delta: deltaVal,
            occupied_count: occ,
            pending_occupied_count: pendingOcc,
            blocked: Boolean(r.blocked ?? (occ >= exQty && exQty > 0 && deltaVal < 0)),
            selected: Boolean(isChecked),
            checked: Boolean(isChecked),
          };
        })
      );
      setFilteredMaterials(Number(res.filtered_materials ?? 0));
      setUnresolvedCount(Number(res.unresolved_count ?? 0));
      setUnmatched(Array.isArray(res.unmatched) ? res.unmatched : []);
    } catch (err) {
      onError(String(err));
    } finally {
      setLoading(false);
    }
  };

  const toggleRow = (idx: number, nextChecked: boolean) => {
    setRows((prev) =>
      prev.map((r, i) => {
        if (i !== idx) return r;
        if (r.blocked && nextChecked) return r;
        return { ...r, selected: nextChecked, checked: nextChecked };
      })
    );
  };

  const updateTargetQty = (idx: number, raw: string) => {
    const parsed = Math.max(0, Math.floor(Number(raw) || 0));
    setRows((prev) =>
      prev.map((r, i) => {
        if (i !== idx) return r;
        const delta = parsed - r.existing_qty;
        const blocked = r.occupied_count >= r.existing_qty && r.existing_qty > 0 && delta < 0;
        const diff_status: BpPreviewRow["diff_status"] =
          r.existing_qty === 0
            ? "new"
            : delta < 0
            ? "delete"
            : delta > 0
            ? "update"
            : "same";
        return {
          ...r,
          target_qty: parsed,
          delta,
          diff_status,
          blocked,
          selected: blocked ? false : r.selected,
          checked: blocked ? false : r.checked,
        };
      })
    );
  };

  const selectAll = () => {
    setRows((prev) =>
      prev.map((r) => (r.blocked ? r : { ...r, selected: true, checked: true }))
    );
  };

  const deselectAll = () => {
    setRows((prev) => prev.map((r) => ({ ...r, selected: false, checked: false })));
  };

  const selectedRows = useMemo(() => rows.filter((r) => r.selected), [rows]);
  const totalClipQty = useMemo(() => rows.reduce((s, r) => s + r.quantity, 0), [rows]);
  const totalExistingQty = useMemo(() => rows.reduce((s, r) => s + r.existing_qty, 0), [rows]);
  const selectedDeltaQty = useMemo(() => selectedRows.reduce((s, r) => s + r.delta, 0), [selectedRows]);
  const blockedCount = useMemo(() => rows.filter((r) => r.blocked).length, [rows]);
  const deleteCount = useMemo(() => rows.filter((r) => r.diff_status === "delete").length, [rows]);
  const newCount = useMemo(() => rows.filter((r) => r.diff_status === "new").length, [rows]);
  const updateCount = useMemo(() => rows.filter((r) => r.diff_status === "update").length, [rows]);

  const handleApply = async () => {
    if (selectedRows.length === 0) return;
    setApplying(true);
    try {
      const res = await apiSend<BpApplyResponse>("POST", "/api/inventory/blueprints/import-apply", {
        hangar_id: hangarId,
        mode: effectiveMode,
        items: rows.map((r) => ({
          ...r,
          selected: r.selected && !r.blocked,
          checked: r.selected && !r.blocked,
        })),
      });
      const appliedCount = Number(res.applied ?? (Number(res.added ?? 0) + Number(res.removed ?? 0)));
      const blockedApplied = Number(res.blocked ?? 0);
      onApplied(appliedCount);
      setChanges(Array.isArray(res.changes) ? res.changes : []);
      const statusParts = [
        `新增 ${Number(res.added ?? 0)} 张`,
        `删除 ${Number(res.removed ?? 0)} 张`,
      ];
      if (blockedApplied > 0) statusParts.push(`运行中跳过 ${blockedApplied} 张`);
      setChangeStatus(statusParts.join(" · "));
      setChangeOpen(true);
      setText("");
      setRows([]);
      setFilteredMaterials(0);
      setUnresolvedCount(0);
      setUnmatched([]);
      onOpenChange(false);
    } catch (err) {
      onError(String(err));
    } finally {
      setApplying(false);
    }
  };

  return (
    <>
      <RhineDialog
        open={open}
        onOpenChange={onOpenChange}
        title="蓝图剪贴板导入审核 & 差异对比"
        subtitle="支持全量对齐与增量追加、BPO/BPC 属性识别、占用保护与变动核账"
        width={900}
        footer={
          <div className="flex items-center justify-between w-full gap-2 flex-wrap">
            <span className="text-[11px] text-[var(--text-secondary)]">
              已选 <b className="text-[var(--text-bright)]">{selectedRows.length}</b> / {rows.length} 组
              {rows.length > 0 && (
                <>
                  （剪贴板 <b className="text-[var(--text-bright)]">{totalClipQty}</b> 张 · 库中 {totalExistingQty} 张 · 净变动 {selectedDeltaQty >= 0 ? "+" : ""}{selectedDeltaQty} 张）
                  {" "}· 新增 {newCount} · 变更 {updateCount} · 待删 {deleteCount}
                  {blockedCount > 0 && (
                    <span className="text-[var(--accent-red)]"> · 运行中跳过 {blockedCount}</span>
                  )}
                </>
              )}
            </span>
            <div className="flex items-center gap-2">
              <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
              <RhineButton onClick={() => void handlePreview()} disabled={loading || !text.trim()}>
                {loading ? "解析中..." : "解析并对比差异"}
              </RhineButton>
              <RhineButton
                variant="primary"
                disabled={applying || selectedRows.length === 0}
                onClick={() => void handleApply()}
              >
                {applying ? "入库中..." : `确定导入 (${selectedRows.length} 组)`}
              </RhineButton>
            </div>
          </div>
        }
      >
        <div className="space-y-3 text-[12px]">
          <div className="flex items-center gap-3 flex-wrap">
            <label className="flex items-center gap-1.5">
              <span className="text-[var(--text-secondary)]">目标机库：</span>
              <select
                value={hangarId}
                onChange={(e) => {
                  const nextId = Number(e.target.value);
                  setHangarId(nextId);
                  if (text.trim() && rows.length > 0) void handlePreview(text, mode, nextId);
                }}
                className="h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
              >
                {hangars.map((h) => (
                  <option key={h.id} value={h.id}>
                    {getHangarDisplayLabel(h)}
                  </option>
                ))}
              </select>
            </label>
            <label className="flex items-center gap-1.5">
              <span className="text-[var(--text-secondary)]">导入模式：</span>
              <select
                value={effectiveMode}
                onChange={(e) => {
                  const nextMode = e.target.value as "full" | "incremental";
                  setMode(nextMode);
                  if (text.trim() && rows.length > 0) void handlePreview(text, nextMode, hangarId);
                }}
                className="h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
              >
                <option value="full">全量对齐（以剪贴板为准，可删多余）</option>
                <option value="incremental">增量追加（仅叠加，不删现有）</option>
              </select>
            </label>
            <RhineButton
              size="compact"
              onClick={async () => {
                const clip = await readFromClipboard();
                if (!clip.trim()) {
                  onError("剪贴板为空或无法读取");
                  return;
                }
                setText(clip);
                await handlePreview(clip, mode, hangarId);
              }}
            >
              重新读取剪贴板
            </RhineButton>
            {rows.length > 0 && (
              <div className="ml-auto flex items-center gap-1.5">
                <RhineButton size="compact" onClick={selectAll}>
                  全选
                </RhineButton>
                <RhineButton size="compact" onClick={deselectAll}>
                  取消全选
                </RhineButton>
              </div>
            )}
          </div>

          <textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            rows={4}
            placeholder={"粘贴 EVE 蓝图清单（支持 5 列或 8 列 Tab 复制），格式：\n<蓝图名>\\t<ME>\\t<TE>\\t<流程数>\\t<原图/拷贝或数量>"}
            className="w-full p-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] font-mono text-[12px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
          />

          {(filteredMaterials > 0 || unresolvedCount > 0 || blockedCount > 0) && (
            <div className="flex items-center gap-3 flex-wrap px-2.5 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] text-[11px]">
              {filteredMaterials > 0 && (
                <span className="text-[var(--text-secondary)]">已自动过滤非蓝图材料行：{filteredMaterials} 行</span>
              )}
              {unresolvedCount > 0 && (
                <span className="text-[var(--accent-yellow)]">未解析蓝图行：{unresolvedCount} 行</span>
              )}
              {blockedCount > 0 && (
                <span className="text-[var(--accent-red)] font-medium">
                  发现 {blockedCount} 项蓝图全部正被运行中产线占用，将自动拦截跳过（未运行产线绑定的蓝图可正常覆盖）
                </span>
              )}
            </div>
          )}

          {rows.length > 0 && (
            <div className="max-h-[52vh] overflow-auto border border-[var(--border)] rounded-[2px]">
              <table className="w-full text-left border-collapse text-[11px]">
                <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[var(--text-secondary)] border-b border-[var(--border)]">
                  <tr>
                    <th className="px-2 py-1.5 text-center w-10">选</th>
                    <th className="px-2 py-1.5 w-20">差异</th>
                    <th className="px-2 py-1.5">蓝图名称</th>
                    <th className="px-2 py-1.5 w-28">属性</th>
                    <th className="px-2 py-1.5 text-right w-14">现有</th>
                    <th className="px-2 py-1.5 text-right w-14">导入</th>
                    <th className="px-2 py-1.5 text-right w-16">增减</th>
                    <th className="px-2 py-1.5 text-right w-20">最终</th>
                    <th className="px-2 py-1.5 w-28">占用/状态</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)]/40">
                  {rows.map((r, i) => {
                    const statusBadge =
                      r.diff_status === "new"
                        ? { tone: "green" as const, text: "新增" }
                        : r.diff_status === "delete"
                        ? { tone: "red" as const, text: "待删" }
                        : r.diff_status === "update"
                        ? { tone: "yellow" as const, text: "变更" }
                        : { tone: "neutral" as const, text: "一致" };
                    const deltaText = r.delta > 0 ? `+${r.delta}` : String(r.delta);
                    const deltaCls =
                      r.delta > 0
                        ? "text-[var(--accent-green)]"
                        : r.delta < 0
                        ? "text-[var(--accent-red)]"
                        : "text-[var(--text-secondary)]";
                    return (
                      <tr
                        key={`${r.blueprint_type_id}-${r.is_bpo ? 1 : 0}-${r.me_level}-${r.te_level}-${i}`}
                        className={r.blocked ? "bg-[var(--accent-red)]/8" : "hover:bg-[var(--bg-hover)]/40"}
                      >
                        <td className="px-2 py-1.5 text-center">
                          <input
                            type="checkbox"
                            checked={r.selected}
                            disabled={r.blocked}
                            title={r.blocked ? `全部 ${r.occupied_count} 张正被运行中产线占用，自动跳过` : undefined}
                            onChange={(e) => toggleRow(i, e.target.checked)}
                            className="accent-[var(--primary)] disabled:opacity-40"
                          />
                        </td>
                        <td className="px-2 py-1.5">
                          <RhineBadge tone={statusBadge.tone}>{statusBadge.text}</RhineBadge>
                        </td>
                        <td className="px-2 py-1.5 text-[var(--text-bright)] truncate max-w-[200px]" title={r.name}>
                          {r.name}
                        </td>
                        <td className="px-2 py-1.5 text-[var(--text-secondary)]">
                          {r.is_bpo ? "BPO" : `BPC(${r.runs}流)`} · {r.me_level}/{r.te_level}
                        </td>
                        <td className="px-2 py-1.5 text-right font-mono">{r.existing_qty}</td>
                        <td className="px-2 py-1.5 text-right font-mono">{r.quantity}</td>
                        <td className={`px-2 py-1.5 text-right font-mono ${deltaCls}`}>{deltaText}</td>
                        <td className="px-2 py-1.5 text-right">
                          {effectiveMode === "full" ? (
                            <input
                              type="number"
                              min={0}
                              value={r.target_qty}
                              onChange={(e) => updateTargetQty(i, e.target.value)}
                              className={`w-16 h-6 px-1 text-right font-mono bg-[var(--bg-surface-light)] border rounded-[2px] ${
                                r.blocked ? "border-[var(--accent-red)] text-[var(--accent-red)]" : "border-[var(--border)]"
                              }`}
                            />
                          ) : (
                            <span className="font-mono text-[var(--primary)]">{r.target_qty}</span>
                          )}
                        </td>
                        <td className="px-2 py-1.5">
                          {r.blocked ? (
                            <RhineBadge tone="red">运行中 {r.occupied_count} · 跳过</RhineBadge>
                          ) : r.occupied_count > 0 && r.delta < 0 ? (
                            <RhineBadge tone="yellow">运行中 {r.occupied_count} · 其余可覆盖</RhineBadge>
                          ) : r.occupied_count > 0 ? (
                            <RhineBadge tone="yellow">运行中 {r.occupied_count}</RhineBadge>
                          ) : (r.pending_occupied_count ?? 0) > 0 ? (
                            <RhineBadge tone="neutral">待产 {r.pending_occupied_count} · 可覆盖</RhineBadge>
                          ) : (
                            <span className="text-[var(--text-secondary)]">可操作</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          {unmatched.length > 0 && (
            <div className="p-2 bg-[var(--accent-red)]/10 border border-[var(--accent-red)]/40 rounded-[2px] text-[11px] text-[var(--accent-red)]">
              未识别 {unmatched.length} 行：{unmatched.slice(0, 5).join("；")}
            </div>
          )}
        </div>
      </RhineDialog>

      <BlueprintImportChangeDialog
        open={changeOpen}
        onOpenChange={setChangeOpen}
        changes={changes}
        statusText={changeStatus}
      />
    </>
  );
};

/* ============================================================================
 * 3. 按库存一键填充可开工流程弹窗 (StartableFillDialog)
 * ========================================================================== */
export interface StartableCandidate {
  product_type_id?: number;
  type_id?: number;
  blueprint_type_id?: number;
  product_name?: string;
  name?: string;
  max_runs?: number;
  runs?: number;
  parallels?: number;
  me?: number;
  me_level?: number;
  te?: number;
  te_level?: number;
  missing_count?: number;
  material_count?: number;
}

export const StartableFillDialog: React.FC<{
  open: boolean;
  candidates: StartableCandidate[];
  hangarId?: number | null;
  depositHangarId?: number | null;
  charName?: string;
  onOpenChange: (o: boolean) => void;
  onCreated: (count: number) => void;
  onError: (msg: string) => void;
}> = ({
  open,
  candidates,
  hangarId: propHangarId,
  depositHangarId: propDepositHangarId,
  charName: propCharName,
  onOpenChange,
  onCreated,
  onError,
}) => {
  const [loadedCandidates, setLoadedCandidates] = useState<StartableCandidate[]>([]);
  const [loading, setLoading] = useState(false);
  const [hangars, setHangars] = useState<HangarRow[]>([]);
  const [hangarId, setHangarId] = useState<number | "">("");
  const [depositHangarId, setDepositHangarId] = useState<number | "">("");
  const [charName, setCharName] = useState("");
  const [selected, setSelected] = useState<Record<number, boolean>>({});
  const [runsMap, setRunsMap] = useState<Record<number, number>>({});
  const [saving, setSaving] = useState(false);

  const effectiveCandidates = candidates.length > 0 ? candidates : loadedCandidates;

  const initSelection = (list: StartableCandidate[]) => {
    const sel: Record<number, boolean> = {};
    const rm: Record<number, number> = {};
    list.forEach((c, idx) => {
      const r = Number(c.max_runs ?? c.runs ?? 0);
      sel[idx] = r > 0 && Number(c.missing_count ?? 0) === 0;
      rm[idx] = Math.max(1, r || 1);
    });
    setSelected(sel);
    setRunsMap(rm);
  };

  const onErrorRef = useRef(onError);
  onErrorRef.current = onError;
  const candidatesRef = useRef(candidates);
  candidatesRef.current = candidates;
  const candidatesKey = candidates.map((c) => `${c.product_type_id ?? c.type_id ?? ""}:${c.max_runs ?? c.runs ?? ""}`).join(",");

  useEffect(() => {
    if (!open) return;
    setHangarId(propHangarId ?? "");
    setDepositHangarId(propDepositHangarId ?? "");
    setCharName(propCharName ?? "");
    void apiGet<{ items?: HangarRow[] }>("/api/inventory/hangars")
      .then((r) => setHangars(Array.isArray(r.items) ? r.items : []))
      .catch(() => setHangars([]));

    const currentCandidates = candidatesRef.current;
    if (currentCandidates.length > 0) {
      initSelection(currentCandidates);
    } else {
      setLoading(true);
      const q = propHangarId ? `?hangar_id=${propHangarId}` : "";
      void apiGet<{ hangar_id?: number | null; items?: StartableCandidate[] }>(`/api/industry/startable${q}`)
        .then((res) => {
          const list = Array.isArray(res.items) ? res.items : [];
          setLoadedCandidates(list);
          if (res.hangar_id && !propHangarId) setHangarId(res.hangar_id);
          initSelection(list);
        })
        .catch((err) => onErrorRef.current(String(err)))
        .finally(() => setLoading(false));
    }
  }, [open, candidatesKey, propHangarId, propDepositHangarId, propCharName]);

  const reloadByHangar = async (nextHid: number | "") => {
    setHangarId(nextHid);
    if (candidates.length > 0) return;
    setLoading(true);
    try {
      const q = nextHid !== "" ? `?hangar_id=${nextHid}` : "";
      const res = await apiGet<{ items?: StartableCandidate[] }>(`/api/industry/startable${q}`);
      const list = Array.isArray(res.items) ? res.items : [];
      setLoadedCandidates(list);
      initSelection(list);
    } catch (err) {
      onError(String(err));
    } finally {
      setLoading(false);
    }
  };

  const checkedList = effectiveCandidates
    .map((c, idx) => ({ c, idx }))
    .filter(({ idx }) => selected[idx]);

  const handleBatchCreate = async () => {
    if (checkedList.length === 0) return;
    setSaving(true);
    try {
      const items = checkedList
        .map(({ c, idx }) => {
          const tid = Number(c.product_type_id ?? c.type_id ?? 0);
          if (!tid) return null;
          return {
            product_type_id: tid,
            name: c.product_name || c.name || String(tid),
            blueprint_type_id: c.blueprint_type_id,
            me_level: Number(c.me_level ?? c.me ?? 0),
            te_level: Number(c.te_level ?? c.te ?? 0),
            runs: Math.max(1, runsMap[idx] ?? 1),
            parallels: Math.max(1, Number(c.parallels ?? 1)),
          };
        })
        .filter((x): x is NonNullable<typeof x> => x !== null);

      const res = await apiSend<{ ok?: boolean; created?: number; failed?: string[] }>(
        "POST",
        "/api/industry/startable/fill",
        {
          items,
          hangar_id: hangarId !== "" ? Number(hangarId) : undefined,
          deposit_hangar_id: depositHangarId !== "" ? Number(depositHangarId) : undefined,
          char_name: charName.trim(),
        }
      );
      if (Array.isArray(res.failed) && res.failed.length > 0) {
        onError(`部分计划创建失败：${res.failed.join("、")}`);
      }
      onCreated(Number(res.created ?? items.length));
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
      title="从库存填充生产计划"
      subtitle={`共发现 ${effectiveCandidates.length} 项候选蓝图（POST /api/industry/startable/fill）`}
      width={720}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton variant="primary" disabled={saving || checkedList.length === 0} onClick={() => void handleBatchCreate()}>
            {saving ? "排产中..." : `生成计划行 (${checkedList.length})`}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
          <label className="flex items-center gap-1.5">
            <span className="text-[var(--text-secondary)] shrink-0">材料库</span>
            <select
              value={hangarId}
              onChange={(e) => void reloadByHangar(e.target.value ? Number(e.target.value) : "")}
              className="flex-1 h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
            >
              <option value="">默认材料机库</option>
              {hangars.map((h) => (
                <option key={h.id} value={h.id}>
                  {getHangarDisplayLabel(h)}
                </option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-1.5">
            <span className="text-[var(--text-secondary)] shrink-0">入库</span>
            <select
              value={depositHangarId}
              onChange={(e) => setDepositHangarId(e.target.value ? Number(e.target.value) : "")}
              className="flex-1 h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
            >
              <option value="">默认产出机库</option>
              {hangars.map((h) => (
                <option key={h.id} value={h.id}>
                  {getHangarDisplayLabel(h)}
                </option>
              ))}
            </select>
          </label>
          <RhineInput
            label="人物"
            placeholder="可选"
            value={charName}
            onChange={(e) => setCharName(e.target.value)}
            className="w-full"
          />
        </div>

        {loading ? (
          <div className="py-10 text-center text-[var(--text-secondary)]">正在反查机库库存可开工蓝图...</div>
        ) : effectiveCandidates.length === 0 ? (
          <div className="py-10 text-center text-[var(--text-secondary)]">
            当前材料机库里没有能立刻开工的蓝图。先去「仓库管理」看看缺什么料。
          </div>
        ) : (
          <div className="max-h-[52vh] overflow-auto border border-[var(--border)] rounded-[2px]">
            <table className="w-full text-left border-collapse text-[12px]">
              <thead className="sticky top-0 bg-[var(--bg-surface)] text-[var(--text-secondary)] border-b border-[var(--border)]">
                <tr>
                  <th className="px-2 py-1.5 w-8">选</th>
                  <th className="px-2 py-1.5">可制造产物</th>
                  <th className="px-2 py-1.5 text-right">可跑上限</th>
                  <th className="px-2 py-1.5 text-right">ME</th>
                  <th className="px-2 py-1.5 text-right w-28">排产流程数</th>
                </tr>
              </thead>
              <tbody>
                {effectiveCandidates.map((c, idx) => (
                  <tr key={idx} className="border-b border-[var(--border)]/40 hover:bg-[var(--row-hover-bg)]">
                    <td className="px-2 py-1.5">
                      <input
                        type="checkbox"
                        checked={!!selected[idx]}
                        onChange={(e) => setSelected((p) => ({ ...p, [idx]: e.target.checked }))}
                        className="accent-[var(--primary)]"
                      />
                    </td>
                    <td className="px-2 py-1.5 text-[var(--text-bright)]">{c.product_name || c.name}</td>
                    <td className="px-2 py-1.5 text-right font-mono text-[var(--accent-green)]">
                      {fmtNum(c.max_runs ?? c.runs ?? 0)}
                    </td>
                    <td className="px-2 py-1.5 text-right font-mono text-[var(--text-secondary)]">
                      {c.me_level ?? c.me ?? 0}
                    </td>
                    <td className="px-2 py-1.5 text-right">
                      <input
                        type="number"
                        min={1}
                        value={runsMap[idx] ?? 1}
                        onChange={(e) => setRunsMap((p) => ({ ...p, [idx]: Math.max(1, Number(e.target.value) || 1) }))}
                        className="w-20 h-6 px-1.5 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] font-mono"
                      />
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
 * 4. 单计划材料缺口弹窗 (PlanMaterialsDialog)
 * ========================================================================== */
interface PlanMatItem {
  type_id: number;
  name?: string;
  zh_name?: string;
  required: number;
  stock: number;
  missing: number;
  unit_price: number;
}

export const PlanMaterialsDialog: React.FC<{
  open: boolean;
  plan: SimplePlanRow | null;
  onOpenChange: (o: boolean) => void;
  onCopied: () => void;
}> = ({ open, plan, onOpenChange, onCopied }) => {
  const [loading, setLoading] = useState(false);
  const [items, setItems] = useState<PlanMatItem[]>([]);

  useEffect(() => {
    if (!open || !plan?.product_type_id) return;
    setLoading(true);
    Promise.all([
      apiGet<{ bom_materials?: { type_id: number; name?: string; zh_name?: string; quantity?: number; qty?: number; sell_price?: number; jita_sell?: number }[] }>(
        `/api/query/item/${plan.product_type_id}`
      ),
      apiGet<{ items?: { type_id: number; quantity: number }[] }>("/api/inventory/items?limit=2000").catch(() => ({ items: [] })),
    ])
      .then(([itemRes, invRes]) => {
        const stockMap = new Map<number, number>();
        for (const it of invRes.items ?? []) {
          stockMap.set(it.type_id, (stockMap.get(it.type_id) ?? 0) + Number(it.quantity ?? 0));
        }
        const runs = Math.max(1, Number(plan.runs ?? 1));
        const meFactor = 1 - Math.min(10, Math.max(0, Number(plan.me ?? 0))) / 100;
        const list: PlanMatItem[] = (itemRes.bom_materials ?? []).map((m) => {
          const base = Math.max(1, Number(m.quantity ?? m.qty ?? 1));
          const req = Math.max(runs, Math.ceil(base * runs * meFactor));
          const stk = stockMap.get(m.type_id) ?? 0;
          return {
            type_id: m.type_id,
            name: m.zh_name || m.name || `#${m.type_id}`,
            required: req,
            stock: stk,
            missing: Math.max(0, req - stk),
            unit_price: Number(m.sell_price ?? m.jita_sell ?? 0),
          };
        });
        setItems(list);
      })
      .finally(() => setLoading(false));
  }, [open, plan]);

  const missingItems = useMemo(() => items.filter((x) => x.missing > 0), [items]);
  const missingCost = useMemo(() => missingItems.reduce((s, x) => s + x.missing * x.unit_price, 0), [missingItems]);

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title="单计划材料缺口明细"
      subtitle={plan ? `${plan.product_name ?? ""} × ${plan.runs ?? 1} 流程 (ME ${plan.me ?? 0})` : ""}
      width={700}
      footer={
        <>
          <RhineButton
            disabled={missingItems.length === 0}
            onClick={async () => {
              const txt = missingItems.map((m) => `${m.name}\t${m.missing}`).join("\n");
              await copyToClipboard(txt);
              onCopied();
            }}
          >
            复制缺料采购清单 ({missingItems.length})
          </RhineButton>
          <RhineButton variant="primary" onClick={() => onOpenChange(false)}>
            关闭
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        <div className="flex items-center justify-between px-2.5 py-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
          <span className="text-[var(--text-secondary)]">
            共 {items.length} 种原料 · 缺料 <b className="text-[var(--accent-red)]">{missingItems.length}</b> 种
          </span>
          <span className="font-mono text-[var(--primary)]">预计补购：{fmtIsk(missingCost, 2)} ISK</span>
        </div>
        {loading ? (
          <div className="py-10 text-center text-[var(--text-secondary)]">正在核算原料与机库余量...</div>
        ) : items.length === 0 ? (
          <div className="py-10 text-center text-[var(--text-secondary)]">无底层制造原料记录</div>
        ) : (
          <div className="max-h-[52vh] overflow-auto border border-[var(--border)] rounded-[2px]">
            <table className="w-full text-left border-collapse text-[12px]">
              <thead className="bg-[var(--bg-surface)] text-[var(--text-secondary)] border-b border-[var(--border)]">
                <tr>
                  <th className="px-2 py-1.5">原料名称</th>
                  <th className="px-2 py-1.5 text-right">需求量</th>
                  <th className="px-2 py-1.5 text-right">机库库存</th>
                  <th className="px-2 py-1.5 text-right">缺口量</th>
                </tr>
              </thead>
              <tbody>
                {items.map((m) => (
                  <tr key={m.type_id} className="border-b border-[var(--border)]/40">
                    <td className="px-2 py-1.5 text-[var(--text-bright)]">{m.name}</td>
                    <td className="px-2 py-1.5 text-right font-mono">{fmtNum(m.required)}</td>
                    <td className="px-2 py-1.5 text-right font-mono text-[var(--accent-green)]">{fmtNum(m.stock)}</td>
                    <td
                      className={`px-2 py-1.5 text-right font-mono ${
                        m.missing > 0 ? "text-[var(--accent-red)] font-semibold" : "text-[var(--text-secondary)]"
                      }`}
                    >
                      {m.missing > 0 ? fmtNum(m.missing) : "已备足"}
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
 * 5. 单品 1-tick 市场建议弹窗 (MarketAdviceDialog) — 对接 GET /api/query/item/{type_id}/advice
 * ========================================================================== */
interface AdviceMetric {
  label: string;
  value: string;
}

interface ItemAdviceResp {
  typeId?: number;
  name?: string;
  region?: string;
  region_id?: number;
  buyPrice?: number | null;
  sellPrice?: number | null;
  suggestedBuyPrice?: number | null;
  suggestedSellPrice?: number | null;
  spreadPct?: number | null;
  net_spread_pct?: number | null;
  roundTripFeePct?: number | null;
  dayVolume?: number | null;
  safe_daily_volume?: number | null;
  percentile_90d?: number | null;
  orderVolume?: number | null;
  turnDays?: number | null;
  caliber?: string;
  verdict?: string;
  title?: string;
  token?: string;
  buyAdvice?: string;
  sellAdvice?: string;
  reasons?: string[];
  metrics?: AdviceMetric[];
}

interface AdviceSuggestItem {
  type_id: number;
  zh_name?: string;
  en_name?: string;
  name?: string;
  icon_url?: string;
}

function adviceTokenColor(token?: string): string {
  switch (token) {
    case "ACCENT_GREEN":
      return "var(--accent-green)";
    case "ACCENT_YELLOW":
      return "var(--accent-yellow)";
    case "ACCENT_RED":
      return "var(--accent-red)";
    case "PRIMARY":
      return "var(--primary)";
    case "TEXT_SECONDARY":
      return "var(--text-secondary)";
    default:
      return "var(--text-primary)";
  }
}

function fmtAdvicePrice(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
  const n = Number(value);
  if (Math.abs(n) >= 1) return n.toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return n.toFixed(6).replace(/0+$/, "").replace(/\.$/, "") || "0";
}

function fmtAdvicePct(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
  return `${Number(value).toFixed(2)}%`;
}

export const MarketAdviceDialog: React.FC<{
  open: boolean;
  onOpenChange: (o: boolean) => void;
  onAskAi?: (prompt: string) => void;
  typeId?: number | null;
  itemName?: string;
  region?: string;
  brokerPct?: number | null;
  salesTaxPct?: number | null;
  minDailyVolume?: number;
}> = ({
  open,
  onOpenChange,
  onAskAi,
  typeId = null,
  itemName = "",
  region = "Jita",
  brokerPct = null,
  salesTaxPct = null,
  minDailyVolume = 10,
}) => {
  const [activeTypeId, setActiveTypeId] = useState<number | null>(typeId ?? null);
  const [activeName, setActiveName] = useState<string>(itemName);
  const [hub, setHub] = useState<string>(region || "Jita");
  const [brokerInput, setBrokerInput] = useState<string>(brokerPct == null ? "" : String(brokerPct));
  const [taxInput, setTaxInput] = useState<string>(salesTaxPct == null ? "" : String(salesTaxPct));
  const [minVolInput, setMinVolInput] = useState<string>(String(minDailyVolume));
  const [searchQuery, setSearchQuery] = useState("");
  const [searchHits, setSearchHits] = useState<AdviceSuggestItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [advice, setAdvice] = useState<ItemAdviceResp | null>(null);

  useEffect(() => {
    if (!open) return;
    setActiveTypeId(typeId ?? null);
    setActiveName(itemName || "");
    setHub(region || "Jita");
    setBrokerInput(brokerPct == null ? "" : String(brokerPct));
    setTaxInput(salesTaxPct == null ? "" : String(salesTaxPct));
    setMinVolInput(String(minDailyVolume));
    setSearchQuery("");
    setSearchHits([]);
    setError("");
    if (!typeId) setAdvice(null);
  }, [open, typeId, itemName, region, brokerPct, salesTaxPct, minDailyVolume]);

  const fetchAdvice = async (
    targetTid: number,
    targetHub: string,
    brokerRaw: string,
    taxRaw: string,
    minVolRaw: string
  ) => {
    setLoading(true);
    setError("");
    try {
      const params = new URLSearchParams({ region: targetHub });
      const bNum = brokerRaw.trim() === "" ? NaN : Number(brokerRaw);
      const tNum = taxRaw.trim() === "" ? NaN : Number(taxRaw);
      const vNum = minVolRaw.trim() === "" ? NaN : Number(minVolRaw);
      if (Number.isFinite(bNum) && bNum >= 0) params.set("broker_pct", String(bNum));
      if (Number.isFinite(tNum) && tNum >= 0) params.set("sales_tax_pct", String(tNum));
      if (Number.isFinite(vNum) && vNum >= 0) params.set("min_daily_volume", String(vNum));
      const res = await apiGet<ItemAdviceResp>(`/api/query/item/${targetTid}/advice?${params.toString()}`);
      setAdvice(res);
      if (res.name) setActiveName(res.name);
    } catch (err) {
      setAdvice(null);
      setError(`获取市场建议失败：${String(err)}`);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!open || !activeTypeId) return;
    void fetchAdvice(activeTypeId, hub, brokerInput, taxInput, minVolInput);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, activeTypeId, hub]);

  const handleSearch = async (q: string) => {
    const kw = q.trim();
    if (!kw) {
      setSearchHits([]);
      return;
    }
    try {
      const res = await apiGet<AdviceSuggestItem[]>(`/api/query/suggest?q=${encodeURIComponent(kw)}&limit=12`);
      setSearchHits(Array.isArray(res) ? res : []);
    } catch {
      setSearchHits([]);
    }
  };

  const hasAdvice = Boolean(advice && advice.verdict);
  const displayName = advice?.name || activeName || (activeTypeId ? `#${activeTypeId}` : "");

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title="挂单建议（1-tick 市场分析）"
      subtitle={activeTypeId ? `${displayName} · #${activeTypeId} · ${hub}` : "请选择物品查看单品挂单 / 吃单判定"}
      width={720}
      height={580}
      error={error}
      footer={
        <>
          {onAskAi && (
            <RhineButton
              onClick={() => {
                onOpenChange(false);
                if (activeTypeId && hasAdvice) {
                  onAskAi(
                    `请基于以下数据进一步研判物品「${displayName}」(#${activeTypeId}, ${hub})：` +
                      `结论=${advice?.title || advice?.verdict}，建议买价=${fmtAdvicePrice(advice?.suggestedBuyPrice)}，` +
                      `建议卖价=${fmtAdvicePrice(advice?.suggestedSellPrice)}，价差=${fmtAdvicePct(advice?.spreadPct)}，` +
                      `净价差=${fmtAdvicePct(advice?.net_spread_pct)}，近7天日均=${advice?.dayVolume ?? "未知"}，` +
                      `安全日量=${advice?.safe_daily_volume ?? "未知"}，90日分位=${advice?.percentile_90d ?? "未知"}%。`
                  );
                } else {
                  onAskAi("请结合当前关注列表价差与高汇率 LP 商店条目，给出今天最值得执行的交易与制造建议");
                }
              }}
            >
              交给 AI 深度研判
            </RhineButton>
          )}
          <RhineButton variant="primary" onClick={() => onOpenChange(false)}>
            关闭
          </RhineButton>
        </>
      }
    >
      <div className="flex flex-col h-full gap-3" style={{ fontSize: "var(--fs-base)" }}>
        {/* 参数与物品切换 */}
        <div className="space-y-2 p-2.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
          <div className="flex items-center gap-2 flex-wrap">
            <div className="relative flex-1 min-w-[200px]">
              <RhineSearchField
                value={searchQuery}
                onChange={setSearchQuery}
                onDebouncedChange={(q) => void handleSearch(q)}
                placeholder={activeTypeId ? "切换其他物品（名称或 Type ID）..." : "搜索物品名称或 Type ID 查看建议..."}
                className="w-full"
              />
              {searchHits.length > 0 && (
                <div className="absolute left-0 right-0 top-full mt-1 z-30 max-h-48 overflow-auto bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-xl">
                  {searchHits.map((hit) => (
                    <button
                      key={hit.type_id}
                      type="button"
                      onClick={() => {
                        setActiveTypeId(hit.type_id);
                        setActiveName(hit.zh_name || hit.name || hit.en_name || `#${hit.type_id}`);
                        setSearchQuery("");
                        setSearchHits([]);
                      }}
                      className="w-full text-left px-2.5 py-1.5 hover:bg-[var(--bg-hover)] flex items-center justify-between gap-2 cursor-pointer"
                    >
                      <span className="flex items-center gap-2 min-w-0">
                        <img
                          src={hit.icon_url || `/api/icons/${hit.type_id}.png`}
                          alt=""
                          className="w-4 h-4 shrink-0 object-contain"
                          onError={(e) => {
                            (e.currentTarget as HTMLImageElement).style.visibility = "hidden";
                          }}
                        />
                        <span className="truncate text-[var(--text-bright)]">
                          {hit.zh_name || hit.name || hit.en_name}
                        </span>
                      </span>
                      <span className="font-mono text-[var(--text-secondary)] shrink-0" style={{ fontSize: "var(--fs-xs)" }}>
                        #{hit.type_id}
                      </span>
                    </button>
                  ))}
                </div>
              )}
            </div>
            <label className="inline-flex items-center gap-1.5 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
              <span>枢纽</span>
              <select
                value={hub}
                onChange={(e) => setHub(e.target.value)}
                className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
                style={{ fontSize: "var(--fs-sm)" }}
              >
                {TRADE_HUBS.map((h) => (
                  <option key={h.name} value={h.name}>
                    {h.label}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <div className="flex items-center gap-2 flex-wrap">
            <RhineInput
              label="经纪人费率(%)"
              type="number"
              step="0.1"
              min={0}
              max={20}
              placeholder="默认基础"
              value={brokerInput}
              onChange={(e) => setBrokerInput(e.target.value)}
              className="w-24"
            />
            <RhineInput
              label="销售税(%)"
              type="number"
              step="0.1"
              min={0}
              max={20}
              placeholder="默认基础"
              value={taxInput}
              onChange={(e) => setTaxInput(e.target.value)}
              className="w-24"
            />
            <RhineInput
              label="薄市场门槛"
              type="number"
              min={0}
              value={minVolInput}
              onChange={(e) => setMinVolInput(e.target.value)}
              className="w-20"
            />
            <RhineButton
              size="compact"
              variant="primary"
              disabled={!activeTypeId || loading}
              onClick={() => {
                if (activeTypeId) void fetchAdvice(activeTypeId, hub, brokerInput, taxInput, minVolInput);
              }}
            >
              {loading ? "计算中..." : "重算建议"}
            </RhineButton>
          </div>
        </div>

        {/* 主体 */}
        {!activeTypeId ? (
          <div className="flex-1 flex flex-col items-center justify-center gap-1.5 text-[var(--text-secondary)] border border-dashed border-[var(--border)] rounded-[2px] p-8 text-center">
            <span>请在上方搜索框选择一只物品查看单品 1-tick 市场建议</span>
            <span style={{ fontSize: "var(--fs-sm)" }}>也可在「可制造物品」或物品查询详情中直接右键打开</span>
          </div>
        ) : loading ? (
          <div className="flex-1 flex items-center justify-center text-[var(--text-secondary)]">正在分析本地行情与挂单深度...</div>
        ) : !hasAdvice ? (
          <div className="flex-1 flex items-center justify-center text-[var(--text-secondary)] border border-dashed border-[var(--border)] rounded-[2px] p-8 text-center">
            没有取到这只物品的挂单/成交数据 —— 先在主界面「更新价格」补齐本地行情
          </div>
        ) : (
          <div className="flex-1 min-h-0 overflow-auto space-y-2.5 pr-1">
            {/* 头部 + Verdict */}
            <div className="flex items-center justify-between gap-2 px-3 py-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
              <div className="flex items-center gap-2 min-w-0">
                <img
                  src={`/api/icons/${activeTypeId}.png`}
                  alt=""
                  className="w-7 h-7 shrink-0 object-contain"
                  onError={(e) => {
                    (e.currentTarget as HTMLImageElement).style.visibility = "hidden";
                  }}
                />
                <div className="min-w-0">
                  <div className="font-semibold text-[var(--text-bright)] truncate">{displayName}</div>
                  <div className="font-mono text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                    #{activeTypeId} · {advice?.region || hub}
                  </div>
                </div>
              </div>
              <div className="font-bold shrink-0" style={{ color: adviceTokenColor(advice?.token), fontSize: "var(--fs-md)" }}>
                {advice?.title || advice?.verdict}
              </div>
            </div>

            {/* 1-tick 建议价高亮 */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
              <div className="p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
                <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                  1-tick 建议买价
                </div>
                <div className="font-mono font-semibold text-[var(--accent-green)] tabular-nums">
                  {fmtAdvicePrice(advice?.suggestedBuyPrice)}
                </div>
              </div>
              <div className="p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
                <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                  1-tick 建议卖价
                </div>
                <div className="font-mono font-semibold text-[var(--accent-red)] tabular-nums">
                  {fmtAdvicePrice(advice?.suggestedSellPrice)}
                </div>
              </div>
              <div className="p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
                <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                  净价差 / 毛价差
                </div>
                <div
                  className={`font-mono font-semibold tabular-nums ${
                    (advice?.net_spread_pct ?? 0) > 0 ? "text-[var(--accent-green)]" : "text-[var(--text-primary)]"
                  }`}
                >
                  {fmtAdvicePct(advice?.net_spread_pct)} / {fmtAdvicePct(advice?.spreadPct)}
                </div>
              </div>
              <div className="p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
                <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                  90 日价格分位
                </div>
                <div className="font-mono font-semibold text-[var(--text-bright)] tabular-nums">
                  {advice?.percentile_90d == null ? "—" : `${Number(advice.percentile_90d).toFixed(1)}%`}
                </div>
              </div>
            </div>

            {/* 关键数字 */}
            <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-1.5">
              <div className="font-semibold text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                关键数字
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-1" style={{ fontSize: "var(--fs-sm)" }}>
                <div className="flex justify-between gap-2">
                  <span className="text-[var(--text-secondary)]">价差（卖 − 买）</span>
                  <span className="font-mono text-[var(--text-primary)]">{fmtAdvicePct(advice?.spreadPct)}</span>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-[var(--text-secondary)]">来回费用（买+卖+税）</span>
                  <span className="font-mono text-[var(--text-primary)]">{fmtAdvicePct(advice?.roundTripFeePct)}</span>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-[var(--text-secondary)]">近 7 天日均成交</span>
                  <span className="font-mono text-[var(--text-primary)]">
                    {advice?.dayVolume == null ? "—" : fmtNum(advice.dayVolume, 2)}
                  </span>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-[var(--text-secondary)]">安全日成交（10%）</span>
                  <span className="font-mono text-[var(--text-primary)]">
                    {advice?.safe_daily_volume == null ? "—" : fmtNum(advice.safe_daily_volume, 1)}
                  </span>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-[var(--text-secondary)]">卖单队列</span>
                  <span className="font-mono text-[var(--text-primary)]">
                    {advice?.orderVolume == null
                      ? "—"
                      : `${fmtNum(advice.orderVolume)} 件${
                          advice.turnDays == null ? "" : ` ≈ ${Number(advice.turnDays).toFixed(1)} 天`
                        }`}
                  </span>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-[var(--text-secondary)]">预计周转天数</span>
                  <span className="font-mono text-[var(--text-primary)]">
                    {advice?.turnDays == null ? "—" : `${Number(advice.turnDays).toFixed(2)} 天`}
                  </span>
                </div>
              </div>
            </div>

            {/* 买 / 卖建议 */}
            <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-1.5">
              <div className="font-semibold text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                买 / 卖建议
              </div>
              <div className="text-[var(--text-primary)] leading-relaxed">{advice?.buyAdvice || "—"}</div>
              <div className="text-[var(--text-primary)] leading-relaxed">{advice?.sellAdvice || "—"}</div>
            </div>

            {/* 依据 */}
            {Array.isArray(advice?.reasons) && advice.reasons.length > 0 && (
              <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-1">
                <div className="font-semibold text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                  依据
                </div>
                <ul className="space-y-1 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                  {advice.reasons.map((r, i) => (
                    <li key={i} className="leading-relaxed">
                      · {r}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {/* 口径 + 免责声明 */}
            <div className="text-[var(--text-secondary)] px-1" style={{ fontSize: "var(--fs-xs)" }}>
              {advice?.caliber || "买卖价=挂单价；成交量=成交历史（近 7 个日历天）"}　· 规则推导，不构成投资建议
            </div>
          </div>
        )}
      </div>
    </RhineDialog>
  );
};

/* ============================================================================
 * 6. 首次启动初始化向导弹窗 (InitWizardDialog) — 对接 /api/system/init/status & /run
 * ========================================================================== */
interface InitStepStatus {
  key: string;
  name?: string;
  label?: string;
  status: "pending" | "running" | "completed" | "failed" | "skipped" | "cancelled" | string;
  critical?: boolean;
  percent?: number;
  progress?: number;
  message?: string;
  detail?: string;
  ready?: boolean;
  done?: boolean;
}

interface InitStatusResp {
  running?: boolean;
  esi?: { ok?: boolean; detail?: string };
  esi_ok?: boolean;
  network_ok?: boolean;
  net_text?: string;
  steps?: InitStepStatus[];
  completed?: number;
  total?: number;
  percent?: number;
  elapsed_sec?: number;
  eta_sec?: number | null;
}

const DEFAULT_INIT_STEPS: InitStepStatus[] = [
  { key: "schema", name: "数据库结构", status: "pending", critical: true },
  { key: "items", name: "物品数据", status: "pending", critical: true },
  { key: "price_baseline", name: "价格基础数据", status: "pending", critical: false },
  { key: "industry", name: "工业数据", status: "pending", critical: true },
  { key: "implants", name: "植入体数据", status: "pending", critical: false },
  { key: "rigs", name: "结构改装件数据", status: "pending", critical: false },
  { key: "blueprints", name: "蓝图数据", status: "pending", critical: true },
  { key: "sde_core", name: "SDE扩展数据(星系/设施)", status: "pending", critical: true },
  { key: "icons", name: "物品图标", status: "pending", critical: false },
  { key: "sde_data", name: "SDE扩展数据(分类)", status: "pending", critical: true },
];

function formatElapsed(seconds: number): string {
  const sAll = Math.max(0, Math.floor(seconds));
  const m = Math.floor(sAll / 60);
  const s = sAll % 60;
  return m > 0 ? `${m}m${s}s` : `${s}s`;
}

function stepMeta(status: string): { icon: string; color: string } {
  const norm = status.toLowerCase();
  if (norm === "running") return { icon: "⏳", color: "var(--primary)" };
  if (norm === "completed" || norm === "done" || norm === "ok") return { icon: "✅", color: "var(--accent-green)" };
  if (norm === "failed" || norm === "error") return { icon: "❌", color: "var(--accent-red)" };
  if (norm === "skipped") return { icon: "⏭️", color: "var(--text-secondary)" };
  if (norm === "cancelled") return { icon: "🚫", color: "var(--text-secondary)" };
  return { icon: "⏸️", color: "var(--text-secondary)" };
}

function normalizeInitSteps(raw?: InitStepStatus[]): InitStepStatus[] {
  if (!Array.isArray(raw) || raw.length === 0) return DEFAULT_INIT_STEPS;
  return raw.map((s) => {
    const isReady = Boolean(s.ready ?? s.done);
    const rawStatus = String(s.status || "").toLowerCase();
    const pct =
      typeof s.percent === "number"
        ? s.percent
        : typeof s.progress === "number"
        ? s.progress
        : isReady
        ? 100
        : 0;
    return {
      ...s,
      name: s.name || s.label || s.key,
      ready: isReady,
      percent: pct,
      status: isReady && rawStatus !== "running" ? "completed" : rawStatus || "pending",
    };
  });
}

function useInitWizardController(opts: {
  enabled: boolean;
  autoStart?: boolean;
  onAutoDone?: () => void;
}) {
  const { enabled, autoStart = false, onAutoDone } = opts;
  const [steps, setSteps] = useState<InitStepStatus[]>(DEFAULT_INIT_STEPS);
  const [esiStatus, setEsiStatus] = useState<{ ok: boolean | null; text: string }>({
    ok: null,
    text: "检测中...",
  });
  const [isRunning, setIsRunning] = useState(false);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [etaSec, setEtaSec] = useState<number | null>(null);
  const [error, setError] = useState("");
  const autoStartedRef = React.useRef(false);
  const autoClosedRef = React.useRef(false);

  const applySnapshot = React.useCallback((res: InitStatusResp) => {
    if (Array.isArray(res.steps) && res.steps.length > 0) {
      setSteps(normalizeInitSteps(res.steps));
    }
    setIsRunning(Boolean(res.running));
    if (typeof res.elapsed_sec === "number") setElapsedSec(res.elapsed_sec);
    setEtaSec(res.eta_sec ?? null);
    const netOk = res.esi_ok ?? res.network_ok ?? res.esi?.ok;
    const netDetail = res.net_text || res.esi?.detail;
    if (typeof netOk === "boolean" && netDetail !== "已跳过探测") {
      setEsiStatus({ ok: netOk, text: netDetail || (netOk ? "ESI 网络正常" : "ESI 连接异常") });
    } else if (netDetail && netDetail !== "已跳过探测") {
      setEsiStatus({ ok: null, text: netDetail });
    }
  }, []);

  const fetchStatus = React.useCallback(
    async (probeEsi = true) => {
      try {
        const res = await apiGet<InitStatusResp>(
          probeEsi ? "/api/system/init/status" : "/api/system/init/status?probe_esi=false"
        );
        applySnapshot(res);
        setError("");
        return res;
      } catch (err) {
        setError(`读取初始化状态失败：${String(err)}`);
        return null;
      }
    },
    [applySnapshot]
  );

  const runAction = React.useCallback(
    async (payload: { action?: string; step?: string; steps?: string[] }) => {
      setError("");
      try {
        const res = await apiSend<InitStatusResp>("POST", "/api/system/init/run", payload);
        if (payload.action === "recheck" && res) {
          applySnapshot(res);
          return;
        }
        if (payload.action === "cancel") setIsRunning(false);
        else if (payload.action !== "skip") setIsRunning(true);
        await fetchStatus(false);
      } catch (err) {
        setError(`操作失败：${String(err)}`);
      }
    },
    [applySnapshot, fetchStatus]
  );

  useEffect(() => {
    if (!enabled) {
      autoStartedRef.current = false;
      autoClosedRef.current = false;
      return;
    }
    let alive = true;
    void fetchStatus(true).then((res) => {
      if (!alive || !res || !autoStart || autoStartedRef.current) return;
      const missing = (res.steps || []).some((s) => !(s.ready ?? s.done));
      if (missing && !res.running) {
        autoStartedRef.current = true;
        void runAction({ action: "start" });
      }
    });

    const es = new EventSource("/api/events/stream");
    const onProgress = (ev: MessageEvent) => {
      try {
        const payload = JSON.parse(ev.data) as InitStatusResp;
        if (alive) applySnapshot(payload);
      } catch {
        // ignore malformed sse frame
      }
    };
    es.addEventListener("init_progress", onProgress as EventListener);

    const fallbackTimer = window.setInterval(() => {
      void fetchStatus(false);
    }, 5000);

    return () => {
      alive = false;
      es.removeEventListener("init_progress", onProgress as EventListener);
      es.close();
      window.clearInterval(fallbackTimer);
    };
  }, [enabled, autoStart, applySnapshot, fetchStatus, runAction]);

  useEffect(() => {
    if (!enabled || !isRunning) return;
    const tick = window.setInterval(() => setElapsedSec((t) => t + 1), 1000);
    return () => window.clearInterval(tick);
  }, [enabled, isRunning]);

  const totalCount = steps.length || 10;
  const doneCount = steps.filter((s) => ["completed", "done", "ok", "skipped"].includes(s.status)).length;
  const failedCount = steps.filter((s) => ["failed", "error", "cancelled"].includes(s.status)).length;
  const criticalDone = steps
    .filter((s) => s.critical !== false)
    .every((s) => ["completed", "done", "ok"].includes(s.status));
  const allDone = doneCount >= totalCount;
  const totalPct = Math.round((doneCount / totalCount) * 100);
  const etaText = allDone
    ? "全部步骤已就绪"
    : etaSec !== null && etaSec > 0
    ? `已用 ${formatElapsed(elapsedSec)} · 预计剩余 ${formatElapsed(etaSec)}`
    : elapsedSec > 0
    ? `已用 ${formatElapsed(elapsedSec)}`
    : `已完成 ${doneCount} / ${totalCount} 步`;

  useEffect(() => {
    if (!enabled || !autoStart || !allDone || isRunning || !onAutoDone || autoClosedRef.current) return;
    autoClosedRef.current = true;
    const timer = window.setTimeout(() => onAutoDone(), 1500);
    return () => window.clearTimeout(timer);
  }, [enabled, autoStart, allDone, isRunning, onAutoDone]);

  return {
    steps,
    esiStatus,
    isRunning,
    error,
    totalCount,
    doneCount,
    failedCount,
    criticalDone,
    allDone,
    totalPct,
    etaText,
    fetchStatus,
    runAction,
  };
}

const InitWizardBody: React.FC<{
  ctrl: ReturnType<typeof useInitWizardController>;
}> = ({ ctrl }) => (
  <div className="flex flex-col h-full gap-3" style={{ fontSize: "var(--fs-base)" }}>
    <div className="flex items-center justify-between gap-2 shrink-0">
      <span className="text-[var(--text-secondary)]">
        实时 SSE 并发检查与下载游戏数据（SDE 单飞复用，已就绪步骤自动跳过）。
      </span>
      <span
        className="shrink-0"
        style={{
          fontSize: "var(--fs-sm)",
          color:
            ctrl.esiStatus.ok === true
              ? "var(--accent-green)"
              : ctrl.esiStatus.ok === false
              ? "var(--accent-red)"
              : "var(--text-secondary)",
        }}
      >
        ● {ctrl.esiStatus.text}
      </span>
    </div>

    <div className="flex-1 min-h-0 overflow-auto space-y-1.5 pr-1">
      {ctrl.steps.map((step) => {
        const meta = stepMeta(step.status);
        const runningStep = step.status === "running";
        const failedStep = step.status === "failed" || step.status === "error";
        const canSkip = !step.critical && (step.status === "pending" || failedStep);
        const pct = Math.min(100, Math.max(0, Number(step.percent ?? 0)));
        return (
          <div
            key={step.key}
            className="flex items-center gap-2.5 px-3 py-2 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)]"
          >
            <span className="w-6 text-center shrink-0" style={{ color: meta.color, fontSize: "var(--fs-md)" }}>
              {meta.icon}
            </span>
            <div className="flex-1 min-w-0">
              <div className="flex items-center gap-1.5 font-semibold text-[var(--text-primary)] truncate">
                <span className="truncate">{step.name || step.label || step.key}</span>
                <RhineBadge tone={step.critical ? "primary" : "neutral"}>
                  {step.critical ? "关键" : "可选"}
                </RhineBadge>
              </div>
              <div className="text-[var(--text-secondary)] truncate" style={{ fontSize: "var(--fs-xs)" }}>
                {step.detail || step.message || (step.status === "completed" ? "已就绪" : step.critical ? "等待中" : "可选")}
              </div>
            </div>

            {runningStep && (
              <div className="relative w-[132px] h-4 shrink-0 rounded-[2px] bg-[var(--bg-surface-light)] border border-[var(--border)] overflow-hidden">
                <div className="h-full bg-[var(--primary)] transition-all duration-150" style={{ width: `${pct}%` }} />
                <span
                  className="absolute inset-0 flex items-center justify-center text-[var(--text-primary)] tabular-nums"
                  style={{ fontSize: "var(--fs-xs)" }}
                >
                  {pct}%
                </span>
              </div>
            )}

            {failedStep && (
              <RhineButton size="compact" onClick={() => void ctrl.runAction({ action: "retry", step: step.key })}>
                重试
              </RhineButton>
            )}

            {canSkip && (
              <RhineButton size="compact" onClick={() => void ctrl.runAction({ action: "skip", step: step.key })}>
                跳过
              </RhineButton>
            )}
          </div>
        );
      })}
    </div>

    <div className="shrink-0 space-y-1">
      <div className="relative h-[22px] w-full rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] overflow-hidden">
        <div className="h-full bg-[var(--primary)] transition-all duration-150" style={{ width: `${ctrl.totalPct}%` }} />
        <div
          className="absolute inset-0 flex items-center justify-center text-[var(--text-primary)] tabular-nums"
          style={{ fontSize: "var(--fs-sm)" }}
        >
          {ctrl.doneCount} / {ctrl.totalCount} ({ctrl.totalPct}%)
        </div>
      </div>
      <div className="flex items-center justify-between text-[var(--text-secondary)] tabular-nums" style={{ fontSize: "var(--fs-xs)" }}>
        <span>{ctrl.etaText}</span>
        {ctrl.criticalDone && !ctrl.allDone && (
          <span className="text-[var(--accent-green)]">关键数据已就绪，可先后台继续进入主界面</span>
        )}
      </div>
    </div>
  </div>
);

export const InitWizardDialog: React.FC<{
  open: boolean;
  onOpenChange: (o: boolean) => void;
  onOpenChar: () => void;
  onOpenHangar: () => void;
  onTriggerSync: (domain: string) => void;
}> = ({ open, onOpenChange, onOpenChar, onOpenHangar }) => {
  const ctrl = useInitWizardController({ enabled: open });

  const markSkipSession = () => {
    try {
      window.sessionStorage.setItem("eve_init_auto_skipped", "1");
    } catch {
      // ignore
    }
    onOpenChange(false);
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title="数据初始化"
      subtitle="DATA INITIALIZATION WIZARD"
      width={720}
      height={580}
      error={ctrl.error}
      footer={
        <div className="flex items-center justify-between w-full gap-2 flex-wrap">
          <div className="flex items-center gap-2">
            {ctrl.allDone ? (
              <RhineButton size="compact" variant="primary" onClick={() => onOpenChange(false)}>
                完成并关闭
              </RhineButton>
            ) : (
              <RhineButton
                size="compact"
                variant="primary"
                disabled={ctrl.isRunning}
                onClick={() => void ctrl.runAction({ action: ctrl.doneCount > 0 ? "continue" : "start" })}
              >
                {ctrl.doneCount > 0 ? "继续未完成" : "开始初始化"}
              </RhineButton>
            )}
            {ctrl.failedCount > 0 && !ctrl.isRunning && (
              <RhineButton size="compact" onClick={() => void ctrl.runAction({ action: "retry_failed" })}>
                重试全部失败 ({ctrl.failedCount})
              </RhineButton>
            )}
            <RhineButton size="compact" onClick={() => void ctrl.runAction({ action: "recheck" })}>
              重新检测
            </RhineButton>
            <RhineButton size="compact" onClick={onOpenChar}>
              人物配置
            </RhineButton>
            <RhineButton size="compact" onClick={onOpenHangar}>
              机库配置
            </RhineButton>
          </div>
          <div className="flex items-center gap-2">
            {ctrl.isRunning && (
              <RhineButton size="compact" variant="danger" onClick={() => void ctrl.runAction({ action: "cancel" })}>
                取消
              </RhineButton>
            )}
            <RhineButton
              size="compact"
              variant={ctrl.criticalDone && !ctrl.allDone ? "primary" : "default"}
              onClick={markSkipSession}
            >
              {ctrl.criticalDone && !ctrl.allDone ? "后台继续并进入" : "后台运行"}
            </RhineButton>
          </div>
        </div>
      }
    >
      <InitWizardBody ctrl={ctrl} />
    </RhineDialog>
  );
};

export const InitWizardWindow: React.FC = () => {
  const openDialog = useShellStore((s) => s.openDialog);
  const autoStart = React.useMemo(() => {
    try {
      return new URLSearchParams(window.location.search).get("auto") === "1";
    } catch {
      return false;
    }
  }, []);

  const ctrl = useInitWizardController({
    enabled: true,
    autoStart,
    onAutoDone: () => void closeToolWindow("init-wizard"),
  });

  const markSkipSession = () => {
    try {
      window.sessionStorage.setItem("eve_init_auto_skipped", "1");
    } catch {
      // ignore
    }
    void closeToolWindow("init-wizard");
  };

  return (
    <StandaloneToolWindowShell
      toolKey="init-wizard"
      title="数据初始化"
      subtitle="DATA INITIALIZATION WIZARD"
      defaultOnTop
      onRefresh={() => void ctrl.runAction({ action: "recheck" })}
      statusText={ctrl.error || ctrl.etaText}
      footerActions={
        <div className="flex items-center gap-2">
          {!ctrl.allDone && (
            <RhineButton
              size="compact"
              variant="primary"
              disabled={ctrl.isRunning}
              onClick={() => void ctrl.runAction({ action: ctrl.doneCount > 0 ? "continue" : "start" })}
            >
              {ctrl.doneCount > 0 ? "继续未完成" : "开始初始化"}
            </RhineButton>
          )}
          {ctrl.failedCount > 0 && !ctrl.isRunning && (
            <RhineButton size="compact" onClick={() => void ctrl.runAction({ action: "retry_failed" })}>
              重试全部失败 ({ctrl.failedCount})
            </RhineButton>
          )}
          {ctrl.isRunning && (
            <RhineButton size="compact" variant="danger" onClick={() => void ctrl.runAction({ action: "cancel" })}>
              取消
            </RhineButton>
          )}
          <RhineButton size="compact" onClick={() => openDialog("char-settings")}>
            人物配置
          </RhineButton>
          <RhineButton size="compact" onClick={() => openDialog("hangar-settings")}>
            机库配置
          </RhineButton>
          <RhineButton
            size="compact"
            variant={ctrl.criticalDone && !ctrl.allDone ? "primary" : "default"}
            onClick={markSkipSession}
          >
            {ctrl.criticalDone && !ctrl.allDone ? "后台继续并进入" : "后台运行"}
          </RhineButton>
        </div>
      }
    >
      <div className="flex flex-col h-full p-3 overflow-hidden">
        <InitWizardBody ctrl={ctrl} />
      </div>
    </StandaloneToolWindowShell>
  );
};
