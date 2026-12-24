/**
 * 估价页 EstimatePage：剪贴板批量解析、精炼估值、双击数量列内联编辑、选机库与价格基准一键入库与复制汇总。
 */

import React, { useEffect, useMemo, useRef, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { copyToClipboard, readFromClipboard } from "../../lib/desktop";
import { TRADE_HUBS } from "../../theme/tokens";
import { RhineBadge, RhineButton, RhineCard, RhineInput } from "../../components/ui/RhineControls";
import { RhineDataTable } from "../../components/table/RhineDataTable";
import { useShellStore } from "../../stores/useShellStore";

interface EstimateRow {
  type_id: number;
  name: string;
  en_name: string;
  qty: number;
  volume: number;
  sell_unit: number;
  buy_unit: number;
  avg_unit: number;
  sell_total: number;
  buy_total: number;
  avg_total: number;
  refine_value?: number;
}

interface HangarOption {
  id: number;
  name: string;
}

const REFINE_PRESETS = [
  { label: "NPC 空间站 (50%)", rate: 0.5 },
  { label: "高安建筑 (54%)", rate: 0.54 },
  { label: "低安建筑 (60%)", rate: 0.6 },
  { label: "00/虫洞建筑 (70%)", rate: 0.7 },
  { label: "满技泰塔拉 (89.3%)", rate: 0.893 },
  { label: "不计精炼 (0%)", rate: 0 },
];

function calcTotals(rows: EstimateRow[]) {
  return {
    volume: Math.round(rows.reduce((s, r) => s + r.volume, 0) * 100) / 100,
    sell: rows.reduce((s, r) => s + r.sell_total, 0),
    buy: rows.reduce((s, r) => s + r.buy_total, 0),
    avg: rows.reduce((s, r) => s + r.avg_total, 0),
    refine: rows.reduce((s, r) => s + Number(r.refine_value ?? 0), 0),
  };
}

export const EstimatePage: React.FC = () => {
  const pushToast = useShellStore((s) => s.pushToast);
  const cfgEventTick = useShellStore(
    (s) => (s.eventVersion.hangar_config_changed || 0) + (s.eventVersion.char_config_changed || 0)
  );
  const pricesTick = useShellStore((s) => s.eventVersion.prices_updated || 0);
  const prevCfgTick = useRef(cfgEventTick);
  const prevPricesTick = useRef(pricesTick);

  const [region, setRegion] = useState("Jita");
  const [discount, setDiscount] = useState(1.0);
  const [refineRate, setRefineRate] = useState(0.54);
  const [rawText, setRawText] = useState("");
  const [rows, setRows] = useState<EstimateRow[]>([]);
  const [unmatched, setUnmatched] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);

  const [editingTypeId, setEditingTypeId] = useState<number | null>(null);
  const [editingQty, setEditingQty] = useState("");
  const [hangars, setHangars] = useState<HangarOption[]>([]);
  const [targetHangarId, setTargetHangarId] = useState<number>(0);
  const [priceBasis, setPriceBasis] = useState<"sell" | "buy" | "avg">("sell");
  const [addingToHangar, setAddingToHangar] = useState(false);

  const loadHangars = () => {
    void apiGet<{ items?: HangarOption[] }>("/api/inventory/hangars")
      .then((res) => {
        const list = res.items || [];
        setHangars(list);
        setTargetHangarId((cur) => (list.some((h) => h.id === cur) ? cur : list[0]?.id ?? 0));
      })
      .catch(() => {});
  };

  useEffect(() => {
    loadHangars();
  }, []);

  useEffect(() => {
    if (prevCfgTick.current === cfgEventTick) return;
    prevCfgTick.current = cfgEventTick;
    loadHangars();
  }, [cfgEventTick]);

  useEffect(() => {
    if (prevPricesTick.current === pricesTick) return;
    prevPricesTick.current = pricesTick;
    if (!rawText.trim() || rows.length === 0) return;
    void apiSend<{ items: EstimateRow[]; unmatched: string[] }>("POST", "/api/estimate/parse", {
      text: rawText,
      region,
      discount,
      refine_rate: refineRate,
    })
      .then((res) => {
        setRows(res.items || []);
        setUnmatched(res.unmatched || []);
      })
      .catch(() => {});
  }, [pricesTick]);

  const totals = useMemo(() => calcTotals(rows), [rows]);

  const runEstimate = async (text: string) => {
    setLoading(true);
    try {
      const res = await apiSend<{
        items: EstimateRow[];
        unmatched: string[];
      }>("POST", "/api/estimate/parse", { text, region, discount, refine_rate: refineRate });
      setRows(res.items || []);
      setUnmatched(res.unmatched || []);
      pushToast("估价完成", `已识别 ${res.items.length} 项物品`, "success");
    } catch (err) {
      pushToast("估价失败", String(err), "error");
    } finally {
      setLoading(false);
    }
  };

  const scaleRowQty = (typeId: number, nextQty: number) => {
    const safeQty = Math.max(1, Math.floor(nextQty));
    setRows((prev) =>
      prev.map((r) => {
        if (r.type_id !== typeId) return r;
        const ratio = r.qty > 0 ? safeQty / r.qty : 1;
        const unitVol = r.qty > 0 ? r.volume / r.qty : 0;
        return {
          ...r,
          qty: safeQty,
          volume: Math.round(unitVol * safeQty * 100) / 100,
          sell_total: r.sell_unit * safeQty,
          buy_total: r.buy_unit * safeQty,
          avg_total: r.avg_unit * safeQty,
          refine_value: Math.round(Number(r.refine_value ?? 0) * ratio * 100) / 100,
        };
      })
    );
  };

  const commitQtyEdit = (typeId: number) => {
    const nextQty = Math.max(1, Number(editingQty) || 1);
    scaleRowQty(typeId, nextQty);
    setEditingTypeId(null);
  };

  const doubleAllQty = () => {
    if (rows.length === 0) return;
    setRows((prev) =>
      prev.map((r) => ({
        ...r,
        qty: r.qty * 2,
        volume: Math.round(r.volume * 2 * 100) / 100,
        sell_total: r.sell_total * 2,
        buy_total: r.buy_total * 2,
        avg_total: r.avg_total * 2,
        refine_value: Math.round(Number(r.refine_value ?? 0) * 2 * 100) / 100,
      }))
    );
    pushToast("数量已翻倍", `共更新 ${rows.length} 项物品`, "info");
  };

  const handleAddToHangar = async () => {
    if (!targetHangarId) {
      pushToast("未选择机库", "请先选择目标机库", "warning");
      return;
    }
    if (!rows.length) {
      pushToast("无可入库物品", "请先执行估价", "warning");
      return;
    }
    setAddingToHangar(true);
    try {
      const res = await apiSend<{ added: number }>("POST", "/api/estimate/add-to-hangar", {
        hangar_id: targetHangarId,
        price_basis: priceBasis,
        items: rows,
      });
      const hName = hangars.find((h) => h.id === targetHangarId)?.name ?? String(targetHangarId);
      pushToast("入库成功", `已写入 ${res.added} 项至「${hName}」`, "success");
    } catch (err) {
      pushToast("入库失败", String(err), "error");
    } finally {
      setAddingToHangar(false);
    }
  };

  const columns = useMemo<ColumnDef<EstimateRow, unknown>[]>(
    () => [
      { header: "物品名称", accessorKey: "name", size: 200 },
      { header: "Type ID", accessorKey: "type_id", size: 75 },
      {
        header: "数量 (双击改)",
        accessorKey: "qty",
        size: 100,
        cell: (c) => {
          const row = c.row.original;
          if (editingTypeId === row.type_id) {
            return (
              <input
                type="number"
                min={1}
                autoFocus
                value={editingQty}
                onChange={(e) => setEditingQty(e.target.value)}
                onBlur={() => commitQtyEdit(row.type_id)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") commitQtyEdit(row.type_id);
                  if (e.key === "Escape") setEditingTypeId(null);
                }}
                onClick={(e) => e.stopPropagation()}
                className="w-20 bg-[var(--bg-dark)] border border-[var(--primary)] rounded-[2px] px-1 text-[12px] tabular-nums outline-none"
              />
            );
          }
          return (
            <span
              className="inline-block w-full cursor-text hover:text-[var(--primary)]"
              onDoubleClick={(e) => {
                e.stopPropagation();
                setEditingTypeId(row.type_id);
                setEditingQty(String(row.qty));
              }}
              title="双击编辑数量"
            >
              {fmtNum(row.qty)}
            </span>
          );
        },
      },
      { header: "体积 (m³)", accessorKey: "volume", size: 90, cell: (c) => fmtNum(c.getValue() as number, 2) },
      { header: "卖单价", accessorKey: "sell_unit", size: 105, cell: (c) => fmtIsk(c.getValue() as number, 2) },
      { header: "买单价", accessorKey: "buy_unit", size: 105, cell: (c) => fmtIsk(c.getValue() as number, 2) },
      { header: "卖价小计", accessorKey: "sell_total", size: 120, cell: (c) => fmtIsk(c.getValue() as number) },
      { header: "买价小计", accessorKey: "buy_total", size: 120, cell: (c) => fmtIsk(c.getValue() as number) },
      { header: "精炼价值", accessorKey: "refine_value", size: 115, cell: (c) => fmtIsk(c.getValue() as number) },
    ],
    [editingTypeId, editingQty]
  );

  const copySummary = () => {
    const text = `估价汇总 (${region}, 折扣 ${discount}, 精炼 ${(refineRate * 100).toFixed(1)}%) | 项数: ${rows.length} | 总体积: ${fmtNum(totals.volume, 2)} m³ | 卖价: ${fmtIsk(totals.sell)} ISK | 买价: ${fmtIsk(totals.buy)} ISK | 均价: ${fmtIsk(totals.avg)} ISK | 精炼: ${fmtIsk(totals.refine)} ISK`;
    void copyToClipboard(text);
    pushToast("已复制汇总", "估价汇总文本已写入剪贴板", "success");
  };

  return (
    <div className="flex flex-col w-full h-full p-3 gap-3 min-h-0">
      <div className="flex items-center gap-2 flex-wrap shrink-0">
        <select
          value={region}
          onChange={(e) => setRegion(e.target.value)}
          className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]"
        >
          {TRADE_HUBS.map((h) => (
            <option key={h.name} value={h.name}>{h.label}</option>
          ))}
        </select>
        <RhineInput
          label="折扣系数"
          type="number"
          step={0.01}
          min={0.01}
          max={10}
          value={discount}
          onChange={(e) => setDiscount(Number(e.target.value))}
          className="w-20"
        />
        <select
          value={String(refineRate)}
          onChange={(e) => setRefineRate(Number(e.target.value))}
          className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]"
        >
          {REFINE_PRESETS.map((p) => (
            <option key={p.label} value={String(p.rate)}>
              {p.label}
            </option>
          ))}
        </select>
        <RhineButton
          variant="primary"
          disabled={loading}
          onClick={async () => {
            const clip = (await readFromClipboard()) || rawText;
            setRawText(clip);
            await runEstimate(clip);
          }}
        >
          {loading ? "计算中..." : "从剪贴板估价"}
        </RhineButton>
        <RhineButton onClick={() => void runEstimate(rawText)}>重新计算</RhineButton>
        <RhineButton disabled={rows.length === 0} onClick={doubleAllQty}>
          数量翻倍
        </RhineButton>
        <RhineButton
          variant="danger"
          onClick={() => {
            setRows([]);
            setUnmatched([]);
            setRawText("");
          }}
        >
          清空
        </RhineButton>
        {unmatched.length > 0 && <RhineBadge tone="yellow">未识别 {unmatched.length} 行</RhineBadge>}
      </div>

      <textarea
        value={rawText}
        onChange={(e) => setRawText(e.target.value)}
        placeholder="在此粘贴 EVE 游戏物品清单（支持 Tab / 多空格分隔，例如：Tritanium 10000）..."
        className="h-24 shrink-0 w-full bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] p-2 text-[12px] outline-none focus:border-[var(--primary)] selectable resize-none"
      />

      <RhineCard title={`估价明细 (${rows.length})`} className="flex-1 min-h-0">
        <RhineDataTable
          data={rows}
          columns={columns}
          persistKey="estimate_table_v2"
          emptyText="粘贴清单并点击「从剪贴板估价」或「重新计算」"
          onRowDoubleClick={(row) => {
            setEditingTypeId(row.type_id);
            setEditingQty(String(row.qty));
          }}
          getContextMenu={(row) => [
            { label: "编辑数量", onClick: () => { setEditingTypeId(row.type_id); setEditingQty(String(row.qty)); } },
            { label: "数量翻倍 (×2)", onClick: () => scaleRowQty(row.type_id, row.qty * 2) },
            {
              label: "复制单行明细",
              onClick: () => {
                const line = `${row.name}\t${row.qty}\t卖:${Math.round(row.sell_total)}\t买:${Math.round(row.buy_total)}\t精炼:${Math.round(Number(row.refine_value ?? 0))}`;
                void copyToClipboard(line);
                pushToast("已复制单行", row.name, "success");
              },
            },
            { label: "复制物品名称", onClick: () => void copyToClipboard(row.name) },
            { label: "复制 Type ID", onClick: () => void copyToClipboard(String(row.type_id)) },
            { separator: true, label: "" },
            {
              label: "删除此行",
              danger: true,
              onClick: () => setRows((prev) => prev.filter((r) => r.type_id !== row.type_id)),
            },
          ]}
        />
      </RhineCard>

      <div className="shrink-0 p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] flex items-center justify-between gap-4 flex-wrap rhine-frame">
        <div className="flex items-center gap-5 text-[13px] tabular-nums flex-wrap">
          <div>
            <span className="text-[11px] text-[var(--text-secondary)] mr-1.5">总体积</span>
            <b>{fmtNum(totals.volume, 2)} m³</b>
          </div>
          <div>
            <span className="text-[11px] text-[var(--text-secondary)] mr-1.5">卖价合计</span>
            <b className="text-[var(--accent-green)]">{fmtIsk(totals.sell)} ISK</b>
          </div>
          <div>
            <span className="text-[11px] text-[var(--text-secondary)] mr-1.5">买价合计</span>
            <b className="text-[var(--accent-yellow)]">{fmtIsk(totals.buy)} ISK</b>
          </div>
          <div>
            <span className="text-[11px] text-[var(--text-secondary)] mr-1.5">均价合计</span>
            <b className="text-[var(--accent-cyan)]">{fmtIsk(totals.avg)} ISK</b>
          </div>
          <div>
            <span className="text-[11px] text-[var(--text-secondary)] mr-1.5">精炼合计</span>
            <b className="text-[var(--primary)]">{fmtIsk(totals.refine)} ISK</b>
          </div>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          <select
            value={targetHangarId}
            onChange={(e) => setTargetHangarId(Number(e.target.value))}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]"
          >
            {hangars.map((h) => (
              <option key={h.id} value={h.id}>入库：{h.name}</option>
            ))}
          </select>
          <select
            value={priceBasis}
            onChange={(e) => setPriceBasis(e.target.value as "sell" | "buy" | "avg")}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]"
          >
            <option value="sell">按卖价记账</option>
            <option value="buy">按买价记账</option>
            <option value="avg">按均价记账</option>
          </select>
          <RhineButton size="compact" variant="primary" disabled={addingToHangar || rows.length === 0} onClick={() => void handleAddToHangar()}>
            {addingToHangar ? "入库中..." : "一键入库"}
          </RhineButton>
          <RhineButton size="compact" onClick={copySummary}>复制汇总</RhineButton>
          <RhineButton size="compact" onClick={() => { void copyToClipboard(String(Math.round(totals.sell))); pushToast("已复制", "卖价合计已写入剪贴板", "success"); }}>
            复制卖价
          </RhineButton>
          <RhineButton size="compact" onClick={() => { void copyToClipboard(String(Math.round(totals.buy))); pushToast("已复制", "买价合计已写入剪贴板", "success"); }}>
            复制买价
          </RhineButton>
        </div>
      </div>
    </div>
  );
};
