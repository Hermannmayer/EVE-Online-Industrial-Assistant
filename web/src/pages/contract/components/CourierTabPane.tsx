/**
 * 公开跑快递子标签核心状态 Hook 对应的视图容器：负责串联控制栏、推荐链条、合同虚拟列表与路径时间轴。
 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineBadge, RhineButton } from "../../../components/ui/RhineControls";
import { useCourierScanner } from "../hooks/useCourierScanner";
import { CourierChainStrip } from "./CourierChainStrip";
import { CourierContractList } from "./CourierContractList";
import { CourierControlBar } from "./CourierControlBar";
import { CourierSystemManagerModal } from "./CourierSystemManagerModal";
import { CourierTimelinePanel } from "./CourierTimelinePanel";

export interface CourierTabPaneProps {
  regionId: number;
  regionIds?: number[];
  charName?: string;
  charOptions?: string[];
  onChangeChar?: (v: string) => void;
}

export const CourierTabPane: React.FC<CourierTabPaneProps> = ({
  regionId: _regionId,
  regionIds: _regionIds,
  charName = "",
  charOptions,
  onChangeChar,
}) => {
  const { t } = useTranslation();
  const s = useCourierScanner(charName);
  const { prefs } = s;

  return (
    <div className="flex-1 min-h-0 flex flex-col gap-2 px-3 pb-2 text-[var(--text-primary)]">
      <CourierControlBar
        route={{
          startSystem: s.startSystem,
          destSystem: prefs.destSystem,
          returnToStart: prefs.returnToStart,
          direction: prefs.direction,
          locatingChar: s.locatingChar,
          corridor: s.corridor,
          onSelectStart: (sys) => { s.startPickedRef.current = true; s.setStartSystem(sys); },
          onSelectDest: (v) => s.setPrefs((p) => ({ ...p, destSystem: v, returnToStart: v ? false : p.returnToStart })),
          onToggleReturnToStart: () => s.setPrefs((p) => ({ ...p, destSystem: null, returnToStart: !p.returnToStart })),
          onChangeDirection: (d) => s.updatePref("direction", d),
          onReadCharLocation: () => void s.readCharLocation(),
          onSwapStartDest: s.swapStartDest,
        }}
        filters={{
          shipCap: prefs.shipCap,
          maxCol: prefs.maxCol,
          maxApproachJumps: s.maxApproachJumps,
          minHoursLeft: s.minHoursLeft,
          maxDetourJumps: prefs.maxDetourJumps,
          corridorOnly: prefs.corridorOnly,
          routeMode: prefs.routeMode,
          shortcutMaxKills: prefs.shortcutMaxKills,
          avoidCount: s.avoidList.length,
          whitelistCount: s.whitelistList.length,
          npcOnly: prefs.npcOnly,
          avoidGank: prefs.avoidGank,
          sortBy: prefs.sortBy,
          keyword: s.keyword,
          onChangeShipCap: (v) => s.updatePref("shipCap", v),
          onChangeMaxCol: (v) => s.updatePref("maxCol", v),
          onChangeMaxApproachJumps: s.setMaxApproachJumps,
          onChangeMinHoursLeft: s.setMinHoursLeft,
          onChangeMaxDetourJumps: (v) => s.updatePref("maxDetourJumps", v),
          onChangeCorridorOnly: (v) => s.updatePref("corridorOnly", v),
          onChangeRouteMode: (v) => s.updatePref("routeMode", v),
          onChangeShortcutMaxKills: (v) => s.updatePref("shortcutMaxKills", v),
          onOpenManager: () => s.setManagerOpen(true),
          onChangeNpcOnly: (v) => s.updatePref("npcOnly", v),
          onChangeAvoidGank: (v) => s.updatePref("avoidGank", v),
          onChangeSortBy: (v) => s.updatePref("sortBy", v),
          onChangeKeyword: s.setKeyword,
          onSubmitSearch: () => void s.loadScan(),
        }}
        dispatch={{
          dispatchPrefs: prefs.dispatchPrefs,
          recommending: s.recommending,
          planning: s.planning,
          selectedCount: s.selectedIds.length,
          charName,
          charOptions,
          onChangeChar,
          onSyncCourier: () => void s.handleSyncCourier(),
          syncing: s.syncingCourier,
          onChangeDispatchPrefs: s.handleDispatchPrefsChange,
          onRunSmartDispatch: () => void s.runSmartDispatch(),
          onPlanSelected: () => void s.planRoute(),
        }}
      />

      <CourierChainStrip
        chains={s.chains}
        activeChainId={s.activeChainId}
        onSelectChain={(chain) => s.selectChain(chain)}
      />

      <div className="flex-1 min-h-0 flex gap-2">
        <div className="flex-1 min-w-0 flex flex-col border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)] overflow-hidden">
          {s.anchorContractId !== null && (
            <div className="flex items-center justify-between px-2.5 py-1.5 bg-[var(--accent-cyan)]/10 border-b border-[var(--accent-cyan)]/40 text-[11px] shrink-0">
              <div className="flex items-center gap-2">
                <RhineBadge tone="cyan">{t("contract.courierx.anchorBadge")}</RhineBadge>
                <span>
                  #{s.anchorContractId} ·{" "}
                  {s.findingNearby
                    ? t("contract.courierx.findingNearby")
                    : t("contract.courierx.nearbyCount", { count: s.nearbyAdditions.length })}
                </span>
              </div>
              <RhineButton size="compact" onClick={s.exitAnchorMode}>
                {t("contract.courierx.exitAnchor")}
              </RhineButton>
            </div>
          )}

          <div
            className={`${s.tableGrid} items-center px-2 py-1.5 bg-[var(--bg-surface-light)] border-b border-[var(--border)] text-[11px] text-[var(--text-secondary)] font-semibold shrink-0`}
          >
            <div />
            <div>{t("contract.courierx.colOrigin")}</div>
            <div>{t("contract.courierx.colDest")}</div>
            <div className="text-right">{t("contract.courierx.colApproach")}</div>
            {s.hasDest && <div className="text-right">{t("contract.courierx.colDetour")}</div>}
            <div className="text-right">{t("contract.courierx.colVolume")}</div>
            <div className="text-right">{t("contract.courierx.colCollateral")}</div>
            <div className="text-right">{t("contract.courierx.colReward")}</div>
            <div className="text-right">{t("contract.courierx.colJumps")}</div>
            <div className="text-right">{t("contract.courierx.colIskPerJump")}</div>
            <div className="text-center">{t("contract.courierx.colAction")}</div>
          </div>

          <CourierContractList
            rows={s.rows}
            tableGrid={s.tableGrid}
            hasDest={s.hasDest}
            loading={s.loading}
            scrollRef={s.scrollRef}
            virtualizer={s.virtualizer}
            selectedIds={s.selectedIds}
            anchorContractId={s.anchorContractId}
            nearbyMap={s.nearbyMap}
            onToggleSelect={s.toggleSelect}
            onAddNearbyToPlan={s.addNearbyToPlan}
            onEnterAnchorMode={(cid) => void s.enterAnchorMode(cid)}
          />
          <div className="px-2.5 py-1 border-t border-[var(--border)] text-[11px] text-[var(--text-secondary)] tabular-nums shrink-0 flex items-center justify-between">
            <span>
              {t("contract.courierx.footerSummary", {
                total: s.totalMatched,
                ms: s.elapsedMs,
                origin: s.startSystem.name,
                dest: prefs.destSystem ? ` → ${prefs.destSystem.name}` : "",
              })}
            </span>
            {s.chainsElapsedMs > 0 && s.chains.length > 0 && (
              <span>{t("contract.courierx.dispatchElapsed", { ms: s.chainsElapsedMs })}</span>
            )}
          </div>
        </div>

        {s.plan && (
          <CourierTimelinePanel
            plan={s.plan}
            startSystemName={s.startSystem.name}
            shipCap={prefs.shipCap}
            maxCol={prefs.maxCol}
            charName={charName}
            onClose={() => { s.setPlan(null); s.setActiveChainId(null); }}
          />
        )}
      </div>

      <CourierSystemManagerModal
        open={s.managerOpen}
        onClose={() => s.setManagerOpen(false)}
        avoidSystems={s.avoidList}
        whitelistSystems={s.whitelistList}
        onChangeAvoid={s.setAvoidList}
        onChangeWhitelist={s.setWhitelistList}
      />
    </div>
  );
};
