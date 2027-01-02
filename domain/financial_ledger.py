"""长期财务账本纯函数核算引擎：内部互转剔除、4 项费用归类、动态重放移动加权成本与防双重扣除。"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

_FACILITY_OPS_REF_TYPES = frozenset(
    {
        "office_rental_fee",
        "contract_brokers_fee",
        "contract_sales_tax",
        "contract_reward_deposited",
        "structure_gate_jump",
        "market_provider_tax",
    }
)

_OPERATING_CASHFLOW_REF_TYPES = frozenset(
    {
        "market_transaction",
        "brokers_fee",
        "transaction_tax",
        "industry_job_tax",
        "contract_price",
        "contract_price_payment_corp",
        "contract_reward",
        "contract_reward_refund",
        "contract_sales_tax",
        "contract_brokers_fee",
        "contract_reward_deposited",
        "office_rental_fee",
        "structure_gate_jump",
        "market_provider_tax",
    }
)

_EXCLUDED_CASHFLOW_REF_TYPES = frozenset(
    {
        "market_escrow",
        "contract_collateral",
        "contract_collateral_deposited",
        "contract_collateral_payout",
    }
)


def classify_journal_expense(ref_type: str) -> str:
    """将 ESI `wallet_journal.ref_type` 归一为 4 项独立经营费用分类或 `other`。"""
    rt = str(ref_type or "").strip().lower()
    if rt == "brokers_fee":
        return "broker_fee"
    if rt == "transaction_tax":
        return "sales_tax"
    if rt == "industry_job_tax":
        return "industry_tax"
    if rt in _FACILITY_OPS_REF_TYPES:
        return "facility_ops"
    return "other"


@dataclass
class _PoolState:
    qty: float = 0.0
    total_cost: float = 0.0
    total_job_tax: float = 0.0

    @property
    def avg_cost(self) -> float:
        return (self.total_cost / self.qty) if self.qty > 0 else 0.0

    @property
    def avg_job_tax(self) -> float:
        return (self.total_job_tax / self.qty) if self.qty > 0 else 0.0

    def add(self, qty: float, unit_cost: float, included_job_tax: float = 0.0) -> None:
        if qty <= 0:
            return
        self.qty += qty
        self.total_cost += qty * max(0.0, unit_cost)
        self.total_job_tax += max(0.0, included_job_tax)

    def consume(self, qty: float) -> tuple[float, float, float]:
        """按当前移动加权均价出库，返回 `(实际匹配量, 匹配成本, 匹配已资本化安装费)`。"""
        if qty <= 0 or self.qty <= 0:
            return 0.0, 0.0, 0.0
        matched = min(qty, self.qty)
        ratio = matched / self.qty
        cost = self.total_cost * ratio
        job_tax = self.total_job_tax * ratio
        self.qty -= matched
        self.total_cost -= cost
        self.total_job_tax -= job_tax
        if self.qty <= 1e-9:
            self.qty = 0.0
            self.total_cost = 0.0
            self.total_job_tax = 0.0
        return matched, cost, job_tax


def _matches_scope(
    row: Mapping[str, Any],
    scope_owner: tuple[str, int] | None,
) -> bool:
    if scope_owner is None:
        return True
    s_type, s_id = scope_owner
    return str(row.get("owner_type") or "") == s_type and int(row.get("owner_id") or 0) == int(s_id)


def _is_internal_tx(row: Mapping[str, Any], owned_entity_ids: set[int]) -> bool:
    if int(row.get("is_internal_transfer") or 0) == 1:
        return True
    client_id = int(row.get("client_id") or 0)
    return bool(client_id and client_id in owned_entity_ids)


def _is_internal_journal(row: Mapping[str, Any], owned_entity_ids: set[int]) -> bool:
    if int(row.get("is_internal_transfer") or 0) == 1:
        return True
    p1 = int(row.get("first_party_id") or 0)
    p2 = int(row.get("second_party_id") or 0)
    if str(row.get("ref_type") or "") == "corporation_account_withdrawal":
        return True
    return bool(p1 and p2 and p1 in owned_entity_ids and p2 in owned_entity_ids)


def compute_financial_ledger(
    *,
    transactions: Sequence[Mapping[str, Any]],
    journals: Sequence[Mapping[str, Any]],
    cost_lots: Sequence[Mapping[str, Any]],
    owned_entity_ids: set[int],
    market_ref_prices: Mapping[int, float] | None = None,
    fuel_block_type_ids: set[int] | None = None,
    type_names: Mapping[int, str] | None = None,
    scope_owner: tuple[str, int] | None = None,
    since_iso: str | None = None,
    exclude_internal: bool = True,
    fuel_blocks_as_expense: bool = False,
) -> dict[str, Any]:
    """按当前主体视角动态正序重放计算财务总览、日序列、4 项费用拆解与单品盈亏表。"""
    ref_prices = market_ref_prices or {}
    fuel_ids = fuel_block_type_ids or set()
    names = type_names or {}
    since = str(since_iso or "").strip()

    pools: dict[int, _PoolState] = defaultdict(_PoolState)
    daily_cashflow: dict[str, float] = defaultdict(float)
    daily_profit: dict[str, float] = defaultdict(float)
    daily_revenue: dict[str, float] = defaultdict(float)

    expense_totals = {
        "broker_fee": 0.0,
        "sales_tax": 0.0,
        "industry_tax": 0.0,
        "facility_ops": 0.0,
    }
    broker_fee_count = 0
    capitalized_job_tax_sold = 0.0
    total_revenue = 0.0
    total_matched_cogs = 0.0
    unmatched_sales_isk = 0.0
    unmatched_sales_qty = 0.0
    unmatched_estimated_cogs = 0.0
    operating_cashflow_total = 0.0

    item_stats: dict[int, dict[str, Any]] = {}

    def _item_bucket(tid: int) -> dict[str, Any]:
        b = item_stats.get(tid)
        if b is None:
            b = {
                "type_id": tid,
                "name": str(names.get(tid) or tid),
                "sold_qty": 0.0,
                "bought_qty": 0.0,
                "revenue": 0.0,
                "cogs": 0.0,
                "matched_qty": 0.0,
                "unmatched_qty": 0.0,
                "unmatched_revenue": 0.0,
                "estimated_cost": 0.0,
                "estimated_profit": 0.0,
                "realized_profit": 0.0,
                "cost_basis": "actual",
                "has_estimated": False,
                "is_industrial": False,
                "on_pool_qty": 0.0,
                "pool_avg_cost": 0.0,
            }
            item_stats[tid] = b
        return b

    # 1. 按时间正序重放所有事实事件（入库批次、工业扣料、市场卖出）
    # 在「全部合并」视角下，EVE ESI 会将同一笔军团市场成交同时写入角色与军团交易表
    # （相同正数 transaction_id），需按 transaction_id 去重（优先保留 corporation 侧）避免双倍入库/双倍营收。
    events: list[tuple[str, int, str, Mapping[str, Any]]] = []
    seen_merged_buy_lot: set[tuple[str, int, int]] = set()
    ordered_lots = (
        sorted(cost_lots, key=lambda r: 0 if str(r.get("owner_type") or "") == "corporation" else 1)
        if scope_owner is None
        else cost_lots
    )
    for lot in ordered_lots:
        if not _matches_scope(lot, scope_owner):
            continue
        if int(lot.get("is_ignored") or 0) == 1:
            continue
        src_kind_l = str(lot.get("source_kind") or "")
        if scope_owner is None and src_kind_l in ("market_buy", "single_item_contract"):
            ref_id = int(lot.get("source_ref_id") or 0)
            tid_l = int(lot.get("type_id") or 0)
            if ref_id > 0 and tid_l > 0:
                dedup_key = (src_kind_l, ref_id, tid_l)
                if dedup_key in seen_merged_buy_lot:
                    continue
                seen_merged_buy_lot.add(dedup_key)
        ts = str(lot.get("occurred_at") or "")
        qty = float(lot.get("quantity") or 0.0)
        # 同一时刻优先入库（0）→ 耗料/卖出（1）
        order_key = 0 if qty > 0 else 1
        events.append((ts, order_key, "lot", lot))

    seen_merged_sell_tx: set[tuple[int, int]] = set()
    ordered_txs = (
        sorted(transactions, key=lambda r: 0 if str(r.get("owner_type") or "") == "corporation" else 1)
        if scope_owner is None
        else transactions
    )
    for tx in ordered_txs:
        if not _matches_scope(tx, scope_owner):
            continue
        if int(tx.get("is_ignored") or 0) == 1:
            continue
        if exclude_internal and _is_internal_tx(tx, owned_entity_ids):
            continue
        if int(tx.get("is_buy") or 0) == 1:
            continue
        if scope_owner is None:
            tx_id = int(tx.get("transaction_id") or 0)
            tid_s = int(tx.get("type_id") or 0)
            owner_t = str(tx.get("owner_type") or "")
            if tx_id != 0 and tid_s > 0 and not (tx_id < 0 and owner_t == "manual"):
                if (tx_id, tid_s) in seen_merged_sell_tx:
                    continue
                seen_merged_sell_tx.add((tx_id, tid_s))
        ts = str(tx.get("date_iso") or "")
        events.append((ts, 2, "sell", tx))

    events.sort(key=lambda e: (e[0], e[1]))

    for ts, _ord, kind, row in events:
        day = ts[:10] if len(ts) >= 10 else ""
        in_window = (not since) or (ts >= since)

        if kind == "lot":
            tid = int(row.get("type_id") or 0)
            if tid <= 0:
                continue
            qty = float(row.get("quantity") or 0.0)
            raw_manual = row.get("manual_unit_cost")
            unit_cost = float(raw_manual) if raw_manual is not None else float(row.get("unit_cost") or 0.0)
            src_kind = str(row.get("source_kind") or "market_buy")
            inc_tax = float(row.get("included_job_tax") or 0.0)
            basis = str(row.get("cost_basis") or "actual")

            if qty > 0:
                if fuel_blocks_as_expense and tid in fuel_ids and src_kind == "market_buy":
                    if in_window:
                        expense_totals["facility_ops"] += qty * max(0.0, unit_cost)
                    continue
                pools[tid].add(qty, unit_cost, inc_tax)
                ib = _item_bucket(tid)
                if in_window:
                    ib["bought_qty"] += qty
                if src_kind in ("plan_completed", "local_plan_output", "esi_job_bom_backfill"):
                    ib["is_industrial"] = True
                if basis in ("bom_estimated", "estimated_market"):
                    ib["cost_basis"] = basis
            elif qty < 0:
                pools[tid].consume(abs(qty))
        else:
            tid = int(row.get("type_id") or 0)
            if tid <= 0:
                continue
            qty = float(row.get("quantity") or 0.0)
            price = float(row.get("unit_price") or 0.0)
            if qty <= 0:
                continue
            gross = qty * price
            matched_qty, matched_cost, matched_job_tax = pools[tid].consume(qty)
            unmatched_qty = max(0.0, qty - matched_qty)

            if not in_window:
                continue

            ib = _item_bucket(tid)
            ib["sold_qty"] += qty
            ib["revenue"] += gross
            total_revenue += gross
            if day:
                daily_revenue[day] += gross

            if matched_qty > 0:
                matched_rev = matched_qty * price
                realized = matched_rev - matched_cost
                total_matched_cogs += matched_cost
                capitalized_job_tax_sold += matched_job_tax
                ib["matched_qty"] += matched_qty
                ib["cogs"] += matched_cost
                ib["realized_profit"] += realized
                if day:
                    daily_profit[day] += realized

            if unmatched_qty > 0:
                unmatched_rev = unmatched_qty * price
                ref_px = float(ref_prices.get(tid) or 0.0)
                est_cost = unmatched_qty * ref_px
                unmatched_sales_isk += unmatched_rev
                unmatched_sales_qty += unmatched_qty
                unmatched_estimated_cogs += est_cost
                ib["unmatched_qty"] += unmatched_qty
                ib["unmatched_revenue"] += unmatched_rev
                ib["estimated_cost"] += est_cost
                ib["estimated_profit"] += unmatched_rev - est_cost
                ib["has_estimated"] = True
                if ib["cost_basis"] == "actual":
                    ib["cost_basis"] = "estimated_market"

    # 2. 统计时间窗内钱包流水费用与经营净现金流（剔除 market_escrow 波动）
    for j in journals:
        if not _matches_scope(j, scope_owner):
            continue
        if int(j.get("is_ignored") or 0) == 1:
            continue
        if exclude_internal and _is_internal_journal(j, owned_entity_ids):
            continue
        ts = str(j.get("date_iso") or "")
        if since and ts < since:
            continue
        day = ts[:10] if len(ts) >= 10 else ""
        ref_type = str(j.get("ref_type") or "").strip().lower()
        amt = float(j.get("amount") or 0.0)
        cat = str(j.get("expense_category") or classify_journal_expense(ref_type))

        if amt < 0 and cat in expense_totals:
            expense_totals[cat] += abs(amt)
            if cat == "broker_fee":
                broker_fee_count += 1

        if ref_type not in _EXCLUDED_CASHFLOW_REF_TYPES and (
            ref_type in _OPERATING_CASHFLOW_REF_TYPES or cat in expense_totals
        ):
            operating_cashflow_total += amt
            if day:
                daily_cashflow[day] += amt

    # 3. 防双重扣除：已通过成品 unit_cost 资本化扣除的工业安装费不再二次扣减
    uncapitalized_industry_tax = max(0.0, expense_totals["industry_tax"] - capitalized_job_tax_sold)
    deducted_expenses = (
        expense_totals["broker_fee"]
        + expense_totals["sales_tax"]
        + uncapitalized_industry_tax
        + expense_totals["facility_ops"]
    )
    gross_profit = total_revenue - unmatched_sales_isk - total_matched_cogs
    net_profit = gross_profit - deducted_expenses
    total_expenses = sum(expense_totals.values())
    broker_fee_ratio_pct = round((expense_totals["broker_fee"] / gross_profit) * 100.0, 2) if gross_profit > 0 else 0.0
    tax_and_fee_ratio_pct = (
        round(((expense_totals["broker_fee"] + expense_totals["sales_tax"]) / gross_profit) * 100.0, 2)
        if gross_profit > 0
        else 0.0
    )
    roi_pct = round((net_profit / total_matched_cogs) * 100.0, 2) if total_matched_cogs > 0 else 0.0

    # 4. 补齐池余额并输出单品明细与 Top 10
    all_items: list[dict[str, Any]] = []
    for tid, b in item_stats.items():
        if b["sold_qty"] <= 0 and b["bought_qty"] <= 0:
            continue
        p = pools.get(tid)
        b["on_pool_qty"] = round(p.qty, 2) if p else 0.0
        b["pool_avg_cost"] = round(p.avg_cost, 2) if p else 0.0
        b["roi_pct"] = round((b["realized_profit"] / b["cogs"]) * 100.0, 2) if b["cogs"] > 0 else 0.0
        for fk in (
            "revenue",
            "cogs",
            "unmatched_revenue",
            "estimated_cost",
            "estimated_profit",
            "realized_profit",
        ):
            b[fk] = round(float(b[fk]), 2)
        all_items.append(b)

    all_items.sort(key=lambda x: float(x["realized_profit"]), reverse=True)
    sold_items = [x for x in all_items if float(x["sold_qty"]) > 0]
    top_profit = [x for x in sold_items if float(x["realized_profit"]) > 0][:10]
    top_loss = sorted(
        [x for x in sold_items if float(x["realized_profit"]) < 0],
        key=lambda x: float(x["realized_profit"]),
    )[:10]

    days_sorted = sorted(set(daily_cashflow.keys()) | set(daily_profit.keys()) | set(daily_revenue.keys()))
    daily_series = [
        {
            "date": d,
            "operating_cashflow": round(daily_cashflow.get(d, 0.0), 2),
            "realized_profit": round(daily_profit.get(d, 0.0), 2),
            "revenue": round(daily_revenue.get(d, 0.0), 2),
        }
        for d in days_sorted
    ]

    return {
        "kpi": {
            "total_revenue": round(total_revenue, 2),
            "gross_profit": round(gross_profit, 2),
            "net_profit": round(net_profit, 2),
            "roi_pct": roi_pct,
            "operating_cashflow": round(operating_cashflow_total, 2),
            "total_expenses": round(total_expenses, 2),
            "deducted_expenses": round(deducted_expenses, 2),
            "capitalized_job_tax_deduped": round(min(expense_totals["industry_tax"], capitalized_job_tax_sold), 2),
            "broker_fee_count": broker_fee_count,
            "broker_fee_ratio_pct": broker_fee_ratio_pct,
            "tax_and_fee_ratio_pct": tax_and_fee_ratio_pct,
            "unmatched_sales_isk": round(unmatched_sales_isk, 2),
            "unmatched_sales_qty": round(unmatched_sales_qty, 2),
            "unmatched_estimated_profit": round(unmatched_sales_isk - unmatched_estimated_cogs, 2),
        },
        "expense_breakdown": {k: round(v, 2) for k, v in expense_totals.items()},
        "daily_series": daily_series,
        "top_profit": top_profit,
        "top_loss": top_loss,
        "items": all_items,
    }
