"""贸易购物车读写与清空 API。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from services.infra import name_resolver
from services.infra.database_manager import get_db
from services.market.trade_cart_service import TradeCartService

from .._i18n_text import text as t
from ._events import publish_event
from .schemas import _icon_url

router = APIRouter()


_cart = TradeCartService()


def _serialize_cart() -> dict[str, Any]:
    """序列化贸易购物车，输出 `/api/icons/{type_id}.png` 与 QML 购物车 6 列字段。"""
    groups = _cart.groups(icon_resolver=_icon_url)
    flat: list[dict[str, Any]] = []
    out_groups: list[dict[str, Any]] = []
    for gi, grp in enumerate(groups):
        rows = grp.get("rows") or []
        norm_rows: list[dict[str, Any]] = []
        for ri, row in enumerate(rows):
            raw = row.get("item") or {}
            tid = int(row.get("typeId") or raw.get("type_id") or 0)
            price_a = float(raw.get("price_a") or 0.0)
            price_b = float(raw.get("price_b") or 0.0)
            spread = float(raw.get("spread") or 0.0)
            qty = int(row.get("qty") or raw.get("qty") or 1)
            amount = price_a * qty
            icon = _icon_url(tid)
            entry = {
                "group_index": gi,
                "row_index": ri,
                "type_id": tid,
                "icon_url": icon,
                "name": str(row.get("name") or raw.get("zh") or raw.get("en") or ""),
                "en_name": str(row.get("en") or raw.get("en") or ""),
                "from_hub": str(raw.get("from_hub") or ""),
                "from_mode": str(raw.get("from_mode") or "sell"),
                "to_hub": str(raw.get("to_hub") or ""),
                "to_mode": str(raw.get("to_mode") or "buy"),
                "price_a": price_a,
                "price_b": price_b,
                "spread": spread,
                "spread_text": str(row.get("spreadText") or f"{spread:,.2f}"),
                "volume": float(raw.get("volume") or 0.0),
                "qty": qty,
                "amount": amount,
                "amount_text": str(row.get("amountText") or f"{amount:,.2f}"),
                "purchased": bool(row.get("purchased") or raw.get("purchased") or raw.get("checked")),
                "checked": bool(row.get("checked") or raw.get("checked") or raw.get("purchased")),
                "list_type": str(raw.get("list_type") or row.get("listType") or "hauling_buy"),
                "target_price": float(raw.get("target_price") or price_a),
                "cost_basis": float(raw.get("cost_basis") or price_a),
                "breakeven_price": float(raw.get("breakeven_price") or price_b),
                "jumps": int(raw.get("jumps") or 0),
                "net_profit": float(raw["net_profit"]) if raw.get("net_profit") is not None else spread,
            }
            norm_rows.append(entry)
            flat.append(entry)
        out_groups.append(
            {
                "key": grp.get("key") or "",
                "label": grp.get("label") or "",
                "summary": grp.get("summary") or "",
                "rows": norm_rows,
            }
        )
    if flat:
        with get_db().connect("ref") as ref_conn:
            name_resolver.localize_stored_item_names(ref_conn, flat, id_key="type_id", name_key="name")
    return {"items": flat, "groups": out_groups, "summary": _cart.totals()}


@router.get("/trade/cart")
def get_trade_cart() -> dict[str, Any]:
    """读取贸易购物车全部条目与汇总统计。"""
    _cart.load()
    return _serialize_cart()


@router.post("/trade/cart/items")
def add_trade_cart_item(payload: dict[str, Any]) -> dict[str, Any]:
    """向贸易购物车新增条目并落盘（兼容简洁字段与 v1 排行字段）。"""
    _cart.load()
    if "id" in payload and "from_hub" in payload:
        row = payload
    else:
        src_price = float(payload.get("buy_price", payload.get("price_a", payload.get("pa", 0.0))) or 0.0)
        dst_price = float(payload.get("sell_price", payload.get("price_b", payload.get("pb", 0.0))) or 0.0)
        spread = float(payload.get("spread", dst_price - src_price) or 0.0)
        row = {
            "id": int(payload.get("type_id") or payload.get("id") or 0),
            "z": str(payload.get("name") or payload.get("zh") or payload.get("z") or ""),
            "e": str(payload.get("en_name") or payload.get("en") or payload.get("e") or ""),
            "from_hub": str(payload.get("src_region") or payload.get("from_hub") or "Jita"),
            "from_mode": str(payload.get("from_mode") or "sell"),
            "to_hub": str(payload.get("dst_region") or payload.get("to_hub") or "Amarr"),
            "to_mode": str(payload.get("to_mode") or "buy"),
            "pa": src_price,
            "pb": dst_price,
            "spread": spread,
            "v": float(payload.get("volume") or payload.get("v") or 0.0),
            "list_type": str(payload.get("list_type") or "hauling_buy"),
            "target_price": float(payload.get("target_price") or src_price),
            "cost_basis": float(payload.get("cost_basis") or src_price),
            "breakeven_price": float(payload.get("breakeven_price") or dst_price),
            "jumps": int(payload.get("jumps") or 0),
            "net_profit": float(payload["net_profit"]) if payload.get("net_profit") is not None else spread,
        }
    ok, msg = _cart.add(row)
    if ok and "qty" in payload:
        req_qty = max(1, int(payload.get("qty") or 1))
        if req_qty > 1:
            target_tid = int(row["id"])
            target_from_hub = str(row.get("from_hub") or "")
            target_to_hub = str(row.get("to_hub") or "")
            target_from_mode = str(row.get("from_mode") or "sell")
            target_to_mode = str(row.get("to_mode") or "buy")
            target_lt = str(row.get("list_type") or "hauling_buy")
            groups = _cart.groups()
            matched = False
            for gi, grp in enumerate(groups):
                for ri, r in enumerate(grp.get("rows") or []):
                    raw = r.get("item") or {}
                    if (
                        int(raw.get("type_id") or 0) == target_tid
                        and str(raw.get("from_hub") or "") == target_from_hub
                        and str(raw.get("to_hub") or "") == target_to_hub
                        and str(raw.get("from_mode") or "sell") == target_from_mode
                        and str(raw.get("to_mode") or "buy") == target_to_mode
                        and str(raw.get("list_type") or "hauling_buy") == target_lt
                    ):
                        _cart.set_qty(gi, ri, max(int(raw.get("qty") or 1), req_qty))
                        matched = True
                        break
                if matched:
                    break
    if ok:
        publish_event("trade_cart_changed", {"action": "add", "type_id": int(row.get("id") or 0)})
    return {"ok": ok, "message": msg, **_serialize_cart()}


@router.post("/trade/cart/items/batch")
def replace_trade_cart_scope(payload: dict[str, Any]) -> dict[str, Any]:
    """批量替换指定分区与航线下的购物车条目（一键自动拼满一船）。"""
    _cart.load()
    list_type = str(payload.get("list_type") or "hauling_buy")
    src_region = str(payload.get("src_region") or payload.get("from_hub") or "Jita")
    dst_region = str(payload.get("dst_region") or payload.get("to_hub") or src_region)
    raw_items = payload.get("items")
    rows = raw_items if isinstance(raw_items, list) else []
    added = _cart.replace_scope_items(list_type, src_region, dst_region, rows)
    publish_event("trade_cart_changed", {"action": "batch_replace", "list_type": list_type, "count": added})
    return {"ok": True, "added_count": added, **_serialize_cart()}


@router.delete("/trade/cart/scope")
def clear_trade_cart_scope(
    list_type: str = Query(...),
    from_hub: str = Query(default=""),
    to_hub: str = Query(default=""),
) -> dict[str, Any]:
    """按业务分区（及可选起终点航线/空间站）清空购物车条目。"""
    _cart.load()
    removed = _cart.clear_scope(list_type, from_hub=from_hub or None, to_hub=to_hub or None)
    if removed > 0:
        publish_event("trade_cart_changed", {"action": "clear_scope", "list_type": list_type, "removed": removed})
    return {"ok": True, "removed_count": removed, **_serialize_cart()}


@router.patch("/trade/cart/items")
def patch_trade_cart_item(payload: dict[str, Any]) -> dict[str, Any]:
    """修改贸易购物车条目数量或切换/设置 purchased 状态。"""
    _cart.load()
    gi = payload.get("group_index")
    ri = payload.get("row_index")
    if gi is None or ri is None:
        raise HTTPException(
            status_code=400,
            detail=t("请提供 group_index 与 row_index", "Provide group_index and row_index"),
        )
    gi_int, ri_int = int(gi), int(ri)
    changed = False
    if "qty" in payload and payload["qty"] is not None:
        changed = _cart.set_qty(gi_int, ri_int, int(payload["qty"])) or changed
    if payload.get("toggle_purchased") or payload.get("toggle_checked"):
        changed = _cart.toggle_purchased(gi_int, ri_int) or changed
    elif "checked" in payload or "purchased" in payload:
        target_flag = bool(payload["checked"]) if "checked" in payload else bool(payload["purchased"])
        item = _cart.locate(gi_int, ri_int)
        if item is not None and bool(item.get("checked", item.get("purchased"))) != target_flag:
            changed = _cart.toggle_purchased(gi_int, ri_int) or changed
    extra_fields = {
        k: payload[k]
        for k in ("list_type", "target_price", "cost_basis", "breakeven_price", "jumps", "net_profit")
        if k in payload
    }
    if extra_fields:
        changed = _cart.update_fields(gi_int, ri_int, **extra_fields) or changed
    if not changed and _cart.locate(gi_int, ri_int) is None:
        raise HTTPException(status_code=404, detail=t("购物车条目不存在", "Cart item not found"))
    if changed:
        publish_event("trade_cart_changed", {"action": "patch", "group_index": gi_int, "row_index": ri_int})
    return {"ok": True, "changed": changed, **_serialize_cart()}


@router.delete("/trade/cart/items")
def delete_trade_cart_item(
    group_index: int = Query(..., ge=0),
    row_index: int = Query(..., ge=0),
) -> dict[str, Any]:
    """删除贸易购物车中的单条记录。"""
    _cart.load()
    removed_name = _cart.remove(group_index, row_index)
    if removed_name is None:
        raise HTTPException(status_code=404, detail=t("购物车条目不存在", "Cart item not found"))
    publish_event("trade_cart_changed", {"action": "delete", "removed": removed_name})
    return {"ok": True, "removed": removed_name, **_serialize_cart()}


@router.delete("/trade/cart/purchased")
def clear_purchased_cart_items() -> dict[str, Any]:
    """清理贸易购物车中已标记购买的条目。"""
    _cart.load()
    removed = _cart.clear_purchased()
    if removed > 0:
        publish_event("trade_cart_changed", {"action": "clear_purchased", "removed_count": removed})
    return {"ok": True, "removed_count": removed, **_serialize_cart()}
