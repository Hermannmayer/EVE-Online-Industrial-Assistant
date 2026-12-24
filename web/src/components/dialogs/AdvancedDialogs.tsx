/**
 * 高阶业务弹窗集合（对照 ui_qml/qml/dialogs/ 补齐）：
 * 1) ResearchCopyInventionDialog（ME/TE 研究、蓝图拷贝、T2 发明 + 解码器预设）
 * 2) ParallelSplitDialog（批量/子计划并行拆线）
 * 3) ParentDecomposeDialog（父级 BOM 拆解生成子制造计划）
 * 4) CompareItemsDialog（多物品横向对比矩阵）
 * 5) ScoreParamsDialog（市场脉动与监控评分权重参数）
 */

import React, { useEffect, useMemo, useState } from "react";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { RhineBadge, RhineButton, RhineInput, RhineSearchField } from "../ui/RhineControls";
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
}

const DECRYPTORS = [
  { id: "none", typeId: null, label: "不使用解码器", probMul: 1.0, meMod: 0, teMod: 0, runsMod: 0 },
  { id: "accelerant", typeId: 34201, label: "加速解码器 (Accelerant)", probMul: 1.2, meMod: 2, teMod: 10, runsMod: 1 },
  { id: "attainment", typeId: 34202, label: "成就解码器 (Attainment)", probMul: 1.8, meMod: -1, teMod: 4, runsMod: 4 },
  { id: "augmentation", typeId: 34203, label: "增效解码器 (Augmentation)", probMul: 0.6, meMod: -2, teMod: 2, runsMod: 9 },
  { id: "parity", typeId: 34204, label: "奇偶解码器 (Parity)", probMul: 1.5, meMod: 1, teMod: -2, runsMod: 3 },
  { id: "process", typeId: 34205, label: "过程解码器 (Process)", probMul: 1.1, meMod: 3, teMod: 6, runsMod: 0 },
  { id: "symmetry", typeId: 34206, label: "对称解码器 (Symmetry)", probMul: 1.0, meMod: 1, teMod: 8, runsMod: 2 },
  { id: "optimized_attainment", typeId: 34207, label: "优化成就 (Opt. Attainment)", probMul: 1.9, meMod: 1, teMod: -2, runsMod: 2 },
  { id: "optimized_augmentation", typeId: 34208, label: "优化增效 (Opt. Augmentation)", probMul: 0.9, meMod: 2, teMod: 0, runsMod: 7 },
] as const;

/* ============================================================================
 * 1. 研究 / 拷贝 / 发明 高阶排产弹窗
 * ========================================================================== */
export const ResearchCopyInventionDialog: React.FC<{
  open: boolean;
  onOpenChange: (o: boolean) => void;
  onCreated: () => void;
  onError: (msg: string) => void;
}> = ({ open, onOpenChange, onCreated, onError }) => {
  const [mode, setMode] = useState<"research_material" | "research_time" | "copying" | "invention">("invention");
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<SuggestItem[]>([]);
  const [selected, setSelected] = useState<SuggestItem | null>(null);
  const [runs, setRuns] = useState(10);
  const [parallels, setParallels] = useState(1);
  const [me, setMe] = useState(10);
  const [te, setTe] = useState(20);
  const [decryptorId, setDecryptorId] = useState<string>("none");
  const [baseProb, setBaseProb] = useState(34);
  const [executor, setExecutor] = useState("");
  const [facility, setFacility] = useState("");
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);

  const decryptor = useMemo(
    () => DECRYPTORS.find((d) => d.id === decryptorId) ?? DECRYPTORS[0],
    [decryptorId]
  );

  const expectedProb = Math.min(100, Math.max(1, baseProb * decryptor.probMul));
  const t2Me = 2 + decryptor.meMod;
  const t2Te = 4 + decryptor.teMod;
  const t2RunsPerCopy = Math.max(1, 1 + decryptor.runsMod);

  const handleSubmit = async () => {
    if (!selected) {
      onError("请先搜索并选择目标蓝图或产品");
      return;
    }
    setSaving(true);
    try {
      const modeLabel =
        mode === "research_material"
          ? `ME研究→${me}`
          : mode === "research_time"
          ? `TE研究→${te}`
          : mode === "copying"
          ? `蓝图拷贝`
          : `T2发明(${decryptor.label}, 预期${expectedProb.toFixed(1)}%, ME${t2Me}/TE${t2Te})`;
      const finalNote = note.trim() ? `${modeLabel} · ${note.trim()}` : modeLabel;
      await apiSend("POST", "/api/industry/plans", {
        product_type_id: selected.type_id,
        blueprint_type_id: selected.type_id,
        product_name: selected.zh_name || selected.name || selected.en_name || String(selected.type_id),
        activity: mode,
        runs: Math.max(1, Math.floor(runs)),
        parallels: Math.max(1, Math.floor(parallels)),
        me_level: mode === "invention" ? t2Me : me,
        te_level: mode === "invention" ? t2Te : te,
        decryptor_type_id: mode === "invention" ? decryptor.typeId : null,
        success_rate: mode === "invention" ? Math.min(1, Math.max(0.01, expectedProb / 100)) : null,
        research_target_level: mode === "research_material" ? me : mode === "research_time" ? te : 0,
        char_name: executor.trim(),
        facility: facility.trim(),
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
      subtitle="对齐 QML ResearchPlan / CopyPlan / InventionPlan"
      width={700}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton variant="primary" disabled={saving || !selected} onClick={() => void handleSubmit()}>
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
              ["research_material", "材料效率研究 (ME)"],
              ["research_time", "时间效率研究 (TE)"],
              ["copying", "蓝图拷贝 (Copying)"],
            ] as const
          ).map(([k, label]) => (
            <RhineButton key={k} variant={mode === k ? "primary" : "default"} onClick={() => setMode(k)}>
              {label}
            </RhineButton>
          ))}
        </div>

        {/* 物品检索 */}
        <div className="relative">
          <div className="text-[11px] text-[var(--text-secondary)] mb-1">目标蓝图 / 产物</div>
          <RhineSearchField
            value={query}
            onChange={setQuery}
            onDebouncedChange={async (q) => {
              if (!q.trim()) {
                setHits([]);
                return;
              }
              try {
                const res = await apiGet<SuggestItem[]>(`/api/query/suggest?q=${encodeURIComponent(q.trim())}&limit=10`);
                setHits(Array.isArray(res) ? res : []);
              } catch {
                setHits([]);
              }
            }}
            placeholder="输入蓝图名、产物名或 Type ID..."
            className="w-full"
          />
          {hits.length > 0 && (
            <div className="absolute left-0 right-0 top-full mt-1 z-30 max-h-48 overflow-auto bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-xl">
              {hits.map((it) => {
                const displayName = it.zh_name || it.name || it.en_name || String(it.type_id);
                return (
                  <button
                    key={it.type_id}
                    type="button"
                    onClick={() => {
                      setSelected(it);
                      setQuery(displayName);
                      setHits([]);
                    }}
                    className="w-full text-left px-2.5 py-1.5 hover:bg-[var(--bg-hover)] flex items-center justify-between text-[12px] cursor-pointer"
                  >
                    <span className="text-[var(--text-bright)] truncate">{displayName}</span>
                    <span className="text-[11px] font-mono text-[var(--text-secondary)]">#{it.type_id}</span>
                  </button>
                );
              })}
            </div>
          )}
          {selected && (
            <div className="mt-1.5 flex items-center gap-2 text-[11px] text-[var(--accent-green)]">
              <span>已选：{selected.zh_name || selected.name || selected.en_name}</span>
              <span className="font-mono text-[var(--text-secondary)]">Type ID {selected.type_id}</span>
            </div>
          )}
        </div>

        {/* 通用参数 */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
          <RhineInput
            label={mode === "invention" ? "发明尝试次数" : mode === "copying" ? "拷贝份数" : "目标等级 / 流程"}
            type="number"
            min={1}
            value={runs}
            onChange={(e) => setRuns(Math.max(1, Number(e.target.value) || 1))}
          />
          <RhineInput
            label="并行产线数"
            type="number"
            min={1}
            max={20}
            value={parallels}
            onChange={(e) => setParallels(Math.min(20, Math.max(1, Number(e.target.value) || 1)))}
          />
          {mode !== "invention" && (
            <>
              <RhineInput
                label="目标 ME (0~10)"
                type="number"
                min={0}
                max={10}
                value={me}
                onChange={(e) => setMe(Math.min(10, Math.max(0, Number(e.target.value) || 0)))}
              />
              <RhineInput
                label="目标 TE (0~20)"
                type="number"
                min={0}
                max={20}
                value={te}
                onChange={(e) => setTe(Math.min(20, Math.max(0, Number(e.target.value) || 0)))}
              />
            </>
          )}
          {mode === "invention" && (
            <RhineInput
              label="基础成功率 (%)"
              type="number"
              min={1}
              max={100}
              value={baseProb}
              onChange={(e) => setBaseProb(Math.min(100, Math.max(1, Number(e.target.value) || 34)))}
            />
          )}
        </div>

        {/* T2 解码器与期望预览 */}
        {mode === "invention" && (
          <div className="p-2.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2">
            <div className="flex items-center justify-between gap-2 flex-wrap">
              <span className="text-[11px] text-[var(--text-secondary)]">T2 发明解码器 (Decryptor)</span>
              <select
                value={decryptorId}
                onChange={(e) => setDecryptorId(e.target.value)}
                className="h-7 px-2 bg-[var(--bg-input)] border border-[var(--border)] rounded-[2px] text-[12px] text-[var(--text-primary)]"
              >
                {DECRYPTORS.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.label}
                  </option>
                ))}
              </select>
            </div>
            <div className="flex items-center gap-3 flex-wrap text-[11px]">
              <RhineBadge tone="primary">成功率 {expectedProb.toFixed(1)}%</RhineBadge>
              <RhineBadge tone="cyan">产物 ME {t2Me} / TE {t2Te}</RhineBadge>
              <RhineBadge tone="green">单份流程 +{decryptor.runsMod} (基准 {t2RunsPerCopy})</RhineBadge>
              <span className="text-[var(--text-secondary)]">
                预计成功 <b className="text-[var(--text-bright)]">{((runs * expectedProb) / 100).toFixed(1)}</b> 次
              </span>
            </div>
          </div>
        )}

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
          <RhineInput label="执行人物（可选）" value={executor} onChange={(e) => setExecutor(e.target.value)} placeholder="如 main" />
          <RhineInput label="作业设施（可选）" value={facility} onChange={(e) => setFacility(e.target.value)} placeholder="如 Raitaru" />
          <RhineInput label="备注（可选）" value={note} onChange={(e) => setNote(e.target.value)} placeholder="附加说明..." />
        </div>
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
      .catch((e) => onError(String(e)))
      .finally(() => setLoading(false));
  }, [open, plan, onError]);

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
          <div className="max-h-72 overflow-auto border border-[var(--border)] rounded-[2px]">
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
 * 4. 多物品横向对比弹窗 (CompareItemsDialog)
 * ========================================================================== */
interface CompareItemDetail {
  type_id: number;
  name: string;
  volume: number;
  sell: number;
  buy: number;
  sellVol: number;
  buyVol: number;
  avg90: number;
}

export const CompareItemsDialog: React.FC<{
  open: boolean;
  onOpenChange: (o: boolean) => void;
}> = ({ open, onOpenChange }) => {
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<SuggestItem[]>([]);
  const [items, setItems] = useState<CompareItemDetail[]>([]);
  const [loadingId, setLoadingId] = useState<number | null>(null);

  const addItem = async (hit: SuggestItem) => {
    if (items.some((x) => x.type_id === hit.type_id) || items.length >= 4) return;
    setLoadingId(hit.type_id);
    try {
      const res = await apiGet<{
        item?: { zh_name?: string; en_name?: string; volume?: number };
        price_snapshot?: { sell_price?: number; buy_price?: number; sell_volume?: number; buy_volume?: number };
        history?: { average?: number }[];
      }>(`/api/query/item/${hit.type_id}`);
      const hist = Array.isArray(res.history) ? res.history : [];
      const avg90 = hist.length
        ? hist.reduce((s, r) => s + Number(r.average ?? 0), 0) / hist.length
        : 0;
      setItems((prev) => [
        ...prev,
        {
          type_id: hit.type_id,
          name: res.item?.zh_name || hit.zh_name || res.item?.en_name || String(hit.type_id),
          volume: Number(res.item?.volume ?? 0),
          sell: Number(res.price_snapshot?.sell_price ?? 0),
          buy: Number(res.price_snapshot?.buy_price ?? 0),
          sellVol: Number(res.price_snapshot?.sell_volume ?? 0),
          buyVol: Number(res.price_snapshot?.buy_volume ?? 0),
          avg90,
        },
      ]);
      setQuery("");
      setHits([]);
    } finally {
      setLoadingId(null);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title="多物品横向对比"
      subtitle="最多同时对比 4 项物品的 Jita 买卖价、价差、体积与 90 日均价"
      width={780}
      footer={
        <>
          <RhineButton onClick={() => setItems([])} disabled={items.length === 0}>
            清空
          </RhineButton>
          <RhineButton variant="primary" onClick={() => onOpenChange(false)}>
            关闭
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        <div className="relative">
          <RhineSearchField
            value={query}
            onChange={setQuery}
            onDebouncedChange={async (q) => {
              if (!q.trim()) {
                setHits([]);
                return;
              }
              try {
                const res = await apiGet<SuggestItem[]>(`/api/query/suggest?q=${encodeURIComponent(q.trim())}&limit=8`);
                setHits(Array.isArray(res) ? res : []);
              } catch {
                setHits([]);
              }
            }}
            placeholder={items.length >= 4 ? "已达上限 (4 项)" : "搜索物品名称或 Type ID 加入对比..."}
            className="w-full"
          />
          {hits.length > 0 && (
            <div className="absolute left-0 right-0 top-full mt-1 z-30 max-h-48 overflow-auto bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-xl">
              {hits.map((h) => (
                <button
                  key={h.type_id}
                  type="button"
                  disabled={loadingId === h.type_id}
                  onClick={() => void addItem(h)}
                  className="w-full text-left px-2.5 py-1.5 hover:bg-[var(--bg-hover)] flex items-center justify-between cursor-pointer"
                >
                  <span className="text-[var(--text-bright)]">{h.zh_name || h.name || h.en_name}</span>
                  <span className="font-mono text-[11px] text-[var(--text-secondary)]">#{h.type_id}</span>
                </button>
              ))}
            </div>
          )}
        </div>

        {items.length === 0 ? (
          <div className="py-12 text-center text-[var(--text-secondary)] border border-dashed border-[var(--border)] rounded-[2px]">
            在上方搜索栏选择 2~4 个物品即可生成横向对比表
          </div>
        ) : (
          <div className="overflow-auto border border-[var(--border)] rounded-[2px]">
            <table className="w-full text-left border-collapse">
              <thead className="bg-[var(--bg-surface)] border-b border-[var(--border)]">
                <tr>
                  <th className="px-3 py-2 text-[var(--text-secondary)] w-32">对比指标</th>
                  {items.map((it) => (
                    <th key={it.type_id} className="px-3 py-2 text-[var(--text-bright)]">
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate">{it.name}</span>
                        <button
                          type="button"
                          onClick={() => setItems((prev) => prev.filter((x) => x.type_id !== it.type_id))}
                          className="text-[11px] text-[var(--text-secondary)] hover:text-[var(--accent-red)] cursor-pointer"
                        >
                          ×
                        </button>
                      </div>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="font-mono">
                {(
                  [
                    ["Type ID", (it: CompareItemDetail) => `#${it.type_id}`],
                    ["Jita 卖价", (it: CompareItemDetail) => `${fmtIsk(it.sell, 2)} ISK`],
                    ["Jita 买价", (it: CompareItemDetail) => `${fmtIsk(it.buy, 2)} ISK`],
                    [
                      "买卖价差 %",
                      (it: CompareItemDetail) =>
                        it.sell > 0 && it.buy > 0 ? `${(((it.sell - it.buy) / it.sell) * 100).toFixed(2)}%` : "—",
                    ],
                    ["单件体积", (it: CompareItemDetail) => `${fmtNum(it.volume)} m³`],
                    [
                      "卖价 ISK/m³",
                      (it: CompareItemDetail) => (it.volume > 0 ? `${fmtIsk(it.sell / it.volume, 2)}` : "—"),
                    ],
                    ["90 日均价", (it: CompareItemDetail) => (it.avg90 > 0 ? `${fmtIsk(it.avg90, 2)} ISK` : "—")],
                    ["卖单/买单量", (it: CompareItemDetail) => `${fmtNum(it.sellVol)} / ${fmtNum(it.buyVol)}`],
                  ] as const
                ).map(([label, fn]) => (
                  <tr key={label} className="border-b border-[var(--border)]/40">
                    <td className="px-3 py-1.5 font-sans text-[var(--text-secondary)]">{label}</td>
                    {items.map((it) => (
                      <td key={it.type_id} className="px-3 py-1.5 text-[var(--text-primary)]">
                        {fn(it)}
                      </td>
                    ))}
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
 * 5. 市场评分权重与监控参数弹窗 (ScoreParamsDialog)
 * ========================================================================== */
const DEFAULT_SCORE_PARAMS = {
  spread_weight: 0.4,
  volume_weight: 0.35,
  volatility_weight: 0.25,
  min_daily_isk_m: 10,
  min_net_spread_pct: 5,
  min_lp_isk_per_lp: 1500,
};

export const ScoreParamsDialog: React.FC<{
  open: boolean;
  onOpenChange: (o: boolean) => void;
  onSaved: () => void;
}> = ({ open, onOpenChange, onSaved }) => {
  const [params, setParams] = useState(DEFAULT_SCORE_PARAMS);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    void apiGet<Record<string, unknown>>("/api/system/settings").then((s) => {
      const saved = (s.monitor_score_params ?? {}) as Partial<typeof DEFAULT_SCORE_PARAMS>;
      setParams({ ...DEFAULT_SCORE_PARAMS, ...saved });
    });
  }, [open]);

  const weightSum = params.spread_weight + params.volume_weight + params.volatility_weight;

  const handleSave = async () => {
    setSaving(true);
    try {
      await apiSend("PATCH", "/api/system/settings", { monitor_score_params: params });
      onSaved();
      onOpenChange(false);
    } finally {
      setSaving(false);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title="市场评分权重与筛选阈值"
      subtitle="控制关注异动与 LP / 市场脉动综合评分参数"
      width={620}
      footer={
        <>
          <RhineButton onClick={() => setParams(DEFAULT_SCORE_PARAMS)}>恢复默认</RhineButton>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton variant="primary" disabled={saving} onClick={() => void handleSave()}>
            {saving ? "保存中..." : "保存参数"}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        <div className="grid grid-cols-3 gap-2.5">
          <RhineInput
            label="价差权重"
            type="number"
            step="0.05"
            min={0}
            max={1}
            value={params.spread_weight}
            onChange={(e) => setParams((p) => ({ ...p, spread_weight: Number(e.target.value) || 0 }))}
          />
          <RhineInput
            label="成交量权重"
            type="number"
            step="0.05"
            min={0}
            max={1}
            value={params.volume_weight}
            onChange={(e) => setParams((p) => ({ ...p, volume_weight: Number(e.target.value) || 0 }))}
          />
          <RhineInput
            label="波动率权重"
            type="number"
            step="0.05"
            min={0}
            max={1}
            value={params.volatility_weight}
            onChange={(e) => setParams((p) => ({ ...p, volatility_weight: Number(e.target.value) || 0 }))}
          />
        </div>
        <div className="text-[11px] text-[var(--text-secondary)]">
          当前权重合计：
          <b className={Math.abs(weightSum - 1) < 0.01 ? "text-[var(--accent-green)]" : "text-[var(--accent-yellow)]"}>
            {weightSum.toFixed(2)}
          </b>{" "}
          （建议总和为 1.00）
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pt-1 border-t border-[var(--border)]/60">
          <RhineInput
            label="最低日成交(M)"
            type="number"
            min={0}
            value={params.min_daily_isk_m}
            onChange={(e) => setParams((p) => ({ ...p, min_daily_isk_m: Number(e.target.value) || 0 }))}
          />
          <RhineInput
            label="最低净价差(%)"
            type="number"
            step="0.5"
            min={0}
            value={params.min_net_spread_pct}
            onChange={(e) => setParams((p) => ({ ...p, min_net_spread_pct: Number(e.target.value) || 0 }))}
          />
          <RhineInput
            label="LP 门槛(ISK)"
            type="number"
            step="100"
            min={0}
            value={params.min_lp_isk_per_lp}
            onChange={(e) => setParams((p) => ({ ...p, min_lp_isk_per_lp: Number(e.target.value) || 0 }))}
          />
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

export const DecomposeDialog: React.FC<{
  open: boolean;
  plan: SimplePlanRow | null;
  onOpenChange: (o: boolean) => void;
  onApplied: (summary: string) => void;
  onError: (msg: string) => void;
}> = ({ open, plan, onOpenChange, onApplied, onError }) => {
  const [loading, setLoading] = useState(false);
  const [applying, setApplying] = useState(false);
  const [groupNumber, setGroupNumber] = useState<number>(0);
  const [items, setItems] = useState<DecomposePreviewItem[]>([]);
  const [removedIds, setRemovedIds] = useState<Set<number>>(new Set());
  const [selectedRows, setSelectedRows] = useState<Set<number>>(new Set());

  useEffect(() => {
    if (!open || !plan?.id) return;
    setLoading(true);
    setRemovedIds(new Set());
    setSelectedRows(new Set());
    void apiSend<DecomposePreviewResp>("POST", `/api/industry/plans/${plan.id}/decompose/preview`, {})
      .then((res) => {
        setGroupNumber(Number(res.group_number ?? 0));
        setItems(Array.isArray(res.items) ? res.items : []);
      })
      .catch((err) => {
        setItems([]);
        onError(String(err));
      })
      .finally(() => setLoading(false));
  }, [open, plan, onError]);

  const visibleItems = useMemo(
    () => items.filter((it) => !removedIds.has(it.product_type_id)),
    [items, removedIds]
  );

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
    if (!plan?.id) return;
    setApplying(true);
    try {
      const res = await apiSend<DecomposeApplyResp>("POST", `/api/industry/plans/${plan.id}/decompose/apply`, {
        group_number: groupNumber > 0 ? groupNumber : undefined,
        removed_type_ids: Array.from(removedIds),
      });
      const summary = `拆解完成（组 #${res.group_number ?? groupNumber}）：新增 ${res.created ?? 0}，更新 ${res.updated ?? 0}，清理 ${res.deleted ?? 0}，移除改外购 ${res.removed ?? 0}`;
      onApplied(summary);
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
      title="母项拆解预览"
      subtitle={plan ? `#${plan.id} ${plan.product_name ?? ""}（组 #${groupNumber || "自动"}）` : undefined}
      width={780}
      footer={
        <div className="flex items-center justify-between w-full gap-2 flex-wrap">
          <div className="flex items-center gap-2">
            {removedIds.size > 0 && (
              <RhineButton size="compact" onClick={() => setRemovedIds(new Set())}>
                恢复已移除 ({removedIds.size})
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
              <RhineButton variant="primary" disabled={applying || !plan} onClick={() => void handleApply()}>
                {applying ? "拆解落库中..." : "确认拆解"}
              </RhineButton>
            )}
          </div>
        </div>
      }
    >
      <div className="space-y-3 text-[12px]">
        {loading ? (
          <div className="py-10 text-center text-[var(--text-secondary)]">正在递归解析蓝图依赖并估算子项利润...</div>
        ) : items.length === 0 ? (
          <div className="py-10 text-center text-[var(--text-secondary)] border border-dashed border-[var(--border)] rounded-[2px]">
            当前计划没有可内造拆解的制造/反应子组件。
          </div>
        ) : (
          <>
            <div className="flex items-center justify-between gap-2 text-[var(--text-secondary)] flex-wrap">
              <span>
                保留内造 <b className="text-[var(--text-bright)]">{visibleItems.length}</b> 项
                {removedIds.size > 0 && (
                  <> · 本轮移除改外购 <b className="text-[var(--accent-yellow)]">{removedIds.size}</b> 项</>
                )}
              </span>
              <span className="text-[11px]">点行内「移除」表示本轮不内造该组件、改外购</span>
            </div>
            <div className="max-h-72 overflow-auto border border-[var(--border)] rounded-[2px]">
              <table className="w-full text-left border-collapse text-[12px]">
                <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[var(--text-secondary)] border-b border-[var(--border)]">
                  <tr>
                    <th className="px-2 py-1.5 w-8">选</th>
                    <th className="px-2 py-1.5">组件</th>
                    <th className="px-2 py-1.5 text-right w-20">需求</th>
                    <th className="px-2 py-1.5 text-right w-20">流程 × 并行</th>
                    <th className="px-2 py-1.5 text-center w-16">ME/TE</th>
                    <th className="px-2 py-1.5 text-right w-24">预估利润</th>
                    <th className="px-2 py-1.5 text-center w-16">操作</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)]/40">
                  {visibleItems.map((it) => {
                    const tid = it.product_type_id;
                    const profit = it.profit;
                    return (
                      <tr key={tid} className="hover:bg-[var(--bg-hover)]/40">
                        <td className="px-2 py-1.5">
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
                        <td className="px-2 py-1.5 text-[var(--text-bright)]">
                          {it.name || `#${tid}`}
                          {it.sub_level ? (
                            <span className="ml-1.5 text-[10px] text-[var(--text-secondary)]">L{it.sub_level}</span>
                          ) : null}
                        </td>
                        <td className="px-2 py-1.5 text-right font-mono">{fmtNum(Number(it.demand ?? 0))}</td>
                        <td className="px-2 py-1.5 text-right font-mono">
                          {fmtNum(Number(it.runs ?? 1))} × {fmtNum(Number(it.parallels ?? 1))}
                        </td>
                        <td className="px-2 py-1.5 text-center font-mono text-[var(--text-secondary)]">
                          {it.me_level ?? 0}/{it.te_level ?? 0}
                        </td>
                        <td
                          className={`px-2 py-1.5 text-right font-mono ${
                            profit == null
                              ? "text-[var(--text-secondary)]"
                              : profit >= 0
                              ? "text-[var(--accent-green)]"
                              : "text-[var(--accent-red)]"
                          }`}
                        >
                          {profit == null ? "—" : fmtIsk(profit)}
                        </td>
                        <td className="px-2 py-1.5 text-center">
                          <RhineButton size="compact" onClick={() => removeTypes([tid])}>
                            移除
                          </RhineButton>
                        </td>
                      </tr>
                    );
                  })}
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
  demand: number;
  available: number;
  net_demand: number;
  current_parallels: number;
  current_runs: number;
  current_output: number;
  parallels: number;
  runs: number;
  output: number;
  locked: boolean;
  short: boolean;
  check: string;
  check_token: string;
}

interface MassParallelResp {
  ok?: boolean;
  mode?: "lines" | "days" | "duration";
  param?: number;
  any_short?: boolean;
  locked_ids?: number[];
  rows?: MassParallelRow[];
  updated?: number;
  skipped_locked?: number[];
}

export const MassParallelDialog: React.FC<{
  open: boolean;
  planIds: number[];
  onOpenChange: (o: boolean) => void;
  onApplied: (summary: string) => void;
  onError: (msg: string) => void;
}> = ({ open, planIds, onOpenChange, onApplied, onError }) => {
  const [mode, setMode] = useState<"lines" | "days">("lines");
  const [param, setParam] = useState<number>(10);
  const [rows, setRows] = useState<MassParallelRow[]>([]);
  const [hasPreview, setHasPreview] = useState(false);
  const [anyShort, setAnyShort] = useState(false);
  const [lockedIds, setLockedIds] = useState<number[]>([]);
  const [loading, setLoading] = useState(false);
  const [applying, setApplying] = useState(false);

  useEffect(() => {
    if (!open) return;
    setRows([]);
    setHasPreview(false);
    setAnyShort(false);
    setLockedIds([]);
  }, [open, planIds]);

  const handleModeChange = (next: "lines" | "days") => {
    setMode(next);
    setParam(10);
    setHasPreview(false);
  };

  const computePreview = async () => {
    setLoading(true);
    try {
      const res = await apiSend<MassParallelResp>("POST", "/api/industry/plans/mass-parallel/preview", {
        plan_ids: planIds,
        mode,
        param: Math.max(1, Math.min(mode === "lines" ? 1000 : 3650, Math.floor(param) || 1)),
      });
      setRows(Array.isArray(res.rows) ? res.rows : []);
      setAnyShort(Boolean(res.any_short));
      setLockedIds(Array.isArray(res.locked_ids) ? res.locked_ids : []);
      setHasPreview(true);
    } catch (err) {
      onError(String(err));
    } finally {
      setLoading(false);
    }
  };

  const handleApply = async () => {
    if (!hasPreview) return;
    setApplying(true);
    try {
      const res = await apiSend<MassParallelResp>("POST", "/api/industry/plans/mass-parallel/apply", {
        plan_ids: planIds,
        mode,
        param: Math.max(1, Math.min(mode === "lines" ? 1000 : 3650, Math.floor(param) || 1)),
      });
      const skipped = Array.isArray(res.skipped_locked) ? res.skipped_locked.length : 0;
      const msg = skipped > 0
        ? `已更新 ${res.updated ?? 0} 条子项并行与流程（跳过 ${skipped} 条在产锁定行）`
        : `已更新 ${res.updated ?? 0} 条子项并行与流程`;
      onApplied(msg);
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
      title="子项大规模产线并行"
      subtitle={`关联 ${planIds.length} 条选定母计划 · 支持按产线数或工期反推`}
      width={860}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton
            variant="primary"
            disabled={applying || !hasPreview || rows.length === 0}
            onClick={() => void handleApply()}
          >
            {applying ? "应用中..." : "确认应用"}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        <div className="flex items-center gap-3 flex-wrap">
          <label className="flex items-center gap-1.5">
            <span className="text-[var(--text-secondary)]">模式：</span>
            <select
              value={mode}
              onChange={(e) => handleModeChange(e.target.value as "lines" | "days")}
              className="h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
            >
              <option value="lines">按可用产线数分配</option>
              <option value="days">按目标工期天数反推</option>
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
              setHasPreview(false);
            }}
            className="w-24"
          />
          <span className="text-[var(--text-secondary)]">{mode === "lines" ? "条产线" : "天"}</span>
          <RhineButton variant="primary" disabled={loading} onClick={() => void computePreview()}>
            {loading ? "计算中..." : "计算预览"}
          </RhineButton>
          {lockedIds.length > 0 && (
            <RhineBadge tone="yellow">在产锁定 {lockedIds.length} 行</RhineBadge>
          )}
        </div>

        {anyShort && (
          <div className="px-2.5 py-1.5 bg-[var(--accent-yellow)]/10 border border-[var(--accent-yellow)]/40 rounded-[2px] text-[11px] text-[var(--accent-yellow)]">
            部分子项调整后仍不满足母项需求，请在确认应用前核实。
          </div>
        )}

        {!hasPreview ? (
          <div className="py-12 text-center text-[var(--text-secondary)] border border-dashed border-[var(--border)] rounded-[2px]">
            选好模式与参数后点「计算预览」查看并行与流程变更对比
          </div>
        ) : rows.length === 0 ? (
          <div className="py-10 text-center text-[var(--text-secondary)] border border-dashed border-[var(--border)] rounded-[2px]">
            当前选定计划没有关联的可拆解子项
          </div>
        ) : (
          <div className="max-h-72 overflow-auto border border-[var(--border)] rounded-[2px]">
            <table className="w-full text-left border-collapse text-[11px]">
              <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[var(--text-secondary)] border-b border-[var(--border)]">
                <tr>
                  <th className="px-2 py-1.5">子项</th>
                  <th className="px-2 py-1.5 text-right">净缺口</th>
                  <th className="px-2 py-1.5 text-right">并行 原→新</th>
                  <th className="px-2 py-1.5 text-right">流程 原→新</th>
                  <th className="px-2 py-1.5 text-right">产出 原→新</th>
                  <th className="px-2 py-1.5">校核 / 状态</th>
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
                        {r.name}
                        {r.locked && <RhineBadge tone="yellow" className="ml-1.5">在产只读</RhineBadge>}
                      </td>
                      <td className="px-2 py-1.5 text-right font-mono">{fmtNum(r.net_demand)}</td>
                      <td className="px-2 py-1.5 text-right font-mono">
                        <span className="text-[var(--text-secondary)]">{r.current_parallels}</span>
                        {" → "}
                        <span className={r.locked ? "text-[var(--text-secondary)]" : "text-[var(--primary)] font-semibold"}>
                          {r.parallels}
                        </span>
                      </td>
                      <td className="px-2 py-1.5 text-right font-mono">
                        <span className="text-[var(--text-secondary)]">{r.current_runs}</span>
                        {" → "}
                        <span className={r.locked ? "text-[var(--text-secondary)]" : "text-[var(--text-bright)]"}>
                          {r.runs}
                        </span>
                      </td>
                      <td className="px-2 py-1.5 text-right font-mono">
                        <span className="text-[var(--text-secondary)]">{fmtNum(r.current_output)}</span>
                        {" → "}
                        <span>{fmtNum(r.output)}</span>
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
