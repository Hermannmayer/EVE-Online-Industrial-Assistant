/**
 * 仓库管理页 StoragePage：机库选择器、剪贴板导入审查、批量改成本、删除/移动机库与蓝图规划弹窗。
 */

import React, { useEffect, useMemo, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { copyToClipboard } from "../../lib/desktop";
import { RhineButton, RhineCard, RhineSearchField } from "../../components/ui/RhineControls";
import { RhineDataTable } from "../../components/table/RhineDataTable";
import {
  BatchCostPriceDialog,
  BlueprintPlanDialog,
  ImportReviewDialog,
  type HangarOption,
} from "../../components/dialogs/StorageDialogs";
import { useShellStore } from "../../stores/useShellStore";

export const StoragePage: React.FC = () => {
  const askAi = useShellStore((s) => s.askAi);
  const pushToast = useShellStore((s) => s.pushToast);

  const [tab, setTab] = useState<"items" | "blueprints">("items");
  const [search, setSearch] = useState("");
  const [hangars, setHangars] = useState<HangarOption[]>([]);
  const [hangarId, setHangarId] = useState<number | null>(null);
  const [items, setItems] = useState<Record<string, unknown>[]>([]);
  const [blueprints, setBlueprints] = useState<Record<string, unknown>[]>([]);

  const [importOpen, setImportOpen] = useState(false);
  const [batchCostItems, setBatchCostItems] = useState<{ id: number; name: string; cost_price: number }[]>([]);
  const [batchCostOpen, setBatchCostOpen] = useState(false);
  const [planBp, setPlanBp] = useState<Record<string, unknown> | null>(null);
  const [planOpen, setPlanOpen] = useState(false);

  const loadHangars = () => {
    void apiGet<{ items?: HangarOption[] }>("/api/inventory/hangars")
      .then((res) => setHangars(res.items || []))
      .catch(() => {});
  };

  const loadData = (activeHangar: number | null = hangarId) => {
    const qs = activeHangar ? `?hangar_id=${activeHangar}` : "";
    void apiGet<{ items?: Record<string, unknown>[] }>(`/api/inventory/items${qs}`)
      .then((res) => setItems(res.items || []))
      .catch(() => {});
    void apiGet<{ items?: Record<string, unknown>[] }>(`/api/inventory/blueprints${qs}`)
      .then((res) => setBlueprints(res.items || []))
      .catch(() => {});
  };

  useEffect(() => {
    loadHangars();
  }, []);

  useEffect(() => {
    loadData(hangarId);
  }, [hangarId]);

  const hangarNameMap = useMemo(() => {
    const m = new Map<number, string>();
    hangars.forEach((h) => m.set(h.id, h.name));
    return m;
  }, [hangars]);

  const filteredItems = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return items;
    return items.filter((r) => String(r.name ?? r.zh_name ?? r.type_id ?? "").toLowerCase().includes(q));
  }, [items, search]);

  const filteredBps = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return blueprints;
    return blueprints.filter((r) => String(r.name ?? r.bp_name ?? r.type_id ?? "").toLowerCase().includes(q));
  }, [blueprints, search]);

  const handleDeleteItem = async (row: Record<string, unknown>) => {
    const id = Number(row.id);
    if (!id) return;
    try {
      await apiSend("DELETE", `/api/inventory/items/${id}`);
      pushToast("已删除库存", String(row.name ?? row.type_id), "success");
      loadData();
    } catch (err) {
      pushToast("删除失败", String(err), "error");
    }
  };

  const handleMoveItem = async (row: Record<string, unknown>, targetHangarId: number) => {
    const id = Number(row.id);
    if (!id) return;
    try {
      await apiSend("PATCH", `/api/inventory/items/${id}`, { hangar_id: targetHangarId });
      pushToast("已移动机库", `${String(row.name ?? row.type_id)} → ${hangarNameMap.get(targetHangarId) ?? targetHangarId}`, "success");
      loadData();
    } catch (err) {
      pushToast("移动失败", String(err), "error");
    }
  };

  const handleDeleteBp = async (row: Record<string, unknown>) => {
    const id = Number(row.id);
    if (!id) return;
    try {
      await apiSend("DELETE", `/api/inventory/blueprints/${id}`);
      pushToast("已删除蓝图", String(row.name ?? row.type_id), "success");
      loadData();
    } catch (err) {
      pushToast("删除蓝图失败", String(err), "error");
    }
  };

  const openBatchCost = (targets: Record<string, unknown>[]) => {
    const list = targets
      .map((r) => ({
        id: Number(r.id),
        name: String(r.name ?? r.type_id ?? ""),
        cost_price: Number(r.cost_price ?? 0),
      }))
      .filter((x) => x.id > 0);
    if (!list.length) {
      pushToast("无有效记录", "请先选择至少一条库存记录", "warning");
      return;
    }
    setBatchCostItems(list);
    setBatchCostOpen(true);
  };

  const itemCols = useMemo<ColumnDef<Record<string, unknown>, unknown>[]>(
    () => [
      { header: "物品名称", accessorKey: "name", size: 220, cell: (c) => String(c.getValue() ?? c.row.original.type_id ?? "—") },
      { header: "Type ID", accessorKey: "type_id", size: 90 },
      { header: "数量", accessorKey: "quantity", size: 100, cell: (c) => fmtNum(c.getValue() as number) },
      { header: "单位成本", accessorKey: "cost_price", size: 120, cell: (c) => fmtIsk(c.getValue() as number, 2) },
      {
        header: "所在机库",
        accessorKey: "hangar_id",
        size: 110,
        cell: (c) => {
          const hid = Number(c.getValue() ?? 0);
          return hangarNameMap.get(hid) ?? String(hid || "—");
        },
      },
    ],
    [hangarNameMap]
  );

  const bpCols = useMemo<ColumnDef<Record<string, unknown>, unknown>[]>(
    () => [
      { header: "蓝图名称", accessorKey: "name", size: 240, cell: (c) => String(c.getValue() ?? c.row.original.type_id ?? "—") },
      { header: "Type ID", accessorKey: "type_id", size: 90 },
      { header: "ME", accessorKey: "me", size: 60 },
      { header: "TE", accessorKey: "te", size: 60 },
      { header: "流程数", accessorKey: "runs", size: 80 },
      { header: "类型", accessorKey: "is_copy", size: 80, cell: (c) => (c.getValue() ? "BPC" : "BPO") },
      {
        header: "所在机库",
        accessorKey: "hangar_id",
        size: 110,
        cell: (c) => {
          const hid = Number(c.getValue() ?? 0);
          return hangarNameMap.get(hid) ?? String(hid || "—");
        },
      },
    ],
    [hangarNameMap]
  );

  return (
    <div className="flex flex-col w-full h-full p-3 gap-3 min-h-0">
      <div className="flex items-center justify-between gap-2 shrink-0 flex-wrap">
        <div className="flex items-center gap-1.5 flex-wrap">
          <RhineButton variant={tab === "items" ? "primary" : "default"} onClick={() => setTab("items")}>
            机库物品 ({items.length})
          </RhineButton>
          <RhineButton variant={tab === "blueprints" ? "primary" : "default"} onClick={() => setTab("blueprints")}>
            蓝图管理 ({blueprints.length})
          </RhineButton>
          <select
            value={hangarId ?? ""}
            onChange={(e) => setHangarId(e.target.value ? Number(e.target.value) : null)}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] ml-1"
          >
            <option value="">全部机库</option>
            {hangars.map((h) => (
              <option key={h.id} value={h.id}>{h.name}</option>
            ))}
          </select>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          <RhineSearchField value={search} onChange={setSearch} placeholder="搜索库存或蓝图..." className="w-52" />
          {tab === "items" && (
            <>
              <RhineButton variant="primary" onClick={() => setImportOpen(true)}>
                剪贴板导入
              </RhineButton>
              <RhineButton onClick={() => openBatchCost(filteredItems)}>
                批量改成本
              </RhineButton>
            </>
          )}
          <RhineButton icon="arrows-clockwise" onClick={() => { loadHangars(); loadData(); }}>刷新</RhineButton>
          <RhineButton icon="star" onClick={() => askAi("请盘点我当前机库库存与蓝图组合，指出缺料与高利润制造方向")}>
            AI 盘点
          </RhineButton>
        </div>
      </div>

      <RhineCard title={tab === "items" ? "机库库存明细" : "蓝图资产明细"} className="flex-1 min-h-0" rhineFrame>
        {tab === "items" ? (
          <RhineDataTable
            data={filteredItems}
            columns={itemCols}
            persistKey="storage_items"
            emptyText="暂无机库库存记录"
            getContextMenu={(row, selected) => {
              const targetRows = selected.length > 0 ? selected : [row];
              const moveMenus = hangars
                .filter((h) => h.id !== Number(row.hangar_id))
                .map((h) => ({
                  label: `移动到：${h.name}`,
                  onClick: () => void handleMoveItem(row, h.id),
                }));
              return [
                { label: "复制名称", onClick: () => void copyToClipboard(String(row.name ?? row.type_id ?? "")) },
                { label: "复制 Type ID", onClick: () => void copyToClipboard(String(row.type_id ?? "")) },
                { separator: true, label: "" },
                { label: targetRows.length > 1 ? `批量改成本 (${targetRows.length} 项)` : "修改成本价", onClick: () => openBatchCost(targetRows) },
                ...moveMenus,
                { separator: true, label: "" },
                { label: "问 AI 分析", onClick: () => askAi(`请分析库存物品 type_id=${row.type_id} 的最佳用途与消耗建议`) },
                { label: "删除此项", danger: true, onClick: () => void handleDeleteItem(row) },
              ];
            }}
          />
        ) : (
          <RhineDataTable
            data={filteredBps}
            columns={bpCols}
            persistKey="storage_blueprints"
            emptyText="暂无蓝图记录"
            getContextMenu={(row) => [
              {
                label: "加入规划（拷贝/发明/研究）",
                onClick: () => {
                  setPlanBp(row);
                  setPlanOpen(true);
                },
              },
              { separator: true, label: "" },
              { label: "复制蓝图名", onClick: () => void copyToClipboard(String(row.name ?? row.type_id ?? "")) },
              { label: "复制 Type ID", onClick: () => void copyToClipboard(String(row.type_id ?? "")) },
              { label: "问 AI 研究建议", onClick: () => askAi(`请评估蓝图 type_id=${row.type_id} 的研究/拷贝/制造收益`) },
              { separator: true, label: "" },
              { label: "删除蓝图", danger: true, onClick: () => void handleDeleteBp(row) },
            ]}
          />
        )}
      </RhineCard>

      <ImportReviewDialog
        open={importOpen}
        onOpenChange={setImportOpen}
        hangars={hangars}
        defaultHangarId={hangarId}
        onApplied={() => loadData()}
      />
      <BatchCostPriceDialog
        open={batchCostOpen}
        onOpenChange={setBatchCostOpen}
        items={batchCostItems}
        onUpdated={() => loadData()}
      />
      <BlueprintPlanDialog
        open={planOpen}
        onOpenChange={setPlanOpen}
        blueprint={planBp}
      />
    </div>
  );
};
