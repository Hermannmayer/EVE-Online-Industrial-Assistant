/**
 * 查看器窗口顶栏的紧凑计划切换器。
 */

import React, { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet } from "../../../lib/api";

interface QuickPlanOption {
  id: number;
  product_type_id?: number;
  blueprint_type_id?: number;
  product_name?: string;
  bp_name?: string;
  runs?: number;
  me_level?: number;
  activity?: string;
  _synthetic?: boolean;
}

/** 独立查看窗顶栏紧凑计划切换器：切换后直接替换 URL 参数，无需重开新窗。 */
export const PlanQuickSwitcher: React.FC<{
  value: string;
  mode: "plan" | "product" | "blueprint";
  onSelect: (plan: QuickPlanOption) => void;
}> = ({ value, mode, onSelect }) => {
  const { t } = useTranslation();
  const [plans, setPlans] = useState<QuickPlanOption[]>([]);

  useEffect(() => {
    let alive = true;
    void apiGet<{ items?: QuickPlanOption[] }>("/api/industry/plans")
      .then((res) => {
        if (!alive) return;
        const list = (Array.isArray(res.items) ? res.items : []).filter((p) => !p._synthetic && p.id > 0);
        const filtered =
          mode === "blueprint"
            ? list.filter((p) => Number(p.blueprint_type_id ?? 0) > 0)
            : mode === "product"
            ? list.filter((p) => Number(p.product_type_id ?? 0) > 0)
            : list;
        setPlans(filtered);
      })
      .catch(() => {
        if (alive) setPlans([]);
      });
    return () => {
      alive = false;
    };
  }, [mode]);

  if (plans.length <= 1) return null;

  return (
    <select
      aria-label={t("windows.viewer.quickSwitcher.ariaLabel")}
      title={t("windows.viewer.quickSwitcher.title")}
      value={value}
      onChange={(e) => {
        const picked = plans.find((p) => String(p.id) === e.target.value);
        if (picked) onSelect(picked);
      }}
      className="h-6 max-w-[190px] px-1.5 text-[11px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
    >
      <option value="">{t("windows.viewer.quickSwitcher.placeholder")}</option>
      {plans.map((p) => {
        const label =
          mode === "blueprint"
            ? p.bp_name || p.product_name || `#${p.blueprint_type_id}`
            : p.product_name || p.bp_name || `#${p.id}`;
        return (
          <option key={p.id} value={String(p.id)}>
            #{p.id} {label}
          </option>
        );
      })}
    </select>
  );
};
