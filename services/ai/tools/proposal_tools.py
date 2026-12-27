"""AI 只读工具：采购建议、生产排产建议与自选清单提案（仅生成待确认草案）。"""

from __future__ import annotations

from typing import Any

from services.ai.tools.common import JITA_RID, _names


def _h_purchase_propose(args: dict[str, Any]) -> dict[str, Any]:
    """按 BOM 缺口生成采购清单提案（**不可应用**：采购由计划派生，见 ai_proposals 说明）。"""
    from services.ai.ai_proposals import build_purchase_proposal
    from services.industry.bom_expander import expand_bom
    from services.storage import inventory_manager

    type_id = int(args["type_id"])
    runs = max(1, int(args.get("runs") or 1))
    hangar_id = int(args["hangar_id"])
    result = expand_bom(type_id=type_id, quantity=runs)
    stock = inventory_manager.get_hangar_stock(hangar_id)
    materials = []
    for item in result.get("raw_materials") or []:
        material_id = int(item.get("type_id") or 0)
        raw_qty = item.get("total_qty") if item.get("total_qty") is not None else item.get("quantity")
        need = int(round(float(raw_qty or 0)))
        have = int(stock.get(material_id) or 0) if isinstance(stock, dict) else 0
        short = max(0, need - have)
        subtotal = float(item.get("subtotal") or 0.0)
        materials.append(
            {
                "type_id": material_id,
                "name": str(item.get("name") or ""),
                "short": short,
                # 缺多少就买多少：按缺口占比折算金额
                "subtotal": subtotal * (short / need) if need > 0 else 0.0,
            }
        )
    tree = result.get("tree")
    root_name = str(result.get("name") or (getattr(tree, "name", "") if tree is not None else "") or "")
    return build_purchase_proposal(root_name, materials, hangar_id=hangar_id)


def _h_plan_propose_build(args: dict[str, Any]) -> dict[str, Any]:
    """把「能造什么」包装成可应用的计划提案（**不写库**，写库只由用户点应用触发）。"""
    from services.ai.ai_proposals import build_proposal
    from services.industry.bom_expander import reverse_lookup
    from services.storage import inventory_manager

    hangar_id = int(args["hangar_id"])
    limit = max(1, min(20, int(args.get("limit") or 5)))
    stock = inventory_manager.get_hangar_stock(hangar_id)
    rows = reverse_lookup(stock, limit=limit)
    return build_proposal(rows, hangar_id=hangar_id, limit=limit)


def _h_watchlist_propose(args: dict[str, Any]) -> dict[str, Any]:
    """把推荐关注的物品包装成可勾选的关注提案（不写库，用户点应用才调用 watchlist_manager）。"""
    from services.ai.ai_proposals import build_watchlist_proposal

    region_id = int(args.get("region_id") or JITA_RID)
    raw_ids = [int(tid) for tid in (args.get("type_ids") or [])][:20]
    names = _names(raw_ids)
    note = str(args.get("note") or "").strip()
    buy_th = args.get("buy_threshold")
    sell_th = args.get("sell_threshold")
    entries = [
        {
            "type_id": tid,
            "name": names.get(tid, str(tid)),
            "region_id": region_id,
            "note": note,
            "buy_threshold": float(buy_th) if buy_th is not None else None,
            "sell_threshold": float(sell_th) if sell_th is not None else None,
        }
        for tid in raw_ids
    ]
    return build_watchlist_proposal(entries, region_id=region_id)


def _h_plan_propose_custom(args: dict[str, Any]) -> dict[str, Any]:
    """生成自定义生产计划提案（不写库，用户点应用后才落盘）。"""
    from services.ai.ai_proposals import build_custom_plan_proposal

    hangar_id = int(args.get("hangar_id") or 0)
    raw_items = list(args.get("items") or [])[:20]
    tids = [int(it.get("type_id") or 0) for it in raw_items if isinstance(it, dict) and int(it.get("type_id") or 0) > 0]
    names = _names(tids)
    entries = []
    for it in raw_items:
        if not isinstance(it, dict):
            continue
        tid = int(it.get("type_id") or 0)
        if tid <= 0:
            continue
        entry = dict(it)
        entry.setdefault("name", names.get(tid, str(tid)))
        entries.append(entry)
    return build_custom_plan_proposal(
        entries,
        hangar_id=hangar_id,
        title=str(args.get("title") or "新建自定义生产计划"),
    )


def _h_plan_propose_update(args: dict[str, Any]) -> dict[str, Any]:
    """生成修改已有生产计划的提案（不写库，用户点应用后才落盘）。"""
    from services.ai.ai_proposals import build_plan_update_proposal

    raw_updates = list(args.get("updates") or [])[:20]
    return build_plan_update_proposal(
        [dict(u) for u in raw_updates if isinstance(u, dict)],
        title=str(args.get("title") or "修改生产计划"),
    )


def _h_watchlist_propose_update(args: dict[str, Any]) -> dict[str, Any]:
    """生成修改市场关注阈值/备注的提案（不写库，用户点应用后才落盘）。"""
    from services.ai.ai_proposals import build_watchlist_update_proposal

    raw_updates = list(args.get("updates") or [])[:20]
    tids = [int(u.get("type_id") or 0) for u in raw_updates if isinstance(u, dict) and int(u.get("type_id") or 0) > 0]
    names = _names(tids) if tids else {}
    entries = []
    for u in raw_updates:
        if not isinstance(u, dict):
            continue
        entry = dict(u)
        tid = int(entry.get("type_id") or 0)
        if tid > 0 and not entry.get("name"):
            entry["name"] = names.get(tid, str(tid))
        entries.append(entry)
    return build_watchlist_update_proposal(
        entries,
        title=str(args.get("title") or "更新市场关注阈值"),
    )


def _h_trade_propose_cart(args: dict[str, Any]) -> dict[str, Any]:
    """生成加入跨区搬砖购物车的提案（不写库，用户点应用后才落盘）。"""
    from services.ai.ai_proposals import build_trade_cart_proposal

    raw_items = list(args.get("items") or [])[:20]
    tids = [int(it.get("type_id") or it.get("id") or 0) for it in raw_items if isinstance(it, dict)]
    names = _names([t for t in tids if t > 0]) if tids else {}
    entries = []
    for it in raw_items:
        if not isinstance(it, dict):
            continue
        entry = dict(it)
        tid = int(entry.get("type_id") or entry.get("id") or 0)
        if tid > 0 and not entry.get("name"):
            entry["name"] = names.get(tid, str(tid))
        entries.append(entry)
    return build_trade_cart_proposal(
        entries,
        title=str(args.get("title") or "加入跨区搬砖购物车"),
    )


def _h_plan_propose_delete(args: dict[str, Any]) -> dict[str, Any]:
    """生成删除生产计划的高危提案（不写库，必须经用户确认）。"""
    from services.ai.ai_proposals import build_plan_delete_proposal
    from services.infra.database_manager import get_db

    raw_ids = [int(pid) for pid in (args.get("plan_ids") or []) if int(pid) > 0][:20]
    names_map: dict[int, str] = {}
    if raw_ids:
        placeholders = ",".join("?" * len(raw_ids))
        rows = get_db().query_all(
            "user",
            f"SELECT id, product_name FROM production_plans WHERE id IN ({placeholders})",
            tuple(raw_ids),
        )
        for r in rows:
            names_map[int(r[0])] = str(r[1] or f"计划 #{r[0]}")
    return build_plan_delete_proposal(
        raw_ids,
        names_map=names_map,
        title=str(args.get("title") or "删除生产计划（高危操作）"),
    )


def _h_watchlist_propose_delete(args: dict[str, Any]) -> dict[str, Any]:
    """生成移除市场关注条目的高危提案（不写库，必须经用户确认）。"""
    from services.ai.ai_proposals import build_watchlist_delete_proposal

    raw_items = list(args.get("items") or [])[:20]
    entries = [dict(it) for it in raw_items if isinstance(it, dict)]
    if not entries and args.get("ids"):
        entries = [{"id": int(wid)} for wid in (args.get("ids") or []) if int(wid) > 0][:20]
    tids = [int(e.get("type_id") or 0) for e in entries if int(e.get("type_id") or 0) > 0]
    names = _names(tids) if tids else {}
    for e in entries:
        tid = int(e.get("type_id") or 0)
        if tid > 0 and not e.get("name"):
            e["name"] = names.get(tid, str(tid))
    return build_watchlist_delete_proposal(
        entries,
        title=str(args.get("title") or "移除市场关注（高危操作）"),
    )
