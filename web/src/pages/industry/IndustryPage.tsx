/**
 * 工业制造主工作台 IndustryPage：数据表 / 甘特图 / 库存可开工 3 视图，
 * 支持行内快速添加、状态+类别双筛选、甘特缩放滑块、汇总弹窗、状态流转与置顶小助手入口。
 */

import React, { useEffect, useMemo, useRef, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { copyToClipboard, openToolWindow } from "../../lib/desktop";
import { RhineBadge, RhineButton, RhineCard, RhineSearchField } from "../../components/ui/RhineControls";
import { RhineDataTable } from "../../components/table/RhineDataTable";
import {
  AddPlanDialog,
  CharUsageDialog,
  CompletePlansDialog,
  CostBreakdownDialog,
  PartialStartDialog,
  PlanEditDialog,
  SummaryTableDialog,
  type IndustryPlanRow,
} from "../../components/dialogs/IndustryDialogs";
import {
  ParallelSplitDialog,
  ParentDecomposeDialog,
  ResearchCopyInventionDialog,
  type SimplePlanRow,
} from "../../components/dialogs/AdvancedDialogs";
import {
  InventionOutcomeDialog,
  PlanMaterialsDialog,
  StartableFillDialog,
} from "../../components/dialogs/ExtendedDialogs";
import { useShellStore } from "../../stores/useShellStore";

const STATUS_BADGE: Record<string, { label: string; tone: "neutral" | "yellow" | "cyan" | "green" | "primary" }> = {
  pending: { label: "待生产", tone: "neutral" },
  in_progress: { label: "生产中", tone: "yellow" },
  running: { label: "生产中", tone: "yellow" },
  ready: { label: "待下线", tone: "green" },
  completing: { label: "待下线", tone: "green" },
  completed: { label: "已完成", tone: "primary" },
  done: { label: "已完成", tone: "primary" },
};

const isRunningStatus = (st?: string) => st === "in_progress" || st === "running";
const isReadyStatus = (st?: string) => st === "ready" || st === "completing";

interface SuggestHit {
  type_id: number;
  zh_name: string;
  en_name: string;
}

export const IndustryPage: React.FC = () => {
  const pushToast = useShellStore((s) => s.pushToast);
  const askAi = useShellStore((s) => s.askAi);
  const industryEventTick = useShellStore(
    (s) =>
      (s.eventVersion.plans_changed || 0) +
      (s.eventVersion.inventory_changed || 0) +
      (s.eventVersion.prices_updated || 0) +
      (s.eventVersion.hangar_config_changed || 0) +
      (s.eventVersion.char_config_changed || 0)
  );
  const prevIndustryTick = useRef(industryEventTick);

  const [view, setView] = useState<"table" | "gantt" | "startable">("table");
  const [statusFilter, setStatusFilter] = useState<string>("全部");
  const [categoryFilter, setCategoryFilter] = useState<string>("");
  const [plans, setPlans] = useState<IndustryPlanRow[]>([]);

  // 行内快速添加蓝图/产品
  const [quickQuery, setQuickQuery] = useState("");
  const [quickHits, setQuickHits] = useState<SuggestHit[]>([]);
  const [quickRuns, setQuickRuns] = useState(1);

  // 甘特图时间粒度（px/h，对齐 QML 4~60）
  const [ganttPxPerHour, setGanttPxPerHour] = useState(14);

  const [addOpen, setAddOpen] = useState(false);
  const [editingPlan, setEditingPlan] = useState<IndustryPlanRow | null>(null);
  const [costPlanId, setCostPlanId] = useState<number | null>(null);
  const [completeTargets, setCompleteTargets] = useState<IndustryPlanRow[]>([]);
  const [partialTarget, setPartialTarget] = useState<IndustryPlanRow | null>(null);
  const [summaryKind, setSummaryKind] = useState<"blueprints" | "materials" | "outputs" | null>(null);
  const [charUsageOpen, setCharUsageOpen] = useState(false);
  const [researchOpen, setResearchOpen] = useState(false);
  const [parallelTargets, setParallelTargets] = useState<SimplePlanRow[]>([]);
  const [decomposeTarget, setDecomposeTarget] = useState<SimplePlanRow | null>(null);
  const [inventionOutcomeTarget, setInventionOutcomeTarget] = useState<SimplePlanRow | null>(null);
  const [materialsTarget, setMaterialsTarget] = useState<SimplePlanRow | null>(null);
  const [startableFillOpen, setStartableFillOpen] = useState(false);

  const loadPlans = () => {
    const qs = new URLSearchParams();
    if (statusFilter !== "全部") qs.set("status", statusFilter);
    if (categoryFilter) qs.set("category", categoryFilter);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    void apiGet<{ items?: IndustryPlanRow[] }>(`/api/industry/plans${suffix}`)
      .then((res) => setPlans(res.items || (Array.isArray(res) ? res : [])))
      .catch((err) => pushToast("读取计划失败", String(err), "error"));
  };

  useEffect(() => {
    loadPlans();
  }, [statusFilter, categoryFilter]);

  useEffect(() => {
    if (prevIndustryTick.current === industryEventTick) return;
    prevIndustryTick.current = industryEventTick;
    loadPlans();
  }, [industryEventTick]);

  const handleQuickAdd = async (hit: SuggestHit) => {
    setQuickHits([]);
    setQuickQuery("");
    try {
      await apiSend("POST", "/api/industry/plans", {
        product_type_id: hit.type_id,
        product_name: hit.zh_name || hit.en_name,
        runs: Math.max(1, quickRuns),
        parallels: 1,
      });
      pushToast("快速添加成功", `${hit.zh_name || hit.en_name} × ${quickRuns}`, "success");
      loadPlans();
    } catch (err) {
      pushToast("添加失败", String(err), "error");
    }
  };

  const handleStatusAction = async (row: IndustryPlanRow, action: "start" | "revert") => {
    try {
      const res = await apiSend<{ ok?: boolean; message?: string }>("POST", `/api/industry/plans/${row.id}/status`, {
        action,
      });
      if (res.ok) {
        pushToast(action === "start" ? "已启动产线" : "已撤销启动", `#${row.id} ${row.product_name ?? ""}`, "success");
        loadPlans();
      } else {
        pushToast("操作未生效", res.message || "状态流转被拒绝", "warning");
      }
    } catch (err) {
      pushToast("状态操作失败", String(err), "error");
    }
  };

  const handleDelete = async (row: IndustryPlanRow) => {
    const ok = window.confirm(`确定删除计划 #${row.id} (${row.product_name ?? row.bp_name ?? ""}) 及其连带子项吗？`);
    if (!ok) return;
    try {
      const res = await apiSend<{ deleted_ids?: number[] }>("DELETE", `/api/industry/plans/${row.id}`);
      pushToast("已删除计划", `共移除 ${res.deleted_ids?.length ?? 1} 条记录`, "success");
      loadPlans();
    } catch (err) {
      pushToast("删除失败", String(err), "error");
    }
  };

  const readyPlans = useMemo(() => plans.filter((p) => isReadyStatus(p.status)), [plans]);
  const runningPlans = useMemo(() => plans.filter((p) => isRunningStatus(p.status)), [plans]);
  const startablePlans = useMemo(
    () => plans.filter((p) => (p.status ?? "pending") === "pending"),
    [plans]
  );
  const totalProfit = useMemo(
    () => plans.reduce((acc, p) => acc + (Number(p.profit ?? 0) || 0), 0),
    [plans]
  );

  const columns = useMemo<ColumnDef<IndustryPlanRow, unknown>[]>(
    () => [
      { header: "ID", accessorKey: "id", size: 58 },
      {
        header: "产品 / 蓝图",
        accessorKey: "product_name",
        size: 210,
        cell: (c) => String(c.getValue() ?? c.row.original.bp_name ?? "—"),
      },
      {
        header: "状态",
        accessorKey: "status",
        size: 92,
        cell: (c) => {
          const st = String(c.getValue() ?? "pending");
          const meta = STATUS_BADGE[st] ?? { label: st, tone: "neutral" as const };
          if (isReadyStatus(st)) {
            return (
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  setCompleteTargets([c.row.original]);
                }}
                className="px-1.5 py-0.5 text-[10px] rounded-[2px] bg-[var(--accent-green)]/20 text-[var(--accent-green)] border border-[var(--accent-green)]/50 hover:bg-[var(--accent-green)]/30 cursor-pointer"
                title="点击立即下线入库"
              >
                待下线 ✓
              </button>
            );
          }
          return <RhineBadge tone={meta.tone}>{meta.label}</RhineBadge>;
        },
      },
      {
        header: "类别",
        id: "activity",
        accessorFn: (r) =>
          ({ manufacturing: "制造", reaction: "反应", research: "研究", research_material: "ME研究", research_time: "TE研究", copying: "拷贝", invention: "发明" }[
            String(r.category ?? "manufacturing")
          ] ?? String(r.category ?? "制造")),
        size: 72,
      },
      { header: "流程", accessorKey: "runs", size: 68, cell: (c) => fmtNum(c.getValue() as number) },
      { header: "并行", accessorKey: "parallels", size: 56 },
      {
        header: "ME/TE",
        id: "mete",
        accessorFn: (r) => (r.me_level ?? r.me ?? 0) * 100 + (r.te_level ?? r.te ?? 0),
        size: 70,
        cell: (c) => `${c.row.original.me_level ?? c.row.original.me ?? 0}/${c.row.original.te_level ?? c.row.original.te ?? 0}`,
      },
      {
        header: "设施",
        accessorKey: "facility",
        size: 110,
        cell: (c) => String(c.getValue() ?? "—"),
      },
      {
        header: "执行人物",
        id: "char_name",
        accessorFn: (r) => r.char_name || r.character || "",
        size: 110,
        cell: (c) => (c.getValue() as string) || "—",
      },
      {
        header: "预估成本",
        id: "cost",
        accessorFn: (r) => Number(r.material_cost ?? 0),
        size: 105,
        cell: (c) => fmtIsk(Number(c.getValue() ?? 0)),
      },
      { header: "预估利润", accessorKey: "profit", size: 110, cell: (c) => fmtIsk(c.getValue() as number) },
      {
        header: "利润率",
        id: "margin",
        accessorFn: (r) => Number(r.margin ?? r.margin_pct ?? 0),
        size: 78,
        cell: (c) => {
          const v = Number(c.getValue() ?? 0);
          return <span className={v >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}>{v.toFixed(1)}%</span>;
        },
      },
      { header: "备注", accessorKey: "notes", size: 150 },
    ],
    []
  );

  const startableCols = useMemo<ColumnDef<IndustryPlanRow, unknown>[]>(
    () => [
      { header: "ID", accessorKey: "id", size: 60 },
      { header: "产品 / 蓝图", accessorKey: "product_name", size: 220 },
      { header: "流程", accessorKey: "runs", size: 70 },
      { header: "并行", accessorKey: "parallels", size: 60 },
      { header: "执行人物", id: "char", size: 110, cell: (c) => c.row.original.char_name || "—" },
      { header: "预估利润", accessorKey: "profit", size: 115, cell: (c) => fmtIsk(c.getValue() as number) },
      {
        header: "操作",
        id: "act",
        size: 90,
        enableSorting: false,
        cell: (c) => (
          <RhineButton size="compact" variant="primary" onClick={() => void handleStatusAction(c.row.original, "start")}>
            启动
          </RhineButton>
        ),
      },
    ],
    [statusFilter, categoryFilter]
  );

  const ganttMaxHours = useMemo(() => {
    let maxH = 24;
    for (const p of plans) {
      const sec = Number(p.calculated_time ?? p.duration_sec ?? 3600) || 3600;
      maxH = Math.max(maxH, Math.ceil(sec / 3600) + 4);
    }
    return Math.min(720, maxH);
  }, [plans]);

  return (
    <div className="flex flex-col w-full h-full p-3 gap-2.5 min-h-0">
      {/* 顶部工具栏 */}
      <div className="flex items-center justify-between gap-2 flex-wrap shrink-0">
        <div className="flex items-center gap-1.5 flex-wrap">
          <RhineButton variant={view === "table" ? "primary" : "default"} onClick={() => setView("table")}>
            计划数据 ({plans.length})
          </RhineButton>
          <RhineButton variant={view === "gantt" ? "primary" : "default"} onClick={() => setView("gantt")}>
            甘特排期
          </RhineButton>
          <RhineButton variant={view === "startable" ? "primary" : "default"} onClick={() => setView("startable")}>
            库存可开工 ({startablePlans.length})
          </RhineButton>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="ml-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]"
          >
            <option value="全部">全部状态</option>
            <option value="待排">待生产</option>
            <option value="运行中">生产中</option>
            <option value="待下线">待下线</option>
            <option value="已完成">已完成</option>
          </select>
          <select
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]"
          >
            <option value="">全部类别</option>
            <option value="manufacturing">制造</option>
            <option value="reaction">反应</option>
            <option value="research">研究 / 拷贝 / 发明</option>
          </select>

          <RhineButton variant="primary" icon="plus" onClick={() => setAddOpen(true)}>
            新增计划
          </RhineButton>
          <RhineButton icon="flask" onClick={() => setResearchOpen(true)}>
            研究 / 发明
          </RhineButton>
          <RhineButton
            title="按库存反查可开工蓝图功能将在阶段 3 接入 reverse_lookup，当前已禁用重复建单"
            onClick={() => {
              pushToast("暂未开放", "库存反查可开工将在阶段 3 接入 reverse_lookup，已阻止重复添加已有待排计划", "info");
              setStartableFillOpen(true);
            }}
          >
            可开工填充
          </RhineButton>
          {readyPlans.length > 0 && (
            <RhineButton icon="check" onClick={() => setCompleteTargets(readyPlans)}>
              批量下线 ({readyPlans.length})
            </RhineButton>
          )}
        </div>

        <div className="flex items-center gap-1.5 flex-wrap">
          <RhineButton size="compact" onClick={() => setSummaryKind("blueprints")}>
            蓝图汇总
          </RhineButton>
          <RhineButton size="compact" onClick={() => setSummaryKind("materials")}>
            填料汇总
          </RhineButton>
          <RhineButton size="compact" onClick={() => setSummaryKind("outputs")}>
            产出汇总
          </RhineButton>
          <RhineButton size="compact" onClick={() => setCharUsageOpen(true)}>
            人物占用
          </RhineButton>
          <RhineButton icon="arrows-clockwise" onClick={loadPlans}>
            刷新
          </RhineButton>
          <RhineButton icon="play" onClick={() => void openToolWindow("launcher", "/window/launcher", "产线启动小助手 (置顶)", 780, 620, true)}>
            启动小助手
          </RhineButton>
          <RhineButton icon="clipboard-text" onClick={() => void openToolWindow("procurement", "/window/procurement", "采购小助手 (置顶)", 860, 640, true)}>
            采购小助手
          </RhineButton>
          <RhineButton icon="flask" onClick={() => void openToolWindow("manufacturable", "/window/manufacturable", "可制造物品浏览器", 1040, 680, false)}>
            可制造浏览器
          </RhineButton>
        </div>
      </div>

      {/* 行内蓝图快速添加条（对齐 QML IndustryPage 快速输入框） */}
      <div className="flex items-center gap-2 shrink-0 flex-wrap text-[12px] px-2.5 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
        <span className="text-[var(--text-secondary)]">快速排产：</span>
        <div className="relative">
          <RhineSearchField
            value={quickQuery}
            onChange={setQuickQuery}
            onDebouncedChange={async (q) => {
              if (!q.trim()) {
                setQuickHits([]);
                return;
              }
              const list = await apiGet<SuggestHit[]>(`/api/query/suggest?q=${encodeURIComponent(q)}&limit=10`);
              setQuickHits(list || []);
            }}
            placeholder="输入产品名 / Type ID 快速加入..."
            className="w-72"
          />
          {quickHits.length > 0 && (
            <div className="absolute left-0 top-full mt-1 z-40 w-80 max-h-60 overflow-auto bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-2xl">
              {quickHits.map((h) => (
                <button
                  key={h.type_id}
                  type="button"
                  onClick={() => void handleQuickAdd(h)}
                  className="w-full text-left px-2.5 py-1.5 text-[12px] hover:bg-[var(--bg-hover)] flex items-center justify-between cursor-pointer border-b border-[var(--border)]/30 last:border-b-0"
                >
                  <span className="truncate">{h.zh_name || h.en_name}</span>
                  <span className="text-[10px] text-[var(--primary)] ml-2">+ 添加</span>
                </button>
              ))}
            </div>
          )}
        </div>
        <label className="flex items-center gap-1 text-[var(--text-secondary)]">
          流程
          <input
            type="number"
            min={1}
            value={quickRuns}
            onChange={(e) => setQuickRuns(Math.max(1, Number(e.target.value) || 1))}
            className="w-16 px-1.5 py-0.5 bg-[var(--bg-dark)] border border-[var(--border)] rounded-[2px] text-[var(--text-bright)]"
          />
        </label>
        <span className="ml-auto text-[11px] text-[var(--text-secondary)] tabular-nums">
          总计 {plans.length} 项 · 运行中 {runningPlans.length} · 待下线 {readyPlans.length} · 预估总利润{" "}
          <b className={totalProfit >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}>
            {fmtIsk(totalProfit, 1)}
          </b>
        </span>
      </div>

      {/* 主内容区 */}
      <RhineCard
        title={view === "table" ? "生产计划总表" : view === "gantt" ? "BOM 依赖甘特图" : "库存可开工建议"}
        className="flex-1 min-h-0"
        rhineFrame
        extra={
          view === "gantt" ? (
            <label className="flex items-center gap-2 text-[11px] text-[var(--text-secondary)]">
              时间粒度 ({ganttPxPerHour} px/h)
              <input
                type="range"
                min={4}
                max={60}
                value={ganttPxPerHour}
                onChange={(e) => setGanttPxPerHour(Number(e.target.value))}
                className="w-28 accent-[var(--primary)]"
              />
            </label>
          ) : view === "startable" ? (
            <RhineButton
              size="compact"
              variant="primary"
              icon="star"
              onClick={() => askAi("请结合我的机库库存与蓝图，列出当前立即可开工且利润率最高的生产方案")}
            >
              AI 推荐最优开工组合
            </RhineButton>
          ) : undefined
        }
      >
        {view === "table" ? (
          <RhineDataTable
            data={plans}
            columns={columns}
            persistKey="industry_plans"
            getRowId={(r) => String(r.id)}
            showSearchBar
            searchPlaceholder="按名称/人物/设施/备注筛选计划..."
            emptyText="暂无生产计划记录"
            getContextMenu={(row, selected) => {
              const st = row.status ?? "pending";
              const batchTargets = selected.length > 0 ? selected : [row];
              const readyBatch = batchTargets.filter((p) => isReadyStatus(p.status) || isRunningStatus(p.status));
              const items: { label: string; danger?: boolean; separator?: boolean; onClick?: () => void }[] = [
                { label: "编辑计划参数", onClick: () => setEditingPlan(row) },
                {
                  label: batchTargets.length > 1 ? `并行产线拆线 (${batchTargets.length} 项)` : "并行产线拆线",
                  onClick: () => setParallelTargets(batchTargets),
                },
                { label: "BOM 父级拆解排产", onClick: () => setDecomposeTarget(row) },
                { label: "查看单计划缺料", onClick: () => setMaterialsTarget(row) },
                { label: "T2 发明结果结算", onClick: () => setInventionOutcomeTarget(row) },
                { label: "查看成本核算", onClick: () => setCostPlanId(row.id) },
              ];
              if (st === "pending") {
                items.push({ label: "立即启动产线", onClick: () => void handleStatusAction(row, "start") });
                if ((row.parallels ?? 1) > 1) {
                  items.push({ label: "部分启动拆分", onClick: () => setPartialTarget(row) });
                }
              }
              if (isRunningStatus(st)) {
                items.push({ label: "撤销启动（返还材料）", onClick: () => void handleStatusAction(row, "revert") });
                items.push({
                  label: readyBatch.length > 1 ? `批量下线完成 (${readyBatch.length} 项)` : "直接下线完成",
                  onClick: () => setCompleteTargets(readyBatch.length > 0 ? readyBatch : [row]),
                });
              }
              if (isReadyStatus(st)) {
                items.push({
                  label: readyBatch.length > 1 ? `批量下线入库 (${readyBatch.length} 项)` : "下线入库完成",
                  onClick: () => setCompleteTargets(readyBatch.length > 0 ? readyBatch : [row]),
                });
              }
              items.push({
                label: "复制蓝图/产品名",
                onClick: () => void copyToClipboard(String(row.bp_name ?? row.product_name ?? "")),
              });
              items.push({
                label: "问 AI 优化此计划",
                onClick: () => askAi(`请帮我分析生产计划 #${row.id} (${row.product_name ?? row.bp_name}) 的利润与排产优化空间`),
              });
              items.push({ label: "删除计划（级联）", danger: true, onClick: () => void handleDelete(row) });
              return items;
            }}
          />
        ) : view === "gantt" ? (
          <div className="p-3 overflow-auto h-full">
            {plans.length === 0 ? (
              <div className="py-12 text-center text-[12px] text-[var(--text-secondary)]">暂无可排期计划</div>
            ) : (
              <div style={{ minWidth: 220 + ganttMaxHours * ganttPxPerHour }} className="space-y-1.5">
                {/* 刻度标尺 */}
                <div className="flex items-center border-b border-[var(--border)] pb-1 text-[10px] font-mono text-[var(--text-secondary)]">
                  <div className="w-52 shrink-0">产品 / 蓝图</div>
                  <div className="relative flex-1 h-4">
                    {Array.from({ length: Math.ceil(ganttMaxHours / 12) + 1 }, (_, i) => i * 12).map((h) => (
                      <span
                        key={h}
                        style={{ left: h * ganttPxPerHour }}
                        className="absolute top-0 border-l border-[var(--border)]/60 pl-1"
                      >
                        +{h}h
                      </span>
                    ))}
                  </div>
                </div>
                {plans.map((p) => {
                  const sec = Number(p.calculated_time ?? p.duration_sec ?? 3600) || 3600;
                  const hours = Math.max(0.2, sec / 3600);
                  const barW = Math.max(36, Math.round(hours * ganttPxPerHour));
                  const st = p.status ?? "pending";
                  const barColor = isReadyStatus(st)
                    ? "var(--accent-green)"
                    : isRunningStatus(st)
                    ? "var(--accent-yellow)"
                    : "var(--primary)";
                  return (
                    <div key={p.id} className="flex items-center text-[12px] h-6 hover:bg-[var(--row-hover-bg)]">
                      <div className="w-52 shrink-0 pr-2 truncate text-[var(--text-primary)]">
                        #{p.id} {p.product_name ?? p.bp_name}
                      </div>
                      <div className="relative flex-1 h-5 bg-[var(--bg-surface-light)]/60 border border-[var(--border)]/40 rounded-[2px]">
                        <div
                          className="h-full flex items-center px-2 text-[10px] text-[var(--text-on-primary)] font-medium rounded-[1px] truncate"
                          style={{ width: barW, backgroundColor: barColor }}
                          title={`${p.product_name ?? ""} · ${hours.toFixed(1)}h · 并行 ${p.parallels ?? 1}`}
                        >
                          {hours.toFixed(1)}h (×{p.parallels ?? 1})
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        ) : (
          <RhineDataTable
            data={startablePlans}
            columns={startableCols}
            persistKey="industry_startable"
            getRowId={(r) => String(r.id)}
            emptyText="当前没有待启动的生产计划"
          />
        )}
      </RhineCard>

      <AddPlanDialog
        open={addOpen}
        onOpenChange={setAddOpen}
        onCreated={() => {
          pushToast("已创建计划", "新计划已写入数据库", "success");
          loadPlans();
        }}
        onError={(t, d) => pushToast(t, d, "error")}
      />
      <PlanEditDialog
        open={Boolean(editingPlan)}
        plan={editingPlan}
        onOpenChange={(o) => !o && setEditingPlan(null)}
        onSaved={() => {
          pushToast("计划已更新", "参数已保存并重算指标", "success");
          loadPlans();
        }}
        onError={(t, d) => pushToast(t, d, "error")}
      />
      <CompletePlansDialog
        open={completeTargets.length > 0}
        plans={completeTargets}
        onOpenChange={(o) => !o && setCompleteTargets([])}
        onCompleted={(msg) => {
          pushToast("下线处理完成", msg, "success");
          loadPlans();
        }}
        onError={(t, d) => pushToast(t, d, "error")}
      />
      <CostBreakdownDialog open={costPlanId !== null} planId={costPlanId} onOpenChange={(o) => !o && setCostPlanId(null)} />
      <SummaryTableDialog open={summaryKind !== null} kind={summaryKind} onOpenChange={(o) => !o && setSummaryKind(null)} />
      <CharUsageDialog open={charUsageOpen} onOpenChange={setCharUsageOpen} />
      <ResearchCopyInventionDialog
        open={researchOpen}
        onOpenChange={setResearchOpen}
        onCreated={() => {
          pushToast("已加入计划", "研究/拷贝/发明计划已创建", "success");
          void loadPlans();
        }}
        onError={(m) => pushToast("创建计划失败", m, "error")}
      />
      <ParallelSplitDialog
        open={parallelTargets.length > 0}
        plans={parallelTargets}
        onOpenChange={(o) => !o && setParallelTargets([])}
        onApplied={() => {
          pushToast("并行数已更新", "已批量更新产线并行配置", "success");
          void loadPlans();
        }}
        onError={(m) => pushToast("更新并行失败", m, "error")}
      />
      <InventionOutcomeDialog
        open={inventionOutcomeTarget !== null}
        plan={inventionOutcomeTarget}
        onOpenChange={(o) => !o && setInventionOutcomeTarget(null)}
        onCompleted={() => {
          pushToast("发明结算完成", "已登记 T2 蓝图产出并更新状态", "success");
          void loadPlans();
        }}
        onError={(m) => pushToast("发明结算失败", m, "error")}
      />
      <PlanMaterialsDialog
        open={materialsTarget !== null}
        plan={materialsTarget}
        onOpenChange={(o) => !o && setMaterialsTarget(null)}
        onCopied={() => pushToast("已复制缺料清单", "可直接粘贴至游戏内批量购买", "success")}
      />
      <StartableFillDialog
        open={startableFillOpen}
        candidates={[]}
        onOpenChange={setStartableFillOpen}
        onCreated={(n) => {
          pushToast("已批量排产", `成功加入 ${n} 条可开工制造计划`, "success");
          void loadPlans();
        }}
        onError={(m) => pushToast("批量排产失败", m, "error")}
      />
      <ParentDecomposeDialog
        open={decomposeTarget !== null}
        plan={decomposeTarget}
        onOpenChange={(o) => !o && setDecomposeTarget(null)}
        onCreated={() => {
          pushToast("BOM 拆解完成", "已批量生成子制造计划", "success");
          void loadPlans();
        }}
        onError={(m) => pushToast("BOM 拆解失败", m, "error")}
      />
      <PartialStartDialog
        open={Boolean(partialTarget)}
        plan={partialTarget}
        onOpenChange={(o) => !o && setPartialTarget(null)}
        onStarted={() => {
          pushToast("部分启动成功", "已拆分并启动指定产线", "success");
          loadPlans();
        }}
        onError={(t, d) => pushToast(t, d, "error")}
      />
    </div>
  );
};
