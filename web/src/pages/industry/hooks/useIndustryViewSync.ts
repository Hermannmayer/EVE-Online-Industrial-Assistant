/** 工业制造页视图切换按需加载与全局事件版本触发的静默刷新。 */

import { useEffect, useRef } from "react";
import { useShellStore } from "../../../stores/useShellStore";
import type { IndustryView } from "../types";

interface Params {
  view: IndustryView;
  loadPlans: (silent?: boolean) => void;
  loadGantt: () => void;
  loadStartable: (hidOverride?: number) => void;
}

export function useIndustryViewSync({ view, loadPlans, loadGantt, loadStartable }: Params) {
  const industryEventTick = useShellStore(
    (s) =>
      (s.eventVersion.plans_changed || 0) +
      (s.eventVersion.inventory_changed || 0) +
      (s.eventVersion.prices_updated || 0) +
      (s.eventVersion.hangar_config_changed || 0) +
      (s.eventVersion.char_config_changed || 0)
  );
  const prevIndustryTick = useRef(industryEventTick);

  useEffect(() => {
    if (view === "gantt") loadGantt();
    if (view === "startable") loadStartable();
  }, [view, loadGantt, loadStartable]);

  useEffect(() => {
    if (prevIndustryTick.current === industryEventTick) return;
    prevIndustryTick.current = industryEventTick;
    loadPlans(true);
    if (view === "gantt") loadGantt();
    if (view === "startable") loadStartable();
  }, [industryEventTick, view, loadPlans, loadGantt, loadStartable]);
}
