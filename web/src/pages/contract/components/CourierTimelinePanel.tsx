/**
 * 跑快递右侧美团外卖骑手式配送时间轴面板。
 */

import React, { useState } from "react";
import { useTranslation } from "react-i18next";
import { apiSend, fmtNum } from "../../../lib/api";
import { copyToClipboard } from "../../../lib/desktop";
import { RhineBadge } from "../../../components/ui/RhineControls";
import { useShellStore } from "../../../stores/useShellStore";

export interface LowsecSystemInfo {
  system_id: number;
  name: string;
  security: number;
  ship_kills: number;
  pod_kills: number;
  whitelisted?: boolean;
}

export interface RouteStep {
  step: number;
  action: "pickup" | "delivery" | "destination";
  contract_id: number;
  system_id?: number;
  system_name: string;
  location_id?: number;
  location_name?: string;
  segment_jumps: number;
  cargo_volume_m3: number;
  cargo_collateral_isk: number;
  reward: number;
  high_risk_systems: { system_id: number; name: string; ship_kills: number }[];
  lowsec_systems?: LowsecSystemInfo[];
}

export interface RoutePlanResp {
  steps: RouteStep[];
  total_jumps: number;
  naive_jumps: number;
  saved_jumps: number;
  highsec_total_jumps?: number | null;
  shortcut_saved_jumps?: number | null;
  route_mode?: string;
  total_reward: number;
  isk_per_jump: number;
  peak_volume_m3: number;
  peak_collateral_isk: number;
  volume_utilization?: number;
  collateral_utilization?: number;
  collateral_bottleneck?: boolean;
  route_label?: string;
  high_risk_systems: { system_id: number; name: string; ship_kills: number }[];
  lowsec_systems?: LowsecSystemInfo[];
  solver_mode: string;
  elapsed_ms: number;
  unfeasible?: boolean;
  reason?: string;
  chain_type?: "roundtrip" | "oneway";
}

export interface CourierTimelinePanelProps {
  plan: RoutePlanResp;
  startSystemName: string;
  shipCap: number;
  maxCol: number;
  charName?: string;
  onClose: () => void;
}

function getSecurityTone(security: number): "green" | "yellow" | "red" {
  if (security >= 0.45) return "green";
  if (security > 0.0) return "yellow";
  return "red";
}

function getBarColor(ratio: number): string {
  if (ratio > 1) return "var(--accent-red)";
  if (ratio >= 0.85) return "var(--accent-yellow)";
  return "var(--accent-cyan)";
}

export const CourierTimelinePanel: React.FC<CourierTimelinePanelProps> = ({
  plan,
  startSystemName,
  shipCap,
  maxCol,
  charName = "",
  onClose,
}) => {
  const pushToast = useShellStore((s) => s.pushToast);
  const { t } = useTranslation();
  const [openedIds, setOpenedIds] = useState<Set<number>>(() => new Set());
  const [waypointKeys, setWaypointKeys] = useState<Set<string>>(() => new Set());
  const [batchingWaypoints, setBatchingWaypoints] = useState(false);

  const volRatio = shipCap > 0 ? plan.peak_volume_m3 / shipCap : 0;
  const colRatio = maxCol > 0 ? plan.peak_collateral_isk / maxCol : 0;
  const volPct = Math.min(100, Math.max(0, volRatio * 100));
  const colPct = Math.min(100, Math.max(0, colRatio * 100));
  const shortcutSaved = plan.shortcut_saved_jumps ?? 0;
  const lowsecList = plan.lowsec_systems || [];

  const handleOpenInGame = (contractId: number) => {
    void apiSend<{ ok: boolean; message?: string }>(
      "POST",
      `/api/commerce/contracts/${contractId}/open-in-game`,
      { char_name: charName.trim() }
    )
      .then((res) => {
        if (res.ok) {
          setOpenedIds((prev) => new Set(prev).add(contractId));
        }
        pushToast(
          res.ok ? t("contract.bidActions.openSent") : t("contract.bidActions.openFailed"),
          res.message || t("contract.ai.pillLabel", { id: contractId }),
          res.ok ? "success" : "warning"
        );
      })
      .catch((err) => pushToast(t("contract.bidActions.openFailed"), String(err), "error"));
  };

  const handleSetWaypoint = (
    destId: number | undefined,
    label: string,
    stepKey?: string
  ) => {
    if (!destId) {
      pushToast(t("contract.courierx.batchWaypointFail"), label, "warning");
      return;
    }
    void apiSend<{ ok?: boolean; message?: string }>(
      "POST",
      "/api/commerce/contracts/courier/waypoint",
      {
        destination_id: destId,
        char_name: charName.trim() || undefined,
        add_to_beginning: false,
        clear_other_waypoints: false,
      }
    )
      .then((res) => {
        if (res.ok !== false && stepKey) {
          setWaypointKeys((prev) => new Set(prev).add(stepKey));
        }
        pushToast(
          res.ok === false ? t("contract.timeline.wpFailed") : t("contract.timeline.wpSent"),
          res.message || label,
          res.ok === false ? "warning" : "success"
        );
      })
      .catch((err) => pushToast(t("contract.timeline.wpFailed"), String(err), "error"));
  };

  const handleBatchWaypoints = async () => {
    const destIds = plan.steps
      .map((s) => s.location_id || s.system_id || 0)
      .filter((id) => id > 0);
    if (destIds.length === 0) {
      pushToast(t("contract.courierx.batchWaypointEmpty"), "", "warning");
      return;
    }
    setBatchingWaypoints(true);
    try {
      const res = await apiSend<{ ok?: boolean; sent?: number; message?: string }>(
        "POST",
        "/api/commerce/contracts/courier/waypoints-batch",
        {
          destination_ids: destIds,
          char_name: charName.trim() || undefined,
        }
      );
      if (res.ok !== false) {
        const allKeys = new Set(
          plan.steps.map((s) => `${s.step}-${s.contract_id}-${s.action}`)
        );
        setWaypointKeys(allKeys);
        pushToast(
          t("contract.courierx.batchWaypointOk", { count: res.sent ?? destIds.length }),
          res.message || "",
          "success"
        );
      } else {
        pushToast(t("contract.courierx.batchWaypointFail"), res.message || "", "warning");
      }
    } catch (err) {
      pushToast(t("contract.courierx.batchWaypointFail"), String(err), "error");
    } finally {
      setBatchingWaypoints(false);
    }
  };

  return (
    <div className="w-[360px] shrink-0 h-full flex flex-col border border-[var(--border)] bg-[var(--bg-surface)] rounded-[2px] overflow-hidden text-[var(--text-primary)]">
      {/* 标题栏 */}
      <div className="flex items-center justify-between px-3 py-2 border-b border-[var(--border)] bg-[var(--bg-surface-light)] shrink-0">
        <div className="flex items-center gap-1.5 min-w-0">
          <span className="text-[12px] font-semibold truncate">
            {t("contract.timeline.title", { mode: plan.solver_mode })}
          </span>
          {plan.chain_type && (
            <RhineBadge tone={plan.chain_type === "roundtrip" ? "green" : "cyan"}>
              {plan.chain_type === "roundtrip" ? t("contract.courierx.roundtripChain") : t("contract.courierx.onewayChain")}
            </RhineBadge>
          )}
        </div>
        <div className="flex items-center gap-1.5 shrink-0">
          {!plan.unfeasible && plan.steps.length > 0 && (
            <button
              type="button"
              disabled={batchingWaypoints}
              onClick={() => void handleBatchWaypoints()}
              className="text-[10px] px-1.5 py-0.5 rounded-[2px] border border-[var(--accent-cyan)]/60 text-[var(--accent-cyan)] hover:bg-[var(--accent-cyan)]/10 cursor-pointer disabled:opacity-40"
            >
              {batchingWaypoints
                ? t("contract.courierx.batchWaypointSending")
                : t("contract.courierx.batchWaypointBtn")}
            </button>
          )}
          <button
            type="button"
            onClick={onClose}
            className="text-[11px] text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer shrink-0"
          >
            {t("contract.timeline.close")}
          </button>
        </div>
      </div>

      {/* 顶部汇总卡 */}
      <div className="p-2.5 border-b border-[var(--border)]/70 space-y-2 shrink-0 text-[11px] tabular-nums">
        <div className="grid grid-cols-2 gap-1.5">
          <div className="p-1.5 rounded-[2px] border border-[var(--border)]/60 bg-[var(--bg-surface-light)]">
            <div className="text-[10px] text-[var(--text-secondary)]">{t("contract.timeline.totalJumps")}</div>
            <div className="flex items-center gap-1.5 flex-wrap">
              <span className="text-[13px] font-semibold text-[var(--accent-cyan)]">
                {t("contract.courierx.jumpsCount", { count: plan.total_jumps })}
              </span>
              {shortcutSaved > 0 && (
                <RhineBadge tone="green">{t("contract.timeline.savedVsHighsec", { count: shortcutSaved })}</RhineBadge>
              )}
            </div>
          </div>
          <div className="p-1.5 rounded-[2px] border border-[var(--border)]/60 bg-[var(--bg-surface-light)]">
            <div className="text-[10px] text-[var(--text-secondary)]">{t("contract.timeline.totalReward")}</div>
            <div className="text-[13px] font-semibold text-[var(--accent-green)]">
              {fmtNum(plan.total_reward / 1_000_000, 2)}M
            </div>
          </div>
          <div className="p-1.5 rounded-[2px] border border-[var(--border)]/60 bg-[var(--bg-surface-light)]">
            <div className="text-[10px] text-[var(--text-secondary)]">{t("contract.timeline.iskPerJump")}</div>
            <div className="text-[12px] font-semibold text-[var(--accent-cyan)]">
              {fmtNum(plan.isk_per_jump, 0)}
            </div>
          </div>
          <div className="p-1.5 rounded-[2px] border border-[var(--border)]/60 bg-[var(--bg-surface-light)]">
            <div className="text-[10px] text-[var(--text-secondary)]">{t("contract.timeline.elapsedAndSaved")}</div>
            <div className="text-[12px] text-[var(--text-secondary)]">
              {plan.elapsed_ms}ms · {t("contract.timeline.savedByBundle", { count: plan.saved_jumps })}
            </div>
          </div>
        </div>

        {/* 双进度条：峰值舱容 & 峰值抵押 */}
        <div className="space-y-1.5">
          <div>
            <div className="flex justify-between text-[10px] mb-0.5">
              <span className="text-[var(--text-secondary)]">{t("contract.timeline.peakVolume")}</span>
              <span className={volRatio > 1 ? "text-[var(--accent-red)] font-semibold" : ""}>
                {fmtNum(plan.peak_volume_m3, 0)} / {fmtNum(shipCap, 0)} m³ ({fmtNum(volRatio * 100, 0)}%)
              </span>
            </div>
            <div className="h-1.5 w-full rounded-[1px] bg-[var(--bg-surface-light)] border border-[var(--border)]/40 overflow-hidden">
              <div
                className="h-full transition-all"
                style={{ width: `${volPct}%`, backgroundColor: getBarColor(volRatio) }}
              />
            </div>
          </div>
          <div>
            <div className="flex justify-between text-[10px] mb-0.5">
              <span className="text-[var(--text-secondary)]">{t("contract.timeline.peakCollateral")}</span>
              <span className={colRatio > 1 ? "text-[var(--accent-red)] font-semibold" : ""}>
                {fmtNum(plan.peak_collateral_isk / 1_000_000, 1)} / {fmtNum(maxCol / 1_000_000, 0)}M ({fmtNum(colRatio * 100, 0)}%)
              </span>
            </div>
            <div className="h-1.5 w-full rounded-[1px] bg-[var(--bg-surface-light)] border border-[var(--border)]/40 overflow-hidden">
              <div
                className="h-full transition-all"
                style={{ width: `${colPct}%`, backgroundColor: getBarColor(colRatio) }}
              />
            </div>
          </div>
          {plan.collateral_bottleneck && (
            <div className="px-2 py-1 rounded-[2px] border border-[var(--accent-yellow)]/50 bg-[var(--accent-yellow)]/10 text-[10px] text-[var(--accent-yellow)]">
              {t("contract.courierx.collateralBottleneckTip")}
            </div>
          )}
        </div>

        {/* 低安/00 近道提示条 */}
        {lowsecList.length > 0 && (
          <div className="p-2 rounded-[2px] border border-[var(--accent-yellow)]/50 bg-[var(--accent-yellow)]/10 space-y-1">
            <div className="text-[10px] font-semibold text-[var(--accent-yellow)]">
              {t("contract.timeline.lowsecTitle", { count: lowsecList.length })}
            </div>
            <div className="flex flex-wrap gap-1">
              {lowsecList.map((ls) => (
                <div
                  key={ls.system_id}
                  className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)]/60 text-[10px]"
                >
                  <span className="font-medium">{ls.name}</span>
                  <RhineBadge tone={getSecurityTone(ls.security)}>
                    {ls.security.toFixed(1)}
                  </RhineBadge>
                  <span className="text-[var(--text-secondary)]">
                    {t("contract.timeline.killsShort", { ship: ls.ship_kills, pod: ls.pod_kills })}
                  </span>
                  {ls.whitelisted && <RhineBadge tone="green">{t("contract.timeline.whitelisted")}</RhineBadge>}
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* 纵向骑手时间轴 */}
      <div className="flex-1 min-h-0 overflow-auto p-3 text-[11px]">
        {plan.unfeasible ? (
          <div className="p-3 border border-[var(--accent-red)]/50 bg-[var(--accent-red)]/10 rounded-[2px] text-[var(--accent-red)]">
            {plan.reason || t("contract.timeline.unfeasibleFallback")}
          </div>
        ) : (
          <div className="relative pl-5 space-y-2.5">
            {/* 竖向连接线 */}
            <div
              className="absolute left-[7px] top-2 bottom-2 w-[2px] bg-[var(--border)]"
              aria-hidden="true"
            />

            {/* 起点出发节点 */}
            <div className="relative">
              <span className="absolute -left-[18px] top-1.5 w-2.5 h-2.5 rounded-full bg-[var(--accent-cyan)] ring-2 ring-[var(--bg-surface)]" />
              <div className="p-2 rounded-[2px] border border-[var(--accent-cyan)]/40 bg-[var(--bg-surface-light)]">
                <div className="font-semibold text-[var(--accent-cyan)]">
                  {t("contract.timeline.startNode", { name: startSystemName })}
                </div>
                <div className="text-[10px] text-[var(--text-secondary)] mt-0.5">
                  {t("contract.timeline.startSub", { count: plan.steps.length })}
                </div>
              </div>
            </div>

            {/* 装货 / 交货 / 终点节点 */}
            {plan.steps.map((s) => {
              const stepKey = `${s.step}-${s.contract_id}-${s.action}`;
              const isPickup = s.action === "pickup";
              const isDest = s.action === "destination";
              const isOpened = !isDest && openedIds.has(s.contract_id);
              const isWpDone = waypointKeys.has(stepKey);
              const wpDestId = s.location_id || s.system_id;
              const wpLabel = s.location_name || s.system_name;
              return (
                <div key={stepKey} className="relative">
                  <span
                    className={`absolute -left-[18px] top-2 w-2.5 h-2.5 rounded-full ring-2 ring-[var(--bg-surface)] ${
                      isDest
                        ? "bg-[var(--accent-cyan)]"
                        : isPickup
                          ? "bg-[var(--accent-yellow)]"
                          : "bg-[var(--accent-green)]"
                    }`}
                  />
                  <div className="p-2 border border-[var(--border)]/70 rounded-[2px] bg-[var(--bg-surface-light)] space-y-1">
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-1.5 min-w-0">
                        <RhineBadge tone={isDest ? "cyan" : isPickup ? "yellow" : "green"}>
                          {isDest
                            ? t("contract.courierx.stepDest")
                            : isPickup
                              ? t("contract.timeline.stepPickup")
                              : t("contract.timeline.stepDelivery")}
                        </RhineBadge>
                        <span className="font-semibold truncate">
                          #{s.step} {s.system_name}
                        </span>
                      </div>
                      <span className="text-[var(--accent-cyan)] font-semibold tabular-nums shrink-0">
                        +{t("contract.courierx.jumpsCount", { count: s.segment_jumps })}
                      </span>
                    </div>
                    {s.location_name && s.location_name !== s.system_name && (
                      <div className="text-[10px] text-[var(--text-primary)]/80 truncate">
                        {s.location_name}
                      </div>
                    )}

                    <div className="text-[10px] text-[var(--text-secondary)] tabular-nums flex items-center justify-between gap-2">
                      <span>{isDest ? t("contract.courierx.finalStop") : t("contract.ai.pillLabel", { id: s.contract_id })}</span>
                      <span>
                        {t("contract.timeline.cargoSummary", { vol: fmtNum(s.cargo_volume_m3, 0), col: fmtNum(s.cargo_collateral_isk / 1_000_000, 1) })}
                      </span>
                    </div>

                    {s.lowsec_systems && s.lowsec_systems.length > 0 && (
                      <div className="flex flex-wrap gap-1 pt-0.5">
                        {s.lowsec_systems.map((ls) => (
                          <span
                            key={ls.system_id}
                            className="inline-flex items-center gap-1 text-[9px] px-1 py-0.5 rounded-[2px] border border-[var(--accent-yellow)]/50 text-[var(--accent-yellow)]"
                          >
                            {ls.name} ({ls.security.toFixed(1)})
                            {ls.whitelisted ? t("contract.timeline.whiteShort") : ""}
                          </span>
                        ))}
                      </div>
                    )}

                    <div className="flex items-center justify-end gap-1 pt-1">
                      {!isDest && (
                        <button
                          type="button"
                          onClick={() => handleOpenInGame(s.contract_id)}
                          className={`text-[10px] px-1.5 py-0.5 rounded-[2px] cursor-pointer hover:opacity-90 ${
                            isOpened
                              ? "border border-[var(--accent-green)]/60 text-[var(--accent-green)] bg-[var(--accent-green)]/10"
                              : "bg-[var(--primary)] text-[var(--text-on-primary)]"
                          }`}
                        >
                          {isOpened ? t("contract.courierx.openedInGame") : t("contract.timeline.openInGame")}
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => handleSetWaypoint(wpDestId, wpLabel, stepKey)}
                        className={`text-[10px] px-1.5 py-0.5 rounded-[2px] border cursor-pointer ${
                          isWpDone
                            ? "border-[var(--accent-green)]/60 text-[var(--accent-green)] bg-[var(--accent-green)]/10"
                            : "border-[var(--accent-cyan)]/60 text-[var(--accent-cyan)] hover:bg-[var(--accent-cyan)]/10"
                        }`}
                      >
                        {isWpDone ? t("contract.courierx.waypointSet") : t("contract.timeline.setWaypoint")}
                      </button>
                      {!isDest && (
                        <button
                          type="button"
                          onClick={() => {
                            void copyToClipboard(String(s.contract_id));
                            pushToast(t("contract.timeline.copiedId"), String(s.contract_id), "success");
                          }}
                          className="text-[10px] px-1.5 py-0.5 rounded-[2px] border border-[var(--border)] hover:bg-[var(--bg-hover)] cursor-pointer"
                        >
                          {t("contract.timeline.copyId")}
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
};
