/**
 * 工业制造主工作台 IndustryPage：数据表 / 甘特图 / 可开工 3 视图，集成完整 CRUD、状态流转、汇总弹窗与置顶小助手入口。
 */

import React, { useEffect, useMemo, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { copyToClipboard, openToolWindow } from "../../lib/desktop";
import { RhineBadge, RhineButton, RhineCard } from "../../components/ui/RhineControls";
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
const isDoneStatus = (st?: string) => st === "completed" || st === "done";

export const IndustryPage: React.FC = () => {
  const pushToast = useShellStore((s) => s.pushToast);
  const askAi = useShellStore((s) => s.askAi);

  const [view, setView] = useState<"table" | "gantt" | "startable">("table");
  const [statusFilter, setStatusFilter] = useState<string>("全部");
  const [plans, setPlans] = useState<IndustryPlanRow[]>([]);

  const [addOpen, setAddOpen] = useState(false);
  const [editingPlan, setEditingPlan] = useState<IndustryPlanRow | null>(null);
  const [costPlanId, setCostPlanId] = useState<number | null>(null);
  const [completeTargets, setCompleteTargets] = useState<IndustryPlanRow[]>([]);
  const [partialTarget, setPartialTarget] = useState<IndustryPlanRow | null>(null);
  const [summaryKind, setSummaryKind] = useState<"blueprints" | "materials" | "outputs" | null>(null);
  const [charUsageOpen, setCharUsageOpen] = useState(false);

  const loadPlans = () => {
    const query = statusFilter === "全部" ? "" : `?status=${encodeURIComponent(statusFilter)}`;
    void apiGet<{ items?: IndustryPlanRow[] }>(`/api/industry/plans${query}`)
      .then((res) => setPlans(res.items || (Array.isArray(res) ? res : [])))
      .catch((err) => pushToast("读取计划失败", String(err), "error"));
  };

  useEffect(() => {
    loadPlans();
  }, [statusFilter]);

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

  const columns = useMemo<ColumnDef<IndustryPlanRow, unknown>[]>(
    () => [
      { header: "ID", accessorKey: "id", size: 60 },
      {
        header: "产品 / 蓝图",
        accessorKey: "product_name",
        size: 220,
        cell: (c) => String(c.getValue() ?? c.row.original.bp_name ?? "—"),
      },
      {
        header: "状态",
        accessorKey: "status",
        size: 86,
        cell: (c) => {
          const st = String(c.getValue() ?? "pending");
          const meta = STATUS_BADGE[st] ?? { label: st, tone: "neutral" as const };
          return <RhineBadge tone={meta.tone}>{meta.label}</RhineBadge>;
        },
      },
      { header: "流程", accessorKey: "runs", size: 70, cell: (c) => fmtNum(c.getValue() as number) },
      { header: "并行", accessorKey: "parallels", size: 60 },
      {
        header: "ME/TE",
        id: "mete",
        size: 76,
        cell: (c) => `${c.row.original.me_level ?? c.row.original.me ?? 0}/${c.row.original.te_level ?? c.row.original.te ?? 0}`,
      },
      {
        header: "执行人物",
        id: "char_name",
        size: 120,
        cell: (c) => c.row.original.char_name || c.row.original.character || "—",
      },
      { header: "预估利润", accessorKey: "profit", size: 115, cell: (c) => fmtIsk(c.getValue() as number) },
      {
        header: "利润率",
        id: "margin",
        size: 82,
        cell: (c) => {
          const v = Number(c.row.original.margin ?? c.row.original.margin_pct ?? 0);
          return <span className={v >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}>{v.toFixed(1)}%</span>;
        },
      },
      { header: "备注", accessorKey: "notes", size: 170 },
    ],
    []
  );

  return (
    <div className="flex flex-col w-full h-full p-3 gap-3 min-h-0">
      <div className="flex items-center justify-between gap-2 flex-wrap shrink-0">
        <div className="flex items-center gap-1.5 flex-wrap">
          <RhineButton variant={view === "table" ? "primary" : "default"} onClick={() => setView("table")}>
            计划数据 ({plans.length})
          </RhineButton>
          <RhineButton variant={view === "gantt" ? "primary" : "default"} onClick={() => setView("gantt")}>
            甘特排期
          </RhineButton>
          <RhineButton variant={view === "startable" ? "primary" : "default"} onClick={() => setView("startable")}>
            库存可开工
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

          <RhineButton variant="primary" icon="plus" onClick={() => setAddOpen(true)}>
            新增计划
          </RhineButton>
          {readyPlans.length > 0 && (
            <RhineButton icon="check-circle" onClick={() => setCompleteTargets(readyPlans)}>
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

      <RhineCard title={view === "table" ? "生产计划总表" : view === "gantt" ? "BOM 依赖甘特图" : "库存可开工建议"} className="flex-1 min-h-0" rhineFrame>
        {view === "table" ? (
          <RhineDataTable
            data={plans}
            columns={columns}
            persistKey="industry_plans"
            emptyText="暂无生产计划记录"
            getContextMenu={(row) => {
              const st = row.status ?? "pending";
              const items = [
                { label: "编辑计划参数", onClick: () => setEditingPlan(row) },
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
                items.push({ label: "直接下线完成", onClick: () => setCompleteTargets([row]) });
              }
              if (isReadyStatus(st)) {
                items.push({ label: "下线入库完成", onClick: () => setCompleteTargets([row]) });
              }
              items.push({
                label: "复制蓝图/产品名",
                onClick: () => void copyToClipboard(String(row.bp_name ?? row.product_name ?? "")),
              });
              items.push({
                label: "问 AI 优化此计划",
                onClick: () => askAi(`请帮我分析生产计划 #${row.id} (${row.product_name ?? row.bp_name}) 的利润与排产优化空间`),
              });
              if (!isDoneStatus(st) || true) {
                items.push({ label: "删除计划（级联）", onClick: () => void handleDelete(row) });
              }
              return items;
            }}
          />
        ) : view === "gantt" ? (
          <div className="p-3 overflow-auto h-full space-y-2">
            {plans.length === 0 ? (
              <div className="py-12 text-center text-[12px] text-[var(--text-secondary)]">暂无可排期计划</div>
            ) : (
              plans.slice(0, 40).map((p) => {
                const sec = Number(p.calculated_time ?? p.duration_sec ?? 3600) || 3600;
                const hours = Math.max(0.1, sec / 3600);
                const widthPct = Math.min(100, Math.max(8, (hours / 48) * 100));
                return (
                  <div key={p.id} className="flex items-center gap-3 text-[12px]">
                    <div className="w-48 truncate text-[var(--text-secondary)]">{p.product_name ?? p.bp_name ?? `#${p.id}`}</div>
                    <div className="flex-1 h-5 bg-[var(--bg-surface-light)] border border-[var(--border)]/50 rounded-[2px] overflow-hidden">
                      <div
                        className="h-full flex items-center px-2 text-[10px] text-[var(--text-on-primary)] font-medium bg-[var(--primary)]/85"
                        style={{ width: `${widthPct}%` }}
                      >
                        {hours.toFixed(1)}h
                      </div>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        ) : (
          <div className="p-6 text-center text-[12px] text-[var(--text-secondary)] space-y-3">
            <div>基于当前机库库存与蓝图组合，一键筛选可立即开工的生产计划。</div>
            <RhineButton variant="primary" icon="star" onClick={() => askAi("请结合我的机库库存与蓝图，列出当前立即可开工且利润率最高的生产方案")}>
              调用 AI 生成可开工清单
            </RhineButton>
          </div>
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
