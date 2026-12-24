/**
 * 仓库管理页 StoragePage：机库选择器、汇总估值条、剪贴板导入审查、批量改成本、多选批量移动、数量/蓝图参数编辑与蓝图规划弹窗。
 */

import React, { useEffect, useMemo, useRef, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { copyToClipboard } from "../../lib/desktop";
import { RhineBadge, RhineButton, RhineCard, RhineInput, RhineSearchField } from "../../components/ui/RhineControls";
import { RhineDialog } from "../../components/ui/RhineDialog";
import { RhineDataTable } from "../../components/table/RhineDataTable";
import {
  BatchCostPriceDialog,
  BlueprintPlanDialog,
  ImportReviewDialog,
  type HangarOption,
} from "../../components/dialogs/StorageDialogs";
import { BlueprintImportReviewDialog } from "../../components/dialogs/ExtendedDialogs";
import { useShellStore } from "../../stores/useShellStore";

export const StoragePage: React.FC = () => {
  const askAi = useShellStore((s) => s.askAi);
  const pushToast = useShellStore((s) => s.pushToast);
  const storageEventTick = useShellStore(
    (s) =>
      (s.eventVersion.inventory_changed || 0) +
      (s.eventVersion.hangar_config_changed || 0) +
      (s.eventVersion.prices_updated || 0)
  );
  const hangarTick = useShellStore((s) => s.eventVersion.hangar_config_changed || 0);
  const prevStorageTick = useRef(storageEventTick);
  const prevHangarTick = useRef(hangarTick);

  const [tab, setTab] = useState<"items" | "blueprints">("items");
  const [search, setSearch] = useState("");
  const [bpTypeFilter, setBpTypeFilter] = useState<"all" | "bpo" | "bpc">("all");
  const [hangars, setHangars] = useState<HangarOption[]>([]);
  const [hangarId, setHangarId] = useState<number | null>(null);
  const [items, setItems] = useState<Record<string, unknown>[]>([]);
  const [blueprints, setBlueprints] = useState<Record<string, unknown>[]>([]);

  const [importOpen, setImportOpen] = useState(false);
  const [bpImportOpen, setBpImportOpen] = useState(false);
  const [batchCostItems, setBatchCostItems] = useState<{ id: number; name: string; cost_price: number }[]>([]);
  const [batchCostOpen, setBatchCostOpen] = useState(false);
  const [planBp, setPlanBp] = useState<Record<string, unknown> | null>(null);
  const [planOpen, setPlanOpen] = useState(false);

  // 编辑单条库存数量弹窗
  const [editQtyRow, setEditQtyRow] = useState<Record<string, unknown> | null>(null);
  const [editQtyVal, setEditQtyVal] = useState(0);

  // 编辑蓝图 ME/TE/流程/成本/机库弹窗
  const [editBpRow, setEditBpRow] = useState<Record<string, unknown> | null>(null);
  const [bpMe, setBpMe] = useState(0);
  const [bpTe, setBpTe] = useState(0);
  const [bpRuns, setBpRuns] = useState(-1);
  const [bpCostRun, setBpCostRun] = useState(0);
  const [bpHangar, setBpHangar] = useState<number>(0);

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

  useEffect(() => {
    if (prevHangarTick.current === hangarTick) return;
    prevHangarTick.current = hangarTick;
    loadHangars();
  }, [hangarTick]);

  useEffect(() => {
    if (prevStorageTick.current === storageEventTick) return;
    prevStorageTick.current = storageEventTick;
    loadData(hangarId);
  }, [storageEventTick]);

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
    return blueprints.filter((r) => {
      if (bpTypeFilter === "bpo" && r.is_copy) return false;
      if (bpTypeFilter === "bpc" && !r.is_copy) return false;
      if (!q) return true;
      return String(r.name ?? r.bp_name ?? r.type_id ?? "").toLowerCase().includes(q);
    });
  }, [blueprints, search, bpTypeFilter]);

  const itemTotalCost = useMemo(
    () => filteredItems.reduce((acc, r) => acc + Number(r.quantity ?? 0) * Number(r.cost_price ?? 0), 0),
    [filteredItems]
  );

  const bpStats = useMemo(() => {
    let bpo = 0;
    let bpc = 0;
    for (const r of filteredBps) {
      if (r.is_copy) bpc++;
      else bpo++;
    }
    return { total: filteredBps.length, bpo, bpc };
  }, [filteredBps]);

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

  const handleMoveItems = async (targetRows: Record<string, unknown>[], targetHangarId: number) => {
    const ids = targetRows.map((r) => Number(r.id)).filter((id) => id > 0);
    if (!ids.length) return;
    try {
      await apiSend("POST", "/api/inventory/items/batch-move", {
        item_ids: ids,
        target_hangar_id: targetHangarId,
      });
      pushToast(
        "已移动机库",
        `已移动 ${ids.length} 项 → ${hangarNameMap.get(targetHangarId) ?? targetHangarId}`,
        "success"
      );
      loadData();
    } catch (err) {
      pushToast("移动失败", String(err), "error");
    }
  };

  const handleSaveQty = async () => {
    if (!editQtyRow) return;
    const id = Number(editQtyRow.id);
    try {
      await apiSend("PATCH", `/api/inventory/items/${id}`, { quantity: Math.max(0, editQtyVal) });
      pushToast("已修改数量", `${String(editQtyRow.name ?? "")} → ${editQtyVal}`, "success");
      setEditQtyRow(null);
      loadData();
    } catch (err) {
      pushToast("修改失败", String(err), "error");
    }
  };

  const handleSaveBp = async () => {
    if (!editBpRow) return;
    const id = Number(editBpRow.id);
    try {
      await apiSend("PATCH", `/api/inventory/blueprints/${id}`, {
        me_level: bpMe,
        te_level: bpTe,
        runs: bpRuns,
        cost_per_run: bpCostRun,
        hangar_id: bpHangar || undefined,
      });
      pushToast("蓝图已更新", String(editBpRow.name ?? ""), "success");
      setEditBpRow(null);
      loadData();
    } catch (err) {
      pushToast("更新蓝图失败", String(err), "error");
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
      { header: "Type ID", accessorKey: "type_id", size: 86 },
      { header: "数量", accessorKey: "quantity", size: 96, cell: (c) => fmtNum(c.getValue() as number) },
      { header: "单位成本", accessorKey: "cost_price", size: 112, cell: (c) => fmtIsk(c.getValue() as number, 2) },
      {
        header: "总成本",
        id: "total_cost",
        accessorFn: (r) => Number(r.quantity ?? 0) * Number(r.cost_price ?? 0),
        size: 120,
        cell: (c) => <span className="text-[var(--accent-cyan)]">{fmtIsk(c.getValue() as number, 1)}</span>,
      },
      {
        header: "总体积 (m³)",
        id: "total_vol",
        accessorFn: (r) => Number(r.quantity ?? 0) * Number(r.volume ?? 0),
        size: 100,
        cell: (c) => fmtNum(c.getValue() as number, 1),
      },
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
      { header: "蓝图名称", accessorKey: "name", size: 230, cell: (c) => String(c.getValue() ?? c.row.original.type_id ?? "—") },
      { header: "Type ID", accessorKey: "type_id", size: 86 },
      { header: "ME", accessorKey: "me", size: 56 },
      { header: "TE", accessorKey: "te", size: 56 },
      { header: "流程数", accessorKey: "runs", size: 76 },
      {
        header: "类型",
        accessorKey: "is_copy",
        size: 72,
        cell: (c) => (
          <RhineBadge tone={c.getValue() ? "cyan" : "primary"}>{c.getValue() ? "BPC" : "BPO"}</RhineBadge>
        ),
      },
      {
        header: "每流程成本",
        accessorKey: "cost_per_run",
        size: 105,
        cell: (c) => fmtIsk(Number(c.getValue() ?? 0), 1),
      },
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
    <div className="flex flex-col w-full h-full p-3 gap-2.5 min-h-0">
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
          {tab === "blueprints" && (
            <select
              value={bpTypeFilter}
              onChange={(e) => setBpTypeFilter(e.target.value as "all" | "bpo" | "bpc")}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]"
            >
              <option value="all">全部类型</option>
              <option value="bpo">仅原图 (BPO)</option>
              <option value="bpc">仅拷贝 (BPC)</option>
            </select>
          )}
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
          {tab === "blueprints" && (
            <RhineButton variant="primary" onClick={() => setBpImportOpen(true)}>
              蓝图剪贴板导入
            </RhineButton>
          )}
          <RhineButton icon="star" onClick={() => askAi("请盘点我当前机库库存与蓝图组合，指出缺料与高利润制造方向")}>
            AI 盘点
          </RhineButton>
        </div>
      </div>

      {/* 汇总估值条 */}
      <div className="shrink-0 flex items-center justify-between px-3 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] text-[12px]">
        {tab === "items" ? (
          <>
            <span className="text-[var(--text-secondary)]">
              当前显示 <b className="text-[var(--text-bright)]">{filteredItems.length}</b> 种库存物品
            </span>
            <span className="tabular-nums">
              账面总成本：<b className="text-[var(--primary)]">{fmtIsk(itemTotalCost, 2)}</b>
            </span>
          </>
        ) : (
          <>
            <span className="text-[var(--text-secondary)]">
              蓝图总计 <b className="text-[var(--text-bright)]">{bpStats.total}</b> 张 · BPO{" "}
              <b className="text-[var(--primary)]">{bpStats.bpo}</b> · BPC{" "}
              <b className="text-[var(--accent-cyan)]">{bpStats.bpc}</b>
            </span>
            <span className="text-[11px] text-[var(--text-secondary)]">右键蓝图可修改 ME/TE/流程/机库或加入规划</span>
          </>
        )}
      </div>

      <RhineCard title={tab === "items" ? "机库库存明细" : "蓝图资产明细"} className="flex-1 min-h-0" rhineFrame>
        {tab === "items" ? (
          <RhineDataTable
            data={filteredItems}
            columns={itemCols}
            persistKey="storage_items"
            getRowId={(r) => String(r.id)}
            emptyText="暂无机库库存记录"
            getContextMenu={(row, selected) => {
              const targetRows = selected.length > 0 ? selected : [row];
              const moveMenus = hangars
                .filter((h) => h.id !== Number(row.hangar_id))
                .map((h) => ({
                  label: targetRows.length > 1 ? `批量移动到：${h.name} (${targetRows.length} 项)` : `移动到：${h.name}`,
                  onClick: () => void handleMoveItems(targetRows, h.id),
                }));
              return [
                { label: "复制名称", onClick: () => void copyToClipboard(String(row.name ?? row.type_id ?? "")) },
                { label: "复制 Type ID", onClick: () => void copyToClipboard(String(row.type_id ?? "")) },
                { separator: true, label: "" },
                {
                  label: "编辑数量",
                  onClick: () => {
                    setEditQtyRow(row);
                    setEditQtyVal(Number(row.quantity ?? 0));
                  },
                },
                {
                  label: targetRows.length > 1 ? `批量改成本 (${targetRows.length} 项)` : "修改成本价",
                  onClick: () => openBatchCost(targetRows),
                },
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
            getRowId={(r) => String(r.id)}
            emptyText="暂无蓝图记录"
            getContextMenu={(row) => [
              {
                label: "加入规划（制造/拷贝/发明/研究）",
                onClick: () => {
                  setPlanBp(row);
                  setPlanOpen(true);
                },
              },
              {
                label: "修改蓝图参数（ME/TE/流程/成本/机库）",
                onClick: () => {
                  setEditBpRow(row);
                  setBpMe(Number(row.me ?? row.me_level ?? 0));
                  setBpTe(Number(row.te ?? row.te_level ?? 0));
                  setBpRuns(Number(row.runs ?? -1));
                  setBpCostRun(Number(row.cost_per_run ?? 0));
                  setBpHangar(Number(row.hangar_id ?? 0));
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

      <BlueprintImportReviewDialog
        open={bpImportOpen}
        hangars={hangars}
        defaultHangarId={hangarId ?? hangars[0]?.id}
        onOpenChange={setBpImportOpen}
        onApplied={(cnt) => {
          pushToast("蓝图导入完成", `已入库/更新 ${cnt} 条蓝图`, "success");
          loadData();
        }}
        onError={(m) => pushToast("蓝图导入失败", m, "error")}
      />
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

      {/* 编辑库存数量弹窗 */}
      <RhineDialog
        open={Boolean(editQtyRow)}
        onOpenChange={(o) => !o && setEditQtyRow(null)}
        title="编辑库存数量"
        subtitle={String(editQtyRow?.name ?? "")}
        width={380}
        height={220}
        footer={
          <>
            <RhineButton onClick={() => setEditQtyRow(null)}>取消</RhineButton>
            <RhineButton variant="primary" onClick={() => void handleSaveQty()}>保存</RhineButton>
          </>
        }
      >
        <RhineInput
          label="新数量（设为 0 将清空）"
          type="number"
          min={0}
          value={editQtyVal}
          onChange={(e) => setEditQtyVal(Number(e.target.value))}
        />
      </RhineDialog>

      {/* 编辑蓝图参数弹窗 */}
      <RhineDialog
        open={Boolean(editBpRow)}
        onOpenChange={(o) => !o && setEditBpRow(null)}
        title="修改蓝图参数"
        subtitle={String(editBpRow?.name ?? "")}
        width={440}
        height={360}
        footer={
          <>
            <RhineButton onClick={() => setEditBpRow(null)}>取消</RhineButton>
            <RhineButton variant="primary" onClick={() => void handleSaveBp()}>保存修改</RhineButton>
          </>
        }
      >
        <div className="space-y-3 text-[12px]">
          <div className="grid grid-cols-3 gap-2">
            <RhineInput label="ME (0-10)" type="number" min={0} max={10} value={bpMe} onChange={(e) => setBpMe(Number(e.target.value))} />
            <RhineInput label="TE (0-20)" type="number" min={0} max={20} value={bpTe} onChange={(e) => setBpTe(Number(e.target.value))} />
            <RhineInput label="流程 (-1=原图)" type="number" min={-1} value={bpRuns} onChange={(e) => setBpRuns(Number(e.target.value))} />
          </div>
          <RhineInput
            label="每流程蓝图成本 (ISK)"
            type="number"
            min={0}
            value={bpCostRun}
            onChange={(e) => setBpCostRun(Number(e.target.value))}
          />
          <label className="flex flex-col gap-1">
            <span className="text-[var(--text-secondary)]">所在机库</span>
            <select
              value={bpHangar}
              onChange={(e) => setBpHangar(Number(e.target.value))}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
            >
              {hangars.map((h) => (
                <option key={h.id} value={h.id}>{h.name}</option>
              ))}
            </select>
          </label>
        </div>
      </RhineDialog>
    </div>
  );
};
