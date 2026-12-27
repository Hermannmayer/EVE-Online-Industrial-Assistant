/**
 * 合同市场页数据 Hook：筛选状态、合同列表/明细请求、任务进度轮询与事件刷新。
 */

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type Dispatch,
  type RefObject,
  type SetStateAction,
} from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend } from "../../../lib/api";
import { useShellStore } from "../../../stores/useShellStore";
import {
  HUB_REGION_IDS,
  TAB_DEFS,
  type ContractCounts,
  type ContractTabKey,
  type ContractTaskState,
  type JumpMode,
  type RegionSuggestItem,
} from "../types";

export interface ContractData {
  tab: ContractTabKey;
  setTab: Dispatch<SetStateAction<ContractTabKey>>;
  regionId: number;
  setRegionId: Dispatch<SetStateAction<number>>;
  regionLabel: string;
  setRegionLabel: Dispatch<SetStateAction<string>>;
  regionQuery: string;
  setRegionQuery: Dispatch<SetStateAction<string>>;
  regionSuggests: RegionSuggestItem[];
  setRegionSuggests: Dispatch<SetStateAction<RegionSuggestItem[]>>;
  suggestOpen: boolean;
  setSuggestOpen: Dispatch<SetStateAction<boolean>>;
  search: string;
  setSearch: Dispatch<SetStateAction<string>>;
  issuer: string;
  setIssuer: Dispatch<SetStateAction<string>>;
  priceType: "sell" | "buy";
  setPriceType: Dispatch<SetStateAction<"sell" | "buy">>;
  priceMin: string;
  setPriceMin: Dispatch<SetStateAction<string>>;
  priceMax: string;
  setPriceMax: Dispatch<SetStateAction<string>>;
  minHoursLeft: string;
  setMinHoursLeft: Dispatch<SetStateAction<string>>;
  blueprintOnly: boolean;
  setBlueprintOnly: Dispatch<SetStateAction<boolean>>;
  hideExpired: boolean;
  setHideExpired: Dispatch<SetStateAction<boolean>>;
  jumpMode: JumpMode;
  setJumpMode: Dispatch<SetStateAction<JumpMode>>;
  minSecurity: number;
  setMinSecurity: Dispatch<SetStateAction<number>>;
  items: Record<string, unknown>[];
  counts: ContractCounts;
  loading: boolean;
  statusText: string;
  setStatusText: Dispatch<SetStateAction<string>>;
  taskState: ContractTaskState;
  selectedContract: Record<string, unknown> | null;
  setSelectedContract: Dispatch<SetStateAction<Record<string, unknown> | null>>;
  selectedIndex: number | null;
  setSelectedIndex: Dispatch<SetStateAction<number | null>>;
  detailItems: Record<string, unknown>[];
  detailLoading: boolean;
  checkedDetailIds: Set<number>;
  setCheckedDetailIds: Dispatch<SetStateAction<Set<number>>>;
  regionBoxRef: RefObject<HTMLDivElement | null>;
  taskPct: number | null;
  currentHubName: string;
  loadContracts: (overrides?: {
    tab?: ContractTabKey;
    regionId?: number;
    jumpMode?: string;
    minSecurity?: number;
  }) => Promise<void>;
  loadDetail: (row: Record<string, unknown>, idx: number) => Promise<void>;
  handleFetchContracts: () => Promise<void>;
  handleFillItems: () => Promise<void>;
  handleCancelTask: () => Promise<void>;
}

export function useContractData(): ContractData {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const pricesTick = useShellStore((s) => s.eventVersion.prices_updated || 0);
  const contractsUpdatedTick = useShellStore((s) => s.eventVersion.contracts_updated || 0);
  const taskProgressTick = useShellStore((s) => s.eventVersion.contracts_task_progress || 0);

  const prevPricesTick = useRef(pricesTick);
  const prevContractsUpdatedTick = useRef(contractsUpdatedTick);
  const prevTaskProgressTick = useRef(taskProgressTick);
  const wasBusyRef = useRef(false);
  const regionBoxRef = useRef<HTMLDivElement>(null);
  const contractsReqRef = useRef(0);
  const detailReqRef = useRef(0);
  const regionSuggestReqRef = useRef(0);

  const [tab, setTab] = useState<ContractTabKey>("auction");
  const [regionId, setRegionId] = useState<number>(HUB_REGION_IDS.Jita);
  const [regionLabel, setRegionLabel] = useState(() => t("contract.region.defaultLabel"));
  const [regionQuery, setRegionQuery] = useState("");
  const [regionSuggests, setRegionSuggests] = useState<RegionSuggestItem[]>([]);
  const [suggestOpen, setSuggestOpen] = useState(false);

  const [search, setSearch] = useState("");
  const [issuer, setIssuer] = useState("");
  const [priceType, setPriceType] = useState<"sell" | "buy">("sell");
  const [priceMin, setPriceMin] = useState("");
  const [priceMax, setPriceMax] = useState("");
  const [minHoursLeft, setMinHoursLeft] = useState("");
  const [blueprintOnly, setBlueprintOnly] = useState(false);
  const [hideExpired, setHideExpired] = useState(true);
  const [jumpMode, setJumpMode] = useState<JumpMode>("none");
  const [minSecurity, setMinSecurity] = useState(0.45);

  const [items, setItems] = useState<Record<string, unknown>[]>([]);
  const [counts, setCounts] = useState<ContractCounts>({ auction: 0, item_exchange: 0, courier: 0 });
  const [loading, setLoading] = useState(false);
  const [statusText, setStatusText] = useState(() => t("contract.status.notFetched"));
  const [taskState, setTaskState] = useState<ContractTaskState>({ busy: false });

  const [selectedContract, setSelectedContract] = useState<Record<string, unknown> | null>(null);
  const [selectedIndex, setSelectedIndex] = useState<number | null>(null);
  const [detailItems, setDetailItems] = useState<Record<string, unknown>[]>([]);
  const [detailLoading, setDetailLoading] = useState(false);
  const [checkedDetailIds, setCheckedDetailIds] = useState<Set<number>>(() => new Set());

  const loadContracts = useCallback(
    async (overrides?: { tab?: ContractTabKey; regionId?: number; jumpMode?: string; minSecurity?: number }) => {
      const targetTab = overrides?.tab ?? tab;
      const targetRid = overrides?.regionId !== undefined ? overrides.regionId : regionId;
      const targetJump = overrides?.jumpMode ?? jumpMode;
      const targetSec = overrides?.minSecurity !== undefined ? overrides.minSecurity : minSecurity;

      const params = new URLSearchParams({
        contract_type: targetTab,
        price_type: priceType,
        hide_expired: hideExpired ? "true" : "false",
        jump_mode: targetJump,
        min_security: String(targetSec),
        limit: "3000",
      });
      if (targetRid > 0) params.set("region_id", String(targetRid));
      if (search.trim()) params.set("q", search.trim());
      if (issuer.trim()) params.set("issuer", issuer.trim());
      if (priceMin.trim()) params.set("min_price", priceMin.trim());
      if (priceMax.trim()) params.set("max_price", priceMax.trim());
      if (minHoursLeft.trim()) params.set("min_hours_left", minHoursLeft.trim());
      if (blueprintOnly && targetTab === "item_exchange") params.set("blueprint_only", "true");

      const reqId = ++contractsReqRef.current;
      setLoading(true);
      try {
        const res = await apiGet<{
          items?: Record<string, unknown>[];
          counts?: Partial<ContractCounts>;
          region_label?: string;
        }>(`/api/commerce/contracts?${params.toString()}`);

        if (reqId !== contractsReqRef.current) return;
        const nextItems = Array.isArray(res.items) ? res.items : [];
        setItems(nextItems);
        setCounts({
          auction: Number(res.counts?.auction ?? 0),
          item_exchange: Number(res.counts?.item_exchange ?? 0),
          courier: Number(res.counts?.courier ?? 0),
        });
        if (res.region_label) setRegionLabel(res.region_label);
        const tabDef = TAB_DEFS.find((item) => item.key === targetTab);
        const tabLabel = tabDef ? t(tabDef.labelKey) : targetTab;
        if (!taskState.busy) {
          setStatusText(
            t("contract.status.count", {
              tab: tabLabel,
              count: nextItems.length.toLocaleString("zh-CN"),
            })
          );
        }
        setSelectedContract((prev) => {
          if (!prev) return null;
          const prevId = Number(prev.contract_id ?? 0);
          const foundIdx = nextItems.findIndex((r) => Number(r.contract_id ?? 0) === prevId);
          if (foundIdx >= 0) {
            setSelectedIndex(foundIdx);
            return nextItems[foundIdx]!;
          }
          setSelectedIndex(null);
          setDetailItems([]);
          setCheckedDetailIds(new Set());
          return null;
        });
      } catch (err) {
        if (reqId !== contractsReqRef.current) return;
        setStatusText(t("contract.status.dbQueryFailed", { error: String(err) }));
        pushToast(t("contract.toast.loadContractsFailed"), String(err), "error");
      } finally {
        if (reqId === contractsReqRef.current) setLoading(false);
      }
    },
    [
      tab,
      regionId,
      priceType,
      hideExpired,
      jumpMode,
      minSecurity,
      search,
      issuer,
      priceMin,
      priceMax,
      minHoursLeft,
      blueprintOnly,
      taskState.busy,
      pushToast,
      t,
    ]
  );

  const fetchTaskStatus = useCallback(async () => {
    try {
      const st = await apiGet<ContractTaskState>("/api/commerce/contracts/task-status");
      setTaskState(st);
      if (st.message) setStatusText(st.message);
      const finished = wasBusyRef.current && !st.busy;
      wasBusyRef.current = Boolean(st.busy);
      if (finished) {
        void loadContracts();
      }
    } catch {
      // ignore transient status poll error
    }
  }, [loadContracts]);

  useEffect(() => {
    void loadContracts();
    void fetchTaskStatus();
  }, [tab, regionId, priceType, hideExpired, blueprintOnly]);

  useEffect(() => {
    if (prevPricesTick.current === pricesTick) return;
    prevPricesTick.current = pricesTick;
    void loadContracts();
  }, [pricesTick, loadContracts]);

  useEffect(() => {
    if (prevContractsUpdatedTick.current === contractsUpdatedTick) return;
    prevContractsUpdatedTick.current = contractsUpdatedTick;
    void loadContracts();
  }, [contractsUpdatedTick, loadContracts]);

  useEffect(() => {
    if (prevTaskProgressTick.current === taskProgressTick) return;
    prevTaskProgressTick.current = taskProgressTick;
    void fetchTaskStatus();
  }, [taskProgressTick, fetchTaskStatus]);

  useEffect(() => {
    if (!taskState.busy) return;
    const timer = window.setInterval(() => {
      void fetchTaskStatus();
    }, 800);
    return () => window.clearInterval(timer);
  }, [taskState.busy, fetchTaskStatus]);

  useEffect(() => {
    const q = regionQuery.trim();
    const reqId = ++regionSuggestReqRef.current;
    if (!q) {
      setRegionSuggests([]);
      return;
    }
    const timer = window.setTimeout(() => {
      void apiGet<{ items?: RegionSuggestItem[] }>(
        `/api/commerce/contracts/regions?q=${encodeURIComponent(q)}&limit=30`
      )
        .then((res) => {
          if (reqId !== regionSuggestReqRef.current) return;
          const list = Array.isArray(res.items) ? res.items : [];
          setRegionSuggests(list);
          setSuggestOpen(list.length > 0);
        })
        .catch(() => {
          if (reqId === regionSuggestReqRef.current) setRegionSuggests([]);
        });
    }, 120);
    return () => window.clearTimeout(timer);
  }, [regionQuery]);

  useEffect(() => {
    return () => {
      contractsReqRef.current += 1;
      detailReqRef.current += 1;
      regionSuggestReqRef.current += 1;
    };
  }, []);

  useEffect(() => {
    if (!suggestOpen) return;
    const onDown = (e: MouseEvent) => {
      if (regionBoxRef.current && !regionBoxRef.current.contains(e.target as Node)) {
        setSuggestOpen(false);
      }
    };
    window.addEventListener("mousedown", onDown);
    return () => window.removeEventListener("mousedown", onDown);
  }, [suggestOpen]);

  const loadDetail = useCallback(
    async (row: Record<string, unknown>, idx: number) => {
      const reqId = ++detailReqRef.current;
      setSelectedIndex(idx);
      setSelectedContract(row);
      setCheckedDetailIds(new Set());
      if (tab === "courier") {
        setDetailItems([]);
        setDetailLoading(false);
        return;
      }
      const cid = Number(row.contract_id ?? 0);
      if (!cid) {
        setDetailItems([]);
        setDetailLoading(false);
        return;
      }
      const rid = Number(row.region_id ?? regionId ?? HUB_REGION_IDS.Jita);
      setDetailLoading(true);
      try {
        const res = await apiGet<{ items?: Record<string, unknown>[] }>(
          `/api/commerce/contracts/${cid}/items?region_id=${rid}&price_type=${priceType}`
        );
        if (reqId !== detailReqRef.current) return;
        setDetailItems(Array.isArray(res.items) ? res.items : []);
      } catch (err) {
        if (reqId !== detailReqRef.current) return;
        setDetailItems([]);
        pushToast(t("contract.toast.loadDetailFailed"), String(err), "error");
      } finally {
        if (reqId === detailReqRef.current) setDetailLoading(false);
      }
    },
    [tab, regionId, priceType, pushToast, t]
  );

  const handleFetchContracts = async () => {
    if (taskState.busy) return;
    try {
      const payload = regionId > 0 ? { region_id: regionId } : {};
      const res = await apiSend<{ ok: boolean } & ContractTaskState>("POST", "/api/commerce/contracts/fetch", payload);
      wasBusyRef.current = Boolean(res.busy);
      setTaskState(res);
      setStatusText(res.message || t("contract.status.fetching"));
    } catch (err) {
      pushToast(t("contract.toast.startFetchFailed"), String(err), "error");
    }
  };

  const handleFillItems = async () => {
    if (taskState.busy) return;
    if (tab === "courier") {
      setStatusText(t("contract.status.courierNoItems"));
      return;
    }
    try {
      const res = await apiSend<{ ok: boolean; message?: string } & ContractTaskState>(
        "POST",
        "/api/commerce/contracts/fill-items",
        {
          region_id: regionId > 0 ? regionId : HUB_REGION_IDS.Jita,
          contract_type: tab,
        }
      );
      wasBusyRef.current = Boolean(res.busy);
      setTaskState(res);
      setStatusText(res.message || t("contract.status.filling"));
      if (!res.ok) pushToast(t("contract.toast.notice"), res.message || t("contract.toast.fillNotStarted"), "warning");
    } catch (err) {
      pushToast(t("contract.toast.startFillFailed"), String(err), "error");
    }
  };

  const handleCancelTask = async () => {
    try {
      const res = await apiSend<{ ok: boolean; message?: string } & ContractTaskState>(
        "POST",
        "/api/commerce/contracts/cancel"
      );
      setTaskState(res);
      setStatusText(res.message || t("contract.status.stopping"));
    } catch (err) {
      pushToast(t("contract.toast.cancelFailed"), String(err), "error");
    }
  };

  const taskPct =
    taskState.busy && Number(taskState.total ?? 0) > 0
      ? Math.min(100, Math.round((Number(taskState.current ?? 0) / Number(taskState.total)) * 100))
      : null;

  const currentHubName = useMemo(() => {
    const entry = Object.entries(HUB_REGION_IDS).find(([, id]) => id === regionId);
    return entry ? entry[0] : "";
  }, [regionId]);

  return {
    tab,
    setTab,
    regionId,
    setRegionId,
    regionLabel,
    setRegionLabel,
    regionQuery,
    setRegionQuery,
    regionSuggests,
    setRegionSuggests,
    suggestOpen,
    setSuggestOpen,
    search,
    setSearch,
    issuer,
    setIssuer,
    priceType,
    setPriceType,
    priceMin,
    setPriceMin,
    priceMax,
    setPriceMax,
    minHoursLeft,
    setMinHoursLeft,
    blueprintOnly,
    setBlueprintOnly,
    hideExpired,
    setHideExpired,
    jumpMode,
    setJumpMode,
    minSecurity,
    setMinSecurity,
    items,
    counts,
    loading,
    statusText,
    setStatusText,
    taskState,
    selectedContract,
    setSelectedContract,
    selectedIndex,
    setSelectedIndex,
    detailItems,
    detailLoading,
    checkedDetailIds,
    setCheckedDetailIds,
    regionBoxRef,
    taskPct,
    currentHubName,
    loadContracts,
    loadDetail,
    handleFetchContracts,
    handleFillItems,
    handleCancelTask,
  };
}
