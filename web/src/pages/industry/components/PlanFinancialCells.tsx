/** 计划表财务列渲染：成本、自制成本/件、利润、市场利润率、个人利润率。 */

import type { ReactNode } from "react";
import { fmtIsk } from "../../../lib/api";
import i18n from "../../../i18n";
import { getMarginTierMeta } from "../helpers";
import type { ExtendedPlanRow, TableMode } from "../types";

export interface FinancialCellResult {
  content: ReactNode;
  cellTitle?: string;
}

export function renderCostCell(p: ExtendedPlanRow, tableMode: TableMode): FinancialCellResult {
  const actKey = String(p.activity ?? "");
  const isSciRow =
    actKey === "invention" ||
    actKey === "copying" ||
    actKey === "researching_material_efficiency" ||
    actKey === "researching_time_efficiency";
  const costVal = isSciRow
    ? Number(p.total_cost ?? p.material_cost ?? 0)
    : Number(p.material_cost ?? 0);
  const cellTitle = isSciRow
    ? i18n.t("industry.finance.totalCostTip", {
        value: costVal.toLocaleString("zh-CN", { maximumFractionDigits: 0 }),
      })
    : `${costVal.toLocaleString("zh-CN", { maximumFractionDigits: 0 })} ISK`;
  const content =
    tableMode === "compact"
      ? fmtIsk(costVal, 1)
      : costVal.toLocaleString("zh-CN", { maximumFractionDigits: 0 });
  return { content, cellTitle };
}

export function renderMakeCostCell(p: ExtendedPlanRow): FinancialCellResult {
  const actKey = String(p.activity ?? "");
  const isSciRow =
    actKey === "invention" ||
    actKey === "copying" ||
    actKey === "researching_material_efficiency" ||
    actKey === "researching_time_efficiency";
  if (isSciRow) {
    const unitVal = p.unit_research_cost ?? p.make_cost;
    const suffix =
      actKey === "researching_material_efficiency" ||
      actKey === "researching_time_efficiency"
        ? i18n.t("industry.finance.perLevel")
        : i18n.t("industry.finance.perRun");
    if (unitVal === null || unitVal === undefined || Number(unitVal) <= 0) {
      return { content: <span className="text-[var(--text-secondary)]">—</span> };
    }
    const tip =
      actKey === "invention"
        ? i18n.t("industry.finance.inventionFeeTip", {
            runs: Number(p.expected_runs ?? 0).toFixed(1),
            rate: (Number(p.success_rate ?? 0) * 100).toFixed(1),
          })
        : actKey === "copying"
        ? i18n.t("industry.finance.copyFeeTip")
        : i18n.t("industry.finance.researchFeeTip");
    return {
      cellTitle: tip,
      content: (
        <span className="text-[var(--accent-cyan)]">
          {Number(unitVal).toLocaleString("zh-CN", { maximumFractionDigits: 0 })}
          <span className="text-[10px] text-[var(--text-secondary)] ml-0.5">{suffix}</span>
        </span>
      ),
    };
  }
  return {
    content:
      p.make_cost === null || p.make_cost === undefined
        ? "—"
        : Number(p.make_cost).toLocaleString("zh-CN", {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2,
          }),
  };
}

export function renderProfitCell(p: ExtendedPlanRow, tableMode: TableMode, indent: number): FinancialCellResult {
  const actKey = String(p.activity ?? "");
  const isCostOnly =
    Boolean(p.is_cost_only) ||
    actKey === "copying" ||
    actKey === "researching_material_efficiency" ||
    actKey === "researching_time_efficiency";
  if (isCostOnly) {
    return {
      cellTitle: i18n.t("industry.finance.costOnlyTip"),
      content: <span className="text-[var(--text-secondary)]">—</span>,
    };
  }
  if (actKey === "invention" && !p.downstream_available) {
    return {
      cellTitle: i18n.t("industry.finance.noDownstreamPriceTip"),
      content: <span className="text-[var(--text-secondary)]">—</span>,
    };
  }
  let cellTitle: string | undefined;
  if (actKey === "invention") {
    cellTitle = i18n.t("industry.finance.inventionProfitTip", {
      name: p.downstream_product_name || i18n.t("industry.finance.t2Product"),
      me: p.output_me ?? 2,
      te: p.output_te ?? 4,
    });
  }
  if (indent > 0 && (p.sub_sell_short || (p.sub_savings !== undefined && p.sub_savings !== null))) {
    if (p.sub_sell_short) {
      cellTitle =
        p.sub_savings !== null && p.sub_savings !== undefined
          ? i18n.t("industry.finance.sellShortTipSavings", {
              value: Math.round(Number(p.sub_savings)).toLocaleString("zh-CN"),
            })
          : i18n.t("industry.finance.sellShortTip");
      return {
        cellTitle,
        content: (
          <span className="inline-flex items-center px-1.5 py-0.5 rounded-[2px] border text-[10px] leading-none bg-[var(--accent-yellow)]/15 text-[var(--accent-yellow)] border-[var(--accent-yellow)]/50">
            {i18n.t("industry.finance.sellShortBadge")}
          </span>
        ),
      };
    }
    const sv = Number(p.sub_savings);
    const outStr =
      p.sub_outsource_total != null
        ? i18n.t("industry.finance.savingsOutsource", {
            outsource: fmtIsk(Number(p.sub_outsource_total), 1),
            make: fmtIsk(Number(p.material_cost ?? 0), 1),
          })
        : i18n.t("industry.finance.savingsBasis");
    cellTitle = i18n.t("industry.finance.savingsTitle", {
      reason:
        p.sub_reason ||
        (sv >= 0
          ? i18n.t("industry.finance.cheaperThanOutsource")
          : i18n.t("industry.finance.costlierThanOutsource")),
      detail: outStr,
    });
    return {
      cellTitle,
      content: (
        <span className={sv >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}>
          {tableMode === "compact"
            ? sv >= 0
              ? i18n.t("industry.finance.save", { value: fmtIsk(sv, 1) })
              : i18n.t("industry.finance.extra", { value: fmtIsk(Math.abs(sv), 1) })
            : sv >= 0
            ? i18n.t("industry.finance.save", { value: Math.round(sv).toLocaleString("zh-CN") })
            : i18n.t("industry.finance.extra", { value: Math.round(sv).toLocaleString("zh-CN") })}
        </span>
      ),
    };
  }
  const pv = Number(p.profit ?? 0);
  const rawMkt = Number(p.market_margin ?? 0);
  const rawMar = Number(p.margin ?? 0);
  const mv = rawMkt !== 0 ? rawMkt : rawMar;
  const tier = getMarginTierMeta(mv);
  cellTitle = `${pv.toLocaleString("zh-CN", { maximumFractionDigits: 0 })} ISK (${mv.toFixed(1)}%)`;
  const content =
    tableMode === "compact" ? (
      <span className="inline-flex items-center gap-1.5 justify-end tabular-nums">
        <span className={pv > 0 ? "text-[var(--accent-green)]" : pv < 0 ? "text-[var(--accent-red)]" : ""}>
          {pv > 0 ? `+${fmtIsk(pv, 1)}` : pv < 0 ? `-${fmtIsk(Math.abs(pv), 1)}` : "0"}
        </span>
        <span className={`px-1.5 py-0.5 rounded-[2px] border text-[11px] leading-none min-w-[54px] text-center ${tier.cls}`}>
          {tier.prefix}{mv.toFixed(1)}%
        </span>
      </span>
    ) : (
      <span className={pv > 0 ? "text-[var(--accent-green)]" : pv < 0 ? "text-[var(--accent-red)]" : ""}>
        {pv.toLocaleString("zh-CN", { maximumFractionDigits: 0 })}
      </span>
    );
  return { content, cellTitle };
}

export function renderMarketMarginCell(p: ExtendedPlanRow): FinancialCellResult {
  const actKey = String(p.activity ?? "");
  const isCostOnly =
    Boolean(p.is_cost_only) ||
    actKey === "copying" ||
    actKey === "researching_material_efficiency" ||
    actKey === "researching_time_efficiency";
  if (isCostOnly || (actKey === "invention" && !p.downstream_available)) {
    return {
      cellTitle: isCostOnly
        ? i18n.t("industry.finance.costOnlyTip")
        : i18n.t("industry.finance.noDownstreamPriceTip"),
      content: <span className="text-[var(--text-secondary)]">—</span>,
    };
  }
  let cellTitle: string | undefined;
  if (actKey === "invention") {
    cellTitle = i18n.t("industry.finance.inventionMarketMarginTip");
  }
  const rawMkt = Number(p.market_margin ?? 0);
  const rawMar = Number(p.margin ?? 0);
  const mv = rawMkt !== 0 ? rawMkt : rawMar;
  const tier = getMarginTierMeta(mv);
  return {
    cellTitle,
    content: (
      <span className={`inline-block px-1.5 py-0.5 rounded-[2px] border text-[11px] leading-none min-w-[54px] text-center ${tier.cls}`}>
        {tier.prefix}{mv.toFixed(1)}%
      </span>
    ),
  };
}

export function renderPersonalMarginCell(p: ExtendedPlanRow): FinancialCellResult {
  const actKey = String(p.activity ?? "");
  const isCostOnly =
    Boolean(p.is_cost_only) ||
    actKey === "copying" ||
    actKey === "researching_material_efficiency" ||
    actKey === "researching_time_efficiency";
  if (isCostOnly || (actKey === "invention" && !p.downstream_available)) {
    return {
      cellTitle: isCostOnly
        ? i18n.t("industry.finance.costOnlyTip")
        : i18n.t("industry.finance.noDownstreamPriceTip"),
      content: <span className="text-[var(--text-secondary)]">—</span>,
    };
  }
  let cellTitle: string | undefined;
  if (actKey === "invention") {
    cellTitle = i18n.t("industry.finance.personalMarginTip", {
      rate: (Number(p.success_rate ?? 0) * 100).toFixed(1),
      runs: Number(p.expected_runs ?? 0).toFixed(1),
    });
  }
  const pv = Number(p.personal_margin ?? p.market_margin ?? p.margin ?? 0);
  return {
    cellTitle,
    content: (
      <span className={pv > 0 ? "text-[var(--accent-green)]" : pv < 0 ? "text-[var(--accent-red)]" : ""}>
        {pv.toFixed(1)}%
      </span>
    ),
  };
}
