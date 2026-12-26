/**
 * 批量设置库存单位成本价的弹窗。
 */

import React, { useEffect, useState } from "react";
import { apiGet, apiSend, fmtIsk } from "../../../lib/api";
import { TRADE_HUBS } from "../../../theme/tokens";
import { RhineDialog } from "../../ui/RhineDialog";
import { RhineButton, RhineInput } from "../../ui/RhineControls";
import { useShellStore } from "../../../stores/useShellStore";

interface BatchCostPriceDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  items: { id: number; type_id?: number; name: string; cost_price: number }[];
  onUpdated: () => void;
}

export const BatchCostPriceDialog: React.FC<BatchCostPriceDialogProps> = ({
  open,
  onOpenChange,
  items,
  onUpdated,
}) => {
  const pushToast = useShellStore((s) => s.pushToast);
  const [mode, setMode] = useState<"market" | "manual">("market");
  const [hub, setHub] = useState<string>("Jita");
  const [priceType, setPriceType] = useState<"sell" | "buy" | "avg">("sell");
  const [multiplier, setMultiplier] = useState<number>(1.0);
  const [costValue, setCostValue] = useState("0");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open) return;
    setError("");
    setMode("market");
    setCostValue(items.length === 1 ? String(items[0].cost_price ?? 0) : "0");
    void apiGet<{ price_settings?: { mat_hub?: string; mat_mult?: number } }>("/api/system/settings")
      .then((res) => {
        const ps = res.price_settings;
        if (ps?.mat_hub) setHub(ps.mat_hub);
        if (typeof ps?.mat_mult === "number" && ps.mat_mult > 0) setMultiplier(ps.mat_mult);
      })
      .catch(() => {});
  }, [open, items]);

  const handleSave = async () => {
    setError("");
    const itemIds = items.map((i) => i.id);
    if (!itemIds.length) return;

    if (mode === "manual") {
      const cost = Number(costValue);
      if (Number.isNaN(cost) || cost < 0) {
        setError("请输入不小于 0 的成本价");
        return;
      }
      setSaving(true);
      try {
        const res = await apiSend<{ updated?: number }>("POST", "/api/inventory/items/batch-cost", {
          mode: "manual",
          item_ids: itemIds,
          cost_price: cost,
        });
        pushToast("批量更新成功", `已更新 ${res.updated ?? itemIds.length} 项成本价为 ${fmtIsk(cost, 2)} ISK`, "success");
        onUpdated();
        onOpenChange(false);
      } catch (err) {
        setError(`更新失败：${String(err)}`);
      } finally {
        setSaving(false);
      }
      return;
    }

    setSaving(true);
    try {
      const res = await apiSend<{ updated?: number; skipped?: number | string[]; skipped_names?: string[] }>(
        "POST",
        "/api/inventory/items/batch-cost",
        {
          mode: "market",
          item_ids: itemIds,
          hub,
          price_type: priceType,
          multiplier,
        }
      );
      const skipped = Array.isArray(res.skipped_names)
        ? res.skipped_names
        : Array.isArray(res.skipped)
        ? res.skipped
        : [];
      const skipCount = skipped.length > 0 ? skipped.length : typeof res.skipped === "number" ? res.skipped : 0;
      const skipMsg =
        skipCount > 0
          ? `；${skipCount} 项无市场价未更新${skipped.length > 0 ? `（${skipped.slice(0, 3).join("、")}）` : ""}`
          : "";
      pushToast(
        "已按市价批量定价",
        `已更新 ${res.updated ?? itemIds.length} 项（${hub} ${priceType} ×${multiplier.toFixed(2)}）${skipMsg}`,
        "success"
      );
      onUpdated();
      onOpenChange(false);
    } catch (err) {
      setError(`按市场价批量更新失败：${String(err)}`);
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
      width={500}
      error={error}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton variant="primary" disabled={saving || items.length === 0} onClick={() => void handleSave()}>
            {saving ? "保存中..." : "确定"}
          </RhineButton>
        </>
      }
    >
      <div className="flex flex-col gap-3" style={{ fontSize: "var(--fs-base)" }}>
        <div className="inline-flex border border-[var(--border)] rounded-[2px] overflow-hidden w-fit">
          <button
            type="button"
            onClick={() => setMode("market")}
            className={`px-3 py-1 cursor-pointer ${
              mode === "market"
                ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-medium"
                : "bg-[var(--bg-surface-light)] text-[var(--text-secondary)]"
            }`}
          >
            按市场价批量定价
          </button>
          <button
            type="button"
            onClick={() => setMode("manual")}
            className={`px-3 py-1 cursor-pointer ${
              mode === "manual"
                ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-medium"
                : "bg-[var(--bg-surface-light)] text-[var(--text-secondary)]"
            }`}
          >
            手动统一设价
          </button>
        </div>

        <div className="max-h-28 overflow-auto border border-[var(--border)] rounded-[2px] p-2 bg-[var(--bg-surface)]" style={{ fontSize: "var(--fs-sm)" }}>
          {items.slice(0, 20).map((it) => (
            <div key={it.id} className="flex justify-between py-0.5">
              <span className="truncate">{it.name}</span>
              <span className="text-[var(--text-secondary)] tabular-nums ml-2">原：{fmtIsk(it.cost_price, 2)}</span>
            </div>
          ))}
          {items.length > 20 && <div className="text-[var(--text-secondary)] mt-1">...共 {items.length} 项</div>}
        </div>

        {mode === "market" ? (
          <div className="space-y-2.5">
            <div className="flex items-center gap-2 flex-wrap">
              <span className="text-[var(--text-secondary)] w-20 shrink-0">贸易中心</span>
              <select
                value={hub}
                onChange={(e) => setHub(e.target.value)}
                className="flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
              >
                {TRADE_HUBS.map((h) => (
                  <option key={h.name} value={h.name}>
                    {h.label}
                  </option>
                ))}
              </select>
            </div>
            <div className="flex items-center gap-2 flex-wrap">
              <span className="text-[var(--text-secondary)] w-20 shrink-0">价格来源</span>
              <select
                value={priceType}
                onChange={(e) => setPriceType(e.target.value as "sell" | "buy" | "avg")}
                className="flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
              >
                <option value="sell">卖单价 (Sell)</option>
                <option value="buy">买单价 (Buy)</option>
                <option value="avg">均价 (Avg)</option>
              </select>
            </div>
            <div className="flex items-center gap-2">
              <span className="text-[var(--text-secondary)] w-20 shrink-0">材料倍率</span>
              <RhineInput
                type="number"
                min={0.1}
                max={10}
                step={0.05}
                value={multiplier}
                onChange={(e) => setMultiplier(Math.min(10, Math.max(0.1, Number(e.target.value) || 1.0)))}
                className="w-32 text-right tabular-nums"
              />
              <span className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                × 市场价
              </span>
            </div>
            <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
              材料倍率与工业规划页共用同一设置，确定后同步写回。
            </div>
          </div>
        ) : (
          <RhineInput
            label="统一成本价 (ISK)"
            type="number"
            min={0}
            step={0.01}
            value={costValue}
            onChange={(e) => setCostValue(e.target.value)}
            className="w-44 text-right tabular-nums"
          />
        )}
      </div>
    </RhineDialog>
  );
};
