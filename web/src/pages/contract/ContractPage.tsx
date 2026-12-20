/**
 * 合同市场页 ContractPage：拍卖 / 物品交换 / 运输三页签，上下分栏展示选中合同物品明细。
 */

import React, { useEffect, useMemo, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { apiGet, fmtIsk, fmtNum } from "../../lib/api";
import { copyToClipboard } from "../../lib/desktop";
import { RhineBadge, RhineButton, RhineCard, RhineSearchField } from "../../components/ui/RhineControls";
import { RhineDataTable } from "../../components/table/RhineDataTable";
import { useShellStore } from "../../stores/useShellStore";

export const ContractPage: React.FC = () => {
  const pushToast = useShellStore((s) => s.pushToast);
  const [tab, setTab] = useState<"item_exchange" | "auction" | "courier">("item_exchange");
  const [search, setSearch] = useState("");
  const [items, setItems] = useState<Record<string, unknown>[]>([]);
  const [counts, setCounts] = useState<Record<string, number>>({});
  const [selectedIndex, setSelectedIndex] = useState<number | null>(null);
  const [selectedContract, setSelectedContract] = useState<Record<string, unknown> | null>(null);
  const [detailItems, setDetailItems] = useState<Record<string, unknown>[]>([]);
  const [detailLoading, setDetailLoading] = useState(false);

  const loadContracts = () => {
    void apiGet<{ items: Record<string, unknown>[]; counts: Record<string, number> }>(
      `/api/commerce/contracts?contract_type=${tab}&limit=200`
    )
      .then((res) => {
        setItems(res.items || []);
        setCounts(res.counts || {});
        setSelectedIndex(null);
        setSelectedContract(null);
        setDetailItems([]);
      })
      .catch(() => {});
  };

  useEffect(() => {
    loadContracts();
  }, [tab]);

  const filteredItems = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return items;
    return items.filter((r) => `${r.title ?? ""} ${r.contract_id ?? ""}`.toLowerCase().includes(q));
  }, [items, search]);

  const loadDetail = async (row: Record<string, unknown>, idx: number) => {
    setSelectedIndex(idx);
    setSelectedContract(row);
    const cid = Number(row.contract_id ?? 0);
    if (!cid) {
      setDetailItems([]);
      return;
    }
    setDetailLoading(true);
    try {
      const res = await apiGet<{ items: Record<string, unknown>[] }>(`/api/commerce/contracts/${cid}/items`);
      setDetailItems(res.items || []);
    } catch (err) {
      setDetailItems([]);
      pushToast("读取合同明细失败", String(err), "error");
    } finally {
      setDetailLoading(false);
    }
  };

  const cols = useMemo<ColumnDef<Record<string, unknown>, unknown>[]>(
    () => [
      { header: "合同 ID", accessorKey: "contract_id", size: 110 },
      { header: "标题", accessorKey: "title", size: 240 },
      { header: "价格 (ISK)", accessorKey: "price", size: 130, cell: (c) => fmtIsk(c.getValue() as number) },
      { header: "体积 (m³)", accessorKey: "volume", size: 100, cell: (c) => fmtNum(c.getValue() as number, 1) },
      { header: "过期时间", accessorKey: "date_expired", size: 170 },
    ],
    []
  );

  const detailCols = useMemo<ColumnDef<Record<string, unknown>, unknown>[]>(
    () => [
      { header: "物品名称", accessorKey: "name", size: 260, cell: (c) => String(c.getValue() ?? c.row.original.type_id ?? "—") },
      { header: "Type ID", accessorKey: "type_id", size: 90 },
      { header: "数量", accessorKey: "quantity", size: 90, cell: (c) => fmtNum(c.getValue() as number) },
      {
        header: "提供/需求",
        accessorKey: "is_included",
        size: 90,
        cell: (c) => (
          <RhineBadge tone={c.getValue() ? "green" : "yellow"}>
            {c.getValue() ? "包含" : "要求"}
          </RhineBadge>
        ),
      },
      {
        header: "蓝图信息",
        accessorKey: "is_blueprint_copy",
        size: 130,
        cell: (c) => {
          const r = c.row.original;
          if (!r.is_blueprint_copy && r.material_efficiency == null) return "—";
          const tag = r.is_blueprint_copy ? "BPC" : "BPO";
          return `${tag} ME${r.material_efficiency ?? 0}/TE${r.time_efficiency ?? 0}${r.runs ? ` (${r.runs}次)` : ""}`;
        },
      },
    ],
    []
  );

  return (
    <div className="flex flex-col w-full h-full p-3 gap-3 min-h-0">
      <div className="flex items-center justify-between gap-2 shrink-0 flex-wrap">
        <div className="flex items-center gap-2">
          {[
            { k: "item_exchange" as const, label: "物品交换" },
            { k: "auction" as const, label: "拍卖" },
            { k: "courier" as const, label: "运输" },
          ].map((t) => (
            <RhineButton key={t.k} variant={tab === t.k ? "primary" : "default"} onClick={() => setTab(t.k)}>
              <span>{t.label}</span>
              <RhineBadge tone={tab === t.k ? "neutral" : "purple"} className="ml-1">
                {counts[t.k] ?? 0}
              </RhineBadge>
            </RhineButton>
          ))}
        </div>
        <div className="flex items-center gap-2">
          <RhineSearchField value={search} onChange={setSearch} placeholder="搜索标题或合同ID..." className="w-56" />
          <RhineButton icon="arrows-clockwise" onClick={loadContracts}>刷新</RhineButton>
        </div>
      </div>

      <div className="flex-1 min-h-0 flex flex-col gap-3">
        <RhineCard title={`公共合同市场 (${filteredItems.length})`} className="flex-[3] min-h-0" rhineFrame>
          <RhineDataTable
            data={filteredItems}
            columns={cols}
            persistKey={`contract_${tab}`}
            selectedIndex={selectedIndex}
            emptyText="本地尚无该类型合同缓存"
            onRowClick={(row, idx) => void loadDetail(row, idx)}
            getContextMenu={(row) => [
              { label: "查看物品明细", onClick: () => void loadDetail(row, filteredItems.indexOf(row)) },
              { label: "复制合同 ID", onClick: () => void copyToClipboard(String(row.contract_id ?? "")) },
            ]}
          />
        </RhineCard>

        <RhineCard
          title={
            selectedContract
              ? `合同物品明细 · #${String(selectedContract.contract_id)} (${detailLoading ? "加载中..." : `${detailItems.length} 项`})`
              : "合同物品明细（点击上方合同行查看）"
          }
          className="flex-[2] min-h-0"
        >
          <RhineDataTable
            data={detailItems}
            columns={detailCols}
            persistKey="contract_items_detail"
            emptyText={selectedContract ? (detailLoading ? "正在读取物品明细..." : "该合同暂无缓存物品明细") : "请选择一份合同以查看物品明细"}
            getContextMenu={(row) => [
              { label: "复制物品名", onClick: () => void copyToClipboard(String(row.name ?? row.type_id ?? "")) },
              { label: "复制 Type ID", onClick: () => void copyToClipboard(String(row.type_id ?? "")) },
            ]}
          />
        </RhineCard>
      </div>
    </div>
  );
};
