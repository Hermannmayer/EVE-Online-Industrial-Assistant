"""统一物品查价、成本拆解、单品制造估值与批量估价服务（零 Qt 依赖，纯 dict DTO）。"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from core.constants import TRADE_HUB_IDS
from core.container import get_container
from core.logger import log

__all__ = [
    "evaluate_estimate_batch",
    "evaluate_item_manufacturing",
    "evaluate_plan_cost_breakdown",
    "get_price_snapshot",
]


def _resolve_region_id(hub: str = "Jita", region_id: int | None = None) -> int:
    if region_id is not None and int(region_id) > 0:
        return int(region_id)
    return int(TRADE_HUB_IDS.get(hub, 10000002))


def _resolve_char_config(plan_or_name: dict | str | None, char_config: dict | None = None) -> dict:
    if char_config is not None:
        return char_config
    char_name = ""
    if isinstance(plan_or_name, dict):
        char_name = str(plan_or_name.get("char_name") or "").strip()
    elif isinstance(plan_or_name, str):
        char_name = plan_or_name.strip()
    if not char_name:
        return {}
    from services.esi.char_config_resolver import resolve_char_config

    return resolve_char_config(char_name=char_name) or {}


def get_price_snapshot(
    type_ids: Iterable[int],
    *,
    hub: str = "Jita",
    region_id: int | None = None,
    container: Any = None,
) -> dict[int, dict[str, Any]]:
    """批量查询指定枢纽/星域最新市场价格快照，返回 `{type_id: snapshot_dict}`。"""
    clean_ids = list(dict.fromkeys(int(t) for t in type_ids if int(t) > 0))
    if not clean_ids:
        return {}
    rid = _resolve_region_id(hub, region_id)
    c = container if container is not None else get_container()
    rows = c.db.query_by_ids(
        "mkt",
        "SELECT mp.type_id, mp.sell_price, mp.buy_price, mp.sell_volume, mp.buy_volume, mp.fetch_time "
        "FROM market_prices mp "
        "WHERE mp.region_id = ? AND mp.type_id IN ({placeholders}) "
        "AND mp.fetch_time IS ("
        "  SELECT MAX(fetch_time) FROM market_prices "
        "  WHERE type_id = mp.type_id AND region_id = mp.region_id"
        ")",
        clean_ids,
        prefix_params=(rid,),
    )
    out: dict[int, dict[str, Any]] = {}
    for row in rows:
        tid = int(row["type_id"])
        out[tid] = {
            "type_id": tid,
            "region_id": rid,
            "sell_price": float(row["sell_price"]) if row["sell_price"] is not None else None,
            "buy_price": float(row["buy_price"]) if row["buy_price"] is not None else None,
            "sell_volume": int(row["sell_volume"] or 0),
            "buy_volume": int(row["buy_volume"] or 0),
            "fetch_time": str(row["fetch_time"] or ""),
        }
    return out


def evaluate_plan_cost_breakdown(
    plan_data: dict,
    *,
    char_config: dict | None = None,
    price_type_mat: str | None = None,
    price_type_prod: str | None = None,
    mat_mult: float = 1.0,
    prod_mult: float = 1.0,
    sub_cost_map: dict[int, Any] | None = None,
    container: Any = None,
) -> dict[str, Any]:
    """统一计算生产计划成本明细与双口径利润/ISK·h 指标，返回纯 dict DTO。"""
    c = container if container is not None else get_container()
    runs = max(int(plan_data.get("runs", 1)), 1)
    parallels = max(int(plan_data.get("parallels", 1)), 1)
    total_mult = runs * parallels
    resolved_char = _resolve_char_config(plan_data, char_config)

    metrics = c.scoring_service().calculate_plan_metrics(
        plan_data,
        resolved_char,
        price_type_mat=price_type_mat,
        price_type_prod=price_type_prod,
        mat_mult=mat_mult,
        prod_mult=prod_mult,
    )
    resolved_sub_costs = sub_cost_map or {}
    market_margin = metrics.get("margin", 0) or 0
    if resolved_sub_costs:
        from services.market.scoring_service import ScoringService

        adj_mat, profit, margin, _ = ScoringService.adjust_mother_metrics(metrics, resolved_sub_costs, total_mult)
        material_cost = adj_mat
    else:
        material_cost = metrics.get("material_cost", 0)
        profit = metrics.get("profit", 0)
        margin = metrics.get("margin", 0)

    hours = metrics.get("calculated_time", 0) / 3600 if metrics.get("calculated_time") else 0
    isk_per_hour = profit / hours if hours > 0 else 0
    return {
        "metrics": metrics,
        "runs": runs,
        "parallels": parallels,
        "total_mult": total_mult,
        "market_margin": market_margin,
        "material_cost": material_cost,
        "profit": profit,
        "margin": margin,
        "score": metrics.get("score", 0) or 0,
        "hours": hours,
        "isk_per_hour": isk_per_hour,
        "daily_output": metrics.get("daily_output", 0),
        "status": metrics.get("status", ""),
    }


def evaluate_item_manufacturing(
    type_id: int,
    *,
    char_config: dict | None = None,
    hub: str = "Jita",
    price_type_mat: str = "sell",
    price_type_prod: str = "sell",
    mat_mult: float = 1.0,
    prod_mult: float = 1.0,
    hangar_id: int | None = None,
    container: Any = None,
) -> dict[str, Any]:
    """统一评估单件物品的市价快照与自制单位成本，返回纯 dict DTO。"""
    tid = int(type_id)
    c = container if container is not None else get_container()
    snapshot = get_price_snapshot([tid], hub=hub, container=c).get(tid, {})
    unit_make_cost: float | None = None
    try:
        costs = c.scoring_service().manufacturing_unit_costs(
            [tid],
            mat_hub=hub,
            price_type_mat=price_type_mat,
            mat_mult=mat_mult,
            hangar_id=hangar_id,
        )
        raw = costs.get(tid)
        if raw is not None:
            unit_make_cost = float(raw)
    except Exception:
        log.debug("计算单品自制成本失败 type_id=%s", tid, exc_info=True)
    return {
        "type_id": tid,
        "hub": hub,
        "price_type_mat": price_type_mat,
        "price_type_prod": price_type_prod,
        "mat_mult": mat_mult,
        "prod_mult": prod_mult,
        "market": snapshot,
        "unit_make_cost": unit_make_cost,
        "has_char_config": bool(_resolve_char_config(None, char_config)),
    }


def evaluate_estimate_batch(
    items: list[dict[str, Any]],
    *,
    hub: str = "Jita",
    discount: float = 1.0,
    price_type: str = "sell",
    container: Any = None,
) -> dict[str, Any]:
    """统一批量物品估价与汇总，返回 `{hub, price_type, discount, total, items}`。"""
    type_ids = [int(it.get("type_id") or 0) for it in items if int(it.get("type_id") or 0) > 0]
    snaps = get_price_snapshot(type_ids, hub=hub, container=container)
    price_key = "buy_price" if price_type == "buy" else "sell_price"
    mult = float(discount)
    rows: list[dict[str, Any]] = []
    total = 0.0
    for it in items:
        tid = int(it.get("type_id") or 0)
        qty = float(it.get("quantity") or 0)
        unit_price = float((snaps.get(tid) or {}).get(price_key) or 0.0)
        line_value = unit_price * qty * mult
        total += line_value
        rows.append(
            {
                "type_id": tid,
                "quantity": qty,
                "unit_price": unit_price,
                "discounted_unit_price": unit_price * mult,
                "line_value": line_value,
            }
        )
    return {
        "hub": hub,
        "price_type": price_type,
        "discount": mult,
        "total": total,
        "items": rows,
    }
