/** LP 商店兑换率面板的状态、数据加载与事件回调。 */

import { useCallback, useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import type { TableContextItem } from "../../../components/table/RhineDataTable";
import { apiGet } from "../../../lib/api";
import { copyToClipboard } from "../../../lib/desktop";
import { useShellStore } from "../../../stores/useShellStore";
import type {
  BpcGapsResponse,
  HangarOption,
  LpOfferType,
  LpPriceBasis,
  LpResponse,
  LpRow,
  LpStorePaneProps,
} from "../types/lpStore";
import { stripMultibuyAsterisk } from "../components/lpStore/lpFormat";
import { buildLpContextMenu } from "../components/lpStore/lpContextMenu";

const FAV_CORPS_STORAGE_KEY = "rhine_lp_fav_corps";

function loadFavCorps(): string[] {
  try {
    const raw = localStorage.getItem(FAV_CORPS_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed.map((x) => String(x).trim()).filter(Boolean) : [];
  } catch {
    return [];
  }
}

function saveFavCorps(corps: string[]): void {
  try {
    localStorage.setItem(FAV_CORPS_STORAGE_KEY, JSON.stringify(corps));
  } catch {}
}

export function useLpStore({ regionId, refreshToken = 0, onSelectItem, onAskAi }: LpStorePaneProps) {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);

  const [faction, setFaction] = useState<string>("");
  const [corpId, setCorpId] = useState<number>(0);
  const [favOnly, setFavOnly] = useState<boolean>(false);
  const [favoriteCorps, setFavoriteCorps] = useState<string[]>(() => loadFavCorps());
  const [offerType, setOfferType] = useState<LpOfferType>("all");
  const [priceBasis, setPriceBasis] = useState<LpPriceBasis>("sell");
  const [minDailyIsk, setMinDailyIsk] = useState<number>(0);
  const [minLiquidity, setMinLiquidity] = useState<string>("0");
  const [sortBy, setSortBy] = useState<string>("isk_per_lp");
  const [accountingLevel, setAccountingLevel] = useState<number>(5);
  const [brokerLevel, setBrokerLevel] = useState<number>(5);
  const [searchInput, setSearchInput] = useState<string>("");
  const [searchQuery, setSearchQuery] = useState<string>("");

  const [data, setData] = useState<LpResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(false);

  const [hangars, setHangars] = useState<HangarOption[]>([]);
  const [selectedOffer, setSelectedOffer] = useState<LpRow | null>(null);
  const [bpcHangarId, setBpcHangarId] = useState<string>("");
  const [bpcRuns, setBpcRuns] = useState<number>(1);
  const [bpcMe, setBpcMe] = useState<number>(0);
  const [bpcGaps, setBpcGaps] = useState<BpcGapsResponse | null>(null);
  const [bpcLoading, setBpcLoading] = useState<boolean>(false);

  useEffect(() => {
    void apiGet<{ hangars?: HangarOption[]; items?: HangarOption[] }>("/api/system/hangars")
      .then((res) => {
        const list = res.hangars ?? res.items ?? [];
        setHangars(list.map((h) => ({ id: Number(h.id), name: String(h.name || "") })));
      })
      .catch(() => {
        void apiGet<{ items?: HangarOption[] }>("/api/inventory/hangars")
          .then((res) => {
            const list = res.items ?? [];
            setHangars(list.map((h) => ({ id: Number(h.id), name: String(h.name || "") })));
          })
          .catch(() => {});
      });
  }, []);

  const toggleFavCorp = useCallback(
    (corpName: string) => {
      const clean = corpName.trim();
      if (!clean) return;
      setFavoriteCorps((prev) => {
        const exists = prev.includes(clean);
        const next = exists ? prev.filter((x) => x !== clean) : [...prev, clean];
        saveFavCorps(next);
        pushToast(
          t("monitor.lp.favCorpsToastTitle"),
          exists
            ? t("monitor.lp.unfavoritedCorp", { name: clean })
            : t("monitor.lp.favoritedCorp", { name: clean }),
          "info"
        );
        return next;
      });
    },
    [pushToast, t]
  );

  const loadLp = useCallback(async () => {
    setLoading(true);
    try {
      const minLiqNum = Math.max(0, Number(minLiquidity) || 0);
      const params = new URLSearchParams({
        region_id: String(regionId || 10000002),
        limit: "200",
        faction,
        corp_id: String(corpId || 0),
        q: searchQuery.trim(),
        price_basis: priceBasis,
        offer_type: offerType,
        min_daily_isk: String(minDailyIsk),
        min_liquidity: String(minLiqNum),
        min_profit: "-1e18",
        sort_by: sortBy,
        fav_only: String(favOnly),
        favorite_corps: favoriteCorps.join(","),
        accounting_level: String(accountingLevel),
        broker_level: String(brokerLevel),
      });
      const res = await apiGet<LpResponse>(`/api/pulse/lp?${params.toString()}`);
      setData(res);
    } catch (err) {
      setData((prev) =>
        prev && prev.items.length > 0
          ? prev
          : {
              synced: false,
              updated_at: null,
              items: [],
              total: 0,
              factions: [],
              corps: [],
              hint: t("monitor.lp.loadFailedHint", { error: String(err) }),
            }
      );
    } finally {
      setLoading(false);
    }
  }, [
    regionId,
    faction,
    corpId,
    searchQuery,
    priceBasis,
    offerType,
    minDailyIsk,
    minLiquidity,
    sortBy,
    favOnly,
    favoriteCorps,
    accountingLevel,
    brokerLevel,
    t,
  ]);

  useEffect(() => {
    void loadLp();
  }, [loadLp, refreshToken]);

  const loadBpcGaps = useCallback(
    async (offer: LpRow, hangarVal = bpcHangarId, runsVal = bpcRuns, meVal = bpcMe) => {
      setBpcLoading(true);
      try {
        const params = new URLSearchParams({
          region_id: String(regionId || 10000002),
          runs: String(Math.max(1, runsVal)),
          me: String(Math.max(0, Math.min(10, meVal))),
        });
        if (hangarVal.trim()) params.set("hangar_id", hangarVal.trim());
        const res = await apiGet<BpcGapsResponse>(`/api/pulse/lp/${offer.offer_id}/bpc-gaps?${params.toString()}`);
        setBpcGaps({
          ...res,
          multibuy_text: stripMultibuyAsterisk(res.multibuy_text || ""),
        });
      } catch (err) {
        setBpcGaps(null);
        pushToast(t("monitor.lp.bpcGapsToastTitle"), t("monitor.common.loadFailed", { error: String(err) }), "error");
      } finally {
        setBpcLoading(false);
      }
    },
    [regionId, bpcHangarId, bpcRuns, bpcMe, pushToast, t]
  );

  const openBpcPanel = useCallback(
    (row: LpRow) => {
      if (selectedOffer?.offer_id === row.offer_id) {
        setSelectedOffer(null);
        setBpcGaps(null);
        return;
      }
      setSelectedOffer(row);
      void loadBpcGaps(row, bpcHangarId, bpcRuns, bpcMe);
    },
    [selectedOffer?.offer_id, loadBpcGaps, bpcHangarId, bpcRuns, bpcMe]
  );

  useEffect(() => {
    if (!selectedOffer) return;
    void loadBpcGaps(selectedOffer, bpcHangarId, bpcRuns, bpcMe);
  }, [bpcHangarId, bpcRuns, bpcMe]);

  const filteredCorps = useMemo(() => {
    const all = data?.corps ?? [];
    if (!faction) return all;
    return all.filter((c) => c.faction === faction);
  }, [data?.corps, faction]);

  const selectedCorpName = useMemo(() => {
    if (!corpId) return "";
    return filteredCorps.find((c) => c.corp_id === corpId)?.corp_name ?? "";
  }, [corpId, filteredCorps]);

  const rows = data?.items ?? [];

  const cleanMultibuy = useMemo(
    () => stripMultibuyAsterisk(bpcGaps?.multibuy_text || ""),
    [bpcGaps?.multibuy_text]
  );

  const changeFaction = useCallback((value: string) => {
    setFaction(value);
    setCorpId(0);
  }, []);

  const copyMultibuy = useCallback(
    (row: LpRow) => {
      const cleanName = row.name.replace(/\*+$/, "").trim();
      const txt = `${cleanName} ${Math.max(1, row.quantity || 1)}`;
      void copyToClipboard(txt);
      pushToast(t("monitor.common.copiedMultibuy"), txt, "success");
    },
    [pushToast, t]
  );

  const getContextMenu = useCallback(
    (row: LpRow): TableContextItem<LpRow>[] =>
      buildLpContextMenu(
        row,
        {
          favoriteCorps,
          onSelectItem,
          onOpenBpcPanel: openBpcPanel,
          onToggleFavCorp: toggleFavCorp,
          onAskAi,
          onCopyMultibuy: copyMultibuy,
        },
        t
      ),
    [favoriteCorps, onSelectItem, openBpcPanel, toggleFavCorp, onAskAi, copyMultibuy, t]
  );

  const copyBpcMultibuy = useCallback(() => {
    if (!cleanMultibuy) return;
    void copyToClipboard(cleanMultibuy);
    pushToast(
      t("monitor.lp.copiedMissingMultibuy"),
      t("monitor.lp.copiedMissingMultibuyDetail", { n: cleanMultibuy.split("\n").length }),
      "success"
    );
  }, [cleanMultibuy, pushToast, t]);

  const closeBpcPanel = useCallback(() => {
    setSelectedOffer(null);
    setBpcGaps(null);
  }, []);

  return {
    faction,
    setFaction,
    changeFaction,
    corpId,
    setCorpId,
    favOnly,
    setFavOnly,
    favoriteCorps,
    offerType,
    setOfferType,
    priceBasis,
    setPriceBasis,
    minDailyIsk,
    setMinDailyIsk,
    minLiquidity,
    setMinLiquidity,
    sortBy,
    setSortBy,
    accountingLevel,
    setAccountingLevel,
    brokerLevel,
    setBrokerLevel,
    searchInput,
    setSearchInput,
    searchQuery,
    setSearchQuery,
    data,
    loading,
    hangars,
    selectedOffer,
    bpcHangarId,
    setBpcHangarId,
    bpcRuns,
    setBpcRuns,
    bpcMe,
    setBpcMe,
    bpcGaps,
    bpcLoading,
    filteredCorps,
    selectedCorpName,
    rows,
    cleanMultibuy,
    toggleFavCorp,
    loadLp,
    openBpcPanel,
    copyBpcMultibuy,
    closeBpcPanel,
    getContextMenu,
  };
}
