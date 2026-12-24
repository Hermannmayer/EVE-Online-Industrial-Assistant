/**
 * 合同市场页 ContractPage：拍卖 / 物品交换 / 运输三页签，完整筛选栏、区域切换与物品估值明细。
 */

import React, { useEffect, useMemo, useRef, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { copyToClipboard } from "../../lib/desktop";
import { RhineBadge, RhineButton, RhineCard, RhineInput, RhineSearchField } from "../../components/ui/RhineControls";
import { RhineDataTable } from "../../components/table/RhineDataTable";
import { useShellStore } from "../../stores/useShellStore";

const REGION_OPTIONS = [
  { id: "", label: "全部星域" },
  { id: "10000002", label: "伏尔戈 (Jita)" },
  { id: "10000043", label: "多美 (Amarr)" },
  { id: "10000032", label: "新克莱 (Dodixie)" },
  { id: "10000030", label: "西玛特尔 (Rens)" },
  { id: "10000042", label: "美特伯里斯 (Hek)" },
];

export const ContractPage: React.FC = () => {
  const pushToast = useShellStore((s) => s.pushToast);
  const pricesTick = useShellStore((s) => s.eventVersion.prices_updated || 0);
  const prevPricesTick = useRef(pricesTick);
  const [tab, setTab] = useState<"auction" | "item_exchange" | "courier">("auction");
  const [regionId, setRegionId] = useState("");
  const [search, setSearch] = useState("");
  const [issuer, setIssuer] = useState("");
  const [minPrice, setMinPrice] = useState("");
  const [maxPrice, setMaxPrice] = useState("");
  const [minHoursLeft, setMinHoursLeft] = useState("");
  const [blueprintOnly, setBlueprintOnly] = useState(false);

  const [items, setItems] = useState<Record<string, unknown>[]>([]);
  const [counts, setCounts] = useState<Record<string, number>>({});
  const [selectedIndex, setSelectedIndex] = useState<number | null>(null);
  const [selectedContract, setSelectedContract] = useState<Record<string, unknown> | null>(null);
  const [detailItems, setDetailItems] = useState<Record<string, unknown>[]>([]);
  const [detailLoading, setDetailLoading] = useState(false);

  const loadContracts = () => {
    const params = new URLSearchParams({ contract_type: tab, limit: "500" });
    if (regionId) params.set("region_id", regionId);
    if (search.trim()) params.set("q", search.trim());
    if (issuer.trim()) params.set("issuer", issuer.trim());
    if (minPrice.trim()) params.set("min_price", minPrice.trim());
    if (maxPrice.trim()) params.set("max_price", maxPrice.trim());
    if (minHoursLeft.trim()) params.set("min_hours_left", minHoursLeft.trim());
    if (blueprintOnly) params.set("blueprint_only", "true");

    void apiGet<{ items: Record<string, unknown>[]; counts: Record<string, number> }>(
      `/api/commerce/contracts?${params.toString()}`
    )
      .then((res) => {
        setItems(res.items || []);
        setCounts(res.counts || {});
        setSelectedIndex(null);
        setSelectedContract(null);
        setDetailItems([]);
      })
      .catch((err) => pushToast("加载合同失败", String(err), "error"));
  };

  useEffect(() => {
    loadContracts();
  }, [tab, regionId, blueprintOnly]);

  useEffect(() => {
    if (prevPricesTick.current === pricesTick) return;
    prevPricesTick.current = pricesTick;
    loadContracts();
  }, [pricesTick]);

  const loadDetail = async (row: Record<string, unknown>, idx: number) => {
    setSelectedIndex(idx);
    setSelectedContract(row);
    if (tab === "courier") {
      setDetailItems([]);
      return;
    }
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

  const addItemToWatchlist = async (typeId: number, name: string) => {
    if (!typeId) return;
    try {
      await apiSend("POST", "/api/pulse/watchlist", { type_id: typeId, region: "Jita", note: `来自合同 #${selectedContract?.contract_id ?? ""}` });
      pushToast("已加入关注列表", name || `#${typeId}`, "success");
    } catch (err) {
      pushToast("加入关注失败", String(err), "error");
    }
  };

  const cols = useMemo<ColumnDef<Record<string, unknown>, unknown>[]>(
    () => [
      { header: "合同 ID", accessorKey: "contract_id", size: 100 },
      { header: "标题", accessorKey: "title", size: 220 },
      {
        header: "发布者",
        accessorKey: "issuer_name",
        size: 130,
        cell: (c) => String(c.getValue() || c.row.original.issuer_id || "—"),
      },
      { header: "价格 (ISK)", accessorKey: "price", size: 125, cell: (c) => fmtIsk(c.getValue() as number) },
      ...(tab === "courier"
        ? [
            { header: "运费 (ISK)", accessorKey: "reward", size: 115, cell: (c: { getValue: () => unknown }) => fmtIsk(c.getValue() as number) },
            { header: "押金 (ISK)", accessorKey: "collateral", size: 115, cell: (c: { getValue: () => unknown }) => fmtIsk(c.getValue() as number) },
          ]
        : []),
      { header: "体积 (m³)", accessorKey: "volume", size: 95, cell: (c) => fmtNum(c.getValue() as number, 1) },
      { header: "过期时间", accessorKey: "date_expired", size: 165 },
    ],
    [tab]
  );

  const detailCols = useMemo<ColumnDef<Record<string, unknown>, unknown>[]>(
    () => [
      { header: "物品名称", accessorKey: "name", size: 220, cell: (c) => String(c.getValue() ?? c.row.original.type_id ?? "—") },
      { header: "Type ID", accessorKey: "type_id", size: 80 },
      { header: "数量", accessorKey: "quantity", size: 80, cell: (c) => fmtNum(c.getValue() as number) },
      { header: "市场单价", accessorKey: "unit_price", size: 105, cell: (c) => fmtIsk(c.getValue() as number, 2) },
      { header: "估值小计", accessorKey: "total_value", size: 115, cell: (c) => fmtIsk(c.getValue() as number) },
      {
        header: "提供/需求",
        accessorKey: "is_included",
        size: 80,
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
          const isBp = Boolean(r.is_blueprint_copy) || Number(r.material_efficiency ?? 0) > 0 || Number(r.time_efficiency ?? 0) > 0 || /蓝图|Blueprint/i.test(String(r.name ?? ""));
          if (!isBp) return "—";
          const tag = r.is_blueprint_copy ? "BPC" : "BPO";
          return `${tag} ME${r.material_efficiency ?? 0}/TE${r.time_efficiency ?? 0}${r.runs ? ` (${r.runs}次)` : ""}`;
        },
      },
    ],
    []
  );

  return (
    <div className="flex flex-col w-full h-full p-3 gap-2.5 min-h-0">
      <div className="flex items-center justify-between gap-2 shrink-0 flex-wrap">
        <div className="flex items-center gap-2">
          {[
            { k: "auction" as const, label: "拍卖" },
            { k: "item_exchange" as const, label: "物品交换" },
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
        <div className="flex items-center gap-2 flex-wrap">
          <select
            value={regionId}
            onChange={(e) => setRegionId(e.target.value)}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]"
          >
            {REGION_OPTIONS.map((r) => (
              <option key={r.id} value={r.id}>
                {r.label}
              </option>
            ))}
          </select>
          <RhineSearchField
            value={search}
            onChange={setSearch}
            onSubmit={loadContracts}
            placeholder="搜索标题 / 合同ID..."
            className="w-44"
          />
          <RhineButton icon="arrows-clockwise" variant="primary" onClick={loadContracts}>
            筛选 / 刷新
          </RhineButton>
        </div>
      </div>

      {/* 扩展筛选栏 */}
      <div className="flex items-end gap-2 flex-wrap shrink-0 px-2.5 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
        <RhineInput label="发布者" value={issuer} onChange={(e) => setIssuer(e.target.value)} placeholder="ID 或名称" className="w-28" />
        <RhineInput label="最低价" type="number" value={minPrice} onChange={(e) => setMinPrice(e.target.value)} placeholder="ISK" className="w-28" />
        <RhineInput label="最高价" type="number" value={maxPrice} onChange={(e) => setMaxPrice(e.target.value)} placeholder="ISK" className="w-28" />
        <RhineInput label="剩余 ≥ 小时" type="number" value={minHoursLeft} onChange={(e) => setMinHoursLeft(e.target.value)} placeholder="如 12" className="w-24" />
        {tab !== "courier" && (
          <label className="flex items-center gap-1.5 text-[12px] pb-1 cursor-pointer select-none">
            <input type="checkbox" checked={blueprintOnly} onChange={(e) => setBlueprintOnly(e.target.checked)} />
            <span>仅含蓝图</span>
          </label>
        )}
        <RhineButton
          size="compact"
          onClick={() => {
            setSearch("");
            setIssuer("");
            setMinPrice("");
            setMaxPrice("");
            setMinHoursLeft("");
            setBlueprintOnly(false);
          }}
        >
          重置筛选
        </RhineButton>
      </div>

      <div className="flex-1 min-h-0 flex flex-col gap-3">
        <RhineCard title={`公共合同市场 (${items.length})`} className={tab === "courier" ? "flex-1 min-h-0" : "flex-[3] min-h-0"} rhineFrame>
          <RhineDataTable
            data={items}
            columns={cols}
            persistKey={`contract_${tab}`}
            getRowId={(r) => String(r.contract_id ?? "")}
            emptyText="本地尚无匹配条件的合同缓存"
            onRowClick={(row, idx) => void loadDetail(row, idx)}
            onRowDoubleClick={(row) => {
              const issuerVal = String(row.issuer_name || row.issuer_id || row.contract_id || "");
              void copyToClipboard(issuerVal);
              pushToast("已复制发布者", issuerVal, "success");
            }}
            getContextMenu={(row) => [
              ...(tab !== "courier"
                ? [{ label: "查看物品明细", onClick: () => void loadDetail(row, items.indexOf(row)) }]
                : []),
              {
                label: "复制发布者",
                onClick: () => {
                  const v = String(row.issuer_name || row.issuer_id || "");
                  void copyToClipboard(v);
                  pushToast("已复制发布者", v, "success");
                },
              },
              { label: "复制合同 ID", onClick: () => void copyToClipboard(String(row.contract_id ?? "")) },
              ...(tab !== "courier" && selectedContract?.contract_id === row.contract_id && detailItems.length > 0
                ? [
                    {
                      label: "复制物品列表",
                      onClick: () => {
                        const txt = detailItems.map((d) => `${d.name ?? d.type_id}\t${d.quantity ?? 1}`).join("\n");
                        void copyToClipboard(txt);
                        pushToast("已复制物品列表", `共 ${detailItems.length} 项`, "success");
                      },
                    },
                  ]
                : []),
            ]}
          />
        </RhineCard>

        {tab !== "courier" && (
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
              persistKey="contract_items_detail_v2"
              emptyText={selectedContract ? (detailLoading ? "正在读取物品明细..." : "该合同暂无缓存物品明细") : "请选择一份合同以查看物品明细"}
              getContextMenu={(row) => [
                { label: "复制物品名", onClick: () => void copyToClipboard(String(row.name ?? row.type_id ?? "")) },
                { label: "复制 Type ID", onClick: () => void copyToClipboard(String(row.type_id ?? "")) },
                { separator: true, label: "" },
                {
                  label: "加入关注列表",
                  onClick: () => void addItemToWatchlist(Number(row.type_id ?? 0), String(row.name ?? "")),
                },
              ]}
            />
          </RhineCard>
        )}
      </div>
    </div>
  );
};
