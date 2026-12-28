/** 工业制造页材料机库与库存可开工反查的加载状态。 */

import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet } from "../../../lib/api";
import type { HangarOption, StartableItem, StartableResponse, ToastFn } from "../types";

export function useIndustryStartable(pushToast: ToastFn) {
  const { t } = useTranslation();
  const [hangars, setHangars] = useState<HangarOption[]>([]);
  const [startableHangarId, setStartableHangarId] = useState<number>(0);
  const [startableActivity, setStartableActivity] = useState<"manufacturing" | "reaction">("manufacturing");
  const [onlyStartable, setOnlyStartable] = useState(true);
  const [startableItems, setStartableItems] = useState<StartableItem[]>([]);
  const [startableLoading, setStartableLoading] = useState(false);

  const startableReqRef = useRef(0);
  const loadStartable = useCallback(
    (hidOverride?: number) => {
      const reqId = ++startableReqRef.current;
      const hid = hidOverride !== undefined ? hidOverride : startableHangarId;
      const qs = new URLSearchParams();
      if (hid > 0) qs.set("hangar_id", String(hid));
      qs.set("activity", startableActivity);
      qs.set("limit", "120");
      qs.set("only_startable", String(onlyStartable));
      setStartableLoading(true);
      void apiGet<StartableResponse>(`/api/industry/startable?${qs.toString()}`)
        .then((res) => {
          if (reqId !== startableReqRef.current) return;
          setStartableItems(Array.isArray(res.items) ? res.items : []);
          if (!hid && res.hangar_id) setStartableHangarId(res.hangar_id);
        })
        .catch((err) => {
          if (reqId === startableReqRef.current) pushToast(t("industry.actions.startableFailed"), String(err), "error");
        })
        .finally(() => {
          if (reqId === startableReqRef.current) setStartableLoading(false);
        });
    },
    [startableHangarId, startableActivity, onlyStartable, pushToast, t]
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
