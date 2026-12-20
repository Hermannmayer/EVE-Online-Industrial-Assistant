/**
 * 独立工具窗口集合：LauncherWindow（产线启动小助手）与 ProcurementWindow（采购小助手）。
 */

import React, { useEffect, useState } from "react";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { copyToClipboard, setToolOnTop } from "../../lib/desktop";
import { RhineBadge, RhineButton, RhineCard, RhineSplitView } from "../../components/ui/RhineControls";
import {
  CompletePlansDialog,
  PartialStartDialog,
  type IndustryPlanRow,
} from "../../components/dialogs/IndustryDialogs";
import { useShellStore } from "../../stores/useShellStore";

interface OccupancyLine {
  line: string;
  label: string;
  active: number;
  max: number;
  cap: number;
}

interface OccupancyRow {
  name: string;
  statusText: string;
  statusToken: string;
  lines: OccupancyLine[];
}

interface LauncherPayload {
  occupancy?: {
    summary?: string;
    slot_total?: number;
    rows?: OccupancyRow[];
  };
  plans?: IndustryPlanRow[];
}

function fmtHms(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}`;
}

export const LauncherWindow: React.FC = () => {
  const pushToast = useShellStore((s) => s.pushToast);
  const [onTop, setOnTop] = useState(true);
  const [data, setData] = useState<LauncherPayload>({});
  const [tickOffset, setTickOffset] = useState(0);
  const [charFilter, setCharFilter] = useState("");
  const [partialTarget, setPartialTarget] = useState<IndustryPlanRow | null>(null);
  const [completeTargets, setCompleteTargets] = useState<IndustryPlanRow[]>([]);

  const loadLauncher = () => {
    const q = charFilter ? `?char_name=${encodeURIComponent(charFilter)}` : "";
    void apiGet<LauncherPayload>(`/api/industry/launcher${q}`)
      .then((res) => {
        setData(res);
        setTickOffset(0);
      })
      .catch((err) => pushToast("刷新启动台失败", String(err), "error"));
  };

  useEffect(() => {
    loadLauncher();
  }, [charFilter]);

  useEffect(() => {
    const timer = window.setInterval(() => setTickOffset((t) => t + 1), 1000);
    return () => window.clearInterval(timer);
  }, []);

  const toggleOnTop = async () => {
    const next = !onTop;
    setOnTop(next);
    const ok = await setToolOnTop("launcher", next);
    if (!ok) pushToast("置顶切换", "当前浏览器模式不支持 OS 级置顶", "info");
  };

  const runAction = async (plan: IndustryPlanRow, action: "start" | "revert") => {
    try {
      const res = await apiSend<{ ok?: boolean; message?: string }>("POST", `/api/industry/plans/${plan.id}/status`, {
        action,
      });
      if (res.ok) {
        pushToast(action === "start" ? "已启动" : "已撤销", `#${plan.id} ${plan.product_name ?? ""}`, "success");
        loadLauncher();
      } else {
        pushToast("操作未生效", res.message || "状态流转失败", "warning");
      }
    } catch (err) {
      pushToast("请求失败", String(err), "error");
    }
  };

  const editNote = async (plan: IndustryPlanRow) => {
    const next = window.prompt(`编辑计划 #${plan.id} 备注`, plan.notes ?? "");
    if (next === null) return;
    try {
      await apiSend("PATCH", `/api/industry/plans/${plan.id}`, { notes: next });
      pushToast("备注已更新", `#${plan.id}`, "success");
      loadLauncher();
    } catch (err) {
      pushToast("备注保存失败", String(err), "error");
    }
  };

  const occupancyRows = data.occupancy?.rows ?? [];
  const plans = data.plans ?? [];

  return (
    <div className="flex flex-col w-screen h-screen bg-[var(--bg-dark)] text-[var(--text-primary)] p-2.5 gap-2.5 min-h-0">
      <div className="flex items-center justify-between gap-2 shrink-0">
        <div className="flex items-center gap-2 min-w-0">
          <span className="inline-block w-2 h-2 bg-[var(--primary)]" />
          <span className="text-[13px] font-semibold text-[var(--text-bright)] truncate">产线启动小助手</span>
          <span className="text-[11px] text-[var(--text-secondary)] truncate">{data.occupancy?.summary ?? ""}</span>
        </div>
        <div className="flex items-center gap-1.5 shrink-0">
          <select
            value={charFilter}
            onChange={(e) => setCharFilter(e.target.value)}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-0.5 text-[11px]"
          >
            <option value="">全部人物</option>
            {occupancyRows.map((r) => (
              <option key={r.name} value={r.name}>
                {r.name}
              </option>
            ))}
          </select>
          <RhineButton size="compact" variant={onTop ? "primary" : "default"} onClick={() => void toggleOnTop()}>
            {onTop ? "已置顶" : "置顶"}
          </RhineButton>
          <RhineButton size="compact" icon="arrows-clockwise" onClick={loadLauncher}>
            刷新
          </RhineButton>
        </div>
      </div>

      {/* 产线占用条 */}
      {occupancyRows.length > 0 && (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5 shrink-0">
          {occupancyRows.map((r) => (
            <div key={r.name} className="px-2.5 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-1">
              <div className="flex items-center justify-between text-[11px]">
                <span className="font-medium text-[var(--text-bright)] truncate">{r.name}</span>
                <RhineBadge tone={r.statusToken === "ACCENT_RED" ? "red" : r.statusToken === "ACCENT_GREEN" ? "green" : "primary"}>
                  {r.statusText}
                </RhineBadge>
              </div>
              <div className="flex items-center gap-2 text-[10px] text-[var(--text-secondary)]">
                {r.lines.map((ln) => {
                  const pct = ln.max > 0 ? Math.min(100, (ln.active / ln.max) * 100) : 0;
                  return (
                    <div key={ln.line} className="flex-1 space-y-0.5">
                      <div className="flex justify-between">
                        <span>{ln.label}</span>
                        <span>
                          {ln.active}/{ln.max}
                        </span>
                      </div>
                      <div className="h-1.5 bg-[var(--bg-dark)] rounded-[1px] overflow-hidden">
                        <div
                          className={`h-full ${ln.active > ln.max ? "bg-[var(--accent-red)]" : "bg-[var(--primary)]"}`}
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* 5 态互斥动作槽列表 */}
      <RhineCard title={`产线队列 (${plans.length})`} className="flex-1 min-h-0" rhineFrame>
        <div className="h-full overflow-auto divide-y divide-[var(--border)]/50">
          {plans.length === 0 ? (
            <div className="py-10 text-center text-[12px] text-[var(--text-secondary)]">当前无匹配产线</div>
          ) : (
            plans.map((p) => {
              const st = p.status ?? "pending";
              const isRunning = st === "in_progress" || st === "running";
              const isReady = st === "ready" || st === "completing";
              const isDone = st === "completed" || st === "done";
              const isPendingShort = st === "pending" && Number(p.shortfall_count ?? 0) > 0;
              const liveRem = p.remaining_sec !== null && p.remaining_sec !== undefined ? Number(p.remaining_sec) - tickOffset : null;
              const remText = liveRem !== null ? (liveRem <= 0 ? "已超时" : fmtHms(liveRem)) : p.remaining_text ?? "";

              return (
                <div
                  key={p.id}
                  onContextMenu={(e) => {
                    e.preventDefault();
                    if (st === "pending" && (p.parallels ?? 1) > 1) {
                      setPartialTarget(p);
                    } else {
                      void editNote(p);
                    }
                  }}
                  title="右键：待生产且并行>1 可部分启动，其余可编辑备注"
                  className="px-2.5 py-2 flex items-center justify-between gap-2 hover:bg-[var(--bg-hover)]/35 text-[12px]"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1.5">
                      <span className="text-[10px] text-[var(--text-secondary)]">#{p.id}</span>
                      <span className="truncate font-medium text-[var(--text-bright)]">{p.product_name ?? p.bp_name ?? "—"}</span>
                      <RhineBadge tone="neutral">
                        {p.runs ?? 1}×{p.parallels ?? 1}
                      </RhineBadge>
                    </div>
                    <div className="flex items-center gap-2 text-[11px] text-[var(--text-secondary)] mt-0.5 truncate">
                      <span>{p.char_name || p.character || "未分配人物"}</span>
                      {p.notes && <span className="text-[var(--accent-cyan)] truncate">· {p.notes}</span>}
                    </div>
                  </div>

                  {/* 5 态互斥动作槽 */}
                  <div className="flex items-center gap-1.5 shrink-0">
                    {isDone ? (
                      <RhineBadge tone="primary">已完成</RhineBadge>
                    ) : isReady ? (
                      <>
                        <RhineBadge tone="green">待下线</RhineBadge>
                        <RhineButton size="compact" variant="primary" onClick={() => setCompleteTargets([p])}>
                          完成入库
                        </RhineButton>
                      </>
                    ) : isRunning ? (
                      <>
                        <RhineBadge tone={liveRem !== null && liveRem <= 0 ? "red" : "yellow"}>{remText || "运行中"}</RhineBadge>
                        <RhineButton size="compact" onClick={() => void runAction(p, "revert")}>
                          撤销
                        </RhineButton>
                        <RhineButton size="compact" variant="primary" onClick={() => setCompleteTargets([p])}>
                          下线
                        </RhineButton>
                      </>
                    ) : isPendingShort ? (
                      <>
                        <RhineBadge tone="red">缺料 {p.shortfall_count} 种</RhineBadge>
                        <RhineButton size="compact" onClick={() => void runAction(p, "start")}>
                          强启
                        </RhineButton>
                      </>
                    ) : (
                      <>
                        <RhineBadge tone="cyan">待启动</RhineBadge>
                        {(p.parallels ?? 1) > 1 && (
                          <RhineButton size="compact" onClick={() => setPartialTarget(p)}>
                            拆分
                          </RhineButton>
                        )}
                        <RhineButton size="compact" variant="primary" onClick={() => void runAction(p, "start")}>
                          启动
                        </RhineButton>
                      </>
                    )}
                  </div>
                </div>
              );
            })
          )}
        </div>
      </RhineCard>

      <PartialStartDialog
        open={Boolean(partialTarget)}
        plan={partialTarget}
        onOpenChange={(o) => !o && setPartialTarget(null)}
        onStarted={() => {
          pushToast("部分启动成功", "已拆分产线", "success");
          loadLauncher();
        }}
        onError={(t, d) => pushToast(t, d, "error")}
      />
      <CompletePlansDialog
        open={completeTargets.length > 0}
        plans={completeTargets}
        onOpenChange={(o) => !o && setCompleteTargets([])}
        onCompleted={(msg) => {
          pushToast("下线完成", msg, "success");
          loadLauncher();
        }}
        onError={(t, d) => pushToast(t, d, "error")}
      />
    </div>
  );
};

interface ProcurementRow {
  type_id?: number;
  name?: string;
  type_name?: string;
  needed?: number;
  in_stock?: number;
  to_buy?: number;
  price?: number;
  make_cost?: number | null;
  total?: number;
  volume?: number;
}

interface ProcurementPayload {
  title?: string;
  summary?: string;
  complete_all_text?: string;
  need_buy?: ProcurementRow[];
  in_stock?: ProcurementRow[];
  clipboard_text?: string;
  ready_plan_ids?: number[];
}

const ProcurementTable: React.FC<{
  rows: ProcurementRow[];
  emptyText: string;
  onDoubleClickRow: (row: ProcurementRow) => void;
}> = ({ rows, emptyText, onDoubleClickRow }) =>
  rows.length === 0 ? (
    <div className="py-8 text-center text-[12px] text-[var(--text-secondary)]">{emptyText}</div>
  ) : (
    <div className="h-full overflow-auto">
      <table className="w-full text-[12px] border-collapse">
        <thead className="sticky top-0 bg-[var(--bg-surface)] text-[11px] text-[var(--text-secondary)]">
          <tr>
            <th className="px-2 py-1 text-left border-b border-[var(--border)]">材料</th>
            <th className="px-2 py-1 text-right border-b border-[var(--border)]">需求</th>
            <th className="px-2 py-1 text-right border-b border-[var(--border)]">库存</th>
            <th className="px-2 py-1 text-right border-b border-[var(--border)]">需买</th>
            <th className="px-2 py-1 text-right border-b border-[var(--border)]">单价</th>
            <th className="px-2 py-1 text-right border-b border-[var(--border)]">金额</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-[var(--border)]/45">
          {rows.map((r, i) => (
            <tr
              key={`${r.type_id ?? i}`}
              onDoubleClick={() => onDoubleClickRow(r)}
              title="双击复制单条采购数量"
              className="hover:bg-[var(--bg-hover)]/45 cursor-pointer"
            >
              <td className="px-2 py-1 truncate max-w-[200px]">{r.name ?? r.type_name ?? r.type_id ?? "—"}</td>
              <td className="px-2 py-1 text-right">{fmtNum(r.needed)}</td>
              <td className="px-2 py-1 text-right">{fmtNum(r.in_stock)}</td>
              <td className={`px-2 py-1 text-right font-medium ${Number(r.to_buy ?? 0) > 0 ? "text-[var(--accent-yellow)]" : "text-[var(--accent-green)]"}`}>
                {fmtNum(r.to_buy)}
              </td>
              <td className="px-2 py-1 text-right">{fmtIsk(r.price)}</td>
              <td className="px-2 py-1 text-right">{fmtIsk(r.total)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );

export const ProcurementWindow: React.FC = () => {
  const pushToast = useShellStore((s) => s.pushToast);
  const [onTop, setOnTop] = useState(true);
  const [hub, setHub] = useState("Jita");
  const [priceType, setPriceType] = useState<"sell" | "buy">("sell");
  const [data, setData] = useState<ProcurementPayload>({});
  const [completingAll, setCompletingAll] = useState(false);

  const loadData = () => {
    void apiGet<ProcurementPayload>(`/api/industry/procurement?hub=${encodeURIComponent(hub)}&price_type=${priceType}`)
      .then((res) => setData(res))
      .catch((err) => pushToast("读取待采购失败", String(err), "error"));
  };

  useEffect(() => {
    loadData();
  }, [hub, priceType]);

  const toggleOnTop = async () => {
    const next = !onTop;
    setOnTop(next);
    const ok = await setToolOnTop("procurement", next);
    if (!ok) pushToast("置顶切换", "当前浏览器模式不支持 OS 级置顶", "info");
  };

  const copyLine = async (row: ProcurementRow) => {
    const name = row.name ?? row.type_name ?? String(row.type_id ?? "");
    const text = `${name}* ${Math.ceil(Number(row.to_buy ?? row.needed ?? 0))}`;
    await copyToClipboard(text);
    pushToast("已复制条目", text, "success");
  };

  const copyAll = async () => {
    const text = data.clipboard_text ?? "";
    if (!text) {
      pushToast("无需复制", "当前没有待采购材料", "info");
      return;
    }
    await copyToClipboard(text);
    pushToast("已复制采购清单", `共 ${(data.need_buy ?? []).length} 种材料`, "success");
  };

  const completeAllReady = async () => {
    const ids = data.ready_plan_ids ?? [];
    if (ids.length === 0) return;
    setCompletingAll(true);
    let okCount = 0;
    for (const id of ids) {
      try {
        const res = await apiSend<{ ok?: boolean }>("POST", `/api/industry/plans/${id}/status`, { action: "complete" });
        if (res.ok) okCount += 1;
      } catch {
        // 单条失败继续处理其余计划
      }
    }
    setCompletingAll(false);
    pushToast("批量下线结束", `成功完成 ${okCount}/${ids.length} 项待下线计划`, okCount > 0 ? "success" : "warning");
    loadData();
  };

  const needBuy = data.need_buy ?? [];
  const inStock = data.in_stock ?? [];

  return (
    <div className="flex flex-col w-screen h-screen bg-[var(--bg-dark)] text-[var(--text-primary)] p-2.5 gap-2.5 min-h-0">
      <div className="flex items-center justify-between gap-2 shrink-0 flex-wrap">
        <div className="flex items-center gap-2 min-w-0">
          <span className="inline-block w-2 h-2 bg-[var(--accent-yellow)]" />
          <span className="text-[13px] font-semibold text-[var(--text-bright)] truncate">{data.title || "采购小助手"}</span>
        </div>
        <div className="flex items-center gap-1.5 shrink-0">
          <select
            value={hub}
            onChange={(e) => setHub(e.target.value)}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[11px]"
          >
            {["Jita", "Amarr", "Dodixie", "Rens", "Hek"].map((h) => (
              <option key={h} value={h}>
                {h}
              </option>
            ))}
          </select>
          <select
            value={priceType}
            onChange={(e) => setPriceType(e.target.value as "sell" | "buy")}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[11px]"
          >
            <option value="sell">卖单价</option>
            <option value="buy">买单价</option>
          </select>
          <RhineButton size="compact" icon="copy" onClick={() => void copyAll()}>
            复制清单
          </RhineButton>
          {data.complete_all_text && (
            <RhineButton size="compact" variant="primary" disabled={completingAll} onClick={() => void completeAllReady()}>
              {completingAll ? "完成中..." : data.complete_all_text}
            </RhineButton>
          )}
          <RhineButton size="compact" variant={onTop ? "primary" : "default"} onClick={() => void toggleOnTop()}>
            {onTop ? "已置顶" : "置顶"}
          </RhineButton>
          <RhineButton size="compact" icon="arrows-clockwise" onClick={loadData}>
            刷新
          </RhineButton>
        </div>
      </div>

      <div className="flex-1 min-h-0">
        <RhineSplitView
          direction="vertical"
          initialRatio={0.6}
          first={
            <RhineCard title={`需采购 (${needBuy.length}) · 双击复制`} className="h-full" rhineFrame>
              <ProcurementTable rows={needBuy} emptyText="所有材料均已备足" onDoubleClickRow={(r) => void copyLine(r)} />
            </RhineCard>
          }
          second={
            <RhineCard title={`已备足 (${inStock.length})`} className="h-full">
              <ProcurementTable rows={inStock} emptyText="暂无已备足材料" onDoubleClickRow={(r) => void copyLine(r)} />
            </RhineCard>
          }
        />
      </div>

      <div className="px-2.5 py-1 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] text-[11px] text-[var(--text-secondary)] shrink-0 truncate">
        {data.summary || "加载汇总中..."}
      </div>
    </div>
  );
};
