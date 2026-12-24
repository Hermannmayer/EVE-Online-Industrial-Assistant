/**
 * 工业制造域弹窗集合：新增计划、编辑计划、下线完成、成本核算、汇总表、人物占用、部分启动。
 */

import React, { useEffect, useState } from "react";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { RhineDialog } from "../ui/RhineDialog";
import { RhineBadge, RhineButton, RhineInput } from "../ui/RhineControls";

export interface IndustryPlanRow {
  id: number;
  product_type_id?: number;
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
  materials_ready?: number;
  output_hangar?: string;
}

interface AddPlanDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCreated: () => void;
  onError?: (title: string, detail: string) => void;
}

export const AddPlanDialog: React.FC<AddPlanDialogProps> = ({ open, onOpenChange, onCreated, onError }) => {
  const [productTypeId, setProductTypeId] = useState("");
  const [productName, setProductName] = useState("");
  const [runs, setRuns] = useState("1");
  const [parallels, setParallels] = useState("1");
  const [meLevel, setMeLevel] = useState("10");
  const [teLevel, setTeLevel] = useState("20");
  const [charName, setCharName] = useState("");
  const [matHub, setMatHub] = useState("Jita");
  const [sellHub, setSellHub] = useState("Jita");
  const [notes, setNotes] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async () => {
    const tid = Number(productTypeId);
    if (!Number.isInteger(tid) || tid <= 0) {
      onError?.("参数校验失败", "请填写有效的正整数物品 type_id");
      return;
    }
    setSubmitting(true);
    try {
      await apiSend("POST", "/api/industry/plans", {
        product_type_id: tid,
        product_name: productName.trim(),
        runs: Math.max(1, Number(runs) || 1),
        parallels: Math.max(1, Number(parallels) || 1),
        me_level: Math.min(10, Math.max(0, Number(meLevel) || 0)),
        te_level: Math.min(20, Math.max(0, Number(teLevel) || 0)),
        char_name: charName.trim(),
        mat_hub: matHub,
        sell_hub: sellHub,
        notes: notes.trim(),
      });
      onCreated();
      onOpenChange(false);
      setProductTypeId("");
      setProductName("");
      setNotes("");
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
      subtitle="POST /api/industry/plans"
      width={540}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton variant="primary" icon="plus" disabled={submitting} onClick={() => void handleSubmit()}>
            {submitting ? "提交中..." : "创建计划"}
          </RhineButton>
        </>
      }
    >
      <div className="grid grid-cols-2 gap-3">
        <RhineInput
          label="产品 ID"
          type="number"
          placeholder="如 587"
          value={productTypeId}
          onChange={(e) => setProductTypeId(e.target.value)}
          className="w-full"
        />
        <RhineInput
          label="产品名称"
          placeholder="留空自动查 SDE"
          value={productName}
          onChange={(e) => setProductName(e.target.value)}
          className="w-full"
        />
        <RhineInput
          label="流程 (Runs)"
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
        <RhineInput
          label="执行人物"
          placeholder="可选"
          value={charName}
          onChange={(e) => setCharName(e.target.value)}
          className="w-full"
        />
        <div className="flex items-center gap-2 text-[12px] text-[var(--text-secondary)]">
          <span>贸易枢纽</span>
          <select
            value={matHub}
            onChange={(e) => {
              setMatHub(e.target.value);
              setSellHub(e.target.value);
            }}
            className="flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] text-[var(--text-primary)]"
          >
            {["Jita", "Amarr", "Dodixie", "Rens", "Hek"].map((h) => (
              <option key={h} value={h}>
                {h}
              </option>
            ))}
          </select>
        </div>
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
    </RhineDialog>
  );
};

interface PlanEditDialogProps {
  open: boolean;
  plan: IndustryPlanRow | null;
  onOpenChange: (open: boolean) => void;
  onSaved: () => void;
  onError?: (title: string, detail: string) => void;
}

export const PlanEditDialog: React.FC<PlanEditDialogProps> = ({ open, plan, onOpenChange, onSaved, onError }) => {
  const [runs, setRuns] = useState("1");
  const [parallels, setParallels] = useState("1");
  const [meLevel, setMeLevel] = useState("0");
  const [teLevel, setTeLevel] = useState("0");
  const [charName, setCharName] = useState("");
  const [matHangarId, setMatHangarId] = useState("");
  const [depositHangarId, setDepositHangarId] = useState("");
  const [notes, setNotes] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!plan) return;
    setRuns(String(plan.runs ?? 1));
    setParallels(String(plan.parallels ?? 1));
    setMeLevel(String(plan.me_level ?? plan.me ?? 0));
    setTeLevel(String(plan.te_level ?? plan.te ?? 0));
    setCharName(String(plan.char_name ?? plan.character ?? ""));
    setMatHangarId(plan.mat_hangar_id ? String(plan.mat_hangar_id) : "");
    setDepositHangarId(plan.deposit_hangar_id ? String(plan.deposit_hangar_id) : "");
    setNotes(String(plan.notes ?? ""));
  }, [plan]);

  const handleSave = async () => {
    if (!plan) return;
    setSaving(true);
    try {
      await apiSend("PATCH", `/api/industry/plans/${plan.id}`, {
        runs: Math.max(1, Number(runs) || 1),
        parallels: Math.max(1, Number(parallels) || 1),
        me_level: Math.min(10, Math.max(0, Number(meLevel) || 0)),
        te_level: Math.min(20, Math.max(0, Number(teLevel) || 0)),
        char_name: charName.trim(),
        mat_hangar_id: matHangarId.trim() ? Number(matHangarId) : null,
        deposit_hangar_id: depositHangarId.trim() ? Number(depositHangarId) : null,
        notes: notes.trim(),
      });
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
      title={plan ? `编辑计划 #${plan.id}` : "编辑计划"}
      subtitle={plan?.product_name ?? plan?.bp_name}
      width={520}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton variant="primary" disabled={saving || !plan} onClick={() => void handleSave()}>
            {saving ? "保存中..." : "保存并重算"}
          </RhineButton>
        </>
      }
    >
      <div className="grid grid-cols-2 gap-3">
        <RhineInput label="流程" type="number" min={1} value={runs} onChange={(e) => setRuns(e.target.value)} className="w-full" />
        <RhineInput label="并行" type="number" min={1} value={parallels} onChange={(e) => setParallels(e.target.value)} className="w-full" />
        <RhineInput label="ME" type="number" min={0} max={10} value={meLevel} onChange={(e) => setMeLevel(e.target.value)} className="w-full" />
        <RhineInput label="TE" type="number" min={0} max={20} value={teLevel} onChange={(e) => setTeLevel(e.target.value)} className="w-full" />
        <RhineInput label="人物" value={charName} onChange={(e) => setCharName(e.target.value)} className="w-full" />
        <RhineInput label="材料机库 ID" type="number" placeholder="可选" value={matHangarId} onChange={(e) => setMatHangarId(e.target.value)} className="w-full" />
        <RhineInput label="入库机库 ID" type="number" placeholder="可选" value={depositHangarId} onChange={(e) => setDepositHangarId(e.target.value)} className="w-full" />
        <RhineInput label="备注" value={notes} onChange={(e) => setNotes(e.target.value)} className="w-full" />
      </div>
    </RhineDialog>
  );
};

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
  const [depositHangarId, setDepositHangarId] = useState("");
  const [allowBpShort, setAllowBpShort] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const handleConfirm = async () => {
    if (plans.length === 0) return;
    setSubmitting(true);
    let okCount = 0;
    const errors: string[] = [];
    for (const p of plans) {
      try {
        const res = await apiSend<{ ok?: boolean; message?: string; failed_reasons?: string[] }>(
          "POST",
          `/api/industry/plans/${p.id}/status`,
          {
            action: "complete",
            deposit_hangar_id: depositHangarId.trim() ? Number(depositHangarId) : undefined,
            allow_bp_short: allowBpShort,
          }
        );
        if (res.ok) okCount += 1;
        else errors.push(res.failed_reasons?.join("; ") || res.message || `#${p.id} 失败`);
      } catch (err) {
        errors.push(`#${p.id}: ${String(err)}`);
      }
    }
    setSubmitting(false);
    if (errors.length > 0) {
      onError?.("部分计划完成失败", errors.join(" | "));
    }
    onCompleted(`已完成 ${okCount}/${plans.length} 条计划`);
    onOpenChange(false);
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title="下线完成确认"
      subtitle={`共 ${plans.length} 条计划`}
      width={520}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton variant="primary" disabled={submitting || plans.length === 0} onClick={() => void handleConfirm()}>
            {submitting ? "下线中..." : "确认下线入库"}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        <div className="max-h-40 overflow-auto border border-[var(--border)] rounded-[2px] divide-y divide-[var(--border)]/50">
          {plans.map((p) => (
            <div key={p.id} className="px-2.5 py-1.5 flex items-center justify-between gap-2">
              <span className="truncate text-[var(--text-primary)]">
                #{p.id} {p.product_name ?? p.bp_name ?? "—"}
              </span>
              <RhineBadge tone="green">
                {p.runs ?? 1}×{p.parallels ?? 1}
              </RhineBadge>
            </div>
          ))}
        </div>
        <RhineInput
          label="入库机库 ID（留空沿用计划默认）"
          type="number"
          value={depositHangarId}
          onChange={(e) => setDepositHangarId(e.target.value)}
          className="w-40"
        />
        <label className="flex items-center gap-2 text-[var(--text-secondary)] cursor-pointer">
          <input type="checkbox" checked={allowBpShort} onChange={(e) => setAllowBpShort(e.target.checked)} />
          允许 BPC 流程缺口强行完成（缺口记入审计列）
        </label>
      </div>
    </RhineDialog>
  );
};

interface CostBreakdownDto {
  plan_id: number;
  product_name?: string;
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

  const materials = Array.isArray(data?.metrics?.materials) ? (data?.metrics?.materials as Record<string, unknown>[]) : [];

  return (
    <RhineDialog open={open} onOpenChange={onOpenChange} title={`成本核算详情 #${planId ?? ""}`} subtitle={data?.product_name} width={680}>
      {loading ? (
        <div className="py-10 text-center text-[12px] text-[var(--text-secondary)]">正在核算成本明细...</div>
      ) : error ? (
        <div className="py-6 text-[12px] text-[var(--accent-red)]">{error}</div>
      ) : data ? (
        <div className="space-y-3 text-[12px]">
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

          <div className="flex items-center gap-3 text-[11px] text-[var(--text-secondary)]">
            <span>流程: {fmtNum(data.runs)}</span>
            <span>并行: {fmtNum(data.parallels)}</span>
            <span>总倍率: {fmtNum(data.total_mult)}</span>
            <span>工时: {Number(data.hours ?? 0).toFixed(2)}h</span>
            <span>评分: {Number(data.score ?? 0).toFixed(2)}</span>
          </div>

          {materials.length > 0 && (
            <div className="border border-[var(--border)] rounded-[2px] overflow-hidden">
              <table className="w-full text-left border-collapse">
                <thead className="bg-[var(--bg-surface)] text-[11px] text-[var(--text-secondary)]">
                  <tr>
                    <th className="px-2 py-1.5 border-b border-[var(--border)]">材料</th>
                    <th className="px-2 py-1.5 border-b border-[var(--border)] text-right">数量</th>
                    <th className="px-2 py-1.5 border-b border-[var(--border)] text-right">单价</th>
                    <th className="px-2 py-1.5 border-b border-[var(--border)] text-right">小计</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)]/50">
                  {materials.map((m, i) => (
                    <tr key={i} className="hover:bg-[var(--bg-hover)]/40">
                      <td className="px-2 py-1">{String(m.name ?? m.type_name ?? m.type_id ?? "—")}</td>
                      <td className="px-2 py-1 text-right">{fmtNum(Number(m.total_qty ?? m.quantity ?? m.qty ?? 0))}</td>
                      <td className="px-2 py-1 text-right">{fmtIsk(Number(m.unit_price ?? m.price ?? 0))}</td>
                      <td className="px-2 py-1 text-right">{fmtIsk(Number(m.subtotal ?? m.cost ?? m.total ?? 0))}</td>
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
      width={780}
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
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">需求线数</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">拥有 BPO</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">拥有 BPC</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">BPC 流程</th>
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
                    <td className="px-2.5 py-1.5 text-right">{fmtNum(Number(r.needed_runs ?? 0))}</td>
                    <td className="px-2.5 py-1.5 text-right">{fmtNum(Number(r.needed_count ?? 0))}</td>
                    <td className="px-2.5 py-1.5 text-right">{fmtNum(Number(r.bpo_count ?? 0))}</td>
                    <td className="px-2.5 py-1.5 text-right">{fmtNum(Number(r.bpc_count ?? 0))}</td>
                    <td className="px-2.5 py-1.5 text-right">{fmtNum(Number(r.bpc_runs ?? 0))}</td>
                  </tr>
                ) : kind === "materials" ? (
                  <tr key={i} className="hover:bg-[var(--bg-hover)]/40">
                    <td className="px-2.5 py-1.5">{String(r.name ?? r.type_id ?? "—")}</td>
                    <td className="px-2.5 py-1.5 text-right">{fmtNum(Number(r.needed ?? 0))}</td>
                    <td className="px-2.5 py-1.5 text-right">{fmtNum(Number(r.in_stock ?? 0))}</td>
                    <td className={`px-2.5 py-1.5 text-right ${Number(r.missing ?? 0) > 0 ? "text-[var(--accent-red)]" : "text-[var(--accent-green)]"}`}>
                      {fmtNum(Number(r.missing ?? 0))}
                    </td>
                    <td className="px-2.5 py-1.5 text-right">{fmtIsk(Number(r.unit_price ?? 0))}</td>
                    <td className="px-2.5 py-1.5 text-right">{fmtIsk(Number(r.missing_cost ?? 0))}</td>
                  </tr>
                ) : (
                  <tr key={i} className="hover:bg-[var(--bg-hover)]/40">
                    <td className="px-2.5 py-1.5">{String(r.plan_name ?? r.product_name ?? r.name ?? "—")}</td>
                    <td className="px-2.5 py-1.5 text-right">{fmtNum(Number(r.total_qty ?? r.total_output ?? r.output_qty ?? 0))}</td>
                    <td className="px-2.5 py-1.5 text-right">{fmtIsk(Number(r.plan_value ?? r.material_cost ?? 0))}</td>
                    <td className="px-2.5 py-1.5 text-right">{fmtIsk(Number(r.profit ?? 0))}</td>
                    <td className={`px-2.5 py-1.5 text-right ${Number(r.margin_pct ?? r.margin ?? 0) >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}`}>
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
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (!plan) return;
    setLines("1");
    setCharName(String(plan.char_name ?? plan.character ?? ""));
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
      width={440}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton variant="primary" disabled={submitting} onClick={() => void handleConfirm()}>
            {submitting ? "拆分启动中..." : "拆分并启动"}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3">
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
      </div>
    </RhineDialog>
  );
};
