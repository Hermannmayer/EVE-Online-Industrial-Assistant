"""机库物品（资产）读写、批量操作与估值路由。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from core.container import get_container
from services.infra import name_resolver, user_settings
from services.infra.database_manager import get_db
from services.infra.event_bus import EVENT_INVENTORY_CHANGED, get_event_bus
from services.storage import inventory_manager

from .._i18n_text import text
from .schemas import (
    _PRICE_UNRELIABLE_TIP,
    _PRICE_UNRELIABLE_TIP_EN,
    _ensure_tables,
    _extract_ids,
    _fetch_item_volumes,
    _hub_region,
    _item_display_name,
    _load_hangars_enriched,
    _positive_mult,
)

router = APIRouter()


@router.get("/awareness")
def get_inventory_awareness_map() -> dict[str, Any]:
    """返回选品页持仓、挂单与在产数量感知映射（键为字符串 `type_id`）。"""
    from services.storage.inventory_awareness import get_inventory_awareness

    data = get_inventory_awareness()
    return {"items": {str(tid): vals for tid, vals in data.items()}}


@router.get("/items")
def list_inventory_items(
    hangar_id: int | None = None,
    q: str | None = None,
    limit: int | None = Query(default=None, ge=1),
) -> dict[str, Any]:
    """查询机库物品库存列表（复用 inventory_manager，默认全量不截断，含 10 列派生与估值汇总）。"""
    hangars, hangar_names, _labels = _load_hangars_enriched()
    target_ids = [int(hangar_id)] if hangar_id is not None else [int(h["id"]) for h in hangars]

    all_rows: list[dict[str, Any]] = []
    sell_total_value = 0.0
    unreliable_count = 0
    unreliable_value = 0.0

    for hid in target_ids:
        raw_items = inventory_manager.get_items(hid, include_derived=True)
        total_info = inventory_manager.get_total_value(hid, "sell")
        sell_total_value += float(total_info.get("market_total") or 0.0)
        unreliable_count += int(total_info.get("unreliable_count") or 0)
        unreliable_value += float(total_info.get("unreliable_total") or 0.0)
        h_name = hangar_names.get(hid, "")
        for it in raw_items:
            row = dict(it)
            row["hangar_id"] = hid
            row["hangar_name"] = h_name
            all_rows.append(row)

    volumes = _fetch_item_volumes([int(r["type_id"]) for r in all_rows])
    enriched: list[dict[str, Any]] = []
    book_total_cost = 0.0
    lang = name_resolver.current_item_language()
    for r in all_rows:
        tid = int(r["type_id"])
        qty = int(r.get("quantity") or 0)
        cost_price = float(r.get("cost_price") or 0.0)
        plan_usage = int(r.get("plan_usage") or 0)
        plan_remain = int(r["plan_remain"]) if r.get("plan_remain") is not None else max(0, qty - plan_usage)
        shortage = max(0, plan_usage - qty)
        tied_capital = round(cost_price * qty, 2)
        sell_price = float(r["sell_price"]) if r.get("sell_price") is not None else None
        sell_total = round(sell_price * qty, 2) if sell_price is not None else None
        credible = r.get("price_credible")
        display_name = _item_display_name(r, lang)
        book_total_cost += cost_price * qty

        enriched.append(
            {
                "id": int(r["id"]),
                "type_id": tid,
                "hangar_id": int(r["hangar_id"]),
                "hangar_name": str(r.get("hangar_name") or ""),
                "display_name": display_name,
                "name": display_name,
                "zh_name": display_name if lang == "en-US" else str(r.get("zh_name") or ""),
                "en_name": str(r.get("en_name") or ""),
                "quantity": qty,
                "cost_price": cost_price,
                "plan_usage": plan_usage,
                "plan_active": int(r.get("plan_active") or 0),
                "plan_remain": plan_remain,
                "shortage": shortage,
                "tied_capital": tied_capital,
                "sell_price": sell_price,
                "sell_total": sell_total,
                "buy_price": float(r["buy_price"]) if r.get("buy_price") is not None else None,
                "buy_volume": float(r["buy_volume"]) if r.get("buy_volume") is not None else None,
                "sell_volume": float(r["sell_volume"]) if r.get("sell_volume") is not None else None,
                "price_credible": credible,
                "price_tip": text(_PRICE_UNRELIABLE_TIP, _PRICE_UNRELIABLE_TIP_EN) if credible is False else "",
                "volume": float(volumes.get(tid, 0.0)),
            }
        )

    if lang == "en-US":
        enriched.sort(key=lambda it: it["display_name"].casefold())

    keyword = (q or "").strip().lower()
    if keyword:
        enriched = [
            it
            for it in enriched
            if keyword in it["display_name"].lower()
            or keyword in it["zh_name"].lower()
            or keyword in it["en_name"].lower()
            or keyword in str(it["type_id"])
        ]

    total_item_count = len(enriched)
    if limit is not None:
        enriched = enriched[:limit]

    return {
        "items": enriched,
        "count": len(enriched),
        "item_count": total_item_count,
        "sell_total_value": round(sell_total_value, 2),
        "unreliable_count": unreliable_count,
        "unreliable_value": round(unreliable_value, 2),
        "book_total_cost": round(book_total_cost, 2),
    }


@router.post("/items")
def upsert_inventory_item(payload: dict[str, Any]) -> dict[str, Any]:
    """新增或更新机库物品数量与成本（mode: add 加权合并 | set 全量覆盖）。"""
    _ensure_tables()
    try:
        hangar_id = int(payload["hangar_id"])
        type_id = int(payload["type_id"])
        quantity = int(payload.get("quantity", 0))
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=text(f"参数无效: {exc}", f"Invalid parameter: {exc}")) from exc
    cost_price = float(payload.get("cost_price", 0.0) or 0.0)
    mode = str(payload.get("mode") or "add").lower()
    if mode == "set":
        item_id = inventory_manager.set_item_quantity(
            hangar_id, type_id, quantity, cost_price if "cost_price" in payload else None
        )
    else:
        if quantity <= 0:
            raise HTTPException(status_code=400, detail=text("数量必须大于 0", "Quantity must be greater than 0"))
        item_id = inventory_manager.add_item(hangar_id, type_id, quantity, cost_price)
    get_event_bus().publish(
        EVENT_INVENTORY_CHANGED,
        {"action": "upsert_item", "hangar_id": hangar_id, "type_id": type_id},
    )
    return {"ok": True, "id": item_id, "hangar_id": hangar_id, "type_id": type_id, "quantity": quantity}


@router.patch("/items/{item_id}")
def patch_inventory_item(item_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    """修改指定库存条目的数量、成本价或移动至其他机库。"""
    _ensure_tables()
    db = get_db()
    existing = db.query_one("user", "SELECT * FROM inventory_items WHERE id = ?", (item_id,))
    if not existing:
        raise HTTPException(status_code=404, detail=text("库存条目不存在", "Inventory entry does not exist"))
    updated = False
    if "quantity" in payload and payload["quantity"] is not None:
        qty = int(payload["quantity"])
        if qty < 0:
            raise HTTPException(status_code=400, detail=text("数量不能为负数", "Quantity cannot be negative"))
        updated = inventory_manager.update_quantity(item_id, qty) or updated
    if "cost_price" in payload and payload["cost_price"] is not None:
        cost = float(payload["cost_price"])
        updated = inventory_manager.update_cost_price(item_id, cost) or updated
    if "hangar_id" in payload and payload["hangar_id"] is not None:
        target_hangar = int(payload["hangar_id"])
        if target_hangar != int(existing["hangar_id"]):
            inventory_manager.move_items([item_id], target_hangar)
            updated = True
    row = db.query_one("user", "SELECT * FROM inventory_items WHERE id = ?", (item_id,))
    if updated:
        get_event_bus().publish(EVENT_INVENTORY_CHANGED, {"action": "patch_item", "item_id": item_id})
    return {"ok": True, "updated": updated, "item": dict(row) if row else None}


@router.delete("/items/{item_id}")
def delete_inventory_item(item_id: int) -> dict[str, Any]:
    """删除单条库存记录。"""
    _ensure_tables()
    ok = inventory_manager.remove_item(item_id)
    if not ok:
        raise HTTPException(status_code=404, detail=text("库存条目不存在", "Inventory entry does not exist"))
    get_event_bus().publish(EVENT_INVENTORY_CHANGED, {"action": "delete_item", "item_id": item_id})
    return {"ok": True, "deleted_id": item_id}


@router.post("/items/batch-delete")
def batch_delete_inventory_items(payload: dict[str, Any]) -> dict[str, Any]:
    """批量删除库存条目。"""
    _ensure_tables()
    ids = _extract_ids(payload, "item_ids", "ids")
    if not ids:
        raise HTTPException(status_code=400, detail=text("item_ids 不能为空", "item_ids cannot be empty"))
    deleted = 0
    for item_id in ids:
        if inventory_manager.remove_item(item_id):
            deleted += 1
    if deleted > 0:
        get_event_bus().publish(EVENT_INVENTORY_CHANGED, {"action": "batch_delete_items", "deleted": deleted})
    return {"ok": True, "deleted": deleted}


@router.post("/items/batch-move")
def batch_move_inventory_items(payload: dict[str, Any]) -> dict[str, Any]:
    """批量将选中的库存条目移动到目标机库。"""
    _ensure_tables()
    ids = _extract_ids(payload, "item_ids", "ids")
    try:
        target_hangar = int(payload["target_hangar_id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=400, detail=text("请指定有效的 target_hangar_id", "Please specify a valid target_hangar_id")
        ) from exc
    if not ids:
        raise HTTPException(status_code=400, detail=text("item_ids 不能为空", "item_ids cannot be empty"))
    db = get_db()
    rows = db.query_by_ids(
        "user",
        "SELECT id, hangar_id FROM inventory_items WHERE id IN ({placeholders})",
        ids,
    )
    movable_ids = [int(r["id"]) for r in rows if int(r["hangar_id"]) != target_hangar]
    if movable_ids:
        inventory_manager.move_items(movable_ids, target_hangar)
        get_event_bus().publish(
            EVENT_INVENTORY_CHANGED,
            {"action": "batch_move", "target_hangar_id": target_hangar, "moved": len(movable_ids)},
        )
    return {"ok": True, "moved": len(movable_ids), "target_hangar_id": target_hangar}


@router.post("/items/batch-cost")
def batch_update_cost_price(payload: dict[str, Any]) -> dict[str, Any]:
    """批量修改库存条目成本价（mode=market 按贸易中心市价×倍率 | mode=manual 手动定价）。"""
    _ensure_tables()
    mode = str(payload.get("mode") or "").strip().lower()
    if not mode:
        mode = "market" if payload.get("price_type") in ("sell", "buy", "avg") else "manual"

    if mode == "market":
        ids = _extract_ids(payload, "item_ids", "ids")
        if not ids:
            raise HTTPException(status_code=400, detail=text("请提供 item_ids", "Please provide item_ids"))
        price_type = str(payload.get("price_type") or "sell").strip().lower()
        if price_type not in ("sell", "buy", "avg"):
            raise HTTPException(
                status_code=400,
                detail=text("price_type 仅支持 sell/buy/avg", "price_type only supports sell/buy/avg"),
            )
        ps = user_settings.get_price_settings()
        hub = str(payload.get("hub") or ps.get("mat_hub") or "Jita")
        region_id = _hub_region(hub)
        mult = _positive_mult(payload.get("multiplier", payload.get("discount", ps.get("mat_mult", 1.0))))
        user_settings.set_material_price_mult(mult)

        db = get_db()
        rows = db.query_by_ids(
            "user",
            "SELECT id, type_id FROM inventory_items WHERE id IN ({placeholders})",
            ids,
        )
        type_ids = list(dict.fromkeys(int(r["type_id"]) for r in rows))
        prices = (
            dict(get_container().market_repo.get_prices_by_region(type_ids, region_id, price_type)) if type_ids else {}
        )
        name_rows = (
            db.query_by_ids(
                "ref",
                "SELECT type_id, zh_name, en_name FROM item WHERE type_id IN ({placeholders})",
                type_ids,
            )
            if type_ids
            else []
        )
        name_map = {
            int(nr["type_id"]): (name_resolver.pick_item_name(nr["zh_name"], nr["en_name"]) or str(nr["type_id"]))
            for nr in name_rows
        }
        updated = 0
        skipped_names: list[str] = []
        for r in rows:
            item_id = int(r["id"])
            tid = int(r["type_id"])
            base_price = prices.get(tid)
            if base_price is None or base_price <= 0:
                skipped_names.append(name_map.get(tid, str(tid)))
                continue
            if inventory_manager.update_cost_price(item_id, round(float(base_price) * mult, 2)):
                updated += 1
        if updated > 0:
            get_event_bus().publish(
                EVENT_INVENTORY_CHANGED,
                {"action": "batch_cost_market", "updated": updated, "hub": hub, "price_type": price_type},
            )
        return {
            "ok": True,
            "mode": "market",
            "hub": hub,
            "price_type": price_type,
            "multiplier": mult,
            "updated": updated,
            "skipped": len(skipped_names),
            "skipped_names": skipped_names,
        }

    updated = 0
    if isinstance(payload.get("items"), list):
        for entry in payload["items"]:
            if not isinstance(entry, dict) or entry.get("id") is None:
                continue
            cost = max(0.0, float(entry.get("cost_price", 0.0) or 0.0))
            if inventory_manager.update_cost_price(int(entry["id"]), cost):
                updated += 1
    else:
        ids = _extract_ids(payload, "item_ids", "ids")
        if not ids:
            raise HTTPException(
                status_code=400, detail=text("请提供 item_ids 或 items", "Please provide item_ids or items")
            )
        cost = max(0.0, float(payload.get("cost_price", 0.0) or 0.0))
        for item_id in ids:
            if inventory_manager.update_cost_price(item_id, cost):
                updated += 1
    if updated > 0:
        get_event_bus().publish(EVENT_INVENTORY_CHANGED, {"action": "batch_cost", "updated": updated})
    return {"ok": True, "mode": "manual", "updated": updated, "skipped": 0}
