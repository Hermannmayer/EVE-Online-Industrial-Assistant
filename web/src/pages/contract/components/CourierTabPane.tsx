/**
 * 合同页「公开跑快递」子标签面板（M10）：防坑过滤条 + 虚拟滚动快递合同表 + 2~10 单避险拼车 TSP 规划。
 */

import React, { useCallback, useEffect, useRef, useState } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import { apiGet, apiSend, fmtNum } from "../../../lib/api";
import { openToolWindow } from "../../../lib/desktop";
import { RhineBadge, RhineButton, RhineSearchField } from "../../../components/ui/RhineControls";
import { useShellStore } from "../../../stores/useShellStore";

interface CourierContractRow {
  contract_id: number;
  region_id: number;
  title: string;
  reward: number;
  collateral: number;
  volume: number;
  days_to_complete: number;
  start_location_id: number;
  end_location_id: number;
  start_name: string;
  end_name: string;
  start_system_id: number;
  end_system_id: number;
  start_system_name: string;
  end_system_name: string;
  start_security: number;
  end_security: number;
  start_is_structure: boolean;
  end_is_structure: boolean;
  jumps: number | null;
  isk_per_jump: number;
  isk_per_m3_jump: number;
  high_risk_systems: { system_id: number; name: string; ship_kills: number }[];
  risk_flags: string[];
}

interface RouteStep {
  step: number;
  action: "pickup" | "delivery";
  contract_id: number;
  system_name: string;
  segment_jumps: number;
  cargo_volume_m3: number;
  cargo_collateral_isk: number;
  reward: number;
  high_risk_systems: { system_id: number; name: string; ship_kills: number }[];
}

interface RoutePlanResp {
  steps: RouteStep[];
  total_jumps: number;
  naive_jumps: number;
  saved_jumps: number;
  total_reward: number;
  isk_per_jump: number;
  peak_volume_m3: number;
  peak_collateral_isk: number;
  high_risk_systems: { system_id: number; name: string; ship_kills: number }[];
  solver_mode: string;
  elapsed_ms: number;
  unfeasible?: boolean;
  reason?: string;
}

export interface CourierTabPaneProps {
  regionId: number;
}

export const CourierTabPane: React.FC<CourierTabPaneProps> = ({ regionId }) => {
  const pushToast = useShellStore((s) => s.pushToast);
  const courierTick = useShellStore((s) => s.eventVersion.courier_contracts_updated || 0);
  const prevTick = useRef(courierTick);

  const [npcOnly, setNpcOnly] = useState(true);
  const [highsecOnly, setHighsecOnly] = useState(true);
  const [avoidGank, setAvoidGank] = useState(true);
  const [shipCap, setShipCap] = useState(62500);
  const [maxCol, setMaxCol] = useState(1_500_000_000);
  const [avoidSystems, setAvoidSystems] = useState("");
  const [keyword, setKeyword] = useState("");
  const [sortBy, setSortBy] = useState("isk_per_jump");

  const [rows, setRows] = useState<CourierContractRow[]>([]);
  const [totalMatched, setTotalMatched] = useState(0);
  const [elapsedMs, setElapsedMs] = useState(0);
  const [loading, setLoading] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  const [plan, setPlan] = useState<RoutePlanResp | null>(null);
  const [planning, setPlanning] = useState(false);

  const scrollRef = useRef<HTMLDivElement | null>(null);
  const virtualizer = useVirtualizer({
    count: rows.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => 44,
    overscan: 12,
  });

  const loadScan = useCallback(async () => {
    setLoading(true);
    const params = new URLSearchParams({
      npc_only: String(npcOnly),
      highsec_only: String(highsecOnly),
      avoid_gank_systems: String(avoidGank),
      max_volume_m3: String(shipCap),
      max_collateral_isk: String(maxCol),
      sort_by: sortBy,
      limit: "500",
    });
    if (regionId > 0) params.set("region_id", String(regionId));
    if (avoidSystems.trim()) params.set("avoid_systems", avoidSystems.trim());
    if (keyword.trim()) params.set("q", keyword.trim());

    try {
      const res = await apiGet<{ total_matched: number; elapsed_ms: number; items: CourierContractRow[] }>(
        `/api/commerce/contracts/courier/scan?${params.toString()}`
      );
      setRows(res.items || []);
      setTotalMatched(res.total_matched || 0);
      setElapsedMs(res.elapsed_ms || 0);
    } catch (err) {
      pushToast("读取公开快递失败", String(err), "error");
    } finally {
      setLoading(false);
    }
  }, [regionId, npcOnly, highsecOnly, avoidGank, shipCap, maxCol, avoidSystems, keyword, sortBy, pushToast]);

  useEffect(() => {
    const t = window.setTimeout(() => void loadScan(), 150);
    return () => window.clearTimeout(t);
  }, [loadScan]);

  useEffect(() => {
    if (prevTick.current === courierTick) return;
    prevTick.current = courierTick;
    setSyncing(false);
    void loadScan();
  }, [courierTick, loadScan]);

  const triggerSync = async () => {
    setSyncing(true);
    try {
      await apiSend("POST", `/api/commerce/contracts/courier/sync?region_id=${regionId || 10000002}`);
      pushToast("已启动同步", "正在后台抓取公开快递合同，完成后自动刷新", "info");
    } catch (err) {
      setSyncing(false);
      pushToast("启动同步失败", String(err), "error");
    }
  };

  const toggleSelect = (cid: number) => {
    setSelectedIds((prev) => {
      if (prev.includes(cid)) return prev.filter((x) => x !== cid);
      if (prev.length >= 10) {
        pushToast("已达上限", "单次拼车最多选择 10 笔合同", "warning");
        return prev;
      }
      return [...prev, cid];
    });
  };

  const planRoute = async () => {
    const chosen = rows.filter((r) => selectedIds.includes(r.contract_id));
    if (chosen.length === 0) {
      pushToast("请选择合同", "请先勾选 1~10 笔快递合同", "info");
      return;
    }
    setPlanning(true);
    try {
      const startSys = chosen[0]!.start_system_id || 30000142;
      const res = await apiSend<RoutePlanResp>("POST", "/api/commerce/contracts/courier/plan-route", {
        start_system_id: startSys,
        contracts: chosen,
        ship_capacity_m3: shipCap,
        max_collateral_isk: maxCol,
        highsec_only: highsecOnly,
        avoid_gank_systems: avoidGank,
        avoid_systems: avoidSystems
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean)
          .map(Number)
          .filter((n) => !Number.isNaN(n)),
      });
      setPlan(res);
      if (res.unfeasible) {
        pushToast("路线不可行", res.reason || "超出船型容量或安全约束", "warning");
      }
    } catch (err) {
      pushToast("规划失败", String(err), "error");
    } finally {
      setPlanning(false);
    }
  };

  return (
    <div className="flex-1 min-h-0 flex flex-col gap-2 px-3 pb-2 text-[var(--text-primary)]">
      {/* 防坑过滤条 */}
      <div className="flex items-center justify-between gap-2 p-2 border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)] flex-wrap shrink-0 text-[11px]">
        <div className="flex items-center gap-2.5 flex-wrap">
          <label className="inline-flex items-center gap-1 cursor-pointer">
            <input type="checkbox" checked={npcOnly} onChange={(e) => setNpcOnly(e.target.checked)} />
            <span>仅限 NPC 站↔NPC 站</span>
          </label>
          <label className="inline-flex items-center gap-1 cursor-pointer">
            <input type="checkbox" checked={highsecOnly} onChange={(e) => setHighsecOnly(e.target.checked)} />
            <span>仅高安</span>
          </label>
          <label className="inline-flex items-center gap-1 cursor-pointer">
            <input type="checkbox" checked={avoidGank} onChange={(e) => setAvoidGank(e.target.checked)} />
            <span>自动绕开高损星系(船损≥5)</span>
          </label>
          <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
            <span>舱容m³</span>
            <input
              type="number"
              value={shipCap}
              onChange={(e) => setShipCap(Math.max(100, Number(e.target.value) || 62500))}
              className="w-20 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
            />
          </label>
          <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
            <span>抵押上限M</span>
            <input
              type="number"
              value={Math.round(maxCol / 1_000_000)}
              onChange={(e) => setMaxCol(Math.max(10, Number(e.target.value) || 1500) * 1_000_000)}
              className="w-16 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
            />
          </label>
          <input
            type="text"
            value={avoidSystems}
            onChange={(e) => setAvoidSystems(e.target.value)}
            placeholder="黑名单星系ID(逗号分隔)"
            className="w-36 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[11px]"
          />
        </div>
        <div className="flex items-center gap-1.5">
          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value)}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5"
          >
            <option value="isk_per_jump">按 ISK/跳</option>
            <option value="reward">按报酬</option>
            <option value="isk_per_m3_jump">按 ISK/(m³·跳)</option>
            <option value="jumps">按跳数升序</option>
          </select>
          <RhineSearchField
            value={keyword}
            onChange={setKeyword}
            onSubmit={() => void loadScan()}
            placeholder="搜星系/空间站/合同ID"
            className="w-[155px]"
          />
          <RhineButton size="compact" onClick={() => void triggerSync()} disabled={syncing}>
            {syncing ? "同步中…" : "后台同步"}
          </RhineButton>
          <RhineButton
            size="compact"
            variant="primary"
            onClick={() => void planRoute()}
            disabled={planning || selectedIds.length === 0}
          >
            规划拼单 ({selectedIds.length}/10)
          </RhineButton>
        </div>
      </div>

      {/* 主表 + 拼单路线面板 */}
      <div className="flex-1 min-h-0 flex gap-2">
        <div className="flex-1 min-w-0 flex flex-col border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)] overflow-hidden">
          <div className="grid grid-cols-[34px_minmax(170px,2fr)_minmax(170px,2fr)_0.8fr_0.9fr_0.9fr_0.7fr_0.9fr] items-center px-2 py-1.5 bg-[var(--bg-surface-light)] border-b border-[var(--border)] text-[11px] text-[var(--text-secondary)] font-semibold shrink-0">
            <div />
            <div>起点</div>
            <div>终点</div>
            <div className="text-right">体积 m³</div>
            <div className="text-right">抵押</div>
            <div className="text-right">报酬</div>
            <div className="text-right">跳数</div>
            <div className="text-right">ISK/跳</div>
          </div>

          <div ref={scrollRef} className="flex-1 min-h-0 overflow-auto">
            {rows.length === 0 ? (
              <div className="p-8 text-center text-[12px] text-[var(--text-secondary)]">
                {loading ? "正在读取本地快照…" : "暂无公开快递合同，请点击右上角「后台同步」"}
              </div>
            ) : (
              <div style={{ height: `${virtualizer.getTotalSize()}px`, position: "relative", width: "100%" }}>
                {virtualizer.getVirtualItems().map((vi) => {
                  const row = rows[vi.index]!;
                  const checked = selectedIds.includes(row.contract_id);
                  const privateBlocked = row.risk_flags.includes("structure_private_403");
                  return (
                    <div
                      key={row.contract_id}
                      style={{
                        position: "absolute",
                        top: 0,
                        left: 0,
                        width: "100%",
                        height: `${vi.size}px`,
                        transform: `translateY(${vi.start}px)`,
                      }}
                      className={`grid grid-cols-[34px_minmax(170px,2fr)_minmax(170px,2fr)_0.8fr_0.9fr_0.9fr_0.7fr_0.9fr] items-center px-2 text-[11px] border-b border-[var(--border)]/35 tabular-nums ${
                        checked ? "bg-[var(--row-selected-bg)]" : "hover:bg-[var(--row-hover-bg)]"
                      }`}
                    >
                      <div className="text-center">
                        <input
                          type="checkbox"
                          checked={checked}
                          disabled={privateBlocked}
                          onChange={() => toggleSelect(row.contract_id)}
                          className="cursor-pointer"
                        />
                      </div>
                      <div className="min-w-0 pr-2">
                        <div className="truncate font-medium">
                          {row.start_is_structure && <RhineBadge tone={privateBlocked ? "red" : "yellow"}>建筑</RhineBadge>}{" "}
                          {row.start_name}
                        </div>
                        <div className="text-[10px] text-[var(--text-secondary)] truncate">
                          {row.start_system_name} ({row.start_security.toFixed(1)})
                        </div>
                      </div>
                      <div className="min-w-0 pr-2">
                        <div className="truncate font-medium">
                          {row.end_is_structure && <RhineBadge tone={privateBlocked ? "red" : "yellow"}>建筑</RhineBadge>}{" "}
                          {row.end_name}
                        </div>
                        <div className="text-[10px] text-[var(--text-secondary)] truncate">
                          {row.end_system_name} ({row.end_security.toFixed(1)})
                        </div>
                      </div>
                      <div className="text-right">{fmtNum(row.volume, 0)}</div>
                      <div className="text-right">{fmtNum(row.collateral / 1_000_000, 1)}M</div>
                      <div className="text-right text-[var(--accent-green)] font-semibold">{fmtNum(row.reward / 1_000_000, 2)}M</div>
                      <div className="text-right">
                        {row.jumps ?? "—"}
                        {row.high_risk_systems.length > 0 && <span className="text-[var(--accent-red)] ml-1">⚠</span>}
                      </div>
                      <div className="text-right font-semibold text-[var(--accent-cyan)]">{fmtNum(row.isk_per_jump, 0)}</div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
          <div className="px-2.5 py-1 border-t border-[var(--border)] text-[11px] text-[var(--text-secondary)] tabular-nums shrink-0">
            匹配 {totalMatched} 笔 · 读取耗时 {elapsedMs}ms
          </div>
        </div>

        {/* 拼单路线卡片面板 */}
        {plan && (
          <div className="w-[330px] shrink-0 h-full flex flex-col border border-[var(--border)] bg-[var(--bg-surface)] rounded-[2px] overflow-hidden">
            <div className="flex items-center justify-between px-3 py-2 border-b border-[var(--border)]">
              <span className="text-[12px] font-semibold">最优拼单路线 ({plan.solver_mode})</span>
              <button
                type="button"
                onClick={() => setPlan(null)}
                className="text-[11px] text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
              >
                关闭
              </button>
            </div>
            <div className="p-2.5 border-b border-[var(--border)]/60 grid grid-cols-2 gap-1.5 text-[11px] tabular-nums">
              <RhineBadge tone="cyan">总跳数 {plan.total_jumps} (省 {plan.saved_jumps})</RhineBadge>
              <RhineBadge tone="green">ISK/跳 {fmtNum(plan.isk_per_jump, 0)}</RhineBadge>
              <div className="text-[var(--text-secondary)]">峰值体积: {fmtNum(plan.peak_volume_m3, 0)} m³</div>
              <div className="text-[var(--text-secondary)]">耗时: {plan.elapsed_ms} ms</div>
            </div>
            <div className="flex-1 min-h-0 overflow-auto p-2 space-y-1.5 text-[11px]">
              {plan.unfeasible ? (
                <div className="p-3 text-[var(--accent-red)]">{plan.reason}</div>
              ) : (
                plan.steps.map((s) => (
                  <div key={`${s.step}-${s.contract_id}-${s.action}`} className="p-2 border border-[var(--border)]/60 rounded-[2px] bg-[var(--bg-surface-light)]">
                    <div className="flex justify-between">
                      <span className="font-semibold">
                        #{s.step} {s.action === "pickup" ? "装货" : "交货"} · {s.system_name}
                      </span>
                      <span className="text-[var(--accent-cyan)] tabular-nums">+{s.segment_jumps} 跳</span>
                    </div>
                    <div className="text-[10px] text-[var(--text-secondary)] tabular-nums">
                      合同 #{s.contract_id} · 舱容 {fmtNum(s.cargo_volume_m3, 0)} m³ · 抵押 {fmtNum(s.cargo_collateral_isk / 1_000_000, 1)}M
                    </div>
                  </div>
                ))
              )}
            </div>
            <div className="p-2 border-t border-[var(--border)]">
              <RhineButton
                variant="primary"
                size="compact"
                className="w-full"
                onClick={() => void openToolWindow("trade-cart", "/window/trade-cart", "交易执行小窗", 860, 600, true)}
              >
                打开置顶执行小窗
              </RhineButton>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
