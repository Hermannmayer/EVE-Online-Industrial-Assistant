/** PLEX 与 SP 面板的参数状态、数据加载、持仓保存与派生行数据逻辑。 */

import { useCallback, useEffect, useRef, useState } from "react";
import type { KeyboardEvent } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend } from "../../../lib/api";
import { useShellStore } from "../../../stores/useShellStore";
import type { HoldingsDraft, HoldingsView, PlexResponse } from "../types/plexSp";

export function usePlexSpData(regionId: number, refreshToken: number, isActive = true) {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);

  const [days, setDays] = useState<number>(365);
  const [remapMode, setRemapMode] = useState<string>("mapped");
  const [implantBonus, setImplantBonus] = useState<number>(4);
  const [biologyLevel, setBiologyLevel] = useState<number>(5);
  const [spTier, setSpTier] = useState<string>("5to50m");
  const [accountingLevel, setAccountingLevel] = useState<number>(5);
  const [brokerLevel, setBrokerLevel] = useState<number>(5);
  const [monthlyPlex, setMonthlyPlex] = useState<number>(500);
  const [tradeMode, setTradeMode] = useState<"sell_order" | "dual_order">("sell_order");

  const [data, setData] = useState<PlexResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [savingHoldings, setSavingHoldings] = useState<boolean>(false);
  const [draft, setDraft] = useState<HoldingsDraft>({
    plexQty: "0",
    plexCost: "",
    extQty: "0",
    extCost: "",
    injQty: "0",
    injCost: "",
  });
  const draftDirtyRef = useRef(false);
  const plexReqRef = useRef(0);

  const syncDraftFromHoldings = useCallback((h?: HoldingsView) => {
    if (!h) return;
    draftDirtyRef.current = false;
    setDraft({
      plexQty: String(h.plexQty ?? 0),
      plexCost: h.plexCost > 0 ? String(Math.round(h.plexCost)) : "",
      extQty: String(h.extQty ?? 0),
      extCost: h.extCost > 0 ? String(Math.round(h.extCost)) : "",
      injQty: String(h.injQty ?? 0),
      injCost: h.injCost > 0 ? String(Math.round(h.injCost)) : "",
    });
  }, []);

  const loadPlex = useCallback(async (forceSyncDraft = false) => {
    const reqId = ++plexReqRef.current;
    setLoading(true);
    try {
      const params = new URLSearchParams({
        region_id: String(regionId || 10000002),
        days: String(days),
        remap_mode: remapMode,
        implant_bonus: String(implantBonus),
        biology_level: String(biologyLevel),
        sp_tier: spTier,
        accounting_level: String(accountingLevel),
        broker_level: String(brokerLevel),
        monthly_plex: String(monthlyPlex),
        trade_mode: tradeMode,
      });
      const res = await apiGet<PlexResponse>(`/api/pulse/plex?${params.toString()}`);
      if (reqId !== plexReqRef.current) return;
      setData(res);
      if (forceSyncDraft || !draftDirtyRef.current) {
        syncDraftFromHoldings(res.holdings);
      }
    } catch (err) {
      if (reqId !== plexReqRef.current) return;
      pushToast(t("monitor.plex.barometerTitle"), t("monitor.common.loadFailed", { error: String(err) }), "error");
    } finally {
      if (reqId === plexReqRef.current) {
        setLoading(false);
      }
    }
  }, [
    regionId,
    days,
    remapMode,
    implantBonus,
    biologyLevel,
    spTier,
    accountingLevel,
    brokerLevel,
    monthlyPlex,
    tradeMode,
    syncDraftFromHoldings,
    pushToast,
    t,
  ]);

  useEffect(() => {
    if (!isActive) return;
    void loadPlex();
    return () => {
      plexReqRef.current += 1;
    };
  }, [loadPlex, refreshToken, isActive]);

  const commitHoldings = useCallback(
    async (override?: HoldingsDraft, onlyIfDirty = false) => {
      if (onlyIfDirty && !draftDirtyRef.current) return;
      const d = override ?? draft;
      setSavingHoldings(true);
      try {
        await apiSend("POST", "/api/pulse/plex/holdings", {
          plexQty: Math.max(0, parseInt(d.plexQty, 10) || 0),
          plexCost: Math.max(0, parseFloat(d.plexCost) || 0),
          extQty: Math.max(0, parseInt(d.extQty, 10) || 0),
          extCost: Math.max(0, parseFloat(d.extCost) || 0),
          injQty: Math.max(0, parseInt(d.injQty, 10) || 0),
          injCost: Math.max(0, parseFloat(d.injCost) || 0),
        });
        draftDirtyRef.current = false;
        pushToast(t("monitor.plex.holdingsCostTitle"), t("monitor.plex.holdingsSaved"), "success");
        await loadPlex(true);
      } catch (err) {
        pushToast(t("monitor.plex.holdingsCostTitle"), t("monitor.common.saveFailed", { error: String(err) }), "error");
      } finally {
        setSavingHoldings(false);
      }
    },
    [draft, loadPlex, pushToast, t]
  );

  const syncFromAssets = useCallback(async () => {
    setSavingHoldings(true);
    try {
      await apiSend("POST", "/api/pulse/plex/holdings", { sync_from_assets: true });
      draftDirtyRef.current = false;
      pushToast(t("monitor.plex.assetSyncTitle"), t("monitor.plex.holdingsSyncSuccess"), "success");
      await loadPlex(true);
    } catch (err) {
      pushToast(t("monitor.plex.assetSyncTitle"), t("monitor.plex.syncFailed", { error: String(err) }), "error");
    } finally {
      setSavingHoldings(false);
    }
  }, [loadPlex, pushToast, t]);

  const updateDraftField = (field: keyof HoldingsDraft, value: string) => {
    draftDirtyRef.current = true;
    setDraft((prev) => ({ ...prev, [field]: value }));
  };

  const handleHoldingKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter") {
      e.currentTarget.blur();
    }
  };

  const updateMonthlyPlex = (raw: string) => {
    const n = Number(raw);
    if (Number.isFinite(n) && n >= 50 && n <= 1000) setMonthlyPlex(Math.round(n));
  };

  const holdingsRows = data?.holdings?.rows ?? [];
  const spCostRows = data?.sp_cost_table ?? [];

  return {
    days,
    setDays,
    remapMode,
    setRemapMode,
    implantBonus,
    setImplantBonus,
    biologyLevel,
    setBiologyLevel,
    spTier,
    setSpTier,
    accountingLevel,
    setAccountingLevel,
    brokerLevel,
    setBrokerLevel,
    monthlyPlex,
    setMonthlyPlex,
    updateMonthlyPlex,
    tradeMode,
    setTradeMode,
    data,
    loading,
    savingHoldings,
    draft,
    updateDraftField,
    handleHoldingKeyDown,
    loadPlex,
    commitHoldings,
    syncFromAssets,
    holdingsRows,
    spCostRows,
  };
}
