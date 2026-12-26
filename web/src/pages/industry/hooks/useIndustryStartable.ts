/** 工业制造页材料机库与库存可开工反查的加载状态。 */

import { useCallback, useEffect, useState } from "react";
import { apiGet } from "../../../lib/api";
import type { HangarOption, StartableItem, StartableResponse, ToastFn } from "../types";

export function useIndustryStartable(pushToast: ToastFn) {
  const [hangars, setHangars] = useState<HangarOption[]>([]);
  const [startableHangarId, setStartableHangarId] = useState<number>(0);
  const [startableActivity, setStartableActivity] = useState<"manufacturing" | "reaction">("manufacturing");
  const [onlyStartable, setOnlyStartable] = useState(true);
  const [startableItems, setStartableItems] = useState<StartableItem[]>([]);
  const [startableLoading, setStartableLoading] = useState(false);

  const loadStartable = useCallback(
    (hidOverride?: number) => {
      const hid = hidOverride !== undefined ? hidOverride : startableHangarId;
      const qs = new URLSearchParams();
      if (hid > 0) qs.set("hangar_id", String(hid));
      qs.set("activity", startableActivity);
      qs.set("limit", "120");
      qs.set("only_startable", String(onlyStartable));
      setStartableLoading(true);
      void apiGet<StartableResponse>(`/api/industry/startable?${qs.toString()}`)
        .then((res) => {
          setStartableItems(Array.isArray(res.items) ? res.items : []);
          if (!hid && res.hangar_id) setStartableHangarId(res.hangar_id);
        })
        .catch((err) => pushToast("库存反查失败", String(err), "error"))
        .finally(() => setStartableLoading(false));
    },
    [startableHangarId, startableActivity, onlyStartable, pushToast]
  );

  useEffect(() => {
    void apiGet<{ items?: HangarOption[] }>("/api/inventory/hangars")
      .then((res) => {
        const list = res.items || [];
        setHangars(list);
        if (list.length > 0) setStartableHangarId((cur) => cur || list[0].id);
      })
      .catch(() => {});
  }, []);

  return {
    hangars,
    startableHangarId,
    setStartableHangarId,
    startableActivity,
    setStartableActivity,
    onlyStartable,
    setOnlyStartable,
    startableItems,
    setStartableItems,
    startableLoading,
    loadStartable,
  };
}
