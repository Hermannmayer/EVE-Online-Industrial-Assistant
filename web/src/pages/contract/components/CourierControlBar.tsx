/**
 * 公开跑快递顶部控制台：起终点与船型配置、主干线提示、NPC/安全/避让开关、排序与智能派单触发区。
 */

import React, { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import i18n from "../../../i18n";
import {
  RhineBadge,
  RhineButton,
  RhineSearchField,
  RhineSelect,
} from "../../../components/ui/RhineControls";
import { RhineIcon } from "../../../components/ui/RhineIcon";
import { ToolbarDivider } from "../../../components/ui/ToolbarDivider";
import type { ManagedSystem } from "./CourierSystemManagerModal";
import { SystemPickerDropdown } from "./SystemPickerDropdown";
import {
  DEFAULT_DISPATCH_PREFS,
  ROUTE_MODES,
  ROUTE_MODE_LABEL,
  SHIP_PRESETS,
  SORT_OPTIONS,
  STRATEGY_OPTIONS,
  type CorridorInfo,
  type CourierDirection,
  type DispatchPrefs,
  type DispatchStrategy,
  type RouteMode,
} from "./courierTypesAndPrefs";

export interface CourierRouteGroup {
  startSystem: ManagedSystem;
  destSystem: ManagedSystem | null;
  returnToStart?: boolean;
  direction?: CourierDirection;
  locatingChar: boolean;
  corridor: CorridorInfo | null;
  onSelectStart: (sys: ManagedSystem) => void;
  onSelectDest: (sys: ManagedSystem | null) => void;
  onToggleReturnToStart?: () => void;
  onChangeDirection?: (dir: CourierDirection) => void;
  onReadCharLocation: () => void;
  onSwapStartDest: () => void;
}

export interface CourierShipFilterGroup {
  shipCap: number;
  maxCol: number;
  maxApproachJumps?: number;
  minHoursLeft?: number;
  maxDetourJumps: number;
  corridorOnly: boolean;
  routeMode: RouteMode;
  shortcutMaxKills: number;
  avoidCount: number;
  whitelistCount: number;
  npcOnly: boolean;
  avoidGank: boolean;
  sortBy: string;
  keyword: string;
  onChangeShipCap: (cap: number) => void;
  onChangeMaxCol: (col: number) => void;
  onChangeMaxApproachJumps?: (jumps: number) => void;
  onChangeMinHoursLeft?: (hours: number) => void;
  onChangeMaxDetourJumps: (jumps: number) => void;
  onChangeCorridorOnly: (val: boolean) => void;
  onChangeRouteMode: (mode: RouteMode) => void;
  onChangeShortcutMaxKills: (kills: number) => void;
  onOpenManager: () => void;
  onChangeNpcOnly: (val: boolean) => void;
  onChangeAvoidGank: (val: boolean) => void;
  onChangeSortBy: (val: string) => void;
  onChangeKeyword: (val: string) => void;
  onSubmitSearch: () => void;
}

export interface CourierDispatchGroup {
  dispatchPrefs: DispatchPrefs;
  recommending: boolean;
  planning: boolean;
  selectedCount: number;
  charName?: string;
  charOptions?: string[];
  onChangeChar?: (v: string) => void;
  onSyncCourier?: () => void;
  syncing?: boolean;
  onChangeDispatchPrefs: React.Dispatch<React.SetStateAction<DispatchPrefs>>;
  onRunSmartDispatch: () => void;
  onPlanSelected: () => void;
}

export interface CourierControlBarProps {
  route: CourierRouteGroup;
  filters: CourierShipFilterGroup;
  dispatch: CourierDispatchGroup;
}

export const CourierControlBar: React.FC<CourierControlBarProps> = ({
  route,
  filters,
  dispatch,
}) => {
  const {
    startSystem,
    destSystem,
    returnToStart = false,
    direction = "all",
    locatingChar,
    corridor,
    onSelectStart,
    onSelectDest,
    onToggleReturnToStart,
    onChangeDirection,
    onReadCharLocation,
    onSwapStartDest,
  } = route;
  const {
    shipCap,
    maxCol,
    maxApproachJumps = -1,
    minHoursLeft = 0,
    maxDetourJumps,
    corridorOnly,
    routeMode,
    shortcutMaxKills,
    avoidCount,
    whitelistCount,
    npcOnly,
    avoidGank,
    sortBy,
    keyword,
    onChangeShipCap,
    onChangeMaxCol,
    onChangeMaxApproachJumps,
    onChangeMinHoursLeft,
    onChangeMaxDetourJumps,
    onChangeCorridorOnly,
    onChangeRouteMode,
    onChangeShortcutMaxKills,
    onOpenManager,
    onChangeNpcOnly,
    onChangeAvoidGank,
    onChangeSortBy,
    onChangeKeyword,
    onSubmitSearch,
  } = filters;
  const {
    dispatchPrefs,
    recommending,
    planning,
    selectedCount,
    charName = "",
    charOptions,
    onChangeChar,
    onSyncCourier,
    syncing = false,
    onChangeDispatchPrefs,
    onRunSmartDispatch,
    onPlanSelected,
  } = dispatch;
  const { t } = useTranslation();
  const [dispatchMenuOpen, setDispatchMenuOpen] = useState(false);
  const dispatchMenuRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!dispatchMenuOpen) return;
    const onDocClick = (e: MouseEvent) => {
      if (dispatchMenuRef.current && !dispatchMenuRef.current.contains(e.target as Node)) {
        setDispatchMenuOpen(false);
      }
    };
    const onDocKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setDispatchMenuOpen(false);
    };
    document.addEventListener("mousedown", onDocClick);
    document.addEventListener("keydown", onDocKey);
    return () => {
      document.removeEventListener("mousedown", onDocClick);
      document.removeEventListener("keydown", onDocKey);
    };
  }, [dispatchMenuOpen]);

  const handleDispatchTrigger = () => {
    setDispatchMenuOpen(false);
    onRunSmartDispatch();
  };

  return (
    <div className="flex flex-col gap-1.5 p-2 border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)] shrink-0 text-[11px]">
      {/* 第一行：起点 ⇄ 目的地 + 读角色位置 + 船型预设 + 舱容/抵押 */}
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <div className="flex items-center gap-2 flex-wrap">
          <SystemPickerDropdown
            label={t("contract.courierCtrl.origin")}
            system={startSystem}
            placeholder={t("contract.courierCtrl.selectOrigin")}
            onSelect={onSelectStart}
          />
          <RhineButton size="compact" onClick={onReadCharLocation} disabled={locatingChar}>
            {locatingChar ? t("contract.courierCtrl.locating") : t("contract.courierCtrl.readCharLoc")}
          </RhineButton>
          {charOptions && charOptions.length > 0 && onChangeChar && (
            <RhineSelect
              size="compact"
              ariaLabel={t("contract.courierx.selectChar")}
              value={charName}
              onChange={onChangeChar}
              options={charOptions.map((c) => ({ value: c, label: c }))}
              className="min-w-[120px]"
            />
          )}
          {onSyncCourier && (
            <RhineButton size="compact" onClick={onSyncCourier} disabled={syncing}>
              {syncing ? t("contract.courierx.syncing") : t("contract.courierx.syncCourier")}
            </RhineButton>
          )}

          <button
            type="button"
            onClick={onSwapStartDest}
            disabled={!destSystem}
            title={t("contract.courierCtrl.swapTip")}
            aria-label={t("contract.courierCtrl.swapTip")}
            className="inline-flex items-center justify-center w-[26px] h-[26px] rounded-[var(--radius-control)] border border-[var(--border)] bg-[var(--bg-surface-light)] hover:bg-[var(--bg-hover)] hover:border-[var(--primary)]/60 text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
          >
            ⇄
          </button>

          <SystemPickerDropdown
            label={t("contract.courierCtrl.dest")}
            system={destSystem}
            placeholder={t("contract.courierCtrl.anyDirection")}
            clearable
            onSelect={onSelectDest}
            onClear={() => onSelectDest(null)}
          />
          {onToggleReturnToStart && (
            <button
              type="button"
              onClick={onToggleReturnToStart}
              className={`px-2 min-h-[24px] rounded-[var(--radius-control)] border text-[11px] cursor-pointer ${
                returnToStart && !destSystem
                  ? "border-[var(--accent-green)] bg-[var(--accent-green)]/15 text-[var(--accent-green)] font-semibold"
                  : "border-[var(--border)] bg-[var(--bg-surface-light)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
              }`}
            >
              {t("contract.courierx.returnToStart")}
            </button>
          )}

          <ToolbarDivider />

          <div className="flex items-center gap-1">
            {SHIP_PRESETS.map((preset) => {
              const active = shipCap === preset.cap;
              return (
                <button
                  key={preset.labelKey}
                  type="button"
                  onClick={() => {
                    onChangeShipCap(preset.cap);
                    onChangeMaxCol(preset.col);
                  }}
                  className={`px-2 min-h-[24px] rounded-[var(--radius-control)] border text-[11px] cursor-pointer ${
                    active
                      ? "border-[var(--accent-cyan)] bg-[var(--accent-cyan)]/15 text-[var(--accent-cyan)] font-semibold"
                      : "border-[var(--border)] bg-[var(--bg-surface-light)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                  }`}
                >
                  {t(preset.labelKey)}
                </button>
              );
            })}
          </div>

          <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
            <span>{t("contract.courierCtrl.cargoCap")}</span>
            <input
              type="number"
              value={shipCap}
              onChange={(e) => onChangeShipCap(Math.max(100, Number(e.target.value) || 62500))}
              className="w-20 min-h-[24px] text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[var(--radius-control)] px-1.5 py-0.5 tabular-nums text-[var(--text-primary)]"
            />
          </label>
          <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
            <span>{t("contract.courierCtrl.maxCollateral")}</span>
            <input
              type="number"
              value={Math.round(maxCol / 1_000_000)}
              onChange={(e) =>
                onChangeMaxCol(Math.max(10, Number(e.target.value) || 1500) * 1_000_000)
              }
              className="w-16 min-h-[24px] text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[var(--radius-control)] px-1.5 py-0.5 tabular-nums text-[var(--text-primary)]"
            />
          </label>
        </div>
      </div>

      {/* 主干线提示条（仅当设置了目的地时显示） */}
      {destSystem && (
        <div className="flex items-center justify-between gap-2 flex-wrap px-2 py-1 rounded-[2px] border border-[var(--accent-cyan)]/40 bg-[var(--accent-cyan)]/8 text-[11px]">
          <div className="flex items-center gap-2 flex-wrap">
            <RhineBadge tone="cyan">{t("contract.courierCtrl.corridorBadge")}</RhineBadge>
            <span>
              {t("contract.courierCtrl.corridorLabel")} <b>{corridor?.start_system_name ?? startSystem.name}</b> →{" "}
              <b>{corridor?.dest_system_name ?? destSystem.name}</b>：
              {t(ROUTE_MODE_LABEL[corridor?.route_mode ?? routeMode])}{" "}
              <b className="tabular-nums">{corridor?.base_jumps ?? corridor?.corridor_jumps ?? "—"}</b> {t("contract.courierCtrl.jumpsUnit")}
              {typeof (corridor?.highsec_base_jumps ?? corridor?.highsec_jumps) === "number" && (
                <span className="text-[var(--text-secondary)]">
                  {t("contract.courierCtrl.highsecJumpsHint", { jumps: corridor?.highsec_base_jumps ?? corridor?.highsec_jumps })}
                </span>
              )}
              {" · "}{t("contract.courierCtrl.detourHintPrefix")} <b className="tabular-nums">{maxDetourJumps}</b> {t("contract.courierCtrl.detourHintSuffix")}
            </span>
          </div>
          <div className="flex items-center gap-2">
            <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
              <span>{t("contract.courierCtrl.detourLe")}</span>
              <input
                type="number"
                min={0}
                max={30}
                value={maxDetourJumps}
                onChange={(e) => onChangeMaxDetourJumps(Math.max(0, Number(e.target.value) || 0))}
                className="w-11 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
              />
              <span>{t("contract.courierCtrl.jumpsUnit")}</span>
            </label>
            <label className="inline-flex items-center gap-1 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={corridorOnly}
                onChange={(e) => onChangeCorridorOnly(e.target.checked)}
                className="accent-[var(--primary)]"
              />
              <span>{t("contract.courierCtrl.corridorOnly")}</span>
            </label>
          </div>
        </div>
      )}

      {/* 第二行：三档路线模式 + 规避管理 + 筛选排序 + 智能派单/设置 + 规划所选 */}
      <div className="flex items-center justify-between gap-2 flex-wrap border-t border-[var(--border)]/50 pt-1.5">
        <div className="flex items-center gap-2 flex-wrap">
          <div className="inline-flex rounded-[var(--radius-control)] border border-[var(--border)] overflow-hidden">
            {ROUTE_MODES.map((m) => {
              const active = routeMode === m.value;
              return (
                <button
                  key={m.value}
                  type="button"
                  onClick={() => onChangeRouteMode(m.value)}
                  className={`px-2 min-h-[24px] text-[11px] cursor-pointer transition-colors ${
                    active
                      ? "bg-[var(--primary)]/16 text-[var(--primary)] font-semibold"
                      : "bg-[var(--bg-surface-light)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                  }`}
                >
                  {t(m.label)}
                </button>
              );
            })}
          </div>
          {routeMode === "safe_shortcut" && (
            <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
              <span>{t("contract.courierCtrl.shortcutMaxKills")}</span>
              <input
                type="number"
                min={0}
                max={50}
                value={shortcutMaxKills}
                onChange={(e) => onChangeShortcutMaxKills(Math.max(0, Number(e.target.value) || 0))}
                className="w-11 min-h-[24px] text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[var(--radius-control)] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
              />
            </label>
          )}

          <button
            type="button"
            onClick={onOpenManager}
            className="px-2 min-h-[24px] rounded-[var(--radius-control)] border border-[var(--border)] bg-[var(--bg-surface-light)] hover:bg-[var(--bg-hover)] text-[11px] cursor-pointer"
          >
            {t("contract.courierCtrl.manageSystems", { avoid: avoidCount, white: whitelistCount })}
          </button>

          <ToolbarDivider />

          <label className="inline-flex items-center gap-1 cursor-pointer" title={i18n.t("onboarding.tips.npcOnly")}>
            <input
              type="checkbox"
              checked={npcOnly}
              onChange={(e) => onChangeNpcOnly(e.target.checked)}
              className="accent-[var(--primary)]"
            />
            <span>{t("contract.courierCtrl.npcOnly")}</span>
          </label>
          <label className="inline-flex items-center gap-1 cursor-pointer">
            <input
              type="checkbox"
              checked={avoidGank}
              onChange={(e) => onChangeAvoidGank(e.target.checked)}
              className="accent-[var(--primary)]"
            />
            <span>{t("contract.courierCtrl.avoidGank")}</span>
          </label>
        </div>

        <div className="flex items-center gap-1.5 flex-wrap">
          {onChangeDirection && (
            <div className="inline-flex rounded-[var(--radius-control)] border border-[var(--border)] overflow-hidden">
              {(["all", "outbound", "inbound"] as CourierDirection[]).map((d) => {
                const active = direction === d;
                const labelKey =
                  d === "outbound"
                    ? "contract.courierx.directionOutbound"
                    : d === "inbound"
                      ? "contract.courierx.directionInbound"
                      : "contract.courierx.directionAll";
                return (
                  <button
                    key={d}
                    type="button"
                    onClick={() => onChangeDirection(d)}
                    className={`px-2 min-h-[24px] text-[11px] cursor-pointer transition-colors ${
                      active
                        ? "bg-[var(--accent-cyan)]/20 text-[var(--accent-cyan)] font-semibold"
                        : "bg-[var(--bg-surface-light)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                    }`}
                  >
                    {t(labelKey)}
                  </button>
                );
              })}
            </div>
          )}
          <RhineSelect
            size="compact"
            ariaLabel={t("contract.courierCtrl.sortAria")}
            value={sortBy}
            onChange={onChangeSortBy}
            options={SORT_OPTIONS.map((o) => ({ value: o.value, label: t(o.label) }))}
            className="min-w-[116px]"
          />
          <RhineSearchField
            value={keyword}
            onChange={onChangeKeyword}
            onSubmit={onSubmitSearch}
            placeholder={t("contract.courierCtrl.searchPlaceholder")}
            className="w-[150px]"
          />

          <div ref={dispatchMenuRef} className="relative inline-flex items-center gap-1">
            <RhineButton
              size="compact"
              variant="primary"
              onClick={handleDispatchTrigger}
              disabled={recommending}
            >
              {recommending ? t("contract.courierCtrl.dispatching") : t("contract.courierCtrl.smartDispatch")}
            </RhineButton>
            <RhineButton
              size="compact"
              onClick={() => setDispatchMenuOpen((v) => !v)}
              aria-expanded={dispatchMenuOpen}
              aria-label={t("contract.courierCtrl.dispatchSettings")}
              className="gap-1"
            >
              <RhineIcon name="gear-six" size={13} />
              <span>{t("contract.courierCtrl.dispatchSettings")}</span>
            </RhineButton>

            {dispatchMenuOpen && (
              <div className="absolute right-0 top-full mt-1 z-50 w-[280px] p-2.5 rounded-[2px] border border-[var(--border)] bg-[var(--bg-elevated)] shadow-2xl space-y-2 text-[11px]">
                <div className="flex items-center justify-between border-b border-[var(--border)]/70 pb-1">
                  <span className="font-semibold text-[var(--text-primary)]">{t("contract.courierCtrl.dispatchParamsTitle")}</span>
                  <button
                    type="button"
                    onClick={() => {
                      onChangeDispatchPrefs(DEFAULT_DISPATCH_PREFS);
                      onChangeMaxDetourJumps(3);
                    }}
                    className="text-[10px] text-[var(--text-secondary)] hover:text-[var(--primary)] cursor-pointer"
                  >
                    {t("contract.courierCtrl.resetDefault")}
                  </button>
                </div>

                <div className="flex items-center justify-between gap-2">
                  <span className="text-[var(--text-secondary)] shrink-0">{t("contract.courierCtrl.strategy")}</span>
                  <RhineSelect
                    size="compact"
                    ariaLabel={t("contract.courierCtrl.strategy")}
                    value={dispatchPrefs.strategy}
                    onChange={(val) =>
                      onChangeDispatchPrefs((prev) => ({
                        ...prev,
                        strategy: val as DispatchStrategy,
                      }))
                    }
                    options={STRATEGY_OPTIONS.map((o) => ({ value: o.value, label: t(o.label) }))}
                    className="w-[148px]"
                  />
                </div>

                <label className="flex items-center justify-between gap-2">
                  <span className="text-[var(--text-secondary)]">{t("contract.courierCtrl.maxContracts")}</span>
                  <input
                    type="number"
                    min={1}
                    max={20}
                    value={dispatchPrefs.maxContracts}
                    onChange={(e) =>
                      onChangeDispatchPrefs((prev) => ({
                        ...prev,
                        maxContracts: Math.min(20, Math.max(1, Number(e.target.value) || 1)),
                      }))
                    }
                    className="w-20 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 tabular-nums text-[var(--text-primary)]"
                  />
                </label>

                <label className="flex items-center justify-between gap-2">
                  <span className="text-[var(--text-secondary)]">{t("contract.courierCtrl.maxTotalJumps")}</span>
                  <input
                    type="number"
                    min={0}
                    max={200}
                    value={dispatchPrefs.maxTotalJumps}
                    onChange={(e) =>
                      onChangeDispatchPrefs((prev) => ({
                        ...prev,
                        maxTotalJumps: Math.max(0, Number(e.target.value) || 0),
                      }))
                    }
                    className="w-20 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 tabular-nums text-[var(--text-primary)]"
                  />
                </label>

                <label className="flex items-center justify-between gap-2">
                  <span className="text-[var(--text-secondary)]">{t("contract.courierCtrl.minRewardM")}</span>
                  <input
                    type="number"
                    min={0}
                    step={0.5}
                    value={dispatchPrefs.minRewardM}
                    onChange={(e) =>
                      onChangeDispatchPrefs((prev) => ({
                        ...prev,
                        minRewardM: Math.max(0, Number(e.target.value) || 0),
                      }))
                    }
                    className="w-20 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 tabular-nums text-[var(--text-primary)]"
                  />
                </label>

                <label className="flex items-center justify-between gap-2">
                  <span className="text-[var(--text-secondary)]">{t("contract.courierCtrl.maxDetourJumps")}</span>
                  <input
                    type="number"
                    min={0}
                    max={30}
                    value={maxDetourJumps}
                    onChange={(e) =>
                      onChangeMaxDetourJumps(Math.max(0, Number(e.target.value) || 0))
                    }
                    className="w-20 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 tabular-nums text-[var(--text-primary)]"
                  />
                </label>

                {onChangeMaxApproachJumps && (
                  <label className="flex items-center justify-between gap-2" title={t("contract.courierx.maxApproachHint")}>
                    <span className="text-[var(--text-secondary)]">{t("contract.audit.maxApproachLabel")}</span>
                    <input
                      type="number"
                      min={-1}
                      max={30}
                      value={maxApproachJumps}
                      onChange={(e) => {
                        const raw = e.target.value;
                        if (raw === "" || raw === "-") {
                          onChangeMaxApproachJumps(-1);
                          return;
                        }
                        const n = parseInt(raw, 10);
                        onChangeMaxApproachJumps(Number.isFinite(n) ? Math.max(-1, Math.min(30, n)) : -1);
                      }}
                      className="w-20 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 tabular-nums text-[var(--text-primary)]"
                    />
                  </label>
                )}

                {onChangeMinHoursLeft && (
                  <label className="flex items-center justify-between gap-2" title={t("contract.audit.minHoursTitle")}>
                    <span className="text-[var(--text-secondary)]">{t("contract.audit.minHoursLabel")}</span>
                    <input
                      type="number"
                      min={0}
                      max={720}
                      value={minHoursLeft}
                      onChange={(e) => onChangeMinHoursLeft(Math.max(0, Math.min(720, parseInt(e.target.value, 10) || 0)))}
                      className="w-20 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 tabular-nums text-[var(--text-primary)]"
                    />
                  </label>
                )}

                <div className="pt-1 border-t border-[var(--border)]/60 flex justify-end gap-1.5">
                  <RhineButton size="compact" onClick={() => setDispatchMenuOpen(false)}>
                    {t("contract.courierCtrl.close")}
                  </RhineButton>
                  <RhineButton
                    size="compact"
                    variant="primary"
                    onClick={handleDispatchTrigger}
                    disabled={recommending}
                  >
                    {t("contract.courierCtrl.runNow")}
                  </RhineButton>
                </div>
              </div>
            )}
          </div>

          <RhineButton
            size="compact"
            onClick={onPlanSelected}
            disabled={planning || selectedCount === 0}
          >
            {t("contract.courierCtrl.planSelected", { count: selectedCount })}
          </RhineButton>
        </div>
      </div>
    </div>
  );
};
