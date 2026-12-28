"""AI 只读工具：生产计划、采购汇总、精炼、合同、研究及统一聚合入口。"""

from __future__ import annotations

from typing import Any

from core.constants import PLAN_ACTIVE_STATUSES
from services.ai.tools.common import JITA_RID, ToolArgumentError, _names
from services.ai.tools.inventory_tools import (
    _h_analytics_appraise,
    _h_analytics_startable,
    _h_inventory_summary,
)
from services.ai.tools.market_tools import (
    _h_market_advice,
    _h_market_analyze,
    _h_market_history,
    _h_market_industry_chain,
    _h_market_price,
    _h_market_pulse_overview,
)
from services.ai.tools.proposal_tools import _h_plan_propose_build
from services.infra.database_manager import get_db


def _h_plan_list(args: dict[str, Any]) -> list[dict[str, Any]]:
    from services.industry import plan_service

    status = str(args.get("status") or "").strip()
    rows = plan_service.load_plans_for_wizard()
    out: list[dict[str, Any]] = []
    for row in rows:
        if status and str(row.get("status") or "") != status:
            continue
        out.append(
            {
                "id": int(row.get("id") or 0),
                "product_name": str(row.get("product_name") or ""),
                "runs": int(row.get("runs") or 0),
                "status": str(row.get("status") or ""),
                "profit": row.get("profit"),
                "margin": row.get("market_margin"),
                "personal_margin": row.get("personal_margin"),
                "isk_per_hour": row.get("iskph"),
                "activity": str(row.get("activity") or ""),
            }
        )
    return out


def _h_plan_metrics(args: dict[str, Any]) -> list[dict[str, Any]]:
    plan_id = int(args["plan_id"])
    from services.industry import plan_service

    for row in plan_service.load_plans_for_wizard():
        if int(row.get("id") or 0) == plan_id:
            return [dict(row)]
    return []


def _h_plan_readiness(args: dict[str, Any]) -> list[dict[str, Any]]:
    """逐计划检查开工就绪状态（材料缺口、子计划依赖、阻塞原因）。"""
    from services.industry import plan_service, plan_start_check, plan_start_gate

    target_id = args.get("plan_id")
    plans = plan_service.load_plans_for_wizard()
    out: list[dict[str, Any]] = []
    for plan in plans:
        pid = int(plan.get("id") or 0)
        if target_id is not None and pid != int(target_id):
            continue
        status = str(plan.get("status") or "")
        if target_id is None and status not in PLAN_ACTIVE_STATUSES:
            continue
        mat_hid = plan.get("mat_hangar_id")
        try:
            shortfalls = plan_start_gate.check_materials(plan, mat_hid, all_plans=plans)
        except Exception:
            shortfalls = []
        short_items = [m for m in shortfalls if int(m.get("short") or 0) > 0]
        block = plan_start_check.plan_start_block(
            plan,
            mat_hid,
            plans,
            shortfall_count=len(short_items),
        )
        out.append(
            {
                "plan_id": pid,
                "product_name": str(plan.get("product_name") or ""),
                "status": status,
                "ready": block is None,
                "block_code": block[0] if block else None,
                "block_reason": block[1] if block else None,
                "shortfall_count": len(short_items),
                "shortfalls": [
                    {
                        "type_id": int(m.get("type_id") or 0),
                        "name": str(m.get("name") or ""),
                        "need": int(m.get("need") or 0),
                        "have": int(m.get("have") or 0),
                        "short": int(m.get("short") or 0),
                    }
                    for m in short_items[:12]
                ],
            }
        )
    return out


def _h_plan_gantt(args: dict[str, Any]) -> dict[str, Any]:
    """生成生产排期甘特图摘要（各计划起止时间、瓶颈时长与角色产线分布）。"""
    from services.industry import plan_gantt, plan_service

    plans = plan_service.load_plans_for_wizard()
    active = [p for p in plans if str(p.get("status") or "") in PLAN_ACTIVE_STATUSES]
    rows = plan_gantt.build_rows(active)
    total_hours = plan_gantt.max_hours(rows) if rows else 0
    return {
        "total_plans": len(rows),
        "max_hours": total_hours,
        "rows": rows[:60],
    }


def _h_procurement_aggregate(args: dict[str, Any]) -> dict[str, Any]:
    """汇总全部活跃生产计划的待采购清单（已扣减机库现有库存）。"""
    from services.industry import plan_aggregator, plan_service

    hangar_id = args.get("hangar_id")
    region_id = int(args.get("region_id") or JITA_RID)
    price_type = str(args.get("price_type") or "sell")
    plans = [p for p in plan_service.load_plans_for_wizard() if str(p.get("status") or "") in PLAN_ACTIVE_STATUSES]
    if not plans:
        return {"items": [], "total_need_isk": 0.0, "total_short_isk": 0.0, "plan_count": 0}
    with get_db().connect("bp", "ref", "mkt", "user") as conn:
        items, total_need, total_short = plan_aggregator.aggregate_procurement(
            conn,
            plans,
            hangar_id=int(hangar_id) if hangar_id is not None else None,
            region_id=region_id,
            price_type=price_type,
        )
    return {
        "plan_count": len(plans),
        "total_need_isk": round(float(total_need), 2),
        "total_short_isk": round(float(total_short), 2),
        "items": items[:120],
    }


def _h_refining_eval(args: dict[str, Any]) -> dict[str, Any]:
    """化矿/精炼评估：比较「直接卖原矿/装备」与「化矿后卖矿物」的收益差。"""
    from services.industry.refining_service import RefiningService

    type_id = int(args["type_id"])
    quantity = max(1, int(args.get("quantity") or 1))
    yield_override = args.get("yield_pct")
    svc = RefiningService(get_db())
    res = svc.calc_value(
        type_id,
        quantity,
        yield_override=(float(yield_override) / 100.0) if yield_override is not None else None,
    )
    res["type_id"] = type_id
    res["name"] = _names([type_id]).get(type_id, str(type_id))
    return res


def _h_contract_list(args: dict[str, Any]) -> list[dict[str, Any]]:
    """查询本机缓存的公开合同（交换 / 拍卖 / 快递）。"""
    from services.market import contract_service

    region_id = int(args.get("region_id") or JITA_RID)
    ctype = str(args.get("contract_type") or "item_exchange")
    limit = max(1, min(60, int(args.get("limit") or 20)))
    if ctype == "courier":
        rows = contract_service.load_courier_contracts(region_id, limit=limit)
    elif ctype == "auction":
        rows = contract_service.load_auction_contracts(region_id, limit=limit)
    else:
        rows = contract_service.load_exchange_contracts(region_id, limit=limit)
    return [dict(r) for r in (rows or [])[:limit]]


def _h_research_cost(args: dict[str, Any]) -> list[dict[str, Any]]:
    from services.industry.research_calculator import research_cost_for_item

    type_id = int(args["type_id"])
    with get_db().connect("bp") as conn:
        cost = research_cost_for_item(conn, type_id)
    return [{"type_id": type_id, "research_cost": cost}]


def _h_research_roi(args: dict[str, Any]) -> dict[str, Any]:
    """评估某张蓝图的科研/发明单次成本与数据核心构成。"""
    from services.industry import research_plans

    bp_id = int(args["blueprint_type_id"])
    info = research_plans.research_cost_per_run(get_db(), bp_id)
    if not info:
        return {"blueprint_type_id": bp_id, "available": False, "note": "未找到该蓝图的科研/发明配方"}
    return {"blueprint_type_id": bp_id, "available": True, **dict(info)}


def _h_inventory_appraise(args: dict[str, Any]) -> dict[str, Any] | list[dict[str, Any]]:
    if bool(args.get("group_by_hangar")):
        return _h_inventory_summary(args)
    return _h_analytics_appraise(args)


def _h_analytics_startable_or_propose(args: dict[str, Any]) -> list[dict[str, Any]] | dict[str, Any]:
    if bool(args.get("as_proposal")):
        return _h_plan_propose_build(args)
    return _h_analytics_startable(args)


def _h_market_snapshot(args: dict[str, Any]) -> dict[str, Any]:
    type_id = int(args["type_id"])
    region_id = int(args.get("region_id") or JITA_RID)
    days = int(args.get("days") or 30)
    raw_include = args.get("include")
    include = list(raw_include) if raw_include else ["price", "analyze"]
    out: dict[str, Any] = {
        "type_id": type_id,
        "region_id": region_id,
        "name": _names([type_id]).get(type_id, str(type_id)),
    }
    if "price" in include:
        price_rows = _h_market_price({"type_id": type_id, "region_id": region_id})
        out["price"] = price_rows[0] if price_rows else None
    if "history" in include:
        out["history"] = _h_market_history({"type_id": type_id, "region_id": region_id, "days": days})
    if "advice" in include:
        out["advice"] = _h_market_advice({"type_id": type_id, "region_id": region_id})
    if "analyze" in include:
        out["analyze"] = _h_market_analyze({"type_id": type_id, "region_id": region_id, "days": max(3, min(90, days))})
    return out


def _h_market_pulse(args: dict[str, Any]) -> dict[str, Any]:
    if args.get("chain_key"):
        return _h_market_industry_chain(args)
    return _h_market_pulse_overview(args)


def _h_research_eval(args: dict[str, Any]) -> dict[str, Any]:
    type_id = args.get("type_id")
    bp_id = args.get("blueprint_type_id")
    if type_id is None and bp_id is None:
        raise ToolArgumentError("缺少必填参数：type_id 或 blueprint_type_id 至少传一个")
    out: dict[str, Any] = {}
    if type_id is not None:
        rows = _h_research_cost({"type_id": int(type_id)})
        out["cost"] = rows[0] if rows else None
    if bp_id is not None:
        out["roi"] = _h_research_roi({"blueprint_type_id": int(bp_id)})
    return out


def _h_plan_list_unified(args: dict[str, Any]) -> list[dict[str, Any]]:
    if bool(args.get("include_readiness")):
        return _h_plan_readiness(args)
    if args.get("plan_id") is not None:
        return _h_plan_metrics(args)
    return _h_plan_list(args)


def _h_plan_simulate(args: dict[str, Any]) -> dict[str, Any]:
    """不落库试算一条生产计划的成本、利润、利润率、ISK/h 与耗时。"""
    from services.industry import plan_service

    type_id = int(args["type_id"])
    runs = max(1, min(10000, int(args.get("runs") or 1)))
    parallels = max(1, min(50, int(args.get("parallels") or 1)))
    me = max(0, min(10, int(args.get("me") or 0)))
    te = max(0, min(20, int(args.get("te") or 0)))
    mat_hub = str(args.get("mat_hub") or "Jita")
    sell_hub = str(args.get("sell_hub") or "Jita")
    mat_price_type = str(args.get("mat_price_type") or "buy")
    prod_price_type = str(args.get("prod_price_type") or "sell")
    name = _names([type_id]).get(type_id, str(type_id))

    plan_input: dict[str, Any] = {
        "type_id": type_id,
        "product_name": name,
        "runs": runs,
        "parallels": parallels,
        "me": me,
        "te": te,
        "mat_hub": mat_hub,
        "sell_hub": sell_hub,
        "char_name": str(args.get("char_name") or ""),
    }
    if args.get("hangar_id") is not None:
        hid = int(args["hangar_id"])
        plan_input["mat_hangar_id"] = hid
        plan_input["deposit_hangar_id"] = hid
    metrics = plan_service.calculate_plan_metrics(
        plan_input,
        char_name=str(args.get("char_name") or ""),
        mat_price_type=mat_price_type,
        prod_price_type=prod_price_type,
    )
    return {
        "type_id": type_id,
        "name": name,
        "runs": runs,
        "parallels": parallels,
        "me": me,
        "te": te,
        "mat_hub": mat_hub,
        "sell_hub": sell_hub,
        "metrics": metrics,
    }


def _h_estimate_analyze(args: dict[str, Any]) -> dict[str, Any]:
    """批量估价与汇总（复用 item_valuation_service.evaluate_estimate_batch）。"""
    from services.market.item_valuation_service import evaluate_estimate_batch

    raw_items = list(args.get("items") or [])
    if not raw_items:
        raise ToolArgumentError("items 不能为空")
    hub = str(args.get("hub") or "Jita")
    price_type = str(args.get("price_type") or "sell")
    raw_discount = args.get("discount")
    discount = float(raw_discount) if raw_discount is not None else 1.0
    normalized = [
        {"type_id": int(it.get("type_id") or 0), "quantity": float(it.get("quantity") or 1)}
        for it in raw_items
        if isinstance(it, dict) and int(it.get("type_id") or 0) > 0
    ]
    if not normalized:
        raise ToolArgumentError("items 中没有有效的 type_id")
    res = evaluate_estimate_batch(normalized, hub=hub, discount=discount, price_type=price_type)
    name_map = _names([int(it["type_id"]) for it in normalized])
    for row in res.get("items") or []:
        row["name"] = name_map.get(int(row.get("type_id") or 0), str(row.get("type_id") or ""))
    return res


def _h_contract_inspect(args: dict[str, Any]) -> dict[str, Any]:
    """查看单份公开合同的详情与包含物品估值对比。"""
    from services.market import contract_service

    contract_id = int(args["contract_id"])
    region_id = int(args.get("region_id") or JITA_RID)
    with get_db().connect("mkt") as conn:
        header_row = conn.execute(
            "SELECT * FROM public_contracts WHERE contract_id = ? LIMIT 1",
            (contract_id,),
        ).fetchone()
    header = dict(header_row) if header_row is not None else {"contract_id": contract_id}
    items = contract_service.load_contract_items(contract_id)
    item_ids = [int(it.get("type_id") or 0) for it in items if int(it.get("type_id") or 0) > 0]
    pmap = contract_service.price_map_for(item_ids, region_id, price_type="sell") if item_ids else {}
    est_total = 0.0
    enriched_items: list[dict[str, Any]] = []
    for it in items[:80]:
        tid = int(it.get("type_id") or 0)
        qty = float(it.get("quantity") or 0)
        unit_p = float(pmap.get(tid) or 0.0)
        is_included = bool(it.get("is_included", True))
        if is_included:
            est_total += unit_p * qty
        enriched_items.append(
            {
                "type_id": tid,
                "name": str(it.get("zh_name") or it.get("en_name") or tid),
                "quantity": qty,
                "is_included": is_included,
                "unit_sell_price": unit_p,
                "line_value": round(unit_p * qty, 2),
            }
        )
    ask_price = float(header.get("price") or 0.0)
    return {
        "contract_id": contract_id,
        "contract": header,
        "region_id": region_id,
        "ask_price": ask_price,
        "estimated_items_value": round(est_total, 2),
        "discount_pct": round((1.0 - ask_price / est_total) * 100.0, 2) if est_total > 0 and ask_price > 0 else None,
        "item_count": len(items),
        "items": enriched_items,
    }


def _h_trade_batch_plan(args: dict[str, Any]) -> dict[str, Any]:
    """批量评估一组物品跨商贸枢纽的搬砖方案（价差、资金占用、总体积、建议跳数）。"""
    from services.ai.tools.common import TRADE_HUBS

    raw_ids = [int(tid) for tid in (args.get("type_ids") or []) if int(tid) > 0][:30]
    if not raw_ids:
        raise ToolArgumentError("type_ids 不能为空")
    from_hub = str(args.get("from_hub") or "Jita").strip()
    to_hub = str(args.get("to_hub") or "Amarr").strip()
    budget_isk = float(args.get("budget_isk") or 0.0)
    hub_id_by_name: dict[str, int] = {}
    for rid, label in TRADE_HUBS.items():
        low = label.lower()
        hub_id_by_name[low] = rid
        short = low.split("(", 1)[0].strip()
        if short:
            hub_id_by_name[short] = rid
        if "(" in low and ")" in low:
            region_part = low.split("(", 1)[1].rsplit(")", 1)[0].strip()
            if region_part:
                hub_id_by_name[region_part] = rid
    from_rid = hub_id_by_name.get(from_hub.lower(), JITA_RID)
    to_rid = hub_id_by_name.get(to_hub.lower(), 10000043)

    rows = get_db().query_by_ids(
        "mkt",
        "SELECT type_id, region_id, buy_price, sell_price, buy_volume, sell_volume"
        " FROM market_prices WHERE region_id IN (?, ?) AND type_id IN ({placeholders})"
        " ORDER BY fetch_time ASC",
        tuple(raw_ids),
        prefix_params=(from_rid, to_rid),
    )
    by_pair: dict[tuple[int, int], dict[str, float]] = {}
    for tid, rid, bp, sp, bv, sv in rows:
        by_pair[(int(tid), int(rid))] = {
            "buy_price": float(bp or 0.0),
            "sell_price": float(sp or 0.0),
            "buy_volume": float(bv or 0.0),
            "sell_volume": float(sv or 0.0),
        }
    name_map = _names(raw_ids)
    plan_items: list[dict[str, Any]] = []
    for tid in raw_ids:
        src = by_pair.get((tid, from_rid)) or {}
        dst = by_pair.get((tid, to_rid)) or {}
        pa = src.get("sell_price", 0.0)
        pb = dst.get("buy_price", 0.0) or dst.get("sell_price", 0.0)
        spread = pb - pa
        spread_pct = round((spread / pa) * 100.0, 2) if pa > 0 else None
        suggested_qty = int(budget_isk // (pa * len(raw_ids))) if (budget_isk > 0 and pa > 0) else 1
        suggested_qty = max(1, suggested_qty)
        plan_items.append(
            {
                "type_id": tid,
                "name": name_map.get(tid, str(tid)),
                "from_hub": from_hub,
                "to_hub": to_hub,
                "price_a": pa,
                "price_b": pb,
                "spread": round(spread, 2),
                "spread_pct": spread_pct,
                "qty": suggested_qty,
                "est_cost": round(pa * suggested_qty, 2),
                "est_profit": round(spread * suggested_qty, 2),
            }
        )
    plan_items.sort(key=lambda x: x["est_profit"], reverse=True)
    return {
        "from_hub": from_hub,
        "to_hub": to_hub,
        "budget_isk": budget_isk,
        "total_est_cost": round(sum(x["est_cost"] for x in plan_items), 2),
        "total_est_profit": round(sum(x["est_profit"] for x in plan_items), 2),
        "items": plan_items,
    }
