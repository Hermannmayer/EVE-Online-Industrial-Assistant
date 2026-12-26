/**
 * 成本核算查看窗口（/window/cost-breakdown）。
 */

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { apiGet, fmtIsk, fmtNum } from "../../../lib/api";
import { ItemIcon } from "../../../components/ui/RhineIcon";
import { RhineButton } from "../../../components/ui/RhineControls";
import { StandaloneToolWindowShell, useCopyFeedback } from "../StandaloneToolWindowShell";
import { compareSortValues, parseIntParam, toCsvText } from "./helpers";
import { PlanQuickSwitcher } from "./PlanQuickSwitcher";
import { useTableSort } from "./useTableSort";

/* ============================================================================
 * 4. CostBreakdownWindow (/window/cost-breakdown?planId=&name=) — 原版双栏
 * ========================================================================== */
interface CostMaterialRow {
  type_id?: number;
  name?: string;
  base_qty?: number;
  reduction_pct?: number;
  total_qty?: number;
  unit_price?: number;
  make_cost?: number | null;
  subtotal?: number;
}

interface RawPenetrationMaterial {
  type_id: number;
  name: string;
  qty: number;
  buy_price: number;
  sell_price: number;
  buy_subtotal: number;
  sell_subtotal: number;
}

interface RawPenetrationDto {
  total_out_qty: number;
  mat_hub: string;
  raw_buy_cost: number;
  raw_sell_cost: number;
  total_cost_buy: number;
  profit_buy: number;
  margin_buy_pct: number;
  total_cost_sell: number;
  profit_sell: number;
  margin_sell_pct: number;
  materials: RawPenetrationMaterial[];
}

interface CostBreakdownDto {
  plan_id: number;
  product_name?: string;
  runs?: number;
  parallels?: number;
  total_mult?: number;
  material_cost?: number;
  total_cost?: number;
  job_cost?: number;
  install_cost?: number;
  research_cost?: number;
  market_fee?: number;
  broker_fee?: number;
  sales_tax?: number;
  revenue?: number;
  profit?: number;
  margin?: number;
  market_margin?: number;
  isk_per_hour?: number;
  hours?: number;
  score?: number;
  daily_output?: number;
  price_context?: {
    mat_hub?: string;
    price_type_mat?: string;
    price_type_prod?: string;
    mat_mult?: number;
    prod_mult?: number;
  };
  raw_penetration?: RawPenetrationDto | null;
  materials?: CostMaterialRow[];
  metrics?: Record<string, unknown>;
}

export const CostBreakdownWindow: React.FC = () => {
  const [sp, setSearchParams] = useSearchParams();
  const planId = parseIntParam(sp.get("planId"), 0);
  const nameParam = sp.get("name") || "";
  const toolKey = `cost-breakdown:${planId}`;
  const { copyNotice, copyText } = useCopyFeedback();

  const [data, setData] = useState<CostBreakdownDto | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [matPriceOverride, setMatPriceOverride] = useState<"" | "tiered" | "buy" | "sell">("");
  const [viewTab, setViewTab] = useState<"direct" | "raw">("direct");
  const { sortKey: rawSortKey, sortDir: rawSortDir, toggleSort: toggleRawSort, indicator: rawIndicator } =
    useTableSort<"name" | "qty" | "buy_price" | "sell_price" | "buy_subtotal" | "sell_subtotal">(
      "buy_subtotal",
      "desc"
    );

  const load = useCallback(async () => {
    if (!planId) return;
    setLoading(true);
    setError("");
    try {
      const qs = matPriceOverride ? `?price_type_mat=${matPriceOverride}` : "";
      const res = await apiGet<CostBreakdownDto>(`/api/industry/plans/${planId}/cost-breakdown${qs}`);
      setData(res);
    } catch (err) {
      setError(String(err));
      setData(null);
    } finally {
      setLoading(false);
    }
  }, [planId, matPriceOverride]);

  useEffect(() => {
    void load();
  }, [load]);

  const metrics = data?.metrics ?? {};
  const materials: CostMaterialRow[] = Array.isArray(data?.materials) ? data.materials : [];
  const jobCost = Number(data?.job_cost ?? metrics.job_cost ?? data?.install_cost ?? metrics.install_cost ?? 0);
  const brokerFee = Number(data?.broker_fee ?? metrics.broker_fee ?? 0);
  const salesTax = Number(data?.sales_tax ?? metrics.sales_tax ?? 0);
  const marketFee = Number(data?.market_fee ?? metrics.market_fee ?? brokerFee + salesTax);
  const researchCost = Number(data?.research_cost ?? 0);
  const revenue = Number(data?.revenue ?? metrics.revenue ?? metrics.sell_value ?? 0);
  const matCost = Number(data?.material_cost ?? metrics.material_cost ?? 0);
  const totalCost = Number(data?.total_cost ?? matCost + jobCost + marketFee + researchCost);
  const rawPen = data?.raw_penetration ?? null;
  const activePriceType = data?.price_context?.price_type_mat ?? (matPriceOverride || "sell");

  const sortedRawMaterials = useMemo(() => {
    const list = rawPen?.materials ?? [];
    return [...list].sort((a, b) => compareSortValues(a[rawSortKey], b[rawSortKey], rawSortDir));
  }, [rawPen, rawSortKey, rawSortDir]);

  const rawSaveVsDirect = rawPen ? matCost - rawPen.raw_buy_cost : 0;

  return (
    <StandaloneToolWindowShell
      toolKey={toolKey}
      title={`核算 — ${data?.product_name || nameParam || `#${planId}`}`}
      subtitle={`计划 #${planId} · 材料${activePriceType === "tiered" ? "智能分级" : activePriceType === "buy" ? "买单" : "卖单"}口径`}
      headerActions={
        <div className="flex items-center gap-1.5">
          <select
            aria-label="材料定价口径"
            title="切换材料定价口径（默认跟随顶栏设置）"
            value={matPriceOverride}
            onChange={(e) => setMatPriceOverride(e.target.value as "" | "tiered" | "buy" | "sell")}
            className="h-6 px-1.5 text-[11px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
          >
            <option value="">跟随顶栏({activePriceType === "tiered" ? "分级" : activePriceType === "buy" ? "买" : "卖"})</option>
            <option value="tiered">智能分级</option>
            <option value="buy">材料按买单</option>
            <option value="sell">材料按卖单(扫货)</option>
          </select>
          <PlanQuickSwitcher
            value={planId ? String(planId) : ""}
            mode="plan"
            onSelect={(p) =>
              setSearchParams({ planId: String(p.id), name: p.product_name || "" }, { replace: true })
            }
          />
        </div>
      }
      onRefresh={() => void load()}
      copyNotice={copyNotice}
      statusText={data ? `流程 ${fmtNum(data.runs)} · 并行 ${fmtNum(data.parallels)} · 总倍率 ${fmtNum(data.total_mult)} · 工时 ${Number(data.hours ?? 0).toFixed(2)}h` : undefined}
      footerActions={
        viewTab === "raw" && rawPen && sortedRawMaterials.length > 0 ? (
          <>
            <RhineButton
              size="compact"
              onClick={() => {
                const csv = toCsvText(
                  ["底层原料", "需求总量", "买单价", "卖单价", "买单小计", "卖单小计"],
                  sortedRawMaterials.map((m) => [m.name, m.qty, m.buy_price, m.sell_price, m.buy_subtotal, m.sell_subtotal])
                );
                void copyText(csv, `底料穿透 CSV (${sortedRawMaterials.length} 行)`);
              }}
            >
              复制 CSV
            </RhineButton>
            <RhineButton
              size="compact"
              variant="primary"
              onClick={() => {
                const txt = sortedRawMaterials.map((m) => `${m.name}\t${Math.ceil(m.qty)}`).join("\n");
                void copyText(txt, `底料 Multibuy (${sortedRawMaterials.length} 种)`);
              }}
            >
              一键复制底料 Multibuy
            </RhineButton>
          </>
        ) : undefined
      }
    >
      <div className="flex-1 min-h-0 flex p-3 gap-3 text-[12px]">
        {loading ? (
          <div className="flex-1 flex items-center justify-center text-[var(--text-secondary)]">正在核算成本明细...</div>
        ) : error ? (
          <div className="flex-1 flex items-center justify-center text-[var(--accent-red)]">{error}</div>
        ) : !data ? (
          <div className="flex-1 flex items-center justify-center text-[var(--text-secondary)]">暂无核算数据</div>
        ) : (
          <>
            {/* 左栏：直接材料明细表 / 递归底料穿透表 */}
            <div className="flex-1 min-w-0 flex flex-col border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)] overflow-hidden">
              <div className="px-2.5 py-1.5 bg-[var(--bg-surface-light)] border-b border-[var(--border)] text-[11px] font-semibold text-[var(--text-secondary)] flex items-center justify-between gap-2">
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    onClick={() => setViewTab("direct")}
                    className={`px-2 py-0.5 rounded-[2px] cursor-pointer ${
                      viewTab === "direct"
                        ? "bg-[var(--primary)] text-[var(--text-on-primary)]"
                        : "text-[var(--text-secondary)] hover:text-[var(--text-bright)]"
                    }`}
                  >
                    直接材料 ({materials.length})
                  </button>
                  {rawPen && (
                    <button
                      type="button"
                      onClick={() => setViewTab("raw")}
                      className={`px-2 py-0.5 rounded-[2px] cursor-pointer ${
                        viewTab === "raw"
                          ? "bg-[var(--primary)] text-[var(--text-on-primary)]"
                          : "text-[var(--text-secondary)] hover:text-[var(--text-bright)]"
                      }`}
                    >
                      递归底料穿透 · 买单 ({rawPen.materials.length})
                    </button>
                  )}
                </div>
                <span className="font-mono text-[10px]">双击单元格复制</span>
              </div>
              <div className="flex-1 min-h-0 overflow-auto">
                {viewTab === "raw" && rawPen ? (
                  <table className="w-full text-left border-collapse">
                    <thead className="sticky top-0 bg-[var(--bg-surface)] text-[11px] text-[var(--text-secondary)] border-b border-[var(--border)] select-none">
                      <tr>
                        <th className="px-2 py-1.5 cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleRawSort("name", "asc")}>
                          底层原料{rawIndicator("name")}
                        </th>
                        <th className="px-2 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleRawSort("qty")}>
                          需求总量{rawIndicator("qty")}
                        </th>
                        <th className="px-2 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleRawSort("buy_price")}>
                          买单价{rawIndicator("buy_price")}
                        </th>
                        <th className="px-2 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleRawSort("sell_price")}>
                          卖单价{rawIndicator("sell_price")}
                        </th>
                        <th className="px-2 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleRawSort("buy_subtotal")}>
                          买单小计{rawIndicator("buy_subtotal")}
                        </th>
                        <th className="px-2 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleRawSort("sell_subtotal")}>
                          卖单小计{rawIndicator("sell_subtotal")}
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[var(--border)]/40">
                      {sortedRawMaterials.map((m) => (
                        <tr key={m.type_id} className="hover:bg-[var(--row-hover-bg)]">
                          <td className="px-2 py-1.5 cursor-pointer" onDoubleClick={() => void copyText(m.name)}>
                            <div className="flex items-center gap-1.5 min-w-0">
                              <ItemIcon typeId={m.type_id} size={16} />
                              <span className="truncate text-[var(--text-bright)]">{m.name}</span>
                            </div>
                          </td>
                          <td className="px-2 py-1.5 text-right font-mono cursor-pointer" onDoubleClick={() => void copyText(String(m.qty))}>
                            {fmtNum(m.qty)}
                          </td>
                          <td className="px-2 py-1.5 text-right font-mono text-[var(--accent-green)] cursor-pointer" onDoubleClick={() => void copyText(String(m.buy_price))}>
                            {fmtIsk(m.buy_price, 2)}
                          </td>
                          <td className="px-2 py-1.5 text-right font-mono text-[var(--text-secondary)] cursor-pointer" onDoubleClick={() => void copyText(String(m.sell_price))}>
                            {fmtIsk(m.sell_price, 2)}
                          </td>
                          <td className="px-2 py-1.5 text-right font-mono cursor-pointer" onDoubleClick={() => void copyText(String(m.buy_subtotal))}>
                            {fmtIsk(m.buy_subtotal, 2)}
                          </td>
                          <td className="px-2 py-1.5 text-right font-mono text-[var(--text-secondary)] cursor-pointer" onDoubleClick={() => void copyText(String(m.sell_subtotal))}>
                            {fmtIsk(m.sell_subtotal, 2)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                ) : (
                  <table className="w-full text-left border-collapse">
                    <thead className="sticky top-0 bg-[var(--bg-surface)] text-[11px] text-[var(--text-secondary)] border-b border-[var(--border)]">
                      <tr>
                        <th className="px-2 py-1.5">材料</th>
                        <th className="px-2 py-1.5 text-right">基准</th>
                        <th className="px-2 py-1.5 text-right">降幅</th>
                        <th className="px-2 py-1.5 text-right">需求总量</th>
                        <th className="px-2 py-1.5 text-right">单价</th>
                        <th className="px-2 py-1.5 text-right">自制/件</th>
                        <th className="px-2 py-1.5 text-right">小计</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[var(--border)]/40">
                      {materials.map((m, i) => {
                        const nm = String(m.name ?? m.type_id ?? "—");
                        const tq = Number(m.total_qty ?? 0);
                        const up = Number(m.unit_price ?? 0);
                        const sub = Number(m.subtotal ?? 0);
                        return (
                          <tr key={m.type_id ?? i} className="hover:bg-[var(--row-hover-bg)]">
                            <td className="px-2 py-1.5 cursor-pointer" onDoubleClick={() => void copyText(nm)}>
                              <div className="flex items-center gap-1.5 min-w-0">
                                {m.type_id ? <ItemIcon typeId={m.type_id} size={16} /> : null}
                                <span className="truncate text-[var(--text-bright)]">{nm}</span>
                              </div>
                            </td>
                            <td
                              className="px-2 py-1.5 text-right font-mono text-[var(--text-secondary)] cursor-pointer"
                              onDoubleClick={() => void copyText(m.base_qty != null ? String(m.base_qty) : "")}
                            >
                              {m.base_qty != null ? fmtNum(m.base_qty) : "—"}
                            </td>
                            <td className="px-2 py-1.5 text-right font-mono text-[var(--accent-cyan)]">
                              {m.reduction_pct != null ? `-${Number(m.reduction_pct).toFixed(1)}%` : "—"}
                            </td>
                            <td
                              className="px-2 py-1.5 text-right font-mono cursor-pointer"
                              onDoubleClick={() => void copyText(String(tq))}
                            >
                              {fmtNum(tq)}
                            </td>
                            <td
                              className="px-2 py-1.5 text-right font-mono cursor-pointer"
                              onDoubleClick={() => void copyText(String(up))}
                            >
                              {fmtIsk(up, 2)}
                            </td>
                            <td
                              className="px-2 py-1.5 text-right font-mono text-[var(--text-secondary)] cursor-pointer"
                              onDoubleClick={() => void copyText(m.make_cost != null ? String(m.make_cost) : "")}
                            >
                              {m.make_cost != null ? fmtIsk(Number(m.make_cost), 2) : "—"}
                            </td>
                            <td
                              className="px-2 py-1.5 text-right font-mono cursor-pointer"
                              onDoubleClick={() => void copyText(String(sub))}
                            >
                              {fmtIsk(sub, 2)}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                )}
              </div>
            </div>

            {/* 右栏：作业费 / 市场费 / 汇总 / 底料穿透 四块卡片 */}
            <div className="w-68 shrink-0 flex flex-col gap-2.5 overflow-auto">
              <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-1.5">
                <div className="text-[11px] font-semibold text-[var(--primary)]">作业费</div>
                <div className="flex justify-between text-[11px]">
                  <span className="text-[var(--text-secondary)]">安装/作业费</span>
                  <span className="font-mono cursor-pointer" onDoubleClick={() => void copyText(String(jobCost))}>
                    {fmtIsk(jobCost, 2)}
                  </span>
                </div>
                {researchCost > 0 && (
                  <div className="flex justify-between text-[11px]">
                    <span className="text-[var(--text-secondary)]">蓝图/科研费</span>
                    <span className="font-mono">{fmtIsk(researchCost, 2)}</span>
                  </div>
                )}
                <div className="flex justify-between text-[11px]">
                  <span className="text-[var(--text-secondary)]">工时</span>
                  <span className="font-mono">{Number(data.hours ?? 0).toFixed(2)} h</span>
                </div>
                <div className="flex justify-between text-[11px]">
                  <span className="text-[var(--text-secondary)]">日产 / 评分</span>
                  <span className="font-mono">
                    {fmtNum(data.daily_output)} / {Number(data.score ?? 0).toFixed(2)}
                  </span>
                </div>
              </div>

              <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-1.5">
                <div className="text-[11px] font-semibold text-[var(--accent-yellow)]">市场费</div>
                <div className="flex justify-between text-[11px]">
                  <span className="text-[var(--text-secondary)]">经纪人费</span>
                  <span className="font-mono">{fmtIsk(brokerFee, 2)}</span>
                </div>
                <div className="flex justify-between text-[11px]">
                  <span className="text-[var(--text-secondary)]">销售税</span>
                  <span className="font-mono">{fmtIsk(salesTax, 2)}</span>
                </div>
                <div className="flex justify-between text-[11px] border-t border-[var(--border)]/50 pt-1">
                  <span className="text-[var(--text-secondary)]">市场费合计</span>
                  <span className="font-mono">{fmtIsk(marketFee, 2)}</span>
                </div>
              </div>

              <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-1.5">
                <div className="text-[11px] font-semibold text-[var(--accent-green)]">汇总</div>
                <div className="flex justify-between text-[11px]">
                  <span className="text-[var(--text-secondary)]">材料成本</span>
                  <span className="font-mono">{fmtIsk(matCost, 2)}</span>
                </div>
                <div className="flex justify-between text-[11px]">
                  <span className="text-[var(--text-secondary)]">总成本</span>
                  <span className="font-mono">{fmtIsk(totalCost, 2)}</span>
                </div>
                {revenue > 0 && (
                  <div className="flex justify-between text-[11px]">
                    <span className="text-[var(--text-secondary)]">预计产出</span>
                    <span className="font-mono">{fmtIsk(revenue, 2)}</span>
                  </div>
                )}
                <div className="flex justify-between text-[12px] font-semibold border-t border-[var(--border)]/50 pt-1.5">
                  <span className="text-[var(--text-secondary)]">预估利润</span>
                  <span
                    className={`font-mono cursor-pointer ${
                      (data.profit ?? 0) >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"
                    }`}
                    onDoubleClick={() => void copyText(String(data.profit ?? 0))}
                  >
                    {fmtIsk(data.profit, 2)}
                  </span>
                </div>
                <div className="flex justify-between text-[11px]">
                  <span className="text-[var(--text-secondary)]">利润率 / 市价</span>
                  <span className="font-mono text-[var(--accent-cyan)]">
                    {Number(data.margin ?? 0).toFixed(1)}% / {Number(data.market_margin ?? 0).toFixed(1)}%
                  </span>
                </div>
                <div className="flex justify-between text-[11px]">
                  <span className="text-[var(--text-secondary)]">ISK / 小时</span>
                  <span className="font-mono text-[var(--accent-yellow)]">{fmtIsk(data.isk_per_hour, 2)}</span>
                </div>
              </div>

              {rawPen && (
                <div className="p-3 bg-[var(--bg-surface)] border border-[var(--primary)]/50 rounded-[2px] space-y-1.5">
                  <div className="flex items-center justify-between">
                    <span className="text-[11px] font-semibold text-[var(--primary)]">底料买单穿透</span>
                    <button
                      type="button"
                      onClick={() => setViewTab("raw")}
                      className="text-[10px] text-[var(--accent-cyan)] hover:underline cursor-pointer"
                    >
                      查看明细
                    </button>
                  </div>
                  <div className="flex justify-between text-[11px]">
                    <span className="text-[var(--text-secondary)]">底料买单成本</span>
                    <span className="font-mono">{fmtIsk(rawPen.raw_buy_cost, 2)}</span>
                  </div>
                  <div className="flex justify-between text-[11px]">
                    <span className="text-[var(--text-secondary)]">穿透总成本</span>
                    <span className="font-mono">{fmtIsk(rawPen.total_cost_buy, 2)}</span>
                  </div>
                  <div className="flex justify-between text-[12px] font-semibold border-t border-[var(--border)]/50 pt-1">
                    <span className="text-[var(--text-secondary)]">穿透净利润</span>
                    <span
                      className={`font-mono ${
                        rawPen.profit_buy >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"
                      }`}
                    >
                      {fmtIsk(rawPen.profit_buy, 2)}
                    </span>
                  </div>
                  <div className="flex justify-between text-[11px]">
                    <span className="text-[var(--text-secondary)]">穿透利润率</span>
                    <span className="font-mono text-[var(--accent-cyan)]">{rawPen.margin_buy_pct.toFixed(1)}%</span>
                  </div>
                  <div className="flex justify-between text-[10px] text-[var(--text-secondary)]">
                    <span>较直接材料</span>
                    <span
                      className={`font-mono ${
                        rawSaveVsDirect >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"
                      }`}
                    >
                      {rawSaveVsDirect >= 0 ? `省 ${fmtIsk(rawSaveVsDirect, 2)}` : `贵 ${fmtIsk(-rawSaveVsDirect, 2)}`}
                    </span>
                  </div>
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </StandaloneToolWindowShell>
  );
};
