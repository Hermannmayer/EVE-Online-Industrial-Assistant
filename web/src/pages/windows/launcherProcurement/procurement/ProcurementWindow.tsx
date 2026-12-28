/**
 * ProcurementWindow：采购小助手，6 列双表、钱包导入、10 秒轮询与 Esc 关闭。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../../../lib/api";
import { fetchCached, STALE_TIME } from "../../../../lib/queryClient";
import {
  copyToClipboard,
  formatBlueprintGameName,
  getDesktopApi,
  getToolOnTop,
  readFromClipboard,
  setToolOnTop,
  subscribeDesktopReady,
} from "../../../../lib/desktop";
import type { IndustryPlanRow } from "../../../../components/dialogs/IndustryDialogs";
import type { TableContextItem } from "../../../../components/table/RhineDataTable";
import { useShellStore } from "../../../../stores/useShellStore";
import type {
  HangarOption,
  ProcurementPayload,
  ProcurementRow,
  WalletImportResult,
} from "../types";
import { fmtExact, procDisplayName } from "./helpers";
import { buildProcurementColumns } from "./columns";
import { ProcurementToolbar } from "./ProcurementToolbar";
import { ProcurementTabs } from "./ProcurementTabs";
import { ProcurementTablesPane } from "./ProcurementTablesPane";
import { ProcurementFooter } from "./ProcurementFooter";
import { ProcurementDialogs } from "./ProcurementDialogs";

export const ProcurementWindow: React.FC = () => {
  const { t } = useTranslation();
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
  const [priceType, setPriceType] = useState<"tiered" | "sell" | "buy">("tiered");
  const [procTab, setProcTab] = useState<"buy" | "sell" | "blueprints">("buy");
  const [data, setData] = useState<ProcurementPayload>({});
  const [copyHint, setCopyHint] = useState("");
  const [hiddenIds, setHiddenIds] = useState<Set<number>>(new Set());
  const [qtyOverrides, setQtyOverrides] = useState<Record<number, number>>({});
  const [editQtyRow, setEditQtyRow] = useState<ProcurementRow | null>(null);
  const [editQtyVal, setEditQtyVal] = useState("");
  const [hangars, setHangars] = useState<HangarOption[]>([]);
  const [targetHangarId, setTargetHangarId] = useState<number>(0);
  const [incImportOpen, setIncImportOpen] = useState(false);

  // 钱包采购导入弹窗
  const [walletOpen, setWalletOpen] = useState(false);
  const [walletText, setWalletText] = useState("");
  const [walletImporting, setWalletImporting] = useState(false);
  const [walletResult, setWalletResult] = useState<WalletImportResult | null>(null);

  // 批量完成结算弹窗
  const [completePlans, setCompletePlans] = useState<IndustryPlanRow[]>([]);

  const loadReqIdRef = useRef(0);
  const mountedRef = useRef(true);
  const hintTimerRef = useRef<number | null>(null);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      loadReqIdRef.current += 1;
      if (hintTimerRef.current !== null) {
        window.clearTimeout(hintTimerRef.current);
        hintTimerRef.current = null;
      }
    };
  }, []);

  const loadData = useCallback(
    (resetLocal = false) => {
      const reqId = ++loadReqIdRef.current;
      void apiGet<ProcurementPayload>(
        `/api/industry/procurement?hub=${encodeURIComponent(hub)}&price_type=${priceType}`
      )
        .then((res) => {
          if (!mountedRef.current || reqId !== loadReqIdRef.current) return;
          setData(res);
          if (resetLocal) {
            setHiddenIds(new Set());
            setQtyOverrides({});
          }
        })
        .catch((err) => {
          if (!mountedRef.current || reqId !== loadReqIdRef.current) return;
          if (resetLocal) pushToast(t("windows.procurement.toast.readFailed"), String(err), "error");
        });
    },
    [hub, priceType, pushToast, t]
  );

  useEffect(() => {
    loadData(true);
  }, [loadData]);

  // 10 秒轮询：保留用户局部隐藏/修改数量/弹窗状态
  useEffect(() => {
    const poll = window.setInterval(() => {
      if (document.hidden) return;
      loadData(false);
    }, 10000);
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
    void fetchCached(["inventory", "hangars"], () => apiGet<{ items?: HangarOption[] }>("/api/inventory/hangars"), STALE_TIME.CATALOG)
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
      if (walletOpen || incImportOpen || editQtyRow || completePlans.length > 0) return;
      const api = getDesktopApi();
      if (api?.close_tool_window) {
        void api.close_tool_window("procurement");
      } else {
        window.close();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [walletOpen, incImportOpen, editQtyRow, completePlans.length]);

  const flashHint = (msg: string) => {
    setCopyHint(msg);
    if (hintTimerRef.current !== null) {
      window.clearTimeout(hintTimerRef.current);
    }
    hintTimerRef.current = window.setTimeout(() => {
      hintTimerRef.current = null;
      if (mountedRef.current) {
        setCopyHint((cur) => (cur === msg ? "" : cur));
      }
    }, 5000);
  };

  const toggleOnTop = async () => {
    const next = !onTop;
    setOnTop(next);
    const ok = await setToolOnTop("procurement", next);
    if (!ok) pushToast(t("windows.shell.pinToggleTitle"), t("windows.shell.pinUnsupported"), "info");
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

  const buyOrderRows = useMemo(
    () => needBuy.filter((r) => r.order_type === "buy"),
    [needBuy]
  );
  const sellOrderRows = useMemo(
    () => needBuy.filter((r) => r.order_type !== "buy"),
    [needBuy]
  );
  const missingBlueprints = useMemo(
    () => data.missing_blueprints ?? [],
    [data.missing_blueprints]
  );

  const clearItemOrderOverride = async (row: ProcurementRow) => {
    const tid = Number(row.type_id ?? 0);
    if (!tid) return;
    try {
      await apiSend("PATCH", "/api/industry/pricing/override", {
        type_id: tid,
        order_type: null,
      });
      pushToast(t("windows.procurement.toast.smartTieringRestored"), procDisplayName(row), "info");
      loadData(false);
    } catch (err) {
      pushToast(t("windows.procurement.toast.restoreFailed"), String(err), "error");
    }
  };

  const toggleItemOrderType = async (row: ProcurementRow) => {
    const tid = Number(row.type_id ?? 0);
    if (!tid) return;
    const next = row.order_type === "buy" ? "sell" : "buy";
    try {
      await apiSend("PATCH", "/api/industry/pricing/override", {
        type_id: tid,
        order_type: next,
      });
      pushToast(
        next === "buy"
          ? t("windows.procurement.toast.switchedToBuy")
          : t("windows.procurement.toast.switchedToSell"),
        procDisplayName(row),
        "info"
      );
      loadData(false);
    } catch (err) {
      pushToast(t("windows.procurement.toast.switchFailed"), String(err), "error");
    }
  };

  const copyGroup = async (rows: ProcurementRow[], label: string) => {
    if (rows.length === 0) {
      pushToast(
        t("windows.procurement.toast.nothingToCopy"),
        t("windows.procurement.toast.groupEmpty", { label }),
        "info"
      );
      return;
    }
    const text = rows
      .map((r) => `${procDisplayName(r)} ${Math.ceil(Number(r.to_buy ?? r.need ?? r.needed ?? 0))}`)
      .join("\n");
    const ok = await copyToClipboard(text);
    if (!ok) return;
    flashHint(t("windows.procurement.toast.copiedGroupCount", { label, count: rows.length }));
    pushToast(
      t("windows.procurement.toast.copiedGroup", { label }),
      t("windows.procurement.toast.groupCountMessage", { count: rows.length }),
      "success"
    );
  };

  const inStock = useMemo(
    () => (data.in_stock ?? []).filter((r) => !hiddenIds.has(Number(r.type_id ?? -1))),
    [data.in_stock, hiddenIds]
  );

  const buyOrderTotal = useMemo(
    () => buyOrderRows.reduce((acc, r) => acc + Math.max(0, Number(r.total ?? 0)), 0),
    [buyOrderRows]
  );
  const sellOrderTotal = useMemo(
    () => sellOrderRows.reduce((acc, r) => acc + Math.max(0, Number(r.total ?? 0)), 0),
    [sellOrderRows]
  );
  const allNeedBuyTotal = buyOrderTotal + sellOrderTotal;
  const buyOrderVol = useMemo(
    () => buyOrderRows.reduce((acc, r) => acc + Math.max(0, Number(r.volume ?? 0)), 0),
    [buyOrderRows]
  );
  const sellOrderVol = useMemo(
    () => sellOrderRows.reduce((acc, r) => acc + Math.max(0, Number(r.volume ?? 0)), 0),
    [sellOrderRows]
  );
  const totalBuyVol = buyOrderVol + sellOrderVol;

  const handleDoubleClickCell = async (row: ProcurementRow, colId: string) => {
    if (colId === "to_buy" || colId === "need") {
      const qty = Math.ceil(
        colId === "need"
          ? Number(row.need ?? row.needed ?? 0)
          : Number(row.to_buy ?? row.need ?? row.needed ?? 0)
      );
      const ok = await copyToClipboard(String(qty));
      if (ok) flashHint(t("windows.procurement.toast.copiedQuantity", { qty }));
      return;
    }
    const name = formatBlueprintGameName(procDisplayName(row));
    const ok = await copyToClipboard(name);
    if (ok) flashHint(t("windows.procurement.toast.copiedName", { name }));
  };

  const copyAll = async () => {
    if (needBuy.length === 0) {
      pushToast(
        t("windows.procurement.toast.nothingToCopy"),
        t("windows.procurement.toast.noMaterials"),
        "info"
      );
      return;
    }
    const text = needBuy
      .map((r) => `${procDisplayName(r)} ${Math.ceil(Number(r.to_buy ?? r.need ?? r.needed ?? 0))}`)
      .join("\n");
    const ok = await copyToClipboard(text);
    if (!ok) return;
    flashHint(t("windows.procurement.toast.copiedMultibuyHint", { count: needBuy.length }));
    pushToast(
      t("windows.procurement.toast.copiedProcurementList"),
      t("windows.procurement.toast.groupCountMessage", { count: needBuy.length }),
      "success"
    );
  };

  const openWalletImport = async () => {
    setWalletResult(null);
    setWalletOpen(true);
    const clip = await readFromClipboard();
    if (clip && !walletText) setWalletText(clip);
  };

  const submitWalletImport = async () => {
    if (!walletText.trim()) {
      pushToast(
        t("windows.procurement.toast.walletPromptTitle"),
        t("windows.procurement.toast.walletPromptMessage"),
        "warning"
      );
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
        t("windows.procurement.toast.walletDone"),
        t("windows.procurement.toast.walletDoneMessage", {
          added: res.added,
          cost: fmtIsk(res.total_cost, 0),
        }),
        res.added > 0 ? "success" : "info"
      );
      loadData(false);
    } catch (err) {
      pushToast(t("windows.procurement.toast.walletFailed"), String(err), "error");
    } finally {
      setWalletImporting(false);
    }
  };

  const openCompleteAllDialog = async () => {
    const ids = data.ready_plan_ids ?? [];
    if (ids.length === 0) return;
    try {
      const res = await fetchCached(["industry", "plans", "all"], () => apiGet<{ items?: IndustryPlanRow[] }>("/api/industry/plans"), STALE_TIME.PLANS);
      const targetSet = new Set(ids);
      const rows = (res.items || []).filter((p) => targetSet.has(p.id) && p.status === "ready");
      if (rows.length > 0) {
        setCompletePlans(rows);
      } else {
        setCompletePlans(
          ids.map((id) => ({ id, status: "ready", product_name: t("windows.procurement.fallback.plan", { id }) }))
        );
      }
    } catch {
      setCompletePlans(
        ids.map((id) => ({ id, status: "ready", product_name: t("windows.procurement.fallback.plan", { id }) }))
      );
    }
  };

  // 严格对齐 ui_qml/bridge/procurement_bridge.py::_HEADERS (6 列)
  const columns = useMemo(() => buildProcurementColumns(t), [t]);

  const buildMenu = (row: ProcurementRow, editable: boolean): TableContextItem<ProcurementRow>[] => {
    const name = procDisplayName(row);
    const qty = Math.ceil(Number(row.to_buy ?? row.need ?? row.needed ?? 0));
    return [
      {
        label: t("windows.common.copyRow"),
        onClick: () => {
          const text = `${formatBlueprintGameName(name)} ${qty}`;
          void copyToClipboard(text).then((ok) => {
            if (ok) flashHint(t("windows.procurement.menu.copiedFullRow", { text }));
          });
        },
      },
      {
        label: t("windows.procurement.menu.copyQuantity"),
        onClick: () => {
          void copyToClipboard(String(qty)).then((ok) => {
            if (ok) flashHint(t("windows.procurement.toast.copiedQuantity", { qty }));
          });
        },
      },
      {
        label: t("windows.common.copyName"),
        onClick: () => {
          const gameName = formatBlueprintGameName(name);
          void copyToClipboard(gameName).then((ok) => {
            if (ok) flashHint(t("windows.procurement.toast.copiedName", { name: gameName }));
          });
        },
      },
      ...(editable
        ? [
            { separator: true, label: "" },
            {
              label: t("windows.procurement.menu.editQuantity"),
              onClick: () => {
                setEditQtyRow(row);
                setEditQtyVal(String(qty));
              },
            },
            {
              label: t("windows.procurement.menu.deleteRow"),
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
    <div className="flex flex-col w-full h-full bg-[var(--bg-dark)] text-[var(--text-primary)] p-2 gap-2 min-h-0">
      <ProcurementToolbar
        priceType={priceType}
        setPriceType={setPriceType}
        hub={hub}
        setHub={setHub}
        onTop={onTop}
        toggleOnTop={toggleOnTop}
        loadData={loadData}
        copyAll={copyAll}
        hangars={hangars}
        targetHangarId={targetHangarId}
        setTargetHangarId={setTargetHangarId}
        setIncImportOpen={setIncImportOpen}
        openWalletImport={openWalletImport}
        needBuyCount={needBuy.length}
        totalBuyVol={totalBuyVol}
        openCompleteAllDialog={openCompleteAllDialog}
        completeAllText={data.complete_all_text}
      />
      <ProcurementTabs
        procTab={procTab}
        setProcTab={setProcTab}
        buyOrderRows={buyOrderRows}
        sellOrderRows={sellOrderRows}
        missingBlueprints={missingBlueprints}
        buyOrderTotal={buyOrderTotal}
        sellOrderTotal={sellOrderTotal}
        copyGroup={copyGroup}
      />
      <ProcurementTablesPane
        procTab={procTab}
        buyOrderRows={buyOrderRows}
        sellOrderRows={sellOrderRows}
        missingBlueprints={missingBlueprints}
        buyOrderTotal={buyOrderTotal}
        sellOrderTotal={sellOrderTotal}
        buyOrderVol={buyOrderVol}
        sellOrderVol={sellOrderVol}
        inStock={inStock}
        columns={columns}
        flashHint={flashHint}
        handleDoubleClickCell={handleDoubleClickCell}
        clearItemOrderOverride={clearItemOrderOverride}
        toggleItemOrderType={toggleItemOrderType}
        buildMenu={buildMenu}
      />
      <ProcurementFooter
        buyOrderTotal={buyOrderTotal}
        sellOrderTotal={sellOrderTotal}
        allNeedBuyTotal={allNeedBuyTotal}
        summary={data.summary}
        copyHint={copyHint}
      />
      <ProcurementDialogs
        editQtyRow={editQtyRow}
        setEditQtyRow={setEditQtyRow}
        editQtyVal={editQtyVal}
        setEditQtyVal={setEditQtyVal}
        onCommitQty={() => {
          if (editQtyRow?.type_id !== undefined) {
            setQtyOverrides((prev) => ({
              ...prev,
              [Number(editQtyRow.type_id)]: Math.max(0, Number(editQtyVal) || 0),
            }));
          }
          setEditQtyRow(null);
        }}
        walletOpen={walletOpen}
        setWalletOpen={setWalletOpen}
        walletText={walletText}
        setWalletText={setWalletText}
        walletImporting={walletImporting}
        walletResult={walletResult}
        submitWalletImport={submitWalletImport}
        hangars={hangars}
        targetHangarId={targetHangarId}
        incImportOpen={incImportOpen}
        setIncImportOpen={setIncImportOpen}
        defaultMatHangarId={data.default_mat_hangar_id}
        completePlans={completePlans}
        setCompletePlans={setCompletePlans}
        pushToast={pushToast}
        loadData={loadData}
      />
    </div>
  );
};
