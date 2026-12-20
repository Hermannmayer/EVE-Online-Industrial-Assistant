"""合同市场、跨区套利与贸易购物车 API。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from services import item_valuation_service
from services.database_manager import get_db
from services.trade_cart_service import TradeCartService

router = APIRouter()
_cart = TradeCartService()


def _serialize_cart() -> dict[str, Any]:
    groups = _cart.groups()
    flat: list[dict[str, Any]] = []
    out_groups: list[dict[str, Any]] = []
    for gi, grp in enumerate(groups):
        rows = grp.get("rows") or []
        norm_rows: list[dict[str, Any]] = []
        for ri, row in enumerate(rows):
            raw = row.get("item") or {}
            entry = {
                "group_index": gi,
                "row_index": ri,
                "type_id": int(row.get("typeId") or raw.get("type_id") or 0),
                "name": str(row.get("name") or raw.get("zh") or raw.get("en") or ""),
                "en_name": str(row.get("en") or raw.get("en") or ""),
                "from_hub": str(raw.get("from_hub") or ""),
                "from_mode": str(raw.get("from_mode") or "sell"),
                "to_hub": str(raw.get("to_hub") or ""),
                "to_mode": str(raw.get("to_mode") or "buy"),
                "price_a": float(raw.get("price_a") or 0.0),
                "price_b": float(raw.get("price_b") or 0.0),
                "spread": float(raw.get("spread") or 0.0),
                "volume": float(raw.get("volume") or 0.0),
                "qty": int(row.get("qty") or raw.get("qty") or 1),
                "purchased": bool(row.get("purchased") or raw.get("purchased")),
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
    return {"items": flat, "groups": out_groups, "summary": _cart.totals()}


def _resolve_hub_region_id(region: str) -> int:
    hub_id = item_valuation_service.TRADE_HUB_IDS.get(region)
    if hub_id:
        return int(hub_id)
    if region.isdigit():
        return int(region)
    return int(item_valuation_service.TRADE_HUB_IDS["Jita"])


@router.get("/contracts")
def list_contracts(
    contract_type: str = "item_exchange",
    region_id: int | None = None,
    limit: int = Query(default=200, ge=1, le=500),
) -> dict[str, Any]:
    """查询本地缓存的公共合同列表。"""
    db = get_db()
    exists = db.query_one("mkt", "SELECT name FROM sqlite_master WHERE type='table' AND name='public_contracts'")
    if not exists:
        return {"items": [], "counts": {"auction": 0, "item_exchange": 0, "courier": 0}}
    where = ["type = ?"]
    params: list[Any] = [contract_type]
    if region_id is not None:
        where.append("region_id = ?")
        params.append(region_id)
    sql = f"SELECT * FROM public_contracts WHERE {' AND '.join(where)} ORDER BY price DESC LIMIT ?"
    params.append(limit)
    rows = [dict(r) for r in db.query_all("mkt", sql, tuple(params))]
    counts_rows = [
        dict(r) for r in db.query_all("mkt", "SELECT type, COUNT(*) AS cnt FROM public_contracts GROUP BY type")
    ]
    counts = {str(r["type"]): int(r["cnt"]) for r in counts_rows if r.get("type")}
    return {"items": rows, "counts": counts}


@router.get("/contracts/{contract_id}/items")
def get_contract_items(contract_id: int) -> dict[str, Any]:
    """查询单份公共合同包含的物品明细（若表不存在返回空数组）。"""
    db = get_db()
    exists = db.query_one("mkt", "SELECT name FROM sqlite_master WHERE type='table' AND name='contract_items'")
    if not exists:
        return {"contract_id": contract_id, "items": []}
    rows = [
        dict(r)
        for r in db.query_all(
            "mkt",
            "SELECT * FROM contract_items WHERE contract_id = ? ORDER BY is_included DESC, record_id ASC",
            (contract_id,),
        )
    ]
    if rows:
        tids = list({int(r["type_id"]) for r in rows if r.get("type_id") is not None})
        if tids:
            meta_rows = db.query_by_ids(
                "ref",
                "SELECT type_id, zh_name, en_name, volume FROM item WHERE type_id IN ({placeholders})",
                tids,
            )
            meta = {int(m["type_id"]): dict(m) for m in meta_rows}
            for r in rows:
                info = meta.get(int(r.get("type_id") or 0), {})
                r["name"] = info.get("zh_name") or info.get("en_name") or str(r.get("type_id"))
                r["en_name"] = info.get("en_name") or ""
                r["volume"] = float(info.get("volume") or 0.0)
    return {"contract_id": contract_id, "items": rows}


@router.get("/trade/rank")
def trade_rank(
    src_region: str = "Jita",
    dst_region: str = "Amarr",
    min_profit: float = 0.0,
    limit: int = Query(default=120, ge=1, le=300),
) -> dict[str, Any]:
    """基于本地 market_prices 快照计算跨贸易中心套利价差排行。"""
    db = get_db()
    src_id = _resolve_hub_region_id(src_region)
    dst_id = _resolve_hub_region_id(dst_region)
    sql = """
        SELECT
            a.type_id,
            a.sell_price AS src_sell,
            a.buy_price AS src_buy,
            b.sell_price AS dst_sell,
            b.buy_price AS dst_buy,
            (b.sell_price - a.sell_price) AS spread,
            CASE WHEN a.sell_price > 0 THEN ((b.sell_price - a.sell_price) / a.sell_price * 100.0) ELSE 0 END AS margin_pct
        FROM market_prices a
        JOIN market_prices b ON a.type_id = b.type_id
        WHERE a.region_id = ? AND b.region_id = ?
          AND a.sell_price > 0 AND b.sell_price > 0
          AND (b.sell_price - a.sell_price) >= ?
        ORDER BY spread DESC
        LIMIT ?
    """
    rows = [dict(r) for r in db.query_all("mkt", sql, (src_id, dst_id, min_profit, limit))]
    ids = [int(r["type_id"]) for r in rows]
    name_map: dict[int, dict[str, Any]] = {}
    if ids:
        info = db.query_by_ids(
            "ref",
            "SELECT type_id, zh_name, en_name, volume FROM item WHERE type_id IN ({placeholders})",
            ids,
        )
        name_map = {int(i["type_id"]): dict(i) for i in info}
    for r in rows:
        meta = name_map.get(int(r["type_id"]), {})
        r["name"] = meta.get("zh_name") or meta.get("en_name") or str(r["type_id"])
        r["en_name"] = meta.get("en_name") or ""
        r["volume"] = float(meta.get("volume") or 0.0)
    return {"src_region": src_region, "dst_region": dst_region, "items": rows}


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
        src_sell = float(payload.get("buy_price", payload.get("price_a", 0.0)) or 0.0)
        dst_sell = float(payload.get("sell_price", payload.get("price_b", 0.0)) or 0.0)
        spread = float(payload.get("spread", dst_sell - src_sell) or 0.0)
        row = {
            "id": int(payload.get("type_id") or 0),
            "z": str(payload.get("name") or payload.get("zh") or ""),
            "e": str(payload.get("en_name") or payload.get("en") or ""),
            "from_hub": str(payload.get("src_region") or payload.get("from_hub") or "Jita"),
            "from_mode": str(payload.get("from_mode") or "sell"),
            "to_hub": str(payload.get("dst_region") or payload.get("to_hub") or "Amarr"),
            "to_mode": str(payload.get("to_mode") or "sell"),
            "pa": src_sell,
            "pb": dst_sell,
            "spread": spread,
            "v": float(payload.get("volume") or 0.0),
        }
    ok, msg = _cart.add(row)
    if ok and "qty" in payload:
        req_qty = max(1, int(payload.get("qty") or 1))
        if req_qty > 1:
            groups = _cart.groups()
            for gi, grp in enumerate(groups):
                for ri, r in enumerate(grp.get("rows") or []):
                    raw = r.get("item") or {}
                    if (
                        int(raw.get("type_id") or 0) == int(row["id"])
                        and raw.get("from_hub") == row["from_hub"]
                        and raw.get("to_hub") == row["to_hub"]
                    ):
                        _cart.set_qty(gi, ri, max(int(raw.get("qty") or 1), req_qty))
                        break
    return {"ok": ok, "message": msg, **_serialize_cart()}


@router.patch("/trade/cart/items")
def patch_trade_cart_item(payload: dict[str, Any]) -> dict[str, Any]:
    """修改贸易购物车条目数量或切换/设置 purchased 状态。"""
    _cart.load()
    gi = payload.get("group_index")
    ri = payload.get("row_index")
    if gi is None or ri is None:
        raise HTTPException(status_code=400, detail="请提供 group_index 与 row_index")
    gi_int, ri_int = int(gi), int(ri)
    changed = False
    if "qty" in payload and payload["qty"] is not None:
        changed = _cart.set_qty(gi_int, ri_int, int(payload["qty"])) or changed
    if payload.get("toggle_purchased"):
        changed = _cart.toggle_purchased(gi_int, ri_int) or changed
    elif "purchased" in payload:
        item = _cart.locate(gi_int, ri_int)
        if item is not None and bool(item.get("purchased")) != bool(payload["purchased"]):
            changed = _cart.toggle_purchased(gi_int, ri_int) or changed
    if not changed and _cart.locate(gi_int, ri_int) is None:
        raise HTTPException(status_code=404, detail="购物车条目不存在")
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
        raise HTTPException(status_code=404, detail="购物车条目不存在")
    return {"ok": True, "removed": removed_name, **_serialize_cart()}


@router.delete("/trade/cart/purchased")
def clear_purchased_cart_items() -> dict[str, Any]:
    """清理贸易购物车中已标记购买的条目。"""
    _cart.load()
    removed = _cart.clear_purchased()
    return {"ok": True, "removed_count": removed, **_serialize_cart()}
