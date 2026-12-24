/**
 * 仓库管理域对话框集合：剪贴板导入审查、批量修改成本价、蓝图规划录入。
 */

import React, { useEffect, useState } from "react";
import { apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { readFromClipboard } from "../../lib/desktop";
import { TRADE_HUBS } from "../../theme/tokens";
import { RhineDialog } from "../ui/RhineDialog";
import { RhineBadge, RhineButton, RhineInput } from "../ui/RhineControls";
import { useShellStore } from "../../stores/useShellStore";

export interface HangarOption {
  id: number;
  name: string;
}

interface PreviewRow {
  type_id: number;
  name: string;
  en_name: string;
  import_qty: number;
  old_qty: number;
  new_qty: number;
  delta: number;
  cost_price: number;
  action: "new" | "update" | "same";
  checked: boolean;
}

interface ImportReviewDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  hangars: HangarOption[];
  defaultHangarId: number | null;
  onApplied: () => void;
}

export const ImportReviewDialog: React.FC<ImportReviewDialogProps> = ({
  open,
  onOpenChange,
  hangars,
  defaultHangarId,
  onApplied,
}) => {
  const pushToast = useShellStore((s) => s.pushToast);
  const [hangarId, setHangarId] = useState<number>(defaultHangarId ?? hangars[0]?.id ?? 0);
  const [mode, setMode] = useState<"add" | "overwrite">("add");
  const [region, setRegion] = useState("Jita");
  const [rawText, setRawText] = useState("");
  const [rows, setRows] = useState<PreviewRow[]>([]);
  const [unmatched, setUnmatched] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);
  const [applying, setApplying] = useState(false);

  useEffect(() => {
    if (open) {
      setHangarId(defaultHangarId ?? hangars[0]?.id ?? 0);
    }
  }, [open, defaultHangarId, hangars]);

  const runPreview = async (textOverride?: string, modeOverride?: "add" | "overwrite") => {
    const text = textOverride ?? rawText;
    const activeMode = modeOverride ?? mode;
    if (!text.trim()) {
      setRows([]);
      setUnmatched([]);
      return;
    }
    setLoading(true);
    try {
      const res = await apiSend<{ items: PreviewRow[]; unmatched: string[] }>(
        "POST",
        "/api/inventory/items/import-preview",
        { hangar_id: hangarId, text, mode: activeMode, region }
      );
      setRows(res.items || []);
      setUnmatched(res.unmatched || []);
    } catch (err) {
      pushToast("导入预览失败", String(err), "error");
    } finally {
      setLoading(false);
    }
  };

  const applyImport = async () => {
    if (!hangarId) {
      pushToast("未选择机库", "请先选择目标机库", "warning");
      return;
    }
    const selected = rows.filter((r) => r.checked);
    if (!selected.length) {
      pushToast("未勾选条目", "请至少勾选一项要导入的物品", "warning");
      return;
    }
    setApplying(true);
    try {
      const res = await apiSend<{ applied: number }>("POST", "/api/inventory/items/import-apply", {
        hangar_id: hangarId,
        mode,
        items: selected,
      });
      pushToast("导入完成", `已写入 ${res.applied} 项物品（${mode === "overwrite" ? "全量覆盖" : "增量累加"}）`, "success");
      onApplied();
      onOpenChange(false);
    } catch (err) {
      pushToast("导入落库失败", String(err), "error");
    } finally {
      setApplying(false);
    }
  };

  const allChecked = rows.length > 0 && rows.every((r) => r.checked);

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title="剪贴板库存导入审查"
      subtitle="支持增量累加 / 全量覆盖两种模式"
      width={860}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton variant="primary" disabled={applying || !rows.some((r) => r.checked)} onClick={() => void applyImport()}>
            {applying ? "写入中..." : `确认导入 (${rows.filter((r) => r.checked).length})`}
          </RhineButton>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <div className="flex items-center gap-2 flex-wrap">
          <select
            value={hangarId}
            onChange={(e) => setHangarId(Number(e.target.value))}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]"
          >
            {hangars.map((h) => (
              <option key={h.id} value={h.id}>机库：{h.name}</option>
            ))}
          </select>
          <div className="inline-flex border border-[var(--border)] rounded-[2px] overflow-hidden">
            <button
              type="button"
              onClick={() => {
                setMode("add");
                if (rawText.trim()) void runPreview(rawText, "add");
              }}
              className={`px-2.5 py-1 text-[12px] cursor-pointer ${
                mode === "add" ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-medium" : "bg-[var(--bg-surface-light)] text-[var(--text-secondary)]"
              }`}
            >
              增量累加
            </button>
            <button
              type="button"
              onClick={() => {
                setMode("overwrite");
                if (rawText.trim()) void runPreview(rawText, "overwrite");
              }}
              className={`px-2.5 py-1 text-[12px] cursor-pointer ${
                mode === "overwrite" ? "bg-[var(--accent-yellow)] text-[#0d1015] font-medium" : "bg-[var(--bg-surface-light)] text-[var(--text-secondary)]"
              }`}
            >
              全量覆盖
            </button>
          </div>
          <select
            value={region}
            onChange={(e) => setRegion(e.target.value)}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]"
          >
            {TRADE_HUBS.map((h) => (
              <option key={h.name} value={h.name}>参考价：{h.label}</option>
            ))}
          </select>
          <RhineButton
            size="compact"
            onClick={async () => {
              const clip = (await readFromClipboard()) || rawText;
              setRawText(clip);
              await runPreview(clip);
            }}
          >
            读取剪贴板并预览
          </RhineButton>
          <RhineButton size="compact" variant="primary" disabled={loading} onClick={() => void runPreview()}>
            {loading ? "解析中..." : "刷新预览"}
          </RhineButton>
          {unmatched.length > 0 && <RhineBadge tone="yellow">未识别 {unmatched.length} 项</RhineBadge>}
        </div>

        <textarea
          value={rawText}
          onChange={(e) => setRawText(e.target.value)}
          placeholder="粘贴物品清单（例如：三钛合金 10000 或 Tritanium\t10000）..."
          className="h-24 w-full bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] p-2 text-[12px] outline-none focus:border-[var(--primary)] resize-none selectable"
        />

        <div className="border border-[var(--border)] rounded-[2px] max-h-72 overflow-auto">
          <table className="w-full text-[12px] border-collapse">
            <thead className="sticky top-0 bg-[var(--bg-surface-light)] border-b border-[var(--border)] text-[var(--text-secondary)]">
              <tr>
                <th className="p-1.5 w-8 text-center">
                  <input
                    type="checkbox"
                    checked={allChecked}
                    onChange={(e) => setRows((prev) => prev.map((r) => ({ ...r, checked: e.target.checked })))}
                  />
                </th>
                <th className="p-1.5 text-left">物品</th>
                <th className="p-1.5 text-right">原数量</th>
                <th className="p-1.5 text-right">导入值</th>
                <th className="p-1.5 text-right">结果数量</th>
                <th className="p-1.5 text-right">单位成本 (ISK)</th>
                <th className="p-1.5 text-center w-16">状态</th>
              </tr>
            </thead>
            <tbody>
              {rows.length === 0 ? (
                <tr>
                  <td colSpan={7} className="p-6 text-center text-[var(--text-secondary)]">
                    粘贴文本后点击「刷新预览」查看变更明细
                  </td>
                </tr>
              ) : (
                rows.map((r, idx) => (
                  <tr key={r.type_id} className="border-b border-[var(--border)]/40 hover:bg-[var(--bg-hover)]/40">
                    <td className="p-1.5 text-center">
                      <input
                        type="checkbox"
                        checked={r.checked}
                        onChange={(e) =>
                          setRows((prev) => prev.map((it, i) => (i === idx ? { ...it, checked: e.target.checked } : it)))
                        }
                      />
                    </td>
                    <td className="p-1.5">{r.name}</td>
                    <td className="p-1.5 text-right tabular-nums text-[var(--text-secondary)]">{fmtNum(r.old_qty)}</td>
                    <td className="p-1.5 text-right">
                      <input
                        type="number"
                        min={mode === "overwrite" ? 0 : 1}
                        value={r.import_qty}
                        onChange={(e) => {
                          const val = Math.max(mode === "overwrite" ? 0 : 1, Number(e.target.value) || 0);
                          setRows((prev) =>
                            prev.map((it, i) =>
                              i === idx
                                ? {
                                    ...it,
                                    import_qty: val,
                                    new_qty: mode === "overwrite" ? val : it.old_qty + val,
                                    delta: (mode === "overwrite" ? val : it.old_qty + val) - it.old_qty,
                                  }
                                : it
                            )
                          );
                        }}
                        className="w-24 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums"
                      />
                    </td>
                    <td className="p-1.5 text-right tabular-nums font-medium">{fmtNum(r.new_qty)}</td>
                    <td className="p-1.5 text-right">
                      <input
                        type="number"
                        min={0}
                        step={0.01}
                        value={r.cost_price}
                        onChange={(e) => {
                          const val = Math.max(0, Number(e.target.value) || 0);
                          setRows((prev) => prev.map((it, i) => (i === idx ? { ...it, cost_price: val } : it)));
                        }}
                        className="w-28 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums"
                      />
                    </td>
                    <td className="p-1.5 text-center">
                      <RhineBadge tone={r.action === "new" ? "green" : r.action === "update" ? "cyan" : "neutral"}>
                        {r.action === "new" ? "新增" : r.action === "update" ? "变更" : "不变"}
                      </RhineBadge>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
        {unmatched.length > 0 && (
          <div className="text-[11px] text-[var(--accent-yellow)]">
            未匹配行：{unmatched.slice(0, 8).join("、")}{unmatched.length > 8 ? ` 等 ${unmatched.length} 项` : ""}
          </div>
        )}
      </div>
    </RhineDialog>
  );
};

interface BatchCostPriceDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  items: { id: number; name: string; cost_price: number }[];
  onUpdated: () => void;
}

export const BatchCostPriceDialog: React.FC<BatchCostPriceDialogProps> = ({
  open,
  onOpenChange,
  items,
  onUpdated,
}) => {
  const pushToast = useShellStore((s) => s.pushToast);
  const [costValue, setCostValue] = useState("0");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (open) {
      setCostValue(items.length === 1 ? String(items[0].cost_price ?? 0) : "0");
    }
  }, [open, items]);

  const handleSave = async () => {
    const cost = Number(costValue);
    if (Number.isNaN(cost) || cost < 0) {
      pushToast("输入无效", "请输入不小于 0 的成本价", "warning");
      return;
    }
    setSaving(true);
    try {
      const res = await apiSend<{ updated: number }>("POST", "/api/inventory/items/batch-cost", {
        item_ids: items.map((i) => i.id),
        cost_price: cost,
      });
      pushToast("批量更新成功", `已更新 ${res.updated} 项成本价为 ${fmtIsk(cost, 2)} ISK`, "success");
      onUpdated();
      onOpenChange(false);
    } catch (err) {
      pushToast("更新失败", String(err), "error");
    } finally {
      setSaving(false);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title="批量修改单位成本价"
      subtitle={`已选 ${items.length} 条库存记录`}
      width={460}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton variant="primary" disabled={saving || items.length === 0} onClick={() => void handleSave()}>
            {saving ? "保存中..." : "应用成本价"}
          </RhineButton>
        </>
      }
    >
      <div className="flex flex-col gap-3 text-[12px]">
        <div className="text-[var(--text-secondary)]">
          将以下库存条目的单位成本价统一覆盖为指定数值（ISK）：
        </div>
        <div className="max-h-32 overflow-auto border border-[var(--border)] rounded-[2px] p-2 bg-[var(--bg-surface)] text-[11px]">
          {items.slice(0, 20).map((it) => (
            <div key={it.id} className="flex justify-between py-0.5">
              <span className="truncate">{it.name}</span>
              <span className="text-[var(--text-secondary)] tabular-nums ml-2">原：{fmtIsk(it.cost_price, 2)}</span>
            </div>
          ))}
          {items.length > 20 && <div className="text-[var(--text-secondary)] mt-1">...共 {items.length} 项</div>}
        </div>
        <RhineInput
          label="新成本价 (ISK)"
          type="number"
          min={0}
          step={0.01}
          value={costValue}
          onChange={(e) => setCostValue(e.target.value)}
          className="w-44"
        />
      </div>
    </RhineDialog>
  );
};

interface BlueprintPlanDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  blueprint: Record<string, unknown> | null;
  onCreated?: () => void;
}

export const BlueprintPlanDialog: React.FC<BlueprintPlanDialogProps> = ({
  open,
  onOpenChange,
  blueprint,
  onCreated,
}) => {
  const pushToast = useShellStore((s) => s.pushToast);
  const [activity, setActivity] = useState<"manufacturing" | "copying" | "invention" | "research_material" | "research_time">("copying");
  const [runs, setRuns] = useState(1);
  const [parallels, setParallels] = useState(1);
  const [targetMe, setTargetMe] = useState(10);
  const [targetTe, setTargetTe] = useState(20);
  const [notes, setNotes] = useState("");
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (open && blueprint) {
      setRuns(Math.max(1, Number(blueprint.runs ?? 1)));
      setTargetMe(Math.min(10, Number(blueprint.me_level ?? blueprint.me ?? 0) + 1));
      setTargetTe(Math.min(20, Number(blueprint.te_level ?? blueprint.te ?? 0) + 2));
      setNotes("");
    }
  }, [open, blueprint]);

  const submitPlan = async () => {
    if (!blueprint) return;
    setSubmitting(true);
    try {
      const bpTypeId = Number(blueprint.blueprint_type_id ?? blueprint.type_id ?? 0);
      await apiSend("POST", "/api/industry/plans", {
        product_type_id: bpTypeId,
        product_name: String(blueprint.name ?? ""),
        blueprint_type_id: bpTypeId,
        activity,
        runs: Math.max(1, runs),
        parallels: Math.max(1, parallels),
        me_level: activity === "research_material" ? targetMe : Number(blueprint.me_level ?? blueprint.me ?? 0),
        te_level: activity === "research_time" ? targetTe : Number(blueprint.te_level ?? blueprint.te ?? 0),
        hangar_id: Number(blueprint.hangar_id ?? 0) || undefined,
        mat_hangar_id: Number(blueprint.hangar_id ?? 0) || undefined,
        notes: notes.trim() || `来自蓝图库：${String(blueprint.name ?? bpTypeId)}`,
      });
      pushToast("已创建规划", `${String(blueprint.name ?? bpTypeId)} (${activity})`, "success");
      onCreated?.();
      onOpenChange(false);
    } catch (err) {
      pushToast("创建规划未完成", `后端接口暂不可用或参数不匹配：${String(err)}`, "warning");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title="蓝图规划录入"
      subtitle={blueprint ? String(blueprint.name ?? blueprint.blueprint_type_id ?? "") : ""}
      width={480}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton variant="primary" disabled={submitting || !blueprint} onClick={() => void submitPlan()}>
            {submitting ? "提交中..." : "加入工业规划"}
          </RhineButton>
        </>
      }
    >
      <div className="flex flex-col gap-3 text-[12px]">
        <div className="flex items-center gap-2">
          <span className="text-[var(--text-secondary)] w-20 shrink-0">活动类型</span>
          <select
            value={activity}
            onChange={(e) => setActivity(e.target.value as typeof activity)}
            className="flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
          >
            <option value="copying">蓝图拷贝 (Copying)</option>
            <option value="invention">蓝图发明 (Invention)</option>
            <option value="research_material">材料效率研究 (ME)</option>
            <option value="research_time">时间效率研究 (TE)</option>
            <option value="manufacturing">直接制造 (Manufacturing)</option>
          </select>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <RhineInput label="流程数 (Runs)" type="number" min={1} value={runs} onChange={(e) => setRuns(Math.max(1, Number(e.target.value) || 1))} />
          <RhineInput label="并行数" type="number" min={1} value={parallels} onChange={(e) => setParallels(Math.max(1, Number(e.target.value) || 1))} />
        </div>
        {(activity === "research_material" || activity === "research_time") && (
          <div className="grid grid-cols-2 gap-3">
            <RhineInput label="目标 ME" type="number" min={0} max={10} value={targetMe} onChange={(e) => setTargetMe(Math.min(10, Math.max(0, Number(e.target.value) || 0)))} />
            <RhineInput label="目标 TE" type="number" min={0} max={20} step={2} value={targetTe} onChange={(e) => setTargetTe(Math.min(20, Math.max(0, Number(e.target.value) || 0)))} />
          </div>
        )}
        <RhineInput label="备注" value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="可选备注信息..." className="flex-1" />
      </div>
    </RhineDialog>
  );
};
