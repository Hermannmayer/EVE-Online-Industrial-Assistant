/**
 * 补齐剩余 6 组细粒度 QML 业务弹窗：
 * 1) InventionOutcomeDialog（T2 发明结果结算与 BPC 入库）
 * 2) BlueprintImportReviewDialog（蓝图剪贴板导入审核与差异对比）
 * 3) StartableFillDialog（按库存一键填充可开工流程）
 * 4) PlanMaterialsDialog（单计划材料缺口与采购复制）
 * 5) MarketAdviceDialog（结构化市场/关注/LP 规则建议）
 * 6) InitWizardDialog（首次启动分步初始化引导向导）
 */

import React, { useEffect, useMemo, useState } from "react";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { copyToClipboard, readFromClipboard } from "../../lib/desktop";
import { RhineBadge, RhineButton, RhineInput } from "../ui/RhineControls";
import { RhineDialog } from "../ui/RhineDialog";
import type { SimplePlanRow } from "./AdvancedDialogs";

interface HangarRow {
  id: number;
  name: string;
}

/* ============================================================================
 * 1. T2 发明结果结算弹窗 (InventionOutcomeDialog)
 * ========================================================================== */
export const InventionOutcomeDialog: React.FC<{
  open: boolean;
  plan: SimplePlanRow | null;
  onOpenChange: (o: boolean) => void;
  onCompleted: () => void;
  onError: (msg: string) => void;
}> = ({ open, plan, onOpenChange, onCompleted, onError }) => {
  const [hangars, setHangars] = useState<HangarRow[]>([]);
  const [hangarId, setHangarId] = useState<number>(1);
  const [successCount, setSuccessCount] = useState<number>(1);
  const [runsPerBpc, setRunsPerBpc] = useState<number>(1);
  const [me, setMe] = useState<number>(2);
  const [te, setTe] = useState<number>(4);
  const [costPerRun, setCostPerRun] = useState<number>(0);
  const [markComplete, setMarkComplete] = useState<boolean>(true);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    void apiGet<{ items?: HangarRow[] }>("/api/inventory/hangars").then((r) => {
      const list = Array.isArray(r.items) ? r.items : [];
      setHangars(list);
      if (list.length > 0) setHangarId(list[0].id);
    });
    if (plan) {
      setSuccessCount(Math.max(1, Math.round((plan.runs ?? 1) * 0.34)));
      setMe(Number(plan.me ?? 2));
      setTe(Number(plan.te ?? 4));
    }
  }, [open, plan]);

  const handleSubmit = async () => {
    if (!plan) return;
    setSaving(true);
    try {
      if (successCount > 0 && plan.product_type_id) {
        await apiSend("POST", "/api/inventory/blueprints", {
          hangar_id: hangarId,
          blueprint_type_id: plan.product_type_id,
          is_bpo: false,
          me_level: me,
          te_level: te,
          runs: Math.max(1, runsPerBpc),
          quantity: successCount,
          cost_per_run: Math.max(0, costPerRun),
          notes: `T2 发明结算 (#${plan.id})`,
        });
      }
      if (markComplete) {
        await apiSend("POST", `/api/industry/plans/${plan.id}/status`, { action: "complete" });
      }
      onCompleted();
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
      title="T2 发明结果结算"
      subtitle={plan ? `${plan.product_name ?? plan.blueprint_name ?? `#${plan.id}`} · 尝试 ${plan.runs ?? 1} 次` : ""}
      width={600}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton variant="primary" disabled={saving || !plan} onClick={() => void handleSubmit()}>
            {saving ? "结算中..." : "登记产出并入库"}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        <div className="p-2.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] flex items-center justify-between">
          <span className="text-[var(--text-secondary)]">实际成功率预览</span>
          <RhineBadge tone="green">
            {plan && (plan.runs ?? 0) > 0 ? `${((successCount / (plan.runs ?? 1)) * 100).toFixed(1)}%` : "—"} · 共产出{" "}
            {successCount * runsPerBpc} 流程
          </RhineBadge>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
          <RhineInput
            label="成功份数 (BPC)"
            type="number"
            min={0}
            value={successCount}
            onChange={(e) => setSuccessCount(Math.max(0, Number(e.target.value) || 0))}
          />
          <RhineInput
            label="单份 BPC 流程"
            type="number"
            min={1}
            value={runsPerBpc}
            onChange={(e) => setRunsPerBpc(Math.max(1, Number(e.target.value) || 1))}
          />
          <RhineInput
            label="产物 ME (0~10)"
            type="number"
            min={0}
            max={10}
            value={me}
            onChange={(e) => setMe(Math.min(10, Math.max(0, Number(e.target.value) || 0)))}
          />
          <RhineInput
            label="产物 TE (0~20)"
            type="number"
            min={0}
            max={20}
            value={te}
            onChange={(e) => setTe(Math.min(20, Math.max(0, Number(e.target.value) || 0)))}
          />
          <RhineInput
            label="单流程分摊成本"
            type="number"
            min={0}
            value={costPerRun}
            onChange={(e) => setCostPerRun(Math.max(0, Number(e.target.value) || 0))}
          />
          <label className="flex items-center gap-2 text-[12px]">
            <span className="text-[var(--text-secondary)] shrink-0">入库机库</span>
            <select
              value={hangarId}
              onChange={(e) => setHangarId(Number(e.target.value))}
              className="flex-1 h-7 px-2 bg-[var(--bg-input)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
            >
              {hangars.map((h) => (
                <option key={h.id} value={h.id}>
                  {h.name}
                </option>
              ))}
            </select>
          </label>
        </div>

        <label className="flex items-center gap-2 text-[12px] cursor-pointer pt-1">
          <input
            type="checkbox"
            checked={markComplete}
            onChange={(e) => setMarkComplete(e.target.checked)}
            className="accent-[var(--primary)]"
          />
          <span className="text-[var(--text-primary)]">同时将该发明计划标记为「已完成」</span>
        </label>
      </div>
    </RhineDialog>
  );
};

/* ============================================================================
 * 2. 蓝图剪贴板导入审核与差异对比弹窗 (BlueprintImportReviewDialog)
 * ========================================================================== */
interface BpPreviewRow {
  type_id: number;
  name: string;
  is_bpo: boolean;
  me_level: number;
  te_level: number;
  runs: number;
  quantity: number;
  existing_id: number | null;
  existing_qty: number;
  diff_status: "new" | "update" | "same";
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
  const [mode, setMode] = useState<"incremental" | "overwrite">("incremental");
  const [rows, setRows] = useState<BpPreviewRow[]>([]);
  const [unmatched, setUnmatched] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);
  const [applying, setApplying] = useState(false);

  useEffect(() => {
    if (open && defaultHangarId) setHangarId(defaultHangarId);
    else if (open && hangars.length > 0 && !hangarId) setHangarId(hangars[0].id);
  }, [open, defaultHangarId, hangars, hangarId]);

  const handlePreview = async (overrideText?: string) => {
    const payloadText = overrideText ?? text;
    if (!payloadText.trim()) return;
    setLoading(true);
    try {
      const res = await apiSend<{ items?: BpPreviewRow[]; unmatched?: string[] }>(
        "POST",
        "/api/inventory/blueprints/import-preview",
        { text: payloadText, hangar_id: hangarId }
      );
      setRows(Array.isArray(res.items) ? res.items : []);
      setUnmatched(Array.isArray(res.unmatched) ? res.unmatched : []);
    } catch (err) {
      onError(String(err));
    } finally {
      setLoading(false);
    }
  };

  const handleApply = async () => {
    if (rows.length === 0) return;
    setApplying(true);
    try {
      const res = await apiSend<{ applied?: number }>("POST", "/api/inventory/blueprints/import-apply", {
        hangar_id: hangarId,
        mode,
        items: rows,
      });
      onApplied(Number(res.applied ?? rows.length));
      setText("");
      setRows([]);
      setUnmatched([]);
      onOpenChange(false);
    } catch (err) {
      onError(String(err));
    } finally {
      setApplying(false);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title="蓝图剪贴板导入审核 & 差异对比"
      subtitle="支持识别 BPO/BPC、ME/TE 与流程数，并与目标机库现有蓝图做增减对比"
      width={780}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton onClick={() => void handlePreview()} disabled={loading || !text.trim()}>
            {loading ? "解析中..." : "解析并对比差异"}
          </RhineButton>
          <RhineButton variant="primary" disabled={applying || rows.length === 0} onClick={() => void handleApply()}>
            {applying ? "入库中..." : `确认入库 (${rows.length} 条)`}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        <div className="flex items-center gap-3 flex-wrap">
          <label className="flex items-center gap-1.5">
            <span className="text-[var(--text-secondary)]">目标机库：</span>
            <select
              value={hangarId}
              onChange={(e) => setHangarId(Number(e.target.value))}
              className="h-7 px-2 bg-[var(--bg-input)] border border-[var(--border)] rounded-[2px]"
            >
              {hangars.map((h) => (
                <option key={h.id} value={h.id}>
                  {h.name}
                </option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-1.5">
            <span className="text-[var(--text-secondary)]">合并模式：</span>
            <select
              value={mode}
              onChange={(e) => setMode(e.target.value as "incremental" | "overwrite")}
              className="h-7 px-2 bg-[var(--bg-input)] border border-[var(--border)] rounded-[2px]"
            >
              <option value="incremental">增量累加数量</option>
              <option value="overwrite">覆盖已有数量与参数</option>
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
              await handlePreview(clip);
            }}
          >
            从剪贴板粘贴并解析
          </RhineButton>
        </div>

        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          rows={4}
          placeholder={"粘贴 EVE 蓝图清单，例如：\n狩猎级蓝图\t1\tME10 TE20\n三钛合金蓝图 BPC\t3\tME2 TE4 流程10"}
          className="w-full p-2 bg-[var(--bg-input)] border border-[var(--border)] rounded-[2px] font-mono text-[12px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
        />

        {rows.length > 0 && (
          <div className="max-h-60 overflow-auto border border-[var(--border)] rounded-[2px]">
            <table className="w-full text-left border-collapse text-[11px]">
              <thead className="bg-[var(--bg-surface)] text-[var(--text-secondary)] border-b border-[var(--border)]">
                <tr>
                  <th className="px-2 py-1.5">差异</th>
                  <th className="px-2 py-1.5">蓝图名称</th>
                  <th className="px-2 py-1.5">类型</th>
                  <th className="px-2 py-1.5 text-right">ME / TE</th>
                  <th className="px-2 py-1.5 text-right">流程</th>
                  <th className="px-2 py-1.5 text-right">现存 → 导入</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r, i) => (
                  <tr key={`${r.type_id}-${i}`} className="border-b border-[var(--border)]/40">
                    <td className="px-2 py-1.5">
                      <RhineBadge tone={r.diff_status === "new" ? "green" : r.diff_status === "update" ? "yellow" : "neutral"}>
                        {r.diff_status === "new" ? "新增" : r.diff_status === "update" ? "变更" : "一致"}
                      </RhineBadge>
                    </td>
                    <td className="px-2 py-1.5 text-[var(--text-bright)]">{r.name}</td>
                    <td className="px-2 py-1.5">{r.is_bpo ? "BPO 原图" : "BPC 拷贝"}</td>
                    <td className="px-2 py-1.5 text-right font-mono">
                      {r.me_level} / {r.te_level}
                    </td>
                    <td className="px-2 py-1.5 text-right font-mono">{r.runs}</td>
                    <td className="px-2 py-1.5 text-right font-mono text-[var(--primary)]">
                      {r.existing_qty} → {mode === "incremental" ? r.existing_qty + r.quantity : r.quantity}
                    </td>
                  </tr>
                ))}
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
  );
};

/* ============================================================================
 * 3. 按库存一键填充可开工流程弹窗 (StartableFillDialog)
 * ========================================================================== */
export interface StartableCandidate {
  product_type_id?: number;
  type_id?: number;
  product_name?: string;
  name?: string;
  max_runs?: number;
  runs?: number;
  parallels?: number;
  me?: number;
  te?: number;
}

export const StartableFillDialog: React.FC<{
  open: boolean;
  candidates: StartableCandidate[];
  onOpenChange: (o: boolean) => void;
  onCreated: (count: number) => void;
  onError: (msg: string) => void;
}> = ({ open, candidates, onOpenChange, onCreated, onError }) => {
  const [selected, setSelected] = useState<Record<number, boolean>>({});
  const [runsMap, setRunsMap] = useState<Record<number, number>>({});
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    const sel: Record<number, boolean> = {};
    const rm: Record<number, number> = {};
    candidates.forEach((c, idx) => {
      sel[idx] = true;
      rm[idx] = Math.max(1, Number(c.max_runs ?? c.runs ?? 1));
    });
    setSelected(sel);
    setRunsMap(rm);
  }, [open, candidates]);

  const checkedList = candidates
    .map((c, idx) => ({ c, idx }))
    .filter(({ idx }) => selected[idx]);

  const handleBatchCreate = async () => {
    if (checkedList.length === 0) return;
    setSaving(true);
    try {
      for (const { c, idx } of checkedList) {
        const tid = Number(c.product_type_id ?? c.type_id ?? 0);
        if (!tid) continue;
        await apiSend("POST", "/api/industry/plans", {
          product_type_id: tid,
          product_name: c.product_name || c.name || String(tid),
          activity: "manufacturing",
          runs: Math.max(1, runsMap[idx] ?? 1),
          parallels: Math.max(1, Number(c.parallels ?? 1)),
          me_level: Number(c.me ?? 10),
          te_level: Number(c.te ?? 20),
          notes: "库存可开工一键填充",
        });
      }
      onCreated(checkedList.length);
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
      title="库存可开工一键填充排产"
      subtitle={`共发现 ${candidates.length} 项满足余料条件的可制造蓝图`}
      width={680}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton variant="primary" disabled={saving || checkedList.length === 0} onClick={() => void handleBatchCreate()}>
            {saving ? "排产中..." : `一键加入 ${checkedList.length} 条制造计划`}
          </RhineButton>
        </>
      }
    >
      {candidates.length === 0 ? (
        <div className="py-10 text-center text-[12px] text-[var(--text-secondary)]">
          当前机库库存尚无满足完整 BOM 原料的可直接开工蓝图，请先同步库存或查看采购清单。
        </div>
      ) : (
        <div className="max-h-72 overflow-auto border border-[var(--border)] rounded-[2px]">
          <table className="w-full text-left border-collapse text-[12px]">
            <thead className="bg-[var(--bg-surface)] text-[var(--text-secondary)] border-b border-[var(--border)]">
              <tr>
                <th className="px-2 py-1.5 w-8">选</th>
                <th className="px-2 py-1.5">可制造产物</th>
                <th className="px-2 py-1.5 text-right">库存上限流程</th>
                <th className="px-2 py-1.5 text-right w-28">排产流程数</th>
              </tr>
            </thead>
            <tbody>
              {candidates.map((c, idx) => (
                <tr key={idx} className="border-b border-[var(--border)]/40">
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
                    {fmtNum(c.max_runs ?? c.runs ?? 1)}
                  </td>
                  <td className="px-2 py-1.5 text-right">
                    <input
                      type="number"
                      min={1}
                      value={runsMap[idx] ?? 1}
                      onChange={(e) => setRunsMap((p) => ({ ...p, [idx]: Math.max(1, Number(e.target.value) || 1) }))}
                      className="w-20 h-6 px-1.5 text-right bg-[var(--bg-input)] border border-[var(--border)] rounded-[2px] font-mono"
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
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
          <div className="max-h-72 overflow-auto border border-[var(--border)] rounded-[2px]">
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
 * 5. 结构化市场建议弹窗 (MarketAdviceDialog)
 * ========================================================================== */
export const MarketAdviceDialog: React.FC<{
  open: boolean;
  onOpenChange: (o: boolean) => void;
  onAskAi: (prompt: string) => void;
}> = ({ open, onOpenChange, onAskAi }) => {
  const [loading, setLoading] = useState(false);
  const [watchlist, setWatchlist] = useState<{ name?: string; last_buy_price?: number; last_sell_price?: number; region?: string }[]>([]);
  const [lpOffers, setLpOffers] = useState<{ name?: string; item_name?: string; corp_name?: string; isk_per_lp?: number }[]>([]);

  useEffect(() => {
    if (!open) return;
    setLoading(true);
    Promise.all([
      apiGet<{ items?: typeof watchlist }>("/api/pulse/watchlist").catch(() => ({ items: [] })),
      apiGet<{ items?: typeof lpOffers }>("/api/pulse/lp?limit=8").catch(() => ({ items: [] })),
    ])
      .then(([w, l]) => {
        setWatchlist(Array.isArray(w.items) ? w.items : []);
        setLpOffers(Array.isArray(l.items) ? l.items : []);
      })
      .finally(() => setLoading(false));
  }, [open]);

  const highSpreadWatch = useMemo(
    () =>
      watchlist
        .map((w) => {
          const buy = Number(w.last_buy_price ?? 0);
          const sell = Number(w.last_sell_price ?? 0);
          const spreadPct = sell > 0 && buy > 0 ? ((sell - buy) / sell) * 100 : 0;
          return { ...w, spreadPct };
        })
        .sort((a, b) => b.spreadPct - a.spreadPct)
        .slice(0, 6),
    [watchlist]
  );

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title="市场规则建议汇总"
      subtitle="基于本地关注列表与 LP 汇率实时筛查机会"
      width={720}
      footer={
        <>
          <RhineButton
            onClick={() => {
              onOpenChange(false);
              onAskAi("请结合当前关注列表价差与高汇率 LP 商店条目，给出今天最值得执行的交易与制造建议");
            }}
          >
            交给 AI 深度研判
          </RhineButton>
          <RhineButton variant="primary" onClick={() => onOpenChange(false)}>
            关闭
          </RhineButton>
        </>
      }
    >
      {loading ? (
        <div className="py-10 text-center text-[12px] text-[var(--text-secondary)]">正在汇总行情规则建议...</div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-[12px]">
          <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2">
            <div className="font-semibold text-[var(--text-bright)]">高价差关注机会 ({highSpreadWatch.length})</div>
            {highSpreadWatch.length === 0 ? (
              <div className="text-[var(--text-secondary)] py-4">暂无关注物品，可先在「关注物品」页签添加。</div>
            ) : (
              highSpreadWatch.map((w, i) => (
                <div key={i} className="flex items-center justify-between py-1 border-b border-[var(--border)]/40">
                  <span className="truncate text-[var(--text-primary)]">{w.name || "未命名"}</span>
                  <RhineBadge tone={w.spreadPct >= 8 ? "green" : "primary"}>{w.spreadPct.toFixed(1)}% 价差</RhineBadge>
                </div>
              ))
            )}
          </div>
          <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2">
            <div className="font-semibold text-[var(--text-bright)]">高汇率 LP 兑换建议 ({lpOffers.length})</div>
            {lpOffers.length === 0 ? (
              <div className="text-[var(--text-secondary)] py-4">暂无 LP 商店快照，请先同步 LP 数据。</div>
            ) : (
              lpOffers.slice(0, 6).map((l, i) => (
                <div key={i} className="flex items-center justify-between py-1 border-b border-[var(--border)]/40 gap-2">
                  <span className="truncate text-[var(--text-primary)]">{l.name ?? l.item_name ?? "—"}</span>
                  <span className="font-mono text-[var(--accent-green)] shrink-0">
                    {fmtIsk(Number(l.isk_per_lp ?? 0), 0)} ISK/LP
                  </span>
                </div>
              ))
            )}
          </div>
        </div>
      )}
    </RhineDialog>
  );
};

/* ============================================================================
 * 6. 首次启动初始化向导弹窗 (InitWizardDialog)
 * ========================================================================== */
export const InitWizardDialog: React.FC<{
  open: boolean;
  onOpenChange: (o: boolean) => void;
  onOpenChar: () => void;
  onOpenHangar: () => void;
  onTriggerSync: (domain: string) => void;
}> = ({ open, onOpenChange, onOpenChar, onOpenHangar, onTriggerSync }) => {
  const [step, setStep] = useState<1 | 2 | 3>(1);

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title="EVE 商人助手 · 首次初始化引导"
      subtitle={`步骤 ${step} / 3`}
      width={620}
      footer={
        <>
          {step > 1 && <RhineButton onClick={() => setStep((s) => (s - 1) as 1 | 2 | 3)}>上一步</RhineButton>}
          {step < 3 ? (
            <RhineButton variant="primary" onClick={() => setStep((s) => (s + 1) as 1 | 2 | 3)}>
              下一步
            </RhineButton>
          ) : (
            <RhineButton
              variant="primary"
              onClick={() => {
                try {
                  localStorage.setItem("eve_init_wizard_done", "1");
                } catch {
                  // ignore
                }
                onOpenChange(false);
              }}
            >
              完成并进入终端
            </RhineButton>
          )}
        </>
      }
    >
      <div className="space-y-4 text-[12px]">
        <div className="flex items-center gap-2">
          {[
            [1, "1. 角色与机库"],
            [2, "2. 数据同步"],
            [3, "3. 就绪确认"],
          ].map(([n, label]) => (
            <RhineBadge key={String(n)} tone={step === n ? "primary" : step > Number(n) ? "green" : "neutral"}>
              {label}
            </RhineBadge>
          ))}
        </div>

        {step === 1 && (
          <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-3">
            <div className="text-[var(--text-bright)] font-semibold">配置你的工业人物槽位与默认机库</div>
            <div className="text-[var(--text-secondary)]">
              设置人物的制造/反应/科研槽位上限、税率技能以及默认原料/成品机库，后续排产、成本核算与库存扣减将自动套用。
            </div>
            <div className="flex items-center gap-2">
              <RhineButton onClick={onOpenChar}>打开人物配置</RhineButton>
              <RhineButton onClick={onOpenHangar}>打开机库配置</RhineButton>
            </div>
          </div>
        )}

        {step === 2 && (
          <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-3">
            <div className="text-[var(--text-bright)] font-semibold">同步本地行情快照与静态参考数据</div>
            <div className="text-[var(--text-secondary)]">
              点击下方按钮可在后台触发市场价格、历史 K 线或全量初始化同步，同步进度将在左下角状态栏实时显示。
            </div>
            <div className="flex items-center gap-2 flex-wrap">
              <RhineButton variant="primary" onClick={() => onTriggerSync("prices")}>
                同步最新市场行情
              </RhineButton>
              <RhineButton onClick={() => onTriggerSync("history")}>同步历史 K 线数据</RhineButton>
              <RhineButton onClick={() => onTriggerSync("init")}>全量初始化同步</RhineButton>
            </div>
          </div>
        )}

        {step === 3 && (
          <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2">
            <div className="text-[var(--accent-green)] font-semibold">终端基础配置已就绪</div>
            <div className="text-[var(--text-secondary)]">
              你随时可以在左下角「系统设置 → 常规」中重新打开本向导，或按 <code className="px-1 bg-[var(--bg-elevated)]">Ctrl + /</code> 唤出莱茵 AI 助手。
            </div>
          </div>
        )}
      </div>
    </RhineDialog>
  );
};
