/** 工业制造页计划列表、状态统计与蓝图/槽位汇总的加载与筛选状态。 */

import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet } from "../../../lib/api";
import { fetchCached, STALE_TIME } from "../../../lib/queryClient";
import { useShellStore } from "../../../stores/useShellStore";
import type { BlueprintAuditResp } from "../BlueprintAuditDialog";
import type {
  BpAuditSummary,
  ExtendedPlanRow,
  PlanStats,
  PlansResponse,
  SlotSummary,
  ToastFn,
} from "../types";

export function useIndustryPlans(pushToast: ToastFn) {
  const { t } = useTranslation();
  const isActive = useShellStore((s) => s.activeNav === "industry");
  const [statusFilter, setStatusFilter] = useState<string>("全部");
  const [categoryFilter, setCategoryFilter] = useState<string>("");
  const [plans, setPlans] = useState<ExtendedPlanRow[]>([]);
  const [totalPlans, setTotalPlans] = useState(0);
  const [stats, setStats] = useState<PlanStats>({
    total: 0,
    running: 0,
    pending: 0,
    ready: 0,
    prepared_lines: 0,
    prep_buy_isk: 0,
    prep_buy_vol: 0,
  });
  const [bpAuditSummary, setBpAuditSummary] = useState<BpAuditSummary>({
    short_count: 0,
    auto_fixable_count: 0,
  });
  const [slotSummary, setSlotSummary] = useState<SlotSummary>({
    total: 11,
    running: 0,
    planned: 0,
    overloaded: 0,
  });

  const plansReqRef = useRef(0);
  const loadPlans = useCallback(
    (silent = false, forceFresh = false) => {
      const reqId = ++plansReqRef.current;
      const qs = new URLSearchParams();
      if (statusFilter !== "全部") qs.set("status", statusFilter);
      if (categoryFilter) qs.set("category", categoryFilter);
      const suffix = qs.toString() ? `?${qs.toString()}` : "";
      void fetchCached(
        ["industry", "plans", statusFilter, categoryFilter],
        () => apiGet<PlansResponse>(`/api/industry/plans${suffix}`),
        STALE_TIME.PLANS,
        forceFresh
      )
        .then((res) => {
          if (reqId !== plansReqRef.current) return;
          const items = Array.isArray(res.items) ? res.items : Array.isArray(res) ? (res as unknown as ExtendedPlanRow[]) : [];
          setPlans(items);
          setTotalPlans(Number(res.total ?? items.length));
          if (res.stats) setStats(res.stats);
        })
        .catch((err) => {
          if (reqId === plansReqRef.current && !silent) {
            pushToast(t("industry.actions.loadPlansFailed"), String(err), "error");
          }
        });
    },
    [statusFilter, categoryFilter, pushToast, t]
  );

  const loadBlueprintAuditSummary = useCallback((forceFresh = false) => {
    void fetchCached(
      ["industry", "blueprint-audit"],
      () => apiGet<BlueprintAuditResp>("/api/industry/plans/blueprint-audit"),
      STALE_TIME.PLANS,
      forceFresh
    )
      .then((res) => {
        setBpAuditSummary({
          short_count: Number(res.short_count ?? 0),
          auto_fixable_count: Number(res.auto_fixable_count ?? 0),
        });
      })
      .catch(() => {});
    void fetchCached(
      ["industry", "slot-summary"],
      () =>
        apiGet<{ lines?: { manufacturing?: { total: number; running: number; planned: number; overloaded: number } } }>(
          "/api/industry/plans/slot-summary"
        ),
      STALE_TIME.PLANS,
      forceFresh
    )
      .then((res) => {
        const m = res.lines?.manufacturing;
        if (m) {
          setSlotSummary({
            total: Number(m.total ?? 11),
            running: Number(m.running ?? 0),
            planned: Number(m.planned ?? 0),
            overloaded: Number(m.overloaded ?? 0),
          });
        }
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    loadBlueprintAuditSummary();
  }, [loadBlueprintAuditSummary]);

  useEffect(() => {
    loadPlans();
  }, [loadPlans]);

  // 仅在页面激活且可见时每 30 秒静默同步服务端到期状态
  useEffect(() => {
    if (!isActive) return;
    const syncTimer = window.setInterval(() => {
      if (!document.hidden) loadPlans(true, true);
    }, 30000);
    return () => window.clearInterval(syncTimer);
  }, [isActive, loadPlans]);

  return {
    plans,
    totalPlans,
    stats,
    statusFilter,
    setStatusFilter,
    categoryFilter,
    setCategoryFilter,
    bpAuditSummary,
    slotSummary,
    loadPlans,
    loadBlueprintAuditSummary,
  };
}
