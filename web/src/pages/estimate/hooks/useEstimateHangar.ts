/** 管理估价页的目标机库列表、入库弹窗状态与入库提交。 */

import { useCallback, useState } from "react";
import { apiGet, apiSend } from "../../../lib/api";
import { useShellStore } from "../../../stores/useShellStore";
import type { EstimateRow, HangarOption, PriceBasis } from "../types";

/**
 * 估价页入库状态与提交逻辑。
 * @param rows 当前估价行；入库时整表提交，由后端按匹配与勾选状态过滤。
 * @param discount 当前折扣；计入入库请求字段。
 */
export function useEstimateHangar(rows: EstimateRow[], discount: number) {
  const pushToast = useShellStore((s) => s.pushToast);
  const [hangars, setHangars] = useState<HangarOption[]>([]);
  const [targetHangarId, setTargetHangarId] = useState<number>(0);
  const [priceBasis, setPriceBasis] = useState<PriceBasis>("buy");
  const [hangarModalOpen, setHangarModalOpen] = useState(false);
  const [addingToHangar, setAddingToHangar] = useState(false);

  const loadHangars = useCallback(() => {
    void apiGet<{ items?: HangarOption[] }>("/api/inventory/hangars")
      .then((res) => {
        const list = res.items || [];
        setHangars(list);
        setTargetHangarId((cur) => (list.some((h) => h.id === cur) ? cur : list[0]?.id ?? 0));
      })
      .catch(() => {});
  }, []);

  const handleConfirmAddToHangar = async () => {
    if (!targetHangarId) {
      pushToast("未选择机库", "请先选择目标机库", "warning");
      return;
    }
    const eligible = rows.filter((r) => r.matched && r.selected);
    if (eligible.length === 0) {
      pushToast("无可入库物品", "请至少勾选一条已匹配的物品行", "warning");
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
      const basisLabel = priceBasis === "buy" ? "买价" : priceBasis === "sell" ? "卖价" : "均价";
      pushToast(
        "入库成功",
        `按${basisLabel}写入 ${res.added} 项至「${hName}」` + (res.skipped > 0 ? `（跳过 ${res.skipped} 项）` : ""),
        "success"
      );
      setHangarModalOpen(false);
    } catch (err) {
      pushToast("入库失败", String(err), "error");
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
