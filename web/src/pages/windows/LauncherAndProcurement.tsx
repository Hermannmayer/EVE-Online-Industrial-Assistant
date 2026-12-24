/**
 * 独立工具窗口集合：LauncherWindow（产线启动小助手，L1-L4 + FCapacityRow + 5 秒轮询）
 * 与 ProcurementWindow（采购小助手，6 列双表 + 钱包导入 + 10 秒轮询 + Esc 关闭）。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { copyToClipboard, dispatchAskAiFromToolWindow, getDesktopApi, getToolOnTop, readFromClipboard, setToolOnTop, subscribeDesktopReady } from "../../lib/desktop";
import {
  RhineBadge,
  RhineButton,
  RhineCard,
  RhineInput,
  RhineSplitView,
  WindowPinButton,
} from "../../components/ui/RhineControls";
import { RhineDialog } from "../../components/ui/RhineDialog";
import { ItemIcon } from "../../components/ui/RhineIcon";
import { RhineContextMenu, type RhineMenuItem } from "../../components/ui/RhineContextMenu";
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
  color?: string;
}

interface OccupancyRow {
  name: string;
  statusText: string;
  statusToken: string;
  lines: OccupancyLine[];
  slotTotal?: number;
}

interface LauncherExecutorOption {
  label: string;
  value: string;
}

interface LauncherPlanRow extends IndustryPlanRow {
  icon_type_id?: number;
  group_id?: number;
  group_number?: number;
  child_level?: number;
  sub_level?: number;
  indent?: number;
  _pending_children?: number;
  action_kind?: "toggle" | "complete" | "start" | "blocked" | "none";
  action_text?: string;
  action_tip?: string;
  can_force_start?: boolean;
  bp_short?: string | null;
  blueprint_ready?: boolean;
  block_code?: string | null;
  block_reason?: string | null;
  duration_text?: string;
  duration_tip?: string;
  mat_hangar_id_effective?: number | null;
  executor_options?: LauncherExecutorOption[];
  line_type?: string;
  line_label?: string;
}

interface LauncherPayload {
  occupancy?: {
    summary?: string;
    slot_total?: number;
    rows?: OccupancyRow[];
  };
  default_mat_hangar_id?: number | null;
  plans?: LauncherPlanRow[];
  total?: number;
  shown?: number;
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

const LINE_COLORS: Record<string, string> = {
  manufacturing: "var(--primary)",
  research: "var(--accent-cyan)",
  science: "var(--accent-cyan)",
  reaction: "var(--accent-green)",
};

function statusTokenToColor(token: string): string {
  if (token === "ACCENT_RED") return "var(--accent-red)";
  if (token === "ACCENT_GREEN") return "var(--accent-green)";
  if (token === "ACCENT_YELLOW") return "var(--accent-yellow)";
  return "var(--primary)";
}

/** 复刻 ui_qml/qml/components/FCapacityRow.qml：按全角色槽位比例对齐渲染单角色产线方块。 */
const CapacityRowBar: React.FC<{ row: OccupancyRow; slotTotal: number }> = ({ row, slotTotal }) => {
  const safeTotal = Math.max(1, slotTotal || row.slotTotal || row.lines.reduce((a, l) => a + Math.max(l.cap, l.max, 0), 0) || 1);
  return (
    <div className="flex items-center gap-2 px-2 h-8 bg-[var(--bg-surface)] border border-[var(--border)]/70 rounded-[2px] text-[12px]">
      <span className="w-20 shrink-0 font-semibold text-[var(--text-primary)] truncate" title={row.name}>
        {row.name}
      </span>
      <div className="flex-1 min-w-0 flex items-center gap-2">
        {row.lines.map((ln) => {
          const cap = Math.max(ln.cap || 0, ln.max || 0, 1);
          const color = ln.color || LINE_COLORS[ln.line] || "var(--primary)";
          const weightPct = (cap / safeTotal) * 100;
          return (
            <div
              key={ln.line}
              className="flex items-center gap-1.5 min-w-0"
              style={{ flex: `${weightPct} 1 0%` }}
              title={`${ln.label}：已占 ${ln.active} / 上限 ${ln.max}`}
            >
              <span className="text-[11px] text-[var(--text-secondary)] shrink-0">{ln.label}</span>
              <div className="flex-1 min-w-0 flex items-center gap-[3px]">
                {Array.from({ length: cap }, (_, i) => {
                  const reachable = i < ln.max;
                  if (!reachable) {
                    return <span key={i} className="flex-1 h-3.5 opacity-0 pointer-events-none" />;
                  }
                  const used = i < ln.active;
                  return (
                    <span
                      key={i}
                      className="flex-1 h-3.5 rounded-[2px] min-w-[4px]"
                      style={
                        used
                          ? {
                              background: `linear-gradient(180deg, color-mix(in srgb, ${color} 100%, #fff 25%), color-mix(in srgb, ${color} 85%, #000 15%))`,
                              border: `1px solid color-mix(in srgb, ${color} 75%, #000 25%)`,
                            }
                          : { backgroundColor: "var(--bg-hover)" }
                      }
                    />
                  );
                })}
              </div>
            </div>
          );
        })}
      </div>
      <div className="relative shrink-0 h-[22px] px-2.5 pl-3 rounded-[3px] bg-[var(--bg-surface-light)] flex items-center justify-center text-[11px] text-[var(--text-primary)] whitespace-nowrap">
        <span
          className="absolute left-[3px] top-[5px] bottom-[5px] w-[3px] rounded-[1px]"
          style={{ backgroundColor: statusTokenToColor(row.statusToken) }}
        />
        {row.statusText}
      </div>
    </div>
  );
};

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
  const listScrollRef = useRef<HTMLDivElement>(null);

  const [onTop, setOnTop] = useState(false);

  useEffect(() => {
    let active = true;
    const syncOnTop = () => {
      void getToolOnTop("launcher").then((val) => {
        if (active && typeof val === "boolean") setOnTop(val);
      });
    };
    syncOnTop();
    const unsub = subscribeDesktopReady(syncOnTop);
    return () => {
      active = false;
      unsub();
    };
  }, []);
  const [data, setData] = useState<LauncherPayload>({});
  const [tickOffset, setTickOffset] = useState(0);
  const [charFilter, setCharFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [showOccupancy, setShowOccupancy] = useState(true);
  const [collapsedGroups, setCollapsedGroups] = useState<Set<number>>(new Set());
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [executorChoices, setExecutorChoices] = useState<Record<number, string>>({});
  const [feedback, setFeedback] = useState("");
  const [partialTarget, setPartialTarget] = useState<IndustryPlanRow | null>(null);
  const [completeTargets, setCompleteTargets] = useState<IndustryPlanRow[]>([]);
  const [noteTarget, setNoteTarget] = useState<LauncherPlanRow | null>(null);
  const [noteDraft, setNoteDraft] = useState("");
  const [ctxMenu, setCtxMenu] = useState<{ x: number; y: number; plan: LauncherPlanRow } | null>(null);

  const loadLauncher = useCallback(
    (silent = false) => {
      const savedScroll = listScrollRef.current?.scrollTop ?? 0;
      const params = new URLSearchParams();
      if (charFilter) params.set("char_name", charFilter);
      if (categoryFilter) params.set("category", categoryFilter);
      const qs = params.toString() ? `?${params.toString()}` : "";
      void apiGet<LauncherPayload>(`/api/industry/launcher${qs}`)
        .then((res) => {
          setData(res);
          setTickOffset(0);
          window.requestAnimationFrame(() => {
            if (listScrollRef.current && savedScroll > 0) {
              listScrollRef.current.scrollTop = savedScroll;
            }
          });
        })
        .catch((err) => {
          if (!silent) pushToast("刷新启动台失败", String(err), "error");
        });
    },
    [charFilter, categoryFilter, pushToast]
  );

  useEffect(() => {
    loadLauncher();
  }, [loadLauncher]);

  // 5 秒轮询（保持滚动位置、选中态、折叠组与本地执行人选择不重置）
  useEffect(() => {
    const poll = window.setInterval(() => loadLauncher(true), 5000);
    return () => window.clearInterval(poll);
  }, [loadLauncher]);

  useEffect(() => {
    if (prevLauncherTick.current === launcherEventTick) return;
    prevLauncherTick.current = launcherEventTick;
    loadLauncher(true);
  }, [launcherEventTick, loadLauncher]);

  useEffect(() => {
    if (prevSettingsTick.current === settingsTick) return;
    prevSettingsTick.current = settingsTick;
    void hydrate();
  }, [settingsTick, hydrate]);

  // 每秒倒计时心跳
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

  const runAction = async (
    plan: LauncherPlanRow,
    action: "start" | "revert",
    extra?: Record<string, unknown>
  ) => {
    const pickedChar = executorChoices[plan.id] ?? plan.char_name ?? plan.character;
    try {
      const res = await apiSend<{ ok?: boolean; message?: string; reason?: string }>(
        "POST",
        `/api/industry/plans/${plan.id}/status`,
        {
          action,
          ...(action === "start" && pickedChar ? { char_name: pickedChar } : {}),
          ...(extra ?? {}),
        }
      );
      if (res.ok) {
        const msg = action === "start" ? `已启动 #${plan.id}` : `已撤销 #${plan.id}`;
        setFeedback(`${msg} ${plan.product_name ?? ""}`);
        pushToast(action === "start" ? "已启动" : "已撤销", `#${plan.id} ${plan.product_name ?? ""}`, "success");
        loadLauncher(true);
      } else {
        const msg = res.message || res.reason || "状态流转失败";
        setFeedback(`操作未生效：${msg}`);
        pushToast("操作未生效", msg, "warning");
      }
    } catch (err) {
      setFeedback(`请求失败：${String(err)}`);
      pushToast("请求失败", String(err), "error");
    }
  };

  const handleStartButton = (plan: LauncherPlanRow) => {
    setSelectedId(plan.id);
    if (plan.block_reason && plan.can_force_start) {
      const ok = window.confirm(`计划 #${plan.id} 存在前置提示：\n${plan.block_reason}\n\n确定强制启动吗？`);
      if (!ok) return;
      void runAction(plan, "start", { allow_short: true, allow_bp_short: Boolean(plan.bp_short) });
      return;
    }
    void runAction(plan, "start");
  };

  const saveNote = async () => {
    if (!noteTarget) return;
    try {
      await apiSend("PATCH", `/api/industry/plans/${noteTarget.id}`, { notes: noteDraft });
      pushToast("备注已更新", `#${noteTarget.id}`, "success");
      setNoteTarget(null);
      loadLauncher(true);
    } catch (err) {
      pushToast("备注保存失败", String(err), "error");
    }
  };

  const toggleGroup = (gid: number) => {
    if (!gid) return;
    setCollapsedGroups((prev) => {
      const next = new Set(prev);
      if (next.has(gid)) next.delete(gid);
      else next.add(gid);
      return next;
    });
  };

  const occupancyRows = data.occupancy?.rows ?? [];
  const slotTotal = Number(data.occupancy?.slot_total || 1);
  const allPlans = data.plans ?? [];

  const visiblePlans = useMemo(() => {
    return allPlans.filter((p) => {
      const lvl = Number(p.indent ?? p.child_level ?? p.sub_level ?? 0);
      if (lvl === 0) return true;
      const gid = Number(p.group_id ?? p.group_number ?? 0);
      return !collapsedGroups.has(gid);
    });
  }, [allPlans, collapsedGroups]);

  const selectedPlan = useMemo(
    () => allPlans.find((p) => p.id === selectedId) ?? null,
    [allPlans, selectedId]
  );

  const filterSummary = `显示 ${visiblePlans.length} / ${data.total ?? allPlans.length}`;

  return (
    <div className="flex flex-col w-screen h-screen bg-[var(--bg-dark)] text-[var(--text-primary)] p-1.5 gap-1.5 min-h-0">
      {/* L1 工具条 */}
      <div className="flex items-center gap-2 px-1 h-8 border-b border-[var(--border)] shrink-0">
        <img src="/assets/app.png" alt="" className="w-4 h-4 object-contain shrink-0" draggable={false} />
        <select
          value={categoryFilter}
          onChange={(e) => setCategoryFilter(e.target.value)}
          className="h-6 w-28 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 text-[11px]"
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
          className="h-6 w-36 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 text-[11px]"
        >
          <option value="">全部人物</option>
          {occupancyRows.map((r) => (
            <option key={r.name} value={r.name}>
              {r.name}
            </option>
          ))}
        </select>
        <span className="text-[12px] text-[var(--text-secondary)] truncate flex-1">{filterSummary}</span>
        <WindowPinButton pinned={onTop} onToggle={() => void toggleOnTop()} />
        <RhineButton
          size="compact"
          icon="star"
          onClick={() =>
            dispatchAskAiFromToolWindow(
              `请对产线启动器当前视图做启动顺序诊断（类别筛选：${categoryFilter || "全部"}，人物筛选：${
                charFilter || "全部人物"
              }，产线占用摘要：${data.occupancy?.summary ?? "无"}），优先列出高时薪、可立即开工且不抢槽位的启动顺序。`
            )
          }
        >
          AI 启动顺序诊断
        </RhineButton>
        <RhineButton size="compact" icon="arrows-clockwise" onClick={() => loadLauncher()}>
          刷新
        </RhineButton>
      </div>

      {/* L2 占用面板（可折叠，≤4 行不滚动） */}
      <div className="shrink-0 space-y-1">
        <div className="flex items-center gap-2 px-1 h-6">
          <RhineButton
            size="compact"
            onClick={() => setShowOccupancy((v) => !v)}
            className="w-6 px-0 justify-center"
            title="折叠/展开产线占用"
          >
            {showOccupancy ? "−" : "+"}
          </RhineButton>
          <span className="text-[12px] font-medium text-[var(--text-primary)]">产线占用</span>
          <span className="text-[11px] text-[var(--text-secondary)] truncate">{data.occupancy?.summary ?? ""}</span>
        </div>
        {showOccupancy && occupancyRows.length > 0 && (
          <div className="space-y-0.5 max-h-[138px] overflow-auto px-0.5">
            {occupancyRows.map((r) => (
              <CapacityRowBar key={r.name} row={r} slotTotal={slotTotal} />
            ))}
          </div>
        )}
      </div>

      {/* L3 产线列表（保留滚动位置） */}
      <div
        ref={listScrollRef}
        className="flex-1 min-h-0 overflow-auto space-y-1 px-0.5"
      >
        {visiblePlans.length === 0 ? (
          <div className="py-12 text-center text-[13px] text-[var(--text-secondary)]">该角色无产线计划</div>
        ) : (
          visiblePlans.map((p) => {
            const st = (p.status || "pending").toLowerCase();
            const isRunning = st === "in_progress" || st === "running";
            const isSelected = selectedId === p.id;
            const indent = Number(p.indent ?? p.child_level ?? p.sub_level ?? 0);
            const gid = Number(p.group_id ?? p.group_number ?? 0);
            const actionKind = p.action_kind || "none";
            const execOptions = p.executor_options || [];
            const chosenChar = executorChoices[p.id] ?? p.char_name ?? execOptions[0]?.value ?? "";

            const liveRem =
              isRunning && p.remaining_sec !== null && p.remaining_sec !== undefined
                ? Number(p.remaining_sec) - tickOffset
                : null;
            const durationDisplay =
              liveRem !== null ? (liveRem <= 0 ? "已超时" : `剩 ${fmtHms(liveRem)}`) : p.duration_text || "";

            const slotWidth = actionKind === "start" && execOptions.length > 1 ? 196 : 96;

            return (
              <div
                key={p.id}
                onClick={() => {
                  setSelectedId(p.id);
                  const copyName = p.bp_name || p.product_name || "";
                  if (copyName) {
                    void copyToClipboard(copyName);
                    setFeedback(`已复制：${copyName}`);
                  }
                }}
                onContextMenu={(e) => {
                  e.preventDefault();
                  setSelectedId(p.id);
                  setCtxMenu({ x: e.clientX, y: e.clientY, plan: p });
                }}
                style={{ paddingLeft: 10 + indent * 14 }}
                className={`flex items-center gap-2.5 pr-2.5 py-1.5 min-h-[64px] rounded-[2px] border transition-colors cursor-pointer ${
                  isSelected
                    ? "bg-[var(--bg-surface-light)] border-[var(--primary)]/70"
                    : "bg-[var(--bg-dark)] border-[var(--border)] hover:bg-[var(--bg-surface-light)]/70"
                }`}
              >
                {indent > 0 && <span className="w-0.5 self-stretch bg-[var(--border)] shrink-0" />}

                {/* 图标 */}
                <div className="w-8 h-8 shrink-0 flex items-center justify-center rounded-[2px] bg-[var(--bg-surface)]">
                  <ItemIcon typeId={p.icon_type_id || p.product_type_id} size={32} />
                </div>

                {/* 标题、状态徽章、副标题 */}
                <div className="flex-1 min-w-0 space-y-1">
                  <div className="flex items-center gap-1.5 min-w-0">
                    <span className="text-[13px] font-medium text-[var(--text-bright)] truncate">
                      {p.product_name ?? p.bp_name ?? `#${p.id}`}
                    </span>
                    <span
                      className="px-1.5 h-5 inline-flex items-center rounded-[2px] bg-[var(--bg-surface-light)] text-[11px] text-[var(--text-primary)] shrink-0"
                      title={p.block_reason || p.action_tip || ""}
                    >
                      {st === "ready" ? "待下线" : isRunning ? "运行中" : "待启动"}
                    </span>
                    {p.bp_short && (
                      <RhineBadge tone="red" className="shrink-0" >
                        缺图
                      </RhineBadge>
                    )}
                    {Number(p.shortfall_count || 0) > 0 && st === "pending" && (
                      <RhineBadge tone="yellow" className="shrink-0">
                        缺料 {p.shortfall_count}
                      </RhineBadge>
                    )}
                  </div>
                  <div className="text-[11px] text-[var(--text-secondary)] truncate flex items-center gap-2">
                    <span>
                      #{p.id} · {p.line_label || p.category || "制造"} · {p.parallels ?? 1}×{p.runs ?? 1}
                    </span>
                    {p.char_name && <span>· {p.char_name}</span>}
                    {p.notes && <span className="text-[var(--accent-cyan)] truncate">· {p.notes}</span>}
                  </div>
                </div>

                {/* 右侧固定宽度动作槽（时长 + 5 态互斥操作） */}
                <div
                  className="flex flex-col items-end gap-1 shrink-0"
                  style={{ width: slotWidth }}
                  onClick={(e) => e.stopPropagation()}
                >
                  <span
                    className={`text-[11px] tabular-nums truncate w-full text-right ${
                      liveRem !== null && liveRem <= 0 ? "text-[var(--accent-red)] font-medium" : "text-[var(--text-primary)]"
                    }`}
                    title={p.duration_tip || ""}
                  >
                    {durationDisplay}
                  </span>
                  <div className="flex items-center justify-end gap-1 w-full h-[26px]">
                    {actionKind === "toggle" && (
                      <RhineButton size="compact" className="w-full" onClick={() => toggleGroup(gid)}>
                        {collapsedGroups.has(gid) ? `展开(${p._pending_children ?? 0})` : p.action_text || "折叠"}
                      </RhineButton>
                    )}
                    {actionKind === "complete" && (
                      <RhineButton
                        size="compact"
                        variant="primary"
                        className="w-full"
                        title={p.action_tip || "点击下线入库"}
                        onClick={() => setCompleteTargets([p])}
                      >
                        {p.action_text || "可下线"}
                      </RhineButton>
                    )}
                    {actionKind === "start" && (
                      <>
                        {execOptions.length > 1 && (
                          <select
                            value={chosenChar}
                            onChange={(e) =>
                              setExecutorChoices((prev) => ({ ...prev, [p.id]: e.target.value }))
                            }
                            title="本条产线执行人物（各行独立，轮询不重置）"
                            className="h-[26px] w-[104px] min-w-0 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 text-[11px]"
                          >
                            {execOptions.map((opt) => (
                              <option key={opt.value} value={opt.value}>
                                {opt.label}
                              </option>
                            ))}
                          </select>
                        )}
                        <RhineButton
                          size="compact"
                          variant="primary"
                          className="flex-1 min-w-[60px]"
                          title={p.action_tip || "启动产线"}
                          onClick={() => handleStartButton(p)}
                        >
                          {p.action_text || "启动"}
                        </RhineButton>
                      </>
                    )}
                    {actionKind === "blocked" && (
                      <RhineButton
                        size="compact"
                        className="w-full text-[var(--accent-yellow)]"
                        title={p.action_tip || p.block_reason || "当前不可启动"}
                        onClick={() => {
                          setSelectedId(p.id);
                          setFeedback(p.block_reason || p.action_tip || "当前不可启动");
                        }}
                      >
                        {p.action_text || "阻塞"}
                      </RhineButton>
                    )}
                  </div>
                </div>
              </div>
            );
          })
        )}
      </div>

      {/* L4 详情 / 执行面板 */}
      <div className="shrink-0 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] p-2 space-y-1.5 text-[12px]">
        {!selectedPlan ? (
          <div className="text-[var(--text-secondary)] truncate">
            点击任意产线查看详情与开工校验（自动复制蓝图/产品名）
          </div>
        ) : (
          <>
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0 space-y-0.5">
                <div className="font-medium text-[var(--text-bright)] truncate">
                  #{selectedPlan.id} {selectedPlan.product_name ?? selectedPlan.bp_name} ·{" "}
                  {selectedPlan.parallels ?? 1}×{selectedPlan.runs ?? 1} · ME{selectedPlan.me_level ?? selectedPlan.me ?? 0}/TE
                  {selectedPlan.te_level ?? selectedPlan.te ?? 0}
                </div>
                <div className="text-[11px] text-[var(--text-secondary)] flex flex-wrap gap-x-3 gap-y-0.5">
                  <span>原料机库 #{selectedPlan.mat_hangar_id_effective ?? data.default_mat_hangar_id ?? "未设"}</span>
                  <span>
                    蓝图：
                    <b className={selectedPlan.bp_short ? "text-[var(--accent-red)]" : "text-[var(--accent-green)]"}>
                      {selectedPlan.bp_short || (selectedPlan.blueprint_ready === false ? "未就绪" : "就绪")}
                    </b>
                  </span>
                  <span>
                    缺料：
                    <b
                      className={
                        Number(selectedPlan.shortfall_count || 0) > 0
                          ? "text-[var(--accent-yellow)]"
                          : "text-[var(--accent-green)]"
                      }
                    >
                      {selectedPlan.shortfall_count ?? 0} 种
                    </b>
                  </span>
                  {selectedPlan.block_reason && (
                    <span className="text-[var(--accent-red)]">校验：{selectedPlan.block_reason}</span>
                  )}
                </div>
              </div>
              <div className="flex items-center gap-1.5 shrink-0">
                {(selectedPlan.status || "").toLowerCase() === "pending" && (selectedPlan.parallels ?? 1) > 1 && (
                  <RhineButton size="compact" onClick={() => setPartialTarget(selectedPlan)}>
                    部分启动
                  </RhineButton>
                )}
                {(selectedPlan.status === "in_progress" || selectedPlan.status === "running") && (
                  <RhineButton size="compact" onClick={() => void runAction(selectedPlan, "revert")}>
                    撤销启动
                  </RhineButton>
                )}
                {selectedPlan.action_kind === "complete" && (
                  <RhineButton size="compact" variant="primary" onClick={() => setCompleteTargets([selectedPlan])}>
                    完成下线
                  </RhineButton>
                )}
                {selectedPlan.action_kind === "start" && (
                  <RhineButton size="compact" variant="primary" onClick={() => handleStartButton(selectedPlan)}>
                    {selectedPlan.action_text || "启动"}
                  </RhineButton>
                )}
              </div>
            </div>
            {feedback && <div className="text-[11px] text-[var(--text-secondary)] truncate">{feedback}</div>}
          </>
        )}
      </div>

      {/* 行右键菜单 */}
      <RhineContextMenu
        open={Boolean(ctxMenu)}
        x={ctxMenu?.x ?? 0}
        y={ctxMenu?.y ?? 0}
        items={
          ctxMenu
            ? ([
                {
                  key: "note",
                  label: "添加备注…",
                  onClick: () => {
                    setNoteTarget(ctxMenu.plan);
                    setNoteDraft(ctxMenu.plan.notes ?? "");
                  },
                },
                ...((ctxMenu.plan.status ?? "pending") === "pending" && (ctxMenu.plan.parallels ?? 1) > 1
                  ? [
                      {
                        key: "partial-start",
                        label: "部分启动…",
                        onClick: () => setPartialTarget(ctxMenu.plan),
                      },
                    ]
                  : []),
                {
                  key: "copy-name",
                  label: "复制物品名称",
                  onClick: () => {
                    const name = ctxMenu.plan.bp_name || ctxMenu.plan.product_name || "";
                    void copyToClipboard(name);
                    pushToast("已复制物品名", name, "success");
                  },
                },
              ] as RhineMenuItem[])
            : []
        }
        onClose={() => setCtxMenu(null)}
      />

      {/* 备注编辑弹窗 */}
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
          loadLauncher(true);
        }}
        onError={(t, d) => pushToast(t, d, "error")}
      />
      <CompletePlansDialog
        open={completeTargets.length > 0}
        plans={completeTargets}
        onOpenChange={(o) => !o && setCompleteTargets([])}
        onCompleted={(msg) => {
          pushToast("下线完成", msg, "success");
          loadLauncher(true);
        }}
        onError={(t, d) => pushToast(t, d, "error")}
      />
    </div>
  );
};

interface ProcurementRow {
  type_id?: number;
  name?: string;
  zh_name?: string;
  en_name?: string;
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
  total_buy_qty?: number;
  ready_plan_ids?: number[];
}

interface HangarOption {
  id: number;
  name: string;
}

interface WalletImportResult {
  ok: boolean;
  hangar_id: number;
  added: number;
  unmatched_count: number;
  sales_skipped: number;
  unparsed_lines: number;
  total_cost: number;
  items?: {
    time?: string;
    type_id: number | null;
    name: string;
    qty: number;
    unit_price: number;
    total_price: number;
    status: string;
  }[];
  changes?: unknown[];
}

function procDisplayName(row: ProcurementRow): string {
  return row.zh_name || row.name || row.type_name || row.en_name || String(row.type_id ?? "—");
}

function fmtExact(val: number | null | undefined, digits = 2): string {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
  return Number(val).toLocaleString("zh-CN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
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

  const [onTop, setOnTop] = useState(false);

  useEffect(() => {
    let active = true;
    const syncOnTop = () => {
      void getToolOnTop("procurement").then((val) => {
        if (active && typeof val === "boolean") setOnTop(val);
      });
    };
    syncOnTop();
    const unsub = subscribeDesktopReady(syncOnTop);
    return () => {
      active = false;
      unsub();
    };
  }, []);
  const [hub, setHub] = useState("Jita");
  const [priceType, setPriceType] = useState<"sell" | "buy">("sell");
  const [data, setData] = useState<ProcurementPayload>({});
  const [copyHint, setCopyHint] = useState("");
  const [hiddenIds, setHiddenIds] = useState<Set<number>>(new Set());
  const [qtyOverrides, setQtyOverrides] = useState<Record<number, number>>({});
  const [editQtyRow, setEditQtyRow] = useState<ProcurementRow | null>(null);
  const [editQtyVal, setEditQtyVal] = useState("");
  const [hangars, setHangars] = useState<HangarOption[]>([]);
  const [targetHangarId, setTargetHangarId] = useState<number>(0);
  const [addingStock, setAddingStock] = useState(false);

  // 钱包采购导入弹窗
  const [walletOpen, setWalletOpen] = useState(false);
  const [walletText, setWalletText] = useState("");
  const [walletImporting, setWalletImporting] = useState(false);
  const [walletResult, setWalletResult] = useState<WalletImportResult | null>(null);

  // 批量完成结算弹窗
  const [completePlans, setCompletePlans] = useState<IndustryPlanRow[]>([]);

  const loadData = useCallback(
    (resetLocal = false) => {
      void apiGet<ProcurementPayload>(
        `/api/industry/procurement?hub=${encodeURIComponent(hub)}&price_type=${priceType}`
      )
        .then((res) => {
          setData(res);
          if (resetLocal) {
            setHiddenIds(new Set());
            setQtyOverrides({});
          }
        })
        .catch((err) => {
          if (resetLocal) pushToast("读取待采购失败", String(err), "error");
        });
    },
    [hub, priceType, pushToast]
  );

  useEffect(() => {
    loadData(true);
  }, [loadData]);

  // 10 秒轮询：保留用户局部隐藏/修改数量/弹窗状态
  useEffect(() => {
    const poll = window.setInterval(() => loadData(false), 10000);
    return () => window.clearInterval(poll);
  }, [loadData]);

  useEffect(() => {
    if (prevProcTick.current === procEventTick) return;
    prevProcTick.current = procEventTick;
    loadData(false);
  }, [procEventTick, loadData]);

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
        if (list.length > 0) setTargetHangarId((cur) => cur || list[0].id);
      })
      .catch(() => {});
  }, []);

  // Esc 快捷关闭工具窗（对齐 ProcurementWindow.qml）
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      if (walletOpen || editQtyRow || completePlans.length > 0) return;
      const api = getDesktopApi();
      if (api?.close_tool_window) {
        void api.close_tool_window("procurement");
      } else {
        window.close();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [walletOpen, editQtyRow, completePlans.length]);

  const flashHint = (msg: string) => {
    setCopyHint(msg);
    window.setTimeout(() => setCopyHint((cur) => (cur === msg ? "" : cur)), 5000);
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

  const totalBuyVol = useMemo(
    () =>
      needBuy.reduce(
        (acc, r) => acc + Number(r.volume ?? 0) * Math.max(0, Number(r.to_buy ?? 0)),
        0
      ),
    [needBuy]
  );

  const copyLine = async (row: ProcurementRow) => {
    const name = procDisplayName(row);
    const qty = Math.ceil(Number(row.to_buy ?? row.need ?? row.needed ?? 0));
    const text = `${name} ${qty}`;
    await copyToClipboard(text);
    flashHint(`已复制：${text}`);
  };

  const copyAll = async () => {
    if (needBuy.length === 0) {
      pushToast("无需复制", "当前没有待采购材料", "info");
      return;
    }
    const text = needBuy
      .map((r) => `${procDisplayName(r)} ${Math.ceil(Number(r.to_buy ?? r.need ?? r.needed ?? 0))}`)
      .join("\n");
    await copyToClipboard(text);
    flashHint(`已复制 ${needBuy.length} 种 Multibuy`);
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
      loadData(true);
    } catch (err) {
      pushToast("增量入库失败", String(err), "error");
    } finally {
      setAddingStock(false);
    }
  };

  const openWalletImport = async () => {
    setWalletResult(null);
    setWalletOpen(true);
    const clip = await readFromClipboard();
    if (clip && !walletText) setWalletText(clip);
  };

  const submitWalletImport = async () => {
    if (!walletText.trim()) {
      pushToast("请输入交易记录", "请从游戏「钱包 → 交易记录」Ctrl+A/C 复制粘贴", "warning");
      return;
    }
    setWalletImporting(true);
    try {
      const res = await apiSend<WalletImportResult>("POST", "/api/industry/procurement/import-wallet", {
        text: walletText,
        hangar_id: targetHangarId || undefined,
      });
      setWalletResult(res);
      pushToast(
        "钱包导入完成",
        `已入库 ${res.added} 种，总成本 ${fmtIsk(res.total_cost, 0)} ISK`,
        res.added > 0 ? "success" : "info"
      );
      loadData(false);
    } catch (err) {
      pushToast("钱包导入失败", String(err), "error");
    } finally {
      setWalletImporting(false);
    }
  };

  const openCompleteAllDialog = async () => {
    const ids = data.ready_plan_ids ?? [];
    if (ids.length === 0) return;
    try {
      const res = await apiGet<{ items?: IndustryPlanRow[] }>("/api/industry/plans?status=待下线");
      const targetSet = new Set(ids);
      const rows = (res.items || []).filter((p) => targetSet.has(p.id));
      if (rows.length > 0) {
        setCompletePlans(rows);
      } else {
        setCompletePlans(ids.map((id) => ({ id, status: "ready", product_name: `计划 #${id}` })));
      }
    } catch {
      setCompletePlans(ids.map((id) => ({ id, status: "ready", product_name: `计划 #${id}` })));
    }
  };

  // 严格对齐 ui_qml/bridge/procurement_bridge.py::_HEADERS (6 列)
  const columns = useMemo<ColumnDef<ProcurementRow, unknown>[]>(
    () => [
      {
        header: "物品名称",
        id: "name",
        accessorFn: (r) => procDisplayName(r),
        size: 180,
        meta: {
          stretch: true,
          tooltip: (r) =>
            `${procDisplayName(r)} · 库存 ${fmtNum(r.owned ?? r.in_stock ?? 0)} · 单价 ${fmtExact(r.price, 2)} · 单件体积 ${fmtNum(r.volume ?? 0, 2)} m³`,
        },
      },
      {
        header: "总需求",
        id: "need",
        accessorFn: (r) => Number(r.need ?? r.needed ?? 0),
        size: 76,
        meta: { align: "right", numeric: true },
        cell: (c) => fmtNum(c.getValue() as number, 0),
      },
      {
        header: "需采购",
        accessorKey: "to_buy",
        size: 76,
        meta: { align: "right", numeric: true },
        cell: (c) => {
          const val = Number(c.getValue() ?? 0);
          return (
            <span className={val > 0 ? "font-medium text-[var(--accent-red)]" : "text-[var(--accent-green)]"}>
              {fmtNum(val, 0)}
            </span>
          );
        },
      },
      {
        header: "买卖差价",
        accessorKey: "spread",
        size: 132,
        meta: { align: "right", numeric: true },
        cell: (c) => (c.getValue() == null ? "—" : fmtExact(Number(c.getValue()), 2)),
      },
      {
        header: "总价",
        accessorKey: "total",
        size: 132,
        meta: { align: "right", numeric: true },
        cell: (c) => fmtExact(Number(c.getValue() ?? 0), 2),
      },
      {
        header: "自制成本/件",
        accessorKey: "make_cost",
        size: 132,
        meta: { align: "right", numeric: true },
        cell: (c) => (c.getValue() == null ? "—" : fmtExact(Number(c.getValue()), 2)),
      },
    ],
    []
  );

  const buildMenu = (row: ProcurementRow, editable: boolean): TableContextItem<ProcurementRow>[] => {
    const name = procDisplayName(row);
    const qty = Math.ceil(Number(row.to_buy ?? row.need ?? row.needed ?? 0));
    return [
      {
        label: "复制整行",
        onClick: () => void copyLine(row),
      },
      {
        label: "复制数量",
        onClick: () => {
          void copyToClipboard(String(qty));
          flashHint(`已复制数量：${qty}`);
        },
      },
      {
        label: "复制名称",
        onClick: () => {
          void copyToClipboard(name);
          flashHint(`已复制名称：${name}`);
        },
      },
      ...(editable
        ? [
            { separator: true, label: "" },
            {
              label: "修改数量",
              onClick: () => {
                setEditQtyRow(row);
                setEditQtyVal(String(qty));
              },
            },
            {
              label: "删除此行",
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
    <div className="flex flex-col w-screen h-screen bg-[var(--bg-dark)] text-[var(--text-primary)] p-2 gap-2 min-h-0">
      {/* 工具栏第一行：价格类型 + 来源 + 置顶 */}
      <div className="flex items-center gap-2 shrink-0 text-[12px]">
        <img src="/assets/app.png" alt="" className="w-4 h-4 object-contain shrink-0" draggable={false} />
        <span className="text-[var(--text-secondary)]">价格类型:</span>
        <select
          value={priceType}
          onChange={(e) => setPriceType(e.target.value as "sell" | "buy")}
          className="h-7 w-[84px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 text-[11px]"
        >
          <option value="sell">卖单价</option>
          <option value="buy">买单价</option>
        </select>
        <span className="text-[var(--text-secondary)]">来源:</span>
        <select
          value={hub}
          onChange={(e) => setHub(e.target.value)}
          className="h-7 w-[92px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 text-[11px]"
        >
          {["Jita", "Amarr", "Dodixie", "Rens", "Hek"].map((h) => (
            <option key={h} value={h}>
              {h}
            </option>
          ))}
        </select>
        <div className="flex-1" />
        <WindowPinButton pinned={onTop} onToggle={() => void toggleOnTop()} />
      </div>

      {/* 工具栏第二行（Flow 自动折行） */}
      <div className="flex flex-wrap items-center gap-1.5 shrink-0">
        <RhineButton size="compact" icon="arrows-clockwise" onClick={() => loadData(true)}>
          刷新计算
        </RhineButton>
        <RhineButton size="compact" icon="copy" onClick={() => void copyAll()}>
          复制到剪贴板
        </RhineButton>
        {hangars.length > 0 && (
          <select
            value={targetHangarId}
            onChange={(e) => setTargetHangarId(Number(e.target.value))}
            className="h-6 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 text-[11px] max-w-[120px]"
          >
            {hangars.map((h) => (
              <option key={h.id} value={h.id}>
                {h.name}
              </option>
            ))}
          </select>
        )}
        <RhineButton
          size="compact"
          disabled={addingStock || needBuy.length === 0}
          onClick={() => void addIncrementalToHangar()}
        >
          {addingStock ? "入库中..." : "增量添加到仓库"}
        </RhineButton>
        <RhineButton
          size="compact"
          onClick={() => void openWalletImport()}
          title="在游戏「钱包 → 交易记录」Ctrl+A/C 复制后粘贴，负 ISK 买入行将按成本价入库"
        >
          从钱包交易记录粘贴
        </RhineButton>
        <RhineButton
          size="compact"
          icon="star"
          onClick={() =>
            dispatchAskAiFromToolWindow(
              `请帮我优化采购清单（采购中心 ${hub}，价格口径 ${priceType}，需采购 ${needBuy.length} 项，估重 ${fmtNum(
                totalBuyVol,
                1
              )} m³），结合体积与价格波动给出分批采购、挂单与跨区拿货建议。`
            )
          }
        >
          AI 分批采购优化
        </RhineButton>
        {data.complete_all_text && (
          <RhineButton size="compact" variant="primary" onClick={() => void openCompleteAllDialog()}>
            {data.complete_all_text}
          </RhineButton>
        )}
      </div>

      {/* 双分区表格 */}
      <div className="flex-1 min-h-0">
        <RhineSplitView
          direction="vertical"
          initialRatio={0.62}
          first={
            <RhineCard
              title={`需采购 (${needBuy.length}) · 估重 ${fmtNum(totalBuyVol, 1)} m³`}
              className="h-full"
              rhineFrame
            >
              <RhineDataTable
                data={needBuy}
                columns={columns}
                persistKey="proc_need_buy_v2"
                emptyText="所有材料均已备足"
                getRowId={(r, i) => String(r.type_id ?? i)}
                onRowDoubleClick={(r) => void copyLine(r)}
                getContextMenu={(r) => buildMenu(r, true)}
              />
            </RhineCard>
          }
          second={
            <RhineCard title={`库存已备足 (${inStock.length})`} className="h-full">
              <RhineDataTable
                data={inStock}
                columns={columns}
                persistKey="proc_in_stock_v2"
                emptyText="暂无已备足材料"
                getRowId={(r, i) => String(r.type_id ?? i)}
                onRowDoubleClick={(r) => void copyLine(r)}
                getContextMenu={(r) => buildMenu(r, false)}
              />
            </RhineCard>
          }
        />
      </div>

      {/* 底部汇总 + 5s 复制提示 */}
      <div className="flex items-center gap-2 px-2 py-1 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] text-[11px] shrink-0">
        <span className="flex-1 text-[var(--text-secondary)] truncate">{data.summary || "加载汇总中..."}</span>
        {copyHint && <span className="text-[var(--accent-green)] shrink-0">{copyHint}</span>}
      </div>

      {/* 修改数量弹窗 */}
      <RhineDialog
        open={Boolean(editQtyRow)}
        onOpenChange={(o) => !o && setEditQtyRow(null)}
        title={`修改数量 · ${editQtyRow ? procDisplayName(editQtyRow) : ""}`}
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
                setQtyOverrides((prev) => ({
                  ...prev,
                  [Number(editQtyRow.type_id)]: Math.max(0, Number(editQtyVal) || 0),
                }));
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
                  setQtyOverrides((prev) => ({
                    ...prev,
                    [Number(editQtyRow.type_id)]: Math.max(0, Number(editQtyVal) || 0),
                  }));
                }
                setEditQtyRow(null);
              }}
            >
              确认
            </RhineButton>
          </div>
        </div>
      </RhineDialog>

      {/* 钱包交易记录粘贴导入弹窗 */}
      <RhineDialog
        open={walletOpen}
        onOpenChange={setWalletOpen}
        title="从钱包交易记录粘贴导入"
        subtitle="POST /api/industry/procurement/import-wallet"
        width={620}
      >
        <div className="space-y-3 text-[12px]">
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <span className="text-[var(--text-secondary)]">
              目标原料机库：
              <b className="text-[var(--text-bright)]">
                {hangars.find((h) => h.id === targetHangarId)?.name || "默认材料机库"}
              </b>
            </span>
            <RhineButton
              size="compact"
              onClick={() =>
                void readFromClipboard().then((t) => {
                  if (t) setWalletText(t);
                  else pushToast("剪贴板为空", "未读取到文本", "info");
                })
              }
            >
              读取剪贴板
            </RhineButton>
          </div>
          <textarea
            value={walletText}
            onChange={(e) => setWalletText(e.target.value)}
            rows={7}
            placeholder="在游戏「钱包 → 交易记录」中 Ctrl+A / Ctrl+C 复制后粘贴至此..."
            className="w-full p-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] font-mono text-[11px] outline-none focus:border-[var(--primary)]"
          />
          {walletResult && (
            <div className="p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-1 text-[11px]">
              <div className="flex flex-wrap gap-3">
                <RhineBadge tone="green">入库 {walletResult.added} 种</RhineBadge>
                <RhineBadge tone={walletResult.unmatched_count > 0 ? "yellow" : "neutral"}>
                  未匹配 {walletResult.unmatched_count}
                </RhineBadge>
                <RhineBadge tone="neutral">跳过卖出 {walletResult.sales_skipped}</RhineBadge>
                <RhineBadge tone="neutral">未解析行 {walletResult.unparsed_lines}</RhineBadge>
                <span className="text-[var(--text-primary)]">
                  总成本 <b>{fmtIsk(walletResult.total_cost, 2)}</b> ISK
                </span>
              </div>
            </div>
          )}
          <div className="flex justify-end gap-2">
            <RhineButton size="compact" onClick={() => setWalletOpen(false)}>
              关闭
            </RhineButton>
            <RhineButton size="compact" variant="primary" disabled={walletImporting} onClick={() => void submitWalletImport()}>
              {walletImporting ? "导入中..." : "解析并入库"}
            </RhineButton>
          </div>
        </div>
      </RhineDialog>

      {/* 批量下线结算弹窗 */}
      <CompletePlansDialog
        open={completePlans.length > 0}
        plans={completePlans}
        onOpenChange={(o) => !o && setCompletePlans([])}
        onCompleted={(msg) => {
          pushToast("批量下线完成", msg, "success");
          loadData(true);
        }}
        onError={(t, d) => pushToast(t, d, "error")}
      />
    </div>
  );
};
