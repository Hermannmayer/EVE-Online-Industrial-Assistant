/** 财务经营总览仪表盘前端类型定义。 */

export interface FinancialOwnerOption {
  key: string;
  owner_type: "character" | "corporation";
  owner_id: number;
  label: string;
}

export interface FinancialSettings {
  fuel_blocks_as_expense: boolean;
  last_synced_at: string;
}

export interface FinancialKpi {
  total_revenue: number;
  gross_profit: number;
  net_profit: number;
  roi_pct: number;
  operating_cashflow: number;
  total_expenses: number;
  deducted_expenses: number;
  capitalized_job_tax_deduped: number;
  broker_fee_count: number;
  broker_fee_ratio_pct: number;
  tax_and_fee_ratio_pct: number;
  unmatched_sales_isk: number;
  unmatched_sales_qty: number;
  unmatched_estimated_profit: number;
}

export interface FinancialExpenseBreakdown {
  broker_fee: number;
  sales_tax: number;
  industry_tax: number;
  facility_ops: number;
}

export interface FinancialDailyPoint {
  date: string;
  operating_cashflow: number;
  realized_profit: number;
  revenue: number;
}

export interface FinancialItemRow {
  type_id: number;
  name: string;
  sold_qty: number;
  bought_qty: number;
  revenue: number;
  cogs: number;
  matched_qty: number;
  unmatched_qty: number;
  unmatched_revenue: number;
  estimated_cost: number;
  estimated_profit: number;
  realized_profit: number;
  roi_pct: number;
  cost_basis: "actual" | "estimated_market" | "bom_estimated" | string;
  has_estimated: boolean;
  is_industrial: boolean;
  on_pool_qty: number;
  pool_avg_cost: number;
}

export interface FinancialOverviewResp {
  ok: boolean;
  owner: string;
  range_key: string;
  exclude_internal: boolean;
  esi_configured?: boolean;
  owners: FinancialOwnerOption[];
  settings: FinancialSettings;
  kpi: FinancialKpi;
  expense_breakdown: FinancialExpenseBreakdown;
  daily_series: FinancialDailyPoint[];
  top_profit: FinancialItemRow[];
  top_loss: FinancialItemRow[];
}

export interface FinancialItemsResp {
  ok: boolean;
  items: FinancialItemRow[];
  total: number;
}

export interface FinancialLotRecord {
  id: number;
  owner_type: string;
  owner_id: number;
  type_id: number;
  quantity: number;
  unit_cost: number;
  manual_unit_cost: number | null;
  source_kind: string;
  source_ref_id: number;
  included_job_tax: number;
  cost_basis: string;
  is_ignored: number;
  occurred_at: string;
}

export interface FinancialSellRecord {
  transaction_id: number;
  owner_type: string;
  owner_id: number;
  date_iso: string;
  quantity: number;
  unit_price: number;
  is_ignored: number;
}

export interface FinancialItemLotsResp {
  ok: boolean;
  type_id: number;
  market_ref_price: number;
  lots: FinancialLotRecord[];
  sells: FinancialSellRecord[];
}
