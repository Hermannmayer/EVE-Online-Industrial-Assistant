/** 工业制造页真实 BOM 甘特图数据的加载与缩放状态。 */

import { useCallback, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet } from "../../../lib/api";
import type { GanttResponse, ToastFn } from "../types";

export function useIndustryGantt(pushToast: ToastFn) {
  const { t } = useTranslation();
  const [ganttData, setGanttData] = useState<GanttResponse>({
    rows: [],
    axis_start_ms: Date.now(),
    total_hours: 48,
    max_hours: 48,
  });
  const [ganttPxPerHour, setGanttPxPerHour] = useState(12);

  const loadGantt = useCallback(() => {
    void apiGet<GanttResponse>("/api/industry/gantt")
      .then((res) => {
        setGanttData({
          rows: Array.isArray(res.rows) ? res.rows : [],
          axis_start_ms: Number(res.axis_start_ms || Date.now()),
          total_hours: Number(res.total_hours || res.max_hours || 48),
          max_hours: Number(res.max_hours || res.total_hours || 48),
        });
      })
      .catch((err) => pushToast(t("industry.actions.loadGanttFailed"), String(err), "error"));
  }, [pushToast, t]);

  return {
    ganttData,
    ganttPxPerHour,
    setGanttPxPerHour,
    loadGantt,
  };
}
