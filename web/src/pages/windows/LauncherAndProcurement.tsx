/**
 * 独立工具窗口集合：LauncherWindow（产线启动小助手）与 ProcurementWindow（采购小助手）。
 */

import React, { useEffect, useMemo, useRef, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { copyToClipboard, setToolOnTop } from "../../lib/desktop";
import {
  RhineBadge,
  RhineButton,
  RhineCard,
  RhineInput,
  RhineSplitView,
} from "../../components/ui/RhineControls";
import { RhineDialog } from "../../components/ui/RhineDialog";
import { RhineDataTable, type TableContextItem } from "../../components/table/RhineDataTable";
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

const LAUNCHER_CATEGORIES = [
  { value: "", label: "全部产线" },
  { value: "manufacturing", label: "制造" },
  { value: "reaction", label: "反应" },
  { value: "research", label: "研究" },
  { value: "copying", label: "拷贝" },
  { value: "invention", label: "发明" },
];

export const LauncherWindow: React.FC = () => {
  const pushToast = useShellStore((s) => s.pushToast);
  const hydrate = useShellStore((s) => s.hydrate);
  const launcherEventTick = useShellStore(
    (s) =>
      (s.eventVersion.plans_changed || 0) +
      (s.eventVersion.inventory_changed || 0) +
      (s.eventVersion.prices_updated || 0)
  );
  const settingsTick = useShellStore((s) => s.eventVersion.settings_changed || 0);
  const prevLauncherTick = useRef(launcherEventTick);
  const prevSettingsTick = useRef(settingsTick);
  const [onTop, setOnTop] = useState(true);
  const [data, setData] = useState<LauncherPayload>({});
  const [tickOffset, setTickOffset] = useState(0);
  const [charFilter, setCharFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [showOccupancy, setShowOccupancy] = useState(true);
  const [partialTarget, setPartialTarget] = useState<IndustryPlanRow | null>(null);
  const [completeTargets, setCompleteTargets] = useState<IndustryPlanRow[]>([]);
  const [noteTarget, setNoteTarget] = useState<IndustryPlanRow | null>(null);
  const [noteDraft, setNoteDraft] = useState("");
  const [ctxMenu, setCtxMenu] = useState<{ x: number; y: number; plan: IndustryPlanRow } | null>(null);

  const loadLauncher = () => {
    const params = new URLSearchParams();
    if (charFilter) params.set("char_name", charFilter);
    if (categoryFilter) params.set("category", categoryFilter);
    const qs = params.toString() ? `?${params.toString()}` : "";
    void apiGet<LauncherPayload>(`/api/industry/launcher${qs}`)
      .then((res) => {
        setData(res);
        setTickOffset(0);
      })
      .catch((err) => pushToast("刷新启动台失败", String(err), "error"));
  };

  useEffect(() => {
    loadLauncher();
  }, [charFilter, categoryFilter]);

  useEffect(() => {
    if (prevLauncherTick.current === launcherEventTick) return;
    prevLauncherTick.current = launcherEventTick;
    loadLauncher();
  }, [launcherEventTick]);

  useEffect(() => {
    if (prevSettingsTick.current === settingsTick) return;
    prevSettingsTick.current = settingsTick;
    void hydrate();
  }, [settingsTick, hydrate]);

  useEffect(() => {
    const timer = window.setInterval(() => setTickOffset((t) => t + 1), 1000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    if (!ctxMenu) return;
    const onDown = () => setCtxMenu(null);
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setCtxMenu(null);
    };
    window.addEventListener("mousedown", onDown);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("mousedown", onDown);
      window.removeEventListener("keydown", onKey);
    };
  }, [ctxMenu]);

  const toggleOnTop = async () => {
    const next = !onTop;
    setOnTop(next);
    const ok = await setToolOnTop("launcher", next);
    if (!ok) pushToast("置顶切换", "当前浏览器模式不支持 OS 级置顶", "info");
  };

  const runAction = async (plan: IndustryPlanRow, action: "start" | "revert", extra?: Record<string, unknown>) => {
    try {
      const res = await apiSend<{ ok?: boolean; message?: string }>("POST", `/api/industry/plans/${plan.id}/status`, {
        action,
        ...(extra ?? {}),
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

  const changeExecutor = async (plan: IndustryPlanRow, charName: string) => {
    try {
      await apiSend("PATCH", `/api/industry/plans/${plan.id}`, { char_name: charName });
      pushToast("执行人已更新", `#${plan.id} → ${charName || "未分配"}`, "success");
      loadLauncher();
    } catch (err) {
      pushToast("更新执行人失败", String(err), "error");
    }
  };

  const openNoteDialog = (plan: IndustryPlanRow) => {
    setNoteTarget(plan);
    setNoteDraft(plan.notes ?? "");
  };

  const saveNote = async () => {
    if (!noteTarget) return;
    try {
      await apiSend("PATCH", `/api/industry/plans/${noteTarget.id}`, { notes: noteDraft });
      pushToast("备注已更新", `#${noteTarget.id}`, "success");
      setNoteTarget(null);
      loadLauncher();
    } catch (err) {
      pushToast("备注保存失败", String(err), "error");
    }
  };

  const occupancyRows = data.occupancy?.rows ?? [];
  const plans = data.plans ?? [];

  return (
    <div className="flex flex-col w-screen h-screen bg-[var(--bg-dark)] text-[var(--text-primary)] p-2.5 gap-2.5 min-h-0">
      <div className="flex items-center justify-between gap-2 shrink-0 flex-wrap">
        <div className="flex items-center gap-2 min-w-0">
          <span className="inline-block w-2 h-2 bg-[var(--primary)]" />
          <span className="text-[13px] font-semibold text-[var(--text-bright)] truncate">产线启动小助手</span>
          <span className="text-[11px] text-[var(--text-secondary)] truncate">{data.occupancy?.summary ?? ""}</span>
        </div>
        <div className="flex items-center gap-1.5 shrink-0 flex-wrap">
          <select
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-0.5 text-[11px]"
          >
            {LAUNCHER_CATEGORIES.map((c) => (
              <option key={c.value} value={c.value}>
                {c.label}
              </option>
            ))}
          </select>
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
          <RhineButton
            size="compact"
            onClick={() => setShowOccupancy((v) => !v)}
            title={showOccupancy ? "折叠人物占用面板" : "展开人物占用面板"}
          >
            {showOccupancy ? "− 占用" : "+ 占用"}
          </RhineButton>
          <RhineButton size="compact" variant={onTop ? "primary" : "default"} onClick={() => void toggleOnTop()}>
            {onTop ? "已置顶" : "置顶"}
          </RhineButton>
          <RhineButton size="compact" icon="arrows-clockwise" onClick={loadLauncher}>
            刷新
          </RhineButton>
        </div>
      </div>

      {/* 可折叠产线占用条 */}
      {showOccupancy && occupancyRows.length > 0 && (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5 shrink-0 max-h-40 overflow-auto">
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
              const curChar = p.char_name || p.character || "";

              return (
                <div
                  key={p.id}
                  onContextMenu={(e) => {
                    e.preventDefault();
                    setCtxMenu({ x: e.clientX, y: e.clientY, plan: p });
                  }}
                  title="点击复制蓝图/产物名，右键打开菜单（添加备注 / 部分启动 / 状态操作）"
                  className="px-2.5 py-2 flex items-center justify-between gap-2 hover:bg-[var(--bg-hover)]/35 text-[12px]"
                >
                  <div
                    className="min-w-0 flex-1 cursor-pointer"
                    onClick={() => {
                      const copyName = p.bp_name || p.product_name || "";
                      if (!copyName) return;
                      void copyToClipboard(copyName);
                      pushToast("已复制名称", copyName, "success");
                    }}
                  >
                    <div className="flex items-center gap-1.5">
                      <span className="text-[10px] text-[var(--text-secondary)]">#{p.id}</span>
                      <span className="truncate font-medium text-[var(--text-bright)]">{p.product_name ?? p.bp_name ?? "—"}</span>
                      <RhineBadge tone="neutral">
                        {p.runs ?? 1}×{p.parallels ?? 1}
                      </RhineBadge>
                    </div>
                    <div className="flex items-center gap-2 text-[11px] text-[var(--text-secondary)] mt-0.5">
                      <select
                        value={curChar}
                        disabled={isDone}
                        onChange={(e) => void changeExecutor(p, e.target.value)}
                        onClick={(e) => e.stopPropagation()}
                        className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0 text-[10px] text-[var(--text-primary)] max-w-[120px]"
                      >
                        <option value="">未分配人物</option>
                        {occupancyRows.map((r) => (
                          <option key={r.name} value={r.name}>
                            {r.name}
                          </option>
                        ))}
                        {curChar && !occupancyRows.some((r) => r.name === curChar) && (
                          <option value={curChar}>{curChar}</option>
                        )}
                      </select>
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
                        <RhineButton size="compact" onClick={() => void runAction(p, "start", { allow_short: true })}>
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

      {/* 右键菜单 */}
      {ctxMenu && (
        <div
          className="fixed z-50 min-w-[148px] bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] shadow-xl py-1 text-[12px]"
          style={{ left: Math.min(ctxMenu.x, window.innerWidth - 160), top: Math.min(ctxMenu.y, window.innerHeight - 140) }}
          onMouseDown={(e) => e.stopPropagation()}
        >
          <button
            type="button"
            className="w-full px-3 py-1.5 text-left hover:bg-[var(--bg-hover)] cursor-pointer"
            onClick={() => {
              const p = ctxMenu.plan;
              setCtxMenu(null);
              openNoteDialog(p);
            }}
          >
            添加/编辑备注…
          </button>
          {(ctxMenu.plan.status ?? "pending") === "pending" && (ctxMenu.plan.parallels ?? 1) > 1 && (
            <button
              type="button"
              className="w-full px-3 py-1.5 text-left hover:bg-[var(--bg-hover)] cursor-pointer"
              onClick={() => {
                const p = ctxMenu.plan;
                setCtxMenu(null);
                setPartialTarget(p);
              }}
            >
              部分启动…
            </button>
          )}
          <button
            type="button"
            className="w-full px-3 py-1.5 text-left hover:bg-[var(--bg-hover)] cursor-pointer"
            onClick={() => {
              const name = ctxMenu.plan.product_name ?? ctxMenu.plan.bp_name ?? "";
              setCtxMenu(null);
              void copyToClipboard(name);
              pushToast("已复制物品名", name, "success");
            }}
          >
            复制物品名称
          </button>
        </div>
      )}

      {/* 备注编辑对话框 */}
      <RhineDialog
        open={Boolean(noteTarget)}
        onOpenChange={(o) => !o && setNoteTarget(null)}
        title={noteTarget ? `编辑备注 · #${noteTarget.id}` : "编辑备注"}
        width={420}
      >
        <div className="space-y-3">
          <div className="text-[12px] text-[var(--text-secondary)]">
            {noteTarget?.product_name ?? noteTarget?.bp_name ?? ""}
          </div>
          <RhineInput
            label="备注内容"
            value={noteDraft}
            onChange={(e) => setNoteDraft(e.target.value)}
            placeholder="输入计划备注..."
            onKeyDown={(e) => {
              if (e.key === "Enter") void saveNote();
            }}
          />
          <div className="flex justify-end gap-2">
            <RhineButton size="compact" onClick={() => setNoteTarget(null)}>
              取消
            </RhineButton>
            <RhineButton size="compact" variant="primary" onClick={() => void saveNote()}>
              保存备注
            </RhineButton>
          </div>
        </div>
      </RhineDialog>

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
  need?: number;
  owned?: number;
  needed?: number;
  in_stock?: number;
  to_buy?: number;
  price?: number;
  spread?: number | null;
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

interface HangarOption {
  id: number;
  name: string;
}

export const ProcurementWindow: React.FC = () => {
  const pushToast = useShellStore((s) => s.pushToast);
  const hydrate = useShellStore((s) => s.hydrate);
  const procEventTick = useShellStore(
    (s) =>
      (s.eventVersion.plans_changed || 0) +
      (s.eventVersion.inventory_changed || 0) +
      (s.eventVersion.prices_updated || 0)
  );
  const settingsTick = useShellStore((s) => s.eventVersion.settings_changed || 0);
  const prevProcTick = useRef(procEventTick);
  const prevSettingsTick = useRef(settingsTick);
  const [onTop, setOnTop] = useState(true);
  const [hub, setHub] = useState("Jita");
  const [priceType, setPriceType] = useState<"sell" | "buy">("sell");
  const [data, setData] = useState<ProcurementPayload>({});
  const [completingAll, setCompletingAll] = useState(false);
  const [copyHint, setCopyHint] = useState("");
  const [hiddenIds, setHiddenIds] = useState<Set<number>>(new Set());
  const [qtyOverrides, setQtyOverrides] = useState<Record<number, number>>({});
  const [editQtyRow, setEditQtyRow] = useState<ProcurementRow | null>(null);
  const [editQtyVal, setEditQtyVal] = useState("");
  const [hangars, setHangars] = useState<HangarOption[]>([]);
  const [targetHangarId, setTargetHangarId] = useState<number>(0);
  const [addingStock, setAddingStock] = useState(false);

  const loadData = () => {
    void apiGet<ProcurementPayload>(`/api/industry/procurement?hub=${encodeURIComponent(hub)}&price_type=${priceType}`)
      .then((res) => {
        setData(res);
        setHiddenIds(new Set());
        setQtyOverrides({});
      })
      .catch((err) => pushToast("读取待采购失败", String(err), "error"));
  };

  useEffect(() => {
    loadData();
  }, [hub, priceType]);

  useEffect(() => {
    if (prevProcTick.current === procEventTick) return;
    prevProcTick.current = procEventTick;
    loadData();
  }, [procEventTick]);

  useEffect(() => {
    if (prevSettingsTick.current === settingsTick) return;
    prevSettingsTick.current = settingsTick;
    void hydrate();
  }, [settingsTick, hydrate]);

  useEffect(() => {
    void apiGet<{ items?: HangarOption[] }>("/api/inventory/hangars")
      .then((res) => {
        const list = res.items || [];
        setHangars(list);
        if (list.length > 0) setTargetHangarId(list[0].id);
      })
      .catch(() => {});
  }, []);

  const flashHint = (msg: string) => {
    setCopyHint(msg);
    window.setTimeout(() => setCopyHint((cur) => (cur === msg ? "" : cur)), 3200);
  };

  const toggleOnTop = async () => {
    const next = !onTop;
    setOnTop(next);
    const ok = await setToolOnTop("procurement", next);
    if (!ok) pushToast("置顶切换", "当前浏览器模式不支持 OS 级置顶", "info");
  };

  const needBuy = useMemo(() => {
    return (data.need_buy ?? [])
      .filter((r) => !hiddenIds.has(Number(r.type_id ?? -1)))
      .map((r) => {
        const tid = Number(r.type_id ?? 0);
        const override = qtyOverrides[tid];
        if (override === undefined) return r;
        const unitPrice = Number(r.price ?? 0);
        return { ...r, to_buy: override, total: override * unitPrice };
      });
  }, [data.need_buy, hiddenIds, qtyOverrides]);

  const inStock = useMemo(
    () => (data.in_stock ?? []).filter((r) => !hiddenIds.has(Number(r.type_id ?? -1))),
    [data.in_stock, hiddenIds]
  );

  const copyLine = async (row: ProcurementRow) => {
    const name = row.name ?? row.type_name ?? String(row.type_id ?? "");
    const qty = Math.ceil(Number(row.to_buy ?? row.need ?? row.needed ?? 0));
    const text = `${name}* ${qty}`;
    await copyToClipboard(text);
    flashHint(`已复制：${text}`);
    pushToast("已复制条目", text, "success");
  };

  const copyAll = async () => {
    if (needBuy.length === 0) {
      pushToast("无需复制", "当前没有待采购材料", "info");
      return;
    }
    const text = needBuy
      .map((r) => `${r.name ?? r.type_name ?? r.type_id}* ${Math.ceil(Number(r.to_buy ?? r.need ?? r.needed ?? 0))}`)
      .join("\n");
    await copyToClipboard(text);
    flashHint(`已复制 ${needBuy.length} 种采购材料`);
    pushToast("已复制采购清单", `共 ${needBuy.length} 种材料`, "success");
  };

  const addIncrementalToHangar = async () => {
    if (!targetHangarId || needBuy.length === 0) {
      pushToast("无法入库", needBuy.length === 0 ? "当前没有待采购材料" : "请先选择目标机库", "warning");
      return;
    }
    setAddingStock(true);
    try {
      const items = needBuy
        .filter((r) => Number(r.type_id ?? 0) > 0 && Number(r.to_buy ?? 0) > 0)
        .map((r) => ({
          type_id: Number(r.type_id),
          qty: Math.ceil(Number(r.to_buy ?? 0)),
          sell_unit: Number(r.price ?? 0),
          buy_unit: Number(r.price ?? 0),
          avg_unit: Number(r.price ?? 0),
        }));
      const res = await apiSend<{ added: number }>("POST", "/api/estimate/add-to-hangar", {
        hangar_id: targetHangarId,
        price_basis: priceType,
        items,
      });
      const hName = hangars.find((h) => h.id === targetHangarId)?.name ?? String(targetHangarId);
      pushToast("增量入库成功", `已将 ${res.added} 种采购材料写入「${hName}」`, "success");
      loadData();
    } catch (err) {
      pushToast("增量入库失败", String(err), "error");
    } finally {
      setAddingStock(false);
    }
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

  const columns = useMemo<ColumnDef<ProcurementRow, unknown>[]>(
    () => [
      {
        header: "材料",
        id: "name",
        accessorFn: (r) => r.name ?? r.type_name ?? String(r.type_id ?? "—"),
        size: 190,
      },
      {
        header: "需求",
        id: "need",
        accessorFn: (r) => Number(r.need ?? r.needed ?? 0),
        size: 80,
        cell: (c) => fmtNum(c.getValue() as number),
      },
      {
        header: "库存",
        id: "owned",
        accessorFn: (r) => Number(r.owned ?? r.in_stock ?? 0),
        size: 80,
        cell: (c) => fmtNum(c.getValue() as number),
      },
      {
        header: "需买",
        accessorKey: "to_buy",
        size: 85,
        cell: (c) => {
          const val = Number(c.getValue() ?? 0);
          return (
            <span className={val > 0 ? "font-medium text-[var(--accent-yellow)]" : "text-[var(--accent-green)]"}>
              {fmtNum(val)}
            </span>
          );
        },
      },
      { header: "单价", accessorKey: "price", size: 95, cell: (c) => fmtIsk(c.getValue() as number) },
      {
        header: "买卖差价",
        accessorKey: "spread",
        size: 95,
        cell: (c) => (c.getValue() == null ? "—" : fmtIsk(Number(c.getValue()))),
      },
      {
        header: "自制/件",
        accessorKey: "make_cost",
        size: 95,
        cell: (c) => (c.getValue() == null ? "—" : fmtIsk(Number(c.getValue()))),
      },
      { header: "金额", accessorKey: "total", size: 105, cell: (c) => fmtIsk(c.getValue() as number) },
    ],
    []
  );

  const buildMenu = (row: ProcurementRow, editable: boolean): TableContextItem<ProcurementRow>[] => {
    const name = row.name ?? row.type_name ?? String(row.type_id ?? "");
    const qty = Math.ceil(Number(row.to_buy ?? row.need ?? row.needed ?? 0));
    return [
      { label: "复制整行 (Multibuy)", onClick: () => void copyLine(row) },
      {
        label: "复制数量",
        onClick: () => {
          void copyToClipboard(String(qty));
          flashHint(`已复制数量：${qty}`);
        },
      },
      {
        label: "复制材料名称",
        onClick: () => {
          void copyToClipboard(name);
          flashHint(`已复制名称：${name}`);
        },
      },
      ...(editable
        ? [
            { separator: true, label: "" },
            {
              label: "修改需买数量…",
              onClick: () => {
                setEditQtyRow(row);
                setEditQtyVal(String(qty));
              },
            },
            {
              label: "从此清单移除此行",
              danger: true,
              onClick: () => {
                if (row.type_id !== undefined) {
                  setHiddenIds((prev) => new Set(prev).add(Number(row.type_id)));
                }
              },
            },
          ]
        : []),
    ];
  };

  return (
    <div className="flex flex-col w-screen h-screen bg-[var(--bg-dark)] text-[var(--text-primary)] p-2.5 gap-2.5 min-h-0">
      <div className="flex items-center justify-between gap-2 shrink-0 flex-wrap">
        <div className="flex items-center gap-2 min-w-0">
          <span className="inline-block w-2 h-2 bg-[var(--accent-yellow)]" />
          <span className="text-[13px] font-semibold text-[var(--text-bright)] truncate">{data.title || "采购小助手"}</span>
          {copyHint && <RhineBadge tone="green">{copyHint}</RhineBadge>}
        </div>
        <div className="flex items-center gap-1.5 shrink-0 flex-wrap">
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
          {hangars.length > 0 && (
            <>
              <select
                value={targetHangarId}
                onChange={(e) => setTargetHangarId(Number(e.target.value))}
                className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[11px] max-w-[110px]"
              >
                {hangars.map((h) => (
                  <option key={h.id} value={h.id}>
                    {h.name}
                  </option>
                ))}
              </select>
              <RhineButton size="compact" disabled={addingStock || needBuy.length === 0} onClick={() => void addIncrementalToHangar()}>
                {addingStock ? "入库中..." : "增量添加到仓库"}
              </RhineButton>
            </>
          )}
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
            <RhineCard title={`需采购 (${needBuy.length}) · 双击复制 · 右键菜单`} className="h-full" rhineFrame>
              <RhineDataTable
                data={needBuy}
                columns={columns}
                persistKey="proc_need_buy"
                emptyText="所有材料均已备足"
                getRowId={(r, i) => String(r.type_id ?? i)}
                onRowDoubleClick={(r) => void copyLine(r)}
                getContextMenu={(r) => buildMenu(r, true)}
              />
            </RhineCard>
          }
          second={
            <RhineCard title={`已备足 (${inStock.length})`} className="h-full">
              <RhineDataTable
                data={inStock}
                columns={columns}
                persistKey="proc_in_stock"
                emptyText="暂无已备足材料"
                getRowId={(r, i) => String(r.type_id ?? i)}
                onRowDoubleClick={(r) => void copyLine(r)}
                getContextMenu={(r) => buildMenu(r, false)}
              />
            </RhineCard>
          }
        />
      </div>

      <div className="px-2.5 py-1 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] text-[11px] text-[var(--text-secondary)] shrink-0 truncate">
        {data.summary || "加载汇总中..."}
      </div>

      <RhineDialog
        open={Boolean(editQtyRow)}
        onOpenChange={(o) => !o && setEditQtyRow(null)}
        title={`修改需买数量 · ${editQtyRow?.name ?? editQtyRow?.type_name ?? ""}`}
        width={360}
      >
        <div className="space-y-3">
          <RhineInput
            label="目标采购数量"
            type="number"
            min={0}
            value={editQtyVal}
            onChange={(e) => setEditQtyVal(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && editQtyRow?.type_id !== undefined) {
                setQtyOverrides((prev) => ({ ...prev, [Number(editQtyRow.type_id)]: Math.max(0, Number(editQtyVal) || 0) }));
                setEditQtyRow(null);
              }
            }}
          />
          <div className="flex justify-end gap-2">
            <RhineButton size="compact" onClick={() => setEditQtyRow(null)}>
              取消
            </RhineButton>
            <RhineButton
              size="compact"
              variant="primary"
              onClick={() => {
                if (editQtyRow?.type_id !== undefined) {
                  setQtyOverrides((prev) => ({ ...prev, [Number(editQtyRow.type_id)]: Math.max(0, Number(editQtyVal) || 0) }));
                }
                setEditQtyRow(null);
              }}
            >
              确认
            </RhineButton>
          </div>
        </div>
      </RhineDialog>
    </div>
  );
};
