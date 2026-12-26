"""AI 只读工具：库存、蓝图、BOM、角色产能与估价分析。"""

from __future__ import annotations

import sqlite3
from typing import Any

from core.logger import log
from domain.ai_metrics import (
    AppraisalRow,
    appraise,
    competitiveness,
    score_investment,
)
from services.ai.tools.common import JITA_RID, _names
from services.infra.database_manager import get_db


def _h_inventory_summary(args: dict[str, Any]) -> list[dict[str, Any]]:
    from services.storage import inventory_manager

    hangar_id = args.get("hangar_id")
    targets = [h for h in inventory_manager.get_hangars() if hangar_id in (None, h["id"])]
    out: list[dict[str, Any]] = []
    for hangar in targets:
        total = inventory_manager.get_total_value(int(hangar["id"]), "sell")
        rows = inventory_manager.get_inventory_rows(int(hangar["id"]))
        result = appraise(_appraisal_rows(rows))
        out.append(
            {
                "hangar_id": int(hangar["id"]),
                "hangar_name": str(hangar.get("name") or ""),
                "market_total": total.get("market_total"),
                "unreliable_total": total.get("unreliable_total"),
                "unreliable_count": total.get("unreliable_count"),
                "item_count": result.item_count,
                "dead_money_share": round(result.dead_money_share, 4),
                "cost_inversion_count": result.cost_inversion_count,
                "by_category": [
                    {"category": c.category, "count": c.count, "total": c.total, "share": round(c.share, 4)}
                    for c in result.by_category
                ],
            }
        )
    return out


def _appraisal_rows(rows: list[dict[str, Any]]) -> list[AppraisalRow]:
    return [
        AppraisalRow(
            type_id=int(row["type_id"]),
            name=str(row.get("name") or ""),
            quantity=int(row.get("quantity") or 0),
            unit_price=row.get("unit_price"),
            reliable=row.get("reliable"),
            category=str(row.get("category") or "其他"),
            cost_price=row.get("cost_price"),
            day_volume=row.get("day_volume"),
            sell_volume=row.get("sell_volume"),
        )
        for row in rows
    ]


def _merge_appraisal_rows(rows: list[AppraisalRow]) -> list[AppraisalRow]:
    """跨机库盘点时按 type_id 合并同类物品（数量相加、成本按数量加权平均），避免同一物品被重复计数。"""
    grouped: dict[int, list[AppraisalRow]] = {}
    for row in rows:
        grouped.setdefault(row.type_id, []).append(row)
    merged: list[AppraisalRow] = []
    for tid, group in grouped.items():
        if len(group) == 1:
            merged.append(group[0])
            continue
        first = group[0]
        total_qty = sum(r.quantity for r in group)
        cost_num = 0.0
        cost_den = 0
        for r in group:
            if r.cost_price is not None and r.quantity > 0:
                cost_num += float(r.cost_price) * r.quantity
                cost_den += r.quantity
        merged.append(
            AppraisalRow(
                type_id=tid,
                name=first.name,
                quantity=total_qty,
                unit_price=first.unit_price,
                reliable=first.reliable,
                category=first.category,
                cost_price=(cost_num / cost_den) if cost_den > 0 else first.cost_price,
                day_volume=first.day_volume,
                sell_volume=first.sell_volume,
            )
        )
    return merged


def _h_inventory_stock(args: dict[str, Any]) -> list[dict[str, Any]]:
    from services.storage import inventory_manager

    hangar_id = int(args["hangar_id"])
    wanted = set(args.get("type_ids") or [])
    limit = int(args.get("limit") or 60)
    stock = inventory_manager.get_hangar_stock(hangar_id)
    names = _names(list(stock))
    items: list[dict[str, Any]] = [
        {"type_id": tid, "name": names.get(tid, str(tid)), "quantity": qty}
        for tid, qty in stock.items()
        if not wanted or tid in wanted
    ]
    items.sort(key=lambda item: (-int(item["quantity"]), int(item["type_id"])))
    return items[: max(1, min(200, limit))]


def _h_inventory_cost_map(args: dict[str, Any]) -> list[dict[str, Any]]:
    from services.storage import inventory_manager

    hangar_id = int(args["hangar_id"])
    costs = inventory_manager.get_hangar_cost_map(hangar_id)
    names = _names(list(costs))
    return [
        {"type_id": tid, "name": names.get(tid, str(tid)), "cost_price": cost} for tid, cost in sorted(costs.items())
    ]


def _h_blueprint_owned(args: dict[str, Any]) -> list[dict[str, Any]]:
    from services.storage import inventory_manager

    hangar_id = args.get("hangar_id")
    is_bpo = args.get("is_bpo")
    me_min = int(args.get("me_min") or 0)
    query = str(args.get("query") or "").strip().lower()
    offset = max(0, int(args.get("offset") or 0))
    limit = max(1, min(500, int(args.get("limit") or 100)))
    rows = inventory_manager.get_blueprints(int(hangar_id) if hangar_id is not None else None)
    out: list[dict[str, Any]] = []
    for row in rows:
        if is_bpo is not None and bool(row.get("is_bpo")) != bool(is_bpo):
            continue
        if int(row.get("me_level") or 0) < me_min:
            continue
        prod_name = str(row.get("product_name") or "")
        bp_name = str(row.get("blueprint_name") or "")
        display_name = prod_name or bp_name
        if query and query not in prod_name.lower() and query not in bp_name.lower():
            continue
        out.append(
            {
                "id": int(row.get("id") or 0),
                "blueprint_type_id": int(row.get("blueprint_type_id") or 0),
                "name": display_name,
                "hangar_id": int(row["hangar_id"]) if row.get("hangar_id") is not None else None,
                "is_bpo": bool(row.get("is_bpo")),
                "me_level": int(row.get("me_level") or 0),
                "te_level": int(row.get("te_level") or 0),
                "runs": int(row.get("runs") or 0),
            }
        )
    return out[offset : offset + limit]


def _h_blueprint_materials(args: dict[str, Any]) -> list[dict[str, Any]]:
    from services.storage.blueprint_reader import get_blueprint_materials

    blueprint_type_id = int(args["blueprint_type_id"])
    activity = str(args.get("activity") or "manufacturing")
    hangar_id = args.get("hangar_id")
    stock: dict[int, int] = {}
    if hangar_id is not None:
        from services.storage import inventory_manager

        stock = inventory_manager.get_hangar_stock(int(hangar_id))
    with get_db().connect("bp") as conn:
        rows = get_blueprint_materials(conn, blueprint_type_id, activity)
    names = _names([int(row[0]) for row in rows])
    out: list[dict[str, Any]] = []
    for tid, qty, waste in rows:
        tid_i, qty_i = int(tid), int(qty)
        entry: dict[str, Any] = {
            "type_id": tid_i,
            "name": names.get(tid_i, str(tid_i)),
            "quantity": qty_i,
            "waste": int(waste or 0),
        }
        if hangar_id is not None:
            have = int(stock.get(tid_i) or 0)
            entry["in_stock"] = have
            entry["short"] = max(0, qty_i - have)
        out.append(entry)
    return out


def _h_bom_expand(args: dict[str, Any]) -> dict[str, Any]:
    from services.industry.bom_expander import expand_bom

    hangar_id = args.get("hangar_id")
    stock: dict[int, int] = {}
    if hangar_id is not None:
        from services.storage import inventory_manager

        stock = inventory_manager.get_hangar_stock(int(hangar_id))
    result = expand_bom(
        type_id=int(args["type_id"]),
        quantity=int(args.get("quantity") or 1),
        bp_me=int(args.get("bp_me") or 0),
    )
    tree = result.get("tree")
    root_name = str(result.get("name") or (getattr(tree, "name", "") if tree is not None else "") or "")
    raw_items: list[dict[str, Any]] = []
    for item in (result.get("raw_materials") or [])[:120]:
        tid = int(item.get("type_id") or 0)
        qty = item.get("total_qty") if item.get("total_qty") is not None else item.get("quantity")
        entry: dict[str, Any] = {
            "type_id": tid,
            "name": str(item.get("name") or ""),
            "quantity": qty,
            "subtotal": item.get("subtotal"),
        }
        if hangar_id is not None:
            need = int(round(float(qty or 0)))
            have = int(stock.get(tid) or 0)
            entry["in_stock"] = have
            entry["short"] = max(0, need - have)
        raw_items.append(entry)
    return {
        "type_id": int(result.get("type_id") or args["type_id"]),
        "name": root_name,
        "full_cost": result.get("full_cost"),
        "raw_materials": raw_items,
    }


def _h_analytics_appraise(args: dict[str, Any]) -> dict[str, Any]:
    from services.storage import inventory_manager

    hangar_id = args.get("hangar_id")
    targets = [h for h in inventory_manager.get_hangars() if hangar_id in (None, h["id"])]
    merged: list[AppraisalRow] = []
    for hangar in targets:
        merged.extend(_appraisal_rows(inventory_manager.get_inventory_rows(int(hangar["id"]))))
    if len(targets) > 1:
        merged = _merge_appraisal_rows(merged)
    result = appraise(merged)
    return {
        "market_total": result.market_total,
        "unreliable_total": result.unreliable_total,
        "unreliable_count": result.unreliable_count,
        "item_count": result.item_count,
        "dead_money_share": round(result.dead_money_share, 4),
        "dead_money_total": result.dead_money_total,
        "cost_inversion_count": result.cost_inversion_count,
        "summary": result.summary_pairs(),
        "by_category": [
            {"category": c.category, "count": c.count, "total": c.total, "share": round(c.share, 4)}
            for c in result.by_category
        ],
    }


def _h_analytics_startable(args: dict[str, Any]) -> list[dict[str, Any]]:
    from services.industry.bom_expander import reverse_lookup
    from services.storage import inventory_manager

    hangar_id = int(args["hangar_id"])
    limit = max(1, min(200, int(args.get("limit") or 60)))
    only_startable = bool(args.get("only_startable"))
    query = str(args.get("query") or "").strip().lower()
    stock = inventory_manager.get_hangar_stock(hangar_id)
    fetch_cap = 2000 if (only_startable or query) else limit
    rows = reverse_lookup(stock, limit=fetch_cap)
    if only_startable:
        rows = [r for r in rows if int(r.get("runs") or 0) > 0]
    if query:
        rows = [r for r in rows if query in str(r.get("product_name") or "").lower()]
    rows = rows[:limit]

    # 批量补齐产成品吉他卖价，方便模型按产值排序解说
    prod_ids = [int(r["product_type_id"]) for r in rows]
    sell_prices: dict[int, float] = {}
    if prod_ids:
        try:
            rows_price = get_db().query_by_ids(
                "mkt",
                "SELECT type_id, sell_price FROM market_prices WHERE region_id = ? AND type_id IN ({placeholders})",
                prod_ids,
                prefix_params=(JITA_RID,),
            )
            for tid, sp in rows_price:
                if sp is not None:
                    sell_prices[int(tid)] = float(sp)
        except sqlite3.Error:
            log.debug("补齐 startable 产成品价格失败", exc_info=True)

    out: list[dict[str, Any]] = []
    for row in rows:
        pid = int(row["product_type_id"])
        runs = int(row["runs"])
        unit_sell = sell_prices.get(pid)
        out.append(
            {
                "product_type_id": pid,
                "name": str(row["product_name"]),
                "blueprint_type_id": int(row["blueprint_type_id"]),
                "runs": runs,
                "missing": [{"type_id": tid, "short": short} for tid, short in row["missing"]][:12],
                "material_count": int(row["material_count"]),
                "unit_sell_price": unit_sell,
                "est_revenue": round(unit_sell * runs, 2) if unit_sell is not None else None,
            }
        )
    return out


def _h_item_search(args: dict[str, Any]) -> list[dict[str, Any]]:
    query = str(args["query"]).strip()
    if not query:
        return []
    limit = max(1, min(50, int(args.get("limit") or 10)))
    escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    pattern = f"%{escaped}%"
    with get_db().connect("ref", "bp") as conn:
        rows = conn.execute(
            "SELECT i.type_id, i.zh_name, i.en_name,"
            " COALESCE(NULLIF(i.zh_market_group_name, ''), NULLIF(i.en_market_group_name, ''),"
            "          NULLIF(i.zh_group_name, ''), i.en_group_name, '') AS category,"
            " (SELECT bp.blueprint_type_id FROM bp.blueprint_products bp"
            "  WHERE bp.product_type_id = i.type_id AND bp.activity = 'manufacturing' LIMIT 1)"
            " FROM item i"
            " WHERE i.zh_name LIKE ? ESCAPE '\\' OR i.en_name LIKE ? ESCAPE '\\'"
            " ORDER BY CASE WHEN i.zh_name = ? OR i.en_name = ? THEN 0 ELSE 1 END,"
            "          LENGTH(COALESCE(NULLIF(i.zh_name, ''), i.en_name)) ASC, i.type_id ASC"
            " LIMIT ?",
            (pattern, pattern, query, query, limit),
        ).fetchall()
    return [
        {
            "type_id": int(r[0]),
            "zh_name": str(r[1] or ""),
            "en_name": str(r[2] or ""),
            "category": str(r[3] or ""),
            "blueprint_type_id": int(r[4]) if r[4] is not None else None,
        }
        for r in rows
    ]


def _h_inventory_hangars(args: dict[str, Any]) -> list[dict[str, Any]]:
    from services.storage import inventory_manager

    return [dict(h) for h in inventory_manager.get_hangars()]


def _h_character_capacity(args: dict[str, Any]) -> list[dict[str, Any]]:
    from services.esi import char_capacity
    from services.industry import plan_service

    include_pending = True if args.get("include_pending") is None else bool(args["include_pending"])
    statuses = char_capacity.PLANNED_STATUSES if include_pending else char_capacity.RUNNING_STATUSES
    plans = plan_service.load_plans_for_wizard()
    per_char, _line_caps = char_capacity.char_line_usage(plans, statuses=statuses)
    return [
        {
            "char_name": char,
            "manufacturing": {
                "used": per_line[char_capacity.CAPACITY_LINE_MANUFACTURING][0],
                "max": per_line[char_capacity.CAPACITY_LINE_MANUFACTURING][1],
            },
            "research": {
                "used": per_line[char_capacity.CAPACITY_LINE_RESEARCH][0],
                "max": per_line[char_capacity.CAPACITY_LINE_RESEARCH][1],
            },
            "reaction": {
                "used": per_line[char_capacity.CAPACITY_LINE_REACTION][0],
                "max": per_line[char_capacity.CAPACITY_LINE_REACTION][1],
            },
        }
        for char, per_line in per_char
    ]


def _h_orders_open(args: dict[str, Any]) -> list[dict[str, Any]]:
    from services.infra.query_dashboard_service import load_open_orders

    rows = load_open_orders() or []
    is_buy = args.get("is_buy")
    type_id = args.get("type_id")
    limit = max(1, min(200, int(args.get("limit") or 100)))
    out: list[dict[str, Any]] = []
    for row in rows:
        if is_buy is not None and bool(row.get("is_buy")) != bool(is_buy):
            continue
        if type_id is not None and int(row.get("type_id") or 0) != int(type_id):
            continue
        out.append(dict(row))
        if len(out) >= limit:
            break
    return out


def _h_analytics_blueprints(args: dict[str, Any]) -> dict[str, Any]:
    from services.industry import plan_service
    from services.storage import inventory_manager

    hangar_id = args.get("hangar_id")
    rows = inventory_manager.get_blueprints(int(hangar_id) if hangar_id is not None else None)
    used_bp = {int(row.get("blueprint_type_id") or 0) for row in plan_service.load_plans_for_wizard()}
    bpo = sum(1 for row in rows if row.get("is_bpo"))
    me_hist: dict[int, int] = {}
    for row in rows:
        me = int(row.get("me_level") or 0)
        me_hist[me] = me_hist.get(me, 0) + 1
    unused = [row for row in rows if int(row.get("blueprint_type_id") or 0) not in used_bp]
    return {
        "total": len(rows),
        "bpo": bpo,
        "bpc": len(rows) - bpo,
        "me_histogram": {str(level): count for level, count in sorted(me_hist.items())},
        "unused_count": len(unused),
        "unused_sample": [
            {"blueprint_type_id": int(row.get("blueprint_type_id") or 0), "name": str(row.get("product_name") or "")}
            for row in unused[:50]
        ],
    }


def _h_analytics_investment(args: dict[str, Any]) -> list[dict[str, Any]]:
    from services.storage import inventory_manager

    hangar_id = args.get("hangar_id")
    limit = int(args.get("limit") or 10)
    targets = [h for h in inventory_manager.get_hangars() if hangar_id in (None, h["id"])]
    rows: list[dict[str, Any]] = []
    for hangar in targets:
        rows.extend(inventory_manager.get_inventory_rows(int(hangar["id"])))
    # 按估值降序取头部 —— 只看最大的那些，全量既慢又没意义
    rows.sort(key=lambda row: -((row.get("unit_price") or 0.0) * int(row.get("quantity") or 0)))
    out: list[dict[str, Any]] = []
    for row in rows[: max(1, limit)]:
        score = score_investment(
            margin_pct=_margin_pct(row),
            day_volume=row.get("day_volume"),
            order_volume=row.get("sell_volume"),
        )
        out.append(
            {
                "type_id": int(row["type_id"]),
                "name": str(row.get("name") or ""),
                "verdict": score.verdict,
                "label": score.label,
                "reasons": score.reasons,
                "unit_price": row.get("unit_price"),
                "quantity": row.get("quantity"),
                "day_volume": row.get("day_volume"),
                "order_ratio": competitiveness(row.get("sell_volume"), row.get("day_volume")),
                "reliable": row.get("reliable"),
            }
        )
    return out


def _margin_pct(row: dict[str, Any]) -> float | None:
    """毛利口径：卖单价相对成本价的涨幅；缺任一侧 → `None`。"""
    price = row.get("unit_price")
    cost = row.get("cost_price")
    if price is None or not cost or float(cost) <= 0:
        return None
    return (float(price) - float(cost)) / float(cost)
