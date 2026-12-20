/**
 * 估价页 EstimatePage：剪贴板批量解析、双击数量列内联编辑、选机库一键入库与复制汇总。
 */

import React, { useEffect, useMemo, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { copyToClipboard } from "../../lib/desktop";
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
}

interface HangarOption {
  id: number;
  name: string;
}

function calcTotals(rows: EstimateRow[]) {
  return {
    volume: Math.round(rows.reduce((s, r) => s + r.volume, 0) * 100) / 100,
    sell: rows.reduce((s, r) => s + r.sell_total, 0),
    buy: rows.reduce((s, r) => s + r.buy_total, 0),
    avg: rows.reduce((s, r) => s + r.avg_total, 0),
  };
}

export const EstimatePage: React.FC = () => {
  const pushToast = useShellStore((s) => s.pushToast);

  const [region, setRegion] = useState("Jita");
  const [discount, setDiscount] = useState(1.0);
  const [rawText, setRawText] = useState("");
  const [rows, setRows] = useState<EstimateRow[]>([]);
  const [unmatched, setUnmatched] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);

  const [editingTypeId, setEditingTypeId] = useState<number | null>(null);
  const [editingQty, setEditingQty] = useState("");
  const [hangars, setHangars] = useState<HangarOption[]>([]);
  const [targetHangarId, setTargetHangarId] = useState<number>(0);
  const [addingToHangar, setAddingToHangar] = useState(false);

  useEffect(() => {
    void apiGet<{ items?: HangarOption[] }>("/api/inventory/hangars")
      .then((res) => {
        const list = res.items || [];
        setHangars(list);
        if (list.length > 0) setTargetHangarId(list[0].id);
      })
      .catch(() => {});
  }, []);

  const totals = useMemo(() => calcTotals(rows), [rows]);

  const runEstimate = async (text: string) => {
    setLoading(true);
    try {
      const res = await apiSend<{
        items: EstimateRow[];
        unmatched: string[];
      }>("POST", "/api/estimate/parse", { text, region, discount });
      setRows(res.items || []);
      setUnmatched(res.unmatched || []);
      pushToast("估价完成", `已识别 ${res.items.length} 项物品`, "success");
    } catch (err) {
      pushToast("估价失败", String(err), "error");
    } finally {
      setLoading(false);
    }
  };

  const commitQtyEdit = (typeId: number) => {
    const nextQty = Math.max(1, Number(editingQty) || 1);
    setRows((prev) =>
      prev.map((r) => {
        if (r.type_id !== typeId) return r;
        const unitVol = r.qty > 0 ? r.volume / r.qty : 0;
        return {
          ...r,
          qty: nextQty,
          volume: Math.round(unitVol * nextQty * 100) / 100,
          sell_total: r.sell_unit * nextQty,
          buy_total: r.buy_unit * nextQty,
          avg_total: r.avg_unit * nextQty,
        };
      })
    );
    setEditingTypeId(null);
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
        price_basis: "sell",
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
      { header: "物品名称", accessorKey: "name", size: 220 },
      { header: "Type ID", accessorKey: "type_id", size: 80 },
      {
        header: "数量 (双击改)",
        accessorKey: "qty",
        size: 105,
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
      { header: "体积 (m³)", accessorKey: "volume", size: 100, cell: (c) => fmtNum(c.getValue() as number, 2) },
      { header: "卖单价", accessorKey: "sell_unit", size: 110, cell: (c) => fmtIsk(c.getValue() as number, 2) },
      { header: "买单价", accessorKey: "buy_unit", size: 110, cell: (c) => fmtIsk(c.getValue() as number, 2) },
      { header: "卖价小计", accessorKey: "sell_total", size: 130, cell: (c) => fmtIsk(c.getValue() as number) },
      { header: "买价小计", accessorKey: "buy_total", size: 130, cell: (c) => fmtIsk(c.getValue() as number) },
    ],
    [editingTypeId, editingQty]
  );

  const copySummary = () => {
    const text = `估价汇总 (${region}, 折扣 ${discount}) | 项数: ${rows.length} | 总体积: ${fmtNum(totals.volume, 2)} m³ | 卖价: ${fmtIsk(totals.sell)} ISK | 买价: ${fmtIsk(totals.buy)} ISK | 均价: ${fmtIsk(totals.avg)} ISK`;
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
          min={0.1}
          max={2}
          value={discount}
          onChange={(e) => setDiscount(Number(e.target.value))}
          className="w-20"
        />
        <RhineButton
          variant="primary"
          disabled={loading}
          onClick={async () => {
            const clip = await navigator.clipboard.readText().catch(() => rawText);
            setRawText(clip);
            await runEstimate(clip);
          }}
        >
          {loading ? "计算中..." : "从剪贴板估价"}
        </RhineButton>
        <RhineButton onClick={() => void runEstimate(rawText)}>重新计算</RhineButton>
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
          persistKey="estimate_table"
          emptyText="粘贴清单并点击「从剪贴板估价」或「重新计算」"
          onRowDoubleClick={(row) => {
            setEditingTypeId(row.type_id);
            setEditingQty(String(row.qty));
          }}
          getContextMenu={(row) => [
            { label: "编辑数量", onClick: () => { setEditingTypeId(row.type_id); setEditingQty(String(row.qty)); } },
            {
              label: "复制单行明细",
              onClick: () => {
                const line = `${row.name}\t${row.qty}\t卖:${Math.round(row.sell_total)}\t买:${Math.round(row.buy_total)}`;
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
        <div className="flex items-center gap-6 text-[13px] tabular-nums flex-wrap">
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
