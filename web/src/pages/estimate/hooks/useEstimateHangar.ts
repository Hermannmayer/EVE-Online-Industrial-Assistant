/** 管理估价页的目标机库列表、入库弹窗状态与入库提交。 */

import { useCallback, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend } from "../../../lib/api";
import { fetchCached, STALE_TIME } from "../../../lib/queryClient";
import { useShellStore } from "../../../stores/useShellStore";
import type { EstimateRow, HangarOption, PriceBasis } from "../types";

/**
 * 估价页入库状态与提交逻辑。
 * @param rows 当前估价行；入库时整表提交，由后端按匹配与勾选状态过滤。
 * @param discount 当前折扣；计入入库请求字段。
 */
export function useEstimateHangar(rows: EstimateRow[], discount: number) {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const [hangars, setHangars] = useState<HangarOption[]>([]);
  const [targetHangarId, setTargetHangarId] = useState<number>(0);
  const [priceBasis, setPriceBasis] = useState<PriceBasis>("buy");
  const [hangarModalOpen, setHangarModalOpen] = useState(false);
  const [addingToHangar, setAddingToHangar] = useState(false);

  const hangarsReqRef = useRef(0);

  const loadHangars = useCallback(() => {
    const reqId = ++hangarsReqRef.current;
    void fetchCached(
      ["inventory", "hangars"],
      () => apiGet<{ items?: HangarOption[] }>("/api/inventory/hangars"),
      STALE_TIME.CATALOG
    )
      .then((res) => {
        if (reqId !== hangarsReqRef.current) return;
        const list = res.items || [];
        setHangars(list);
        setTargetHangarId((cur) => (list.some((h) => h.id === cur) ? cur : list[0]?.id ?? 0));
      })
      .catch(() => {});
  }, []);

  const handleConfirmAddToHangar = async () => {
    if (!targetHangarId) {
      pushToast(t("estimate.toasts.hangarEmptyTargetTitle"), t("estimate.toasts.hangarEmptyTargetMsg"), "warning");
      return;
    }
    const eligible = rows.filter((r) => r.matched && r.selected);
    if (eligible.length === 0) {
      pushToast(t("estimate.toasts.hangarNoEligibleTitle"), t("estimate.toasts.hangarNoEligibleMsg"), "warning");
      return;
    }
    setAddingToHangar(true);
    try {
      const res = await apiSend<{ added: number; skipped: number; price_basis: string }>(
        "POST",
        "/api/estimate/add-to-hangar",
        {
          hangar_id: targetHangarId,
          price_basis: priceBasis,
          discount,
          items: rows,
        }
      );
      const hName = hangars.find((h) => h.id === targetHangarId)?.name ?? String(targetHangarId);
      const basisLabel =
        priceBasis === "buy"
          ? t("estimate.priceBasis.buy")
          : priceBasis === "sell"
          ? t("estimate.priceBasis.sell")
          : t("estimate.priceBasis.avg");
      pushToast(
        t("estimate.toasts.hangarSuccessTitle"),
        t("estimate.toasts.hangarSuccessMsg", { basis: basisLabel, added: res.added, hangar: hName }) +
          (res.skipped > 0 ? t("estimate.toasts.hangarSkipped", { skipped: res.skipped }) : ""),
        "success"
      );
      setHangarModalOpen(false);
    } catch (err) {
      pushToast(t("estimate.toasts.hangarFailedTitle"), String(err), "error");
    } finally {
      setAddingToHangar(false);
    }
  };

  const handleOpenHangarModal = () => {
    setPriceBasis("buy");
    setHangarModalOpen(true);
  };

  const handleTargetHangarChange = (hangarId: number) => setTargetHangarId(hangarId);

  const handlePriceBasisChange = (basis: PriceBasis) => setPriceBasis(basis);

  const handleHangarModalOpenChange = (open: boolean) => setHangarModalOpen(open);

  return {
    hangars,
    targetHangarId,
    priceBasis,
    hangarModalOpen,
    addingToHangar,
    loadHangars,
    handleConfirmAddToHangar,
    handleOpenHangarModal,
    handleTargetHangarChange,
    handlePriceBasisChange,
    handleHangarModalOpenChange,
  };
}
