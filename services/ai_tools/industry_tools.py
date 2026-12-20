"""AI 只读工具：生产计划、采购汇总、精炼、合同、研究及统一聚合入口。"""

from __future__ import annotations

from typing import Any

from core.constants import PLAN_ACTIVE_STATUSES
from services.ai_tools.common import JITA_RID, ToolArgumentError, _names
from services.ai_tools.inventory_tools import (
    _h_analytics_appraise,
    _h_analytics_startable,
    _h_inventory_summary,
)
from services.ai_tools.market_tools import (
    _h_market_advice,
    _h_market_analyze,
    _h_market_history,
    _h_market_industry_chain,
    _h_market_price,
    _h_market_pulse_overview,
)
from services.ai_tools.proposal_tools import _h_plan_propose_build
from services.database_manager import get_db


def _h_plan_list(args: dict[str, Any]) -> list[dict[str, Any]]:
    from services import plan_service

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
    from services import plan_service

    for row in plan_service.load_plans_for_wizard():
        if int(row.get("id") or 0) == plan_id:
            return [dict(row)]
    return []


def _h_plan_readiness(args: dict[str, Any]) -> list[dict[str, Any]]:
    """逐计划检查开工就绪状态（材料缺口、子计划依赖、阻塞原因）。"""
    from services import plan_service, plan_start_check, plan_start_gate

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
    from services import plan_gantt, plan_service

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
    from services import plan_aggregator, plan_service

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
    from services.refining_service import RefiningService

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
    from services import contract_service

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
    from services.research_calculator import research_cost_for_item

    type_id = int(args["type_id"])
    with get_db().connect("bp") as conn:
        cost = research_cost_for_item(conn, type_id)
    return [{"type_id": type_id, "research_cost": cost}]


def _h_research_roi(args: dict[str, Any]) -> dict[str, Any]:
    """评估某张蓝图的科研/发明单次成本与数据核心构成。"""
    from services import research_plans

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
