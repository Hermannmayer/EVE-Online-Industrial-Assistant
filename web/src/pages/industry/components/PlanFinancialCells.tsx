/** 计划表财务列渲染：成本、自制成本/件、利润、市场利润率、个人利润率。 */

import type { ReactNode } from "react";
import { fmtIsk } from "../../../lib/api";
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
    ? `投入总成本（含材料/解码器与系统安装费）: ${costVal.toLocaleString("zh-CN", { maximumFractionDigits: 0 })} ISK`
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
        ? "/级"
        : "/流";
    if (unitVal === null || unitVal === undefined || Number(unitVal) <= 0) {
      return { content: <span className="text-[var(--text-secondary)]">—</span> };
    }
    const tip =
      actKey === "invention"
        ? `单流程发明费（期望产出 ${Number(p.expected_runs ?? 0).toFixed(1)} 流程，成功率 ${(Number(p.success_rate ?? 0) * 100).toFixed(1)}%）`
        : actKey === "copying"
        ? "单流程拷贝费"
        : "单级研究费";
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
      cellTitle: "前置/升值成本作业，不直接产生市场销售收入",
      content: <span className="text-[var(--text-secondary)]">—</span>,
    };
  }
  if (actKey === "invention" && !p.downstream_available) {
    return {
      cellTitle: "未能获取下游 T2 成品市价",
      content: <span className="text-[var(--text-secondary)]">—</span>,
    };
  }
  let cellTitle: string | undefined;
  if (actKey === "invention") {
    cellTitle = `含本次发明分摊费的 T2 下游预期总毛利（${p.downstream_product_name || "T2 产物"}，ME${p.output_me ?? 2}/TE${p.output_te ?? 4}）`;
  }
  if (indent > 0 && (p.sub_sell_short || (p.sub_savings !== undefined && p.sub_savings !== null))) {
    if (p.sub_sell_short) {
      cellTitle =
        p.sub_savings !== null && p.sub_savings !== undefined
          ? `市场卖单挂量不足以全额购买，需自制（与卖单差价: ${Math.round(Number(p.sub_savings)).toLocaleString("zh-CN")} ISK）`
          : "市场卖单挂量不足或无挂单，需自制保证供应";
      return {
        cellTitle,
        content: (
          <span className="inline-flex items-center px-1.5 py-0.5 rounded-[2px] border text-[10px] leading-none bg-[var(--accent-yellow)]/15 text-[var(--accent-yellow)] border-[var(--accent-yellow)]/50">
            盘口缺货·自制
          </span>
        ),
      };
    }
    const sv = Number(p.sub_savings);
    const outStr =
      p.sub_outsource_total != null
        ? `不扣税外购价 ${fmtIsk(Number(p.sub_outsource_total), 1)} vs 自制成本 ${fmtIsk(Number(p.material_cost ?? 0), 1)}`
        : "自制省钱口径（不扣销售税）";
    cellTitle = `${p.sub_reason || (sv >= 0 ? "比外购省" : "比外购贵")}：${outStr}`;
    return {
      cellTitle,
      content: (
        <span className={sv >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}>
          {tableMode === "compact"
            ? sv >= 0
              ? `省 ${fmtIsk(sv, 1)}`
              : `贵 ${fmtIsk(Math.abs(sv), 1)}`
            : sv >= 0
            ? `省 ${Math.round(sv).toLocaleString("zh-CN")}`
            : `贵 ${Math.round(sv).toLocaleString("zh-CN")}`}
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
        ? "前置/升值成本作业，不直接产生市场销售收入"
        : "未能获取下游 T2 成品市价",
      content: <span className="text-[var(--text-secondary)]">—</span>,
    };
  }
  let cellTitle: string | undefined;
  if (actKey === "invention") {
    cellTitle = "含本次发明分摊费的下游 T2 预期每流程利润率%";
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
        ? "前置/升值成本作业，不直接产生市场销售收入"
        : "未能获取下游 T2 成品市价",
      content: <span className="text-[var(--text-secondary)]">—</span>,
    };
  }
  let cellTitle: string | undefined;
  if (actKey === "invention") {
    cellTitle = `下游预期利润率%（成功率 ${(Number(p.success_rate ?? 0) * 100).toFixed(1)}%，期望 ${Number(p.expected_runs ?? 0).toFixed(1)} 流程）`;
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
