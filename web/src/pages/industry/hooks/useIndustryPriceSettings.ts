/** 工业制造页定价口径、策略门槛与策略配置弹窗的状态和持久化动作。 */

import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend } from "../../../lib/api";
import { DEFAULT_HUBS, DEFAULT_PRICE_TYPES } from "../constants";
import type {
  BpReuseStrategy,
  IndustryView,
  PriceSettings,
  StrategyDraft,
  ToastFn,
} from "../types";

interface Params {
  pushToast: ToastFn;
  loadPlans: (silent?: boolean) => void;
  loadGantt: () => void;
  view: IndustryView;
}

export function useIndustryPriceSettings({ pushToast, loadPlans, loadGantt, view }: Params) {
  const { t } = useTranslation();
  const [priceSettings, setPriceSettings] = useState<PriceSettings>({
    mat_hub: "Jita",
    mat_price_type: "sell",
    mat_mult: 1.0,
    prod_hub: "Jita",
    prod_price_type: "sell",
    prod_mult: 1.0,
    hubs: DEFAULT_HUBS,
    price_types: DEFAULT_PRICE_TYPES,
  });
  const [matMultDraft, setMatMultDraft] = useState("1.00");
  const [prodMultDraft, setProdMultDraft] = useState("1.00");
  const [refreshing, setRefreshing] = useState(false);
  const [bpReuseStrategy, setBpReuseStrategy] = useState<BpReuseStrategy>("slot_saver");
  const [targetChildHours, setTargetChildHours] = useState<number>(24);
  const [buyBrokerPct, setBuyBrokerPct] = useState<number>(2.0);
  const [buyBrokerSource, setBuyBrokerSource] = useState<string>("");
  const [buyBrokerIsManual, setBuyBrokerIsManual] = useState<boolean>(false);
  const [minBuyNetPct, setMinBuyNetPct] = useState<number>(2.0);
  const [minBuyNetIsk, setMinBuyNetIsk] = useState<number>(5_000_000);
  const [minMakeSavePct, setMinMakeSavePct] = useState<number>(5.0);
  const [minMakeSaveIsk, setMinMakeSaveIsk] = useState<number>(5_000_000);
  const [strategyDialogOpen, setStrategyDialogOpen] = useState(false);
  const [strategySaving, setStrategySaving] = useState(false);
  const [strategyDraft, setStrategyDraft] = useState<StrategyDraft>({
    mat_hub: "Jita",
    mat_price_type: "tiered",
    mat_mult: "1.00",
    prod_hub: "Jita",
    prod_price_type: "sell",
    prod_mult: "1.00",
    buy_order_broker_pct: "2.0",
    min_buy_net_save_pct: "2.0",
    min_buy_net_save_m: "5",
    min_make_save_pct: "5.0",
    min_make_save_m: "5",
    target_child_hours: "72",
    bp_reuse_strategy: "slot_saver",
  });

  const loadPriceSettings = useCallback(() => {
    void apiGet<
      PriceSettings & {
        target_child_hours?: number;
        bp_reuse_strategy?: "slot_saver" | "speed" | "clear_scraps";
        buy_order_broker_pct?: number;
        buy_order_broker_source?: string;
        buy_order_broker_is_manual?: boolean;
        min_buy_net_save_pct?: number;
        min_buy_net_save_isk?: number;
        min_make_save_pct?: number;
        min_make_save_isk?: number;
      }
    >("/api/industry/price-settings")
      .then((res) => {
        const matType =
          res.mat_price_type === "tiered" ? "tiered" : res.mat_price_type === "buy" ? "buy" : "sell";
        setPriceSettings({
          mat_hub: res.mat_hub || "Jita",
          mat_price_type: matType,
          mat_mult: Number(res.mat_mult ?? 1.0),
          prod_hub: res.prod_hub || "Jita",
          prod_price_type: res.prod_price_type === "buy" ? "buy" : "sell",
          prod_mult: Number(res.prod_mult ?? 1.0),
          hubs: res.hubs?.length ? res.hubs : DEFAULT_HUBS,
          price_types: res.price_types?.length ? res.price_types : DEFAULT_PRICE_TYPES,
        });
        if (typeof res.target_child_hours === "number") {
          setTargetChildHours(res.target_child_hours);
        }
        if (res.bp_reuse_strategy === "slot_saver" || res.bp_reuse_strategy === "speed" || res.bp_reuse_strategy === "clear_scraps") {
          setBpReuseStrategy(res.bp_reuse_strategy);
        }
        if (typeof res.buy_order_broker_pct === "number") setBuyBrokerPct(res.buy_order_broker_pct);
        if (typeof res.buy_order_broker_source === "string") setBuyBrokerSource(res.buy_order_broker_source);
        if (typeof res.buy_order_broker_is_manual === "boolean") setBuyBrokerIsManual(res.buy_order_broker_is_manual);
        if (typeof res.min_buy_net_save_pct === "number") setMinBuyNetPct(res.min_buy_net_save_pct);
        if (typeof res.min_buy_net_save_isk === "number") setMinBuyNetIsk(res.min_buy_net_save_isk);
        if (typeof res.min_make_save_pct === "number") setMinMakeSavePct(res.min_make_save_pct);
        if (typeof res.min_make_save_isk === "number") setMinMakeSaveIsk(res.min_make_save_isk);
        setMatMultDraft(Number(res.mat_mult ?? 1.0).toFixed(2));
        setProdMultDraft(Number(res.prod_mult ?? 1.0).toFixed(2));
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    loadPriceSettings();
  }, [loadPriceSettings]);

  const updatePriceSetting = async (patch: Partial<PriceSettings>) => {
    try {
      const res = await apiSend<{ ok: boolean; settings?: PriceSettings; recalculated?: number }>(
        "PATCH",
        "/api/industry/price-settings",
        { ...patch, recalculate: true }
      );
      if (res.settings) {
        setPriceSettings((prev) => ({ ...prev, ...res.settings }));
        setMatMultDraft(Number(res.settings.mat_mult ?? 1).toFixed(2));
        setProdMultDraft(Number(res.settings.prod_mult ?? 1).toFixed(2));
      }
      pushToast(
        t("industry.pricing.sourceUpdated"),
        t("industry.pricing.sourceUpdatedMsg", { count: res.recalculated ?? 0 }),
        "success"
      );
      loadPlans(true);
    } catch (err) {
      pushToast(t("industry.pricing.sourceUpdateFailed"), String(err), "error");
    }
  };

  const handleRefreshPrices = async () => {
    setRefreshing(true);
    try {
      const res = await apiSend<{ updated?: number; type_count?: number }>("POST", "/api/industry/refresh-prices", {
        fetch_remote: false,
      });
      pushToast(
        t("industry.pricing.refreshed"),
        t("industry.pricing.refreshedMsg", { types: res.type_count ?? 0, plans: res.updated ?? 0 }),
        "success"
      );
      loadPlans();
      if (view === "gantt") loadGantt();
    } catch (err) {
      pushToast(t("industry.pricing.refreshFailed"), String(err), "error");
    } finally {
      setRefreshing(false);
    }
  };

  const handleSavePrices = async () => {
    try {
      const res = await apiSend<{ count?: number }>("POST", "/api/industry/save-prices");
      pushToast(
        t("industry.pricing.snapshotSaved"),
        t("industry.pricing.snapshotSavedMsg", { count: res.count ?? 0 }),
        "success"
      );
    } catch (err) {
      pushToast(t("industry.pricing.savePricesFailed"), String(err), "error");
    }
  };

  const openStrategyDialog = () => {
    setStrategyDraft({
      mat_hub: priceSettings.mat_hub,
      mat_price_type: priceSettings.mat_price_type,
      mat_mult: priceSettings.mat_mult.toFixed(2),
      prod_hub: priceSettings.prod_hub,
      prod_price_type: priceSettings.prod_price_type,
      prod_mult: priceSettings.prod_mult.toFixed(2),
      buy_order_broker_pct: buyBrokerIsManual ? String(buyBrokerPct) : "",
      min_buy_net_save_pct: String(minBuyNetPct),
      min_buy_net_save_m: String(Math.round((minBuyNetIsk / 1_000_000) * 100) / 100),
      min_make_save_pct: String(minMakeSavePct),
      min_make_save_m: String(Math.round((minMakeSaveIsk / 1_000_000) * 100) / 100),
      target_child_hours: String(targetChildHours),
      bp_reuse_strategy: bpReuseStrategy,
    });
    setStrategyDialogOpen(true);
  };

  const handleSaveStrategyDialog = async () => {
    setStrategySaving(true);
    try {
      const payload = {
        mat_hub: strategyDraft.mat_hub,
        mat_price_type: strategyDraft.mat_price_type,
        mat_mult: Math.max(0.01, Number(strategyDraft.mat_mult) || 1.0),
        prod_hub: strategyDraft.prod_hub,
        prod_price_type: strategyDraft.prod_price_type,
        prod_mult: Math.max(0.01, Number(strategyDraft.prod_mult) || 1.0),
        buy_order_broker_pct:
          strategyDraft.buy_order_broker_pct.trim() === ""
            ? null
            : Math.max(0, Math.min(10, Number(strategyDraft.buy_order_broker_pct) || 0)),
        min_buy_net_save_pct: Math.max(0, Math.min(50, Number(strategyDraft.min_buy_net_save_pct) || 0)),
        min_buy_net_save_isk: Math.max(0, (Number(strategyDraft.min_buy_net_save_m) || 0) * 1_000_000),
        min_make_save_pct: Math.max(0, Math.min(50, Number(strategyDraft.min_make_save_pct) || 0)),
        min_make_save_isk: Math.max(0, (Number(strategyDraft.min_make_save_m) || 0) * 1_000_000),
        target_child_hours: Math.max(0, Math.min(720, Number(strategyDraft.target_child_hours) || 0)),
        bp_reuse_strategy: strategyDraft.bp_reuse_strategy,
        recalculate: true,
      };
      await apiSend("PATCH", "/api/industry/price-settings", payload);
      if (payload.buy_order_broker_pct !== null) setBuyBrokerPct(payload.buy_order_broker_pct);
      setBuyBrokerIsManual(payload.buy_order_broker_pct !== null);
      setMinBuyNetPct(payload.min_buy_net_save_pct);
      setMinBuyNetIsk(payload.min_buy_net_save_isk);
      setMinMakeSavePct(payload.min_make_save_pct);
      setMinMakeSaveIsk(payload.min_make_save_isk);
      setTargetChildHours(payload.target_child_hours);
      setBpReuseStrategy(payload.bp_reuse_strategy);
      loadPriceSettings();
      loadPlans(true);
      setStrategyDialogOpen(false);
      pushToast(t("industry.pricing.strategySaved"), t("industry.pricing.strategySavedMsg"), "success");
    } catch (err) {
      pushToast(t("industry.pricing.strategySaveFailed"), String(err), "error");
    } finally {
      setStrategySaving(false);
    }
  };

  const hubs = priceSettings.hubs?.length ? priceSettings.hubs : DEFAULT_HUBS;
  const priceTypes = priceSettings.price_types?.length ? priceSettings.price_types : DEFAULT_PRICE_TYPES;

  return {
    priceSettings,
    matMultDraft,
    prodMultDraft,
    refreshing,
    bpReuseStrategy,
    targetChildHours,
    buyBrokerPct,
    buyBrokerSource,
    buyBrokerIsManual,
    minBuyNetPct,
    minBuyNetIsk,
    minMakeSavePct,
    minMakeSaveIsk,
    strategyDialogOpen,
    setStrategyDialogOpen,
    strategySaving,
    strategyDraft,
    setStrategyDraft,
    hubs,
    priceTypes,
    loadPriceSettings,
    updatePriceSetting,
    handleRefreshPrices,
    handleSavePrices,
    openStrategyDialog,
    handleSaveStrategyDialog,
  };
}
