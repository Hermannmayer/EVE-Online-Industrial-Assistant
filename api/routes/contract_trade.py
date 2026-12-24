"""合同市场、跨区套利与贸易购物车 API。"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from api.events import publish_event
from core.constants import TRADE_HUB_IDS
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
    hub_id = TRADE_HUB_IDS.get(region)
    if hub_id:
        return int(hub_id)
    if region.isdigit():
        return int(region)
    return int(TRADE_HUB_IDS["Jita"])


@router.get("/contracts")
def list_contracts(
    contract_type: str = "item_exchange",
    region_id: int | None = None,
    q: str = "",
    issuer: str = "",
    min_price: float | None = None,
    max_price: float | None = None,
    min_hours_left: float | None = None,
    blueprint_only: bool = False,
    limit: int = Query(default=500, ge=1, le=2000),
) -> dict[str, Any]:
    """查询本地缓存的公共合同列表（支持星域、关键字、发布者、价格区间、剩余时长与蓝图筛选）。"""
    db = get_db()
    exists = db.query_one("mkt", "SELECT name FROM sqlite_master WHERE type='table' AND name='public_contracts'")
    if not exists:
        return {"items": [], "counts": {"auction": 0, "item_exchange": 0, "courier": 0}}
    has_issuers = (
        db.query_one("mkt", "SELECT name FROM sqlite_master WHERE type='table' AND name='contract_issuers'") is not None
    )
    where = ["pc.type = ?"]
    params: list[Any] = [contract_type]
    if region_id is not None and region_id > 0:
        where.append("pc.region_id = ?")
        params.append(region_id)
    if q.strip():
        like = f"%{q.strip()}%"
        where.append("(pc.title LIKE ? OR CAST(pc.contract_id AS TEXT) LIKE ?)")
        params.extend([like, like])
    if issuer.strip():
        ilike = f"%{issuer.strip()}%"
        if has_issuers:
            where.append("(CAST(pc.issuer_id AS TEXT) LIKE ? OR COALESCE(ci.name, '') LIKE ?)")
            params.extend([ilike, ilike])
        else:
            where.append("CAST(pc.issuer_id AS TEXT) LIKE ?")
            params.append(ilike)
    if min_price is not None:
        where.append("pc.price >= ?")
        params.append(float(min_price))
    if max_price is not None and max_price > 0:
        where.append("pc.price <= ?")
        params.append(float(max_price))
    if blueprint_only and db.query_one(
        "mkt", "SELECT name FROM sqlite_master WHERE type='table' AND name='contract_items'"
    ):
        where.append(
            "pc.contract_id IN (SELECT DISTINCT contract_id FROM contract_items WHERE is_blueprint_copy = 1 OR material_efficiency > 0 OR time_efficiency > 0)"
        )

    if has_issuers:
        sql = (
            f"SELECT pc.*, ci.name AS issuer_name FROM public_contracts pc "
            f"LEFT JOIN contract_issuers ci ON ci.issuer_id = pc.issuer_id "
            f"WHERE {' AND '.join(where)} ORDER BY pc.price DESC LIMIT ?"
        )
    else:
        sql = f"SELECT pc.* FROM public_contracts pc WHERE {' AND '.join(where)} ORDER BY pc.price DESC LIMIT ?"
    params.append(limit)
    rows = [dict(r) for r in db.query_all("mkt", sql, tuple(params))]

    if min_hours_left is not None and min_hours_left > 0:
        now = datetime.now(UTC)
        filtered: list[dict[str, Any]] = []
        for r in rows:
            exp = str(r.get("date_expired") or "")
            if not exp:
                continue
            try:
                dt = datetime.fromisoformat(exp.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=UTC)
                hrs = (dt - now).total_seconds() / 3600.0
                if hrs >= min_hours_left:
                    filtered.append(r)
            except ValueError:
                filtered.append(r)
        rows = filtered

    counts_where = "WHERE region_id = ?" if (region_id is not None and region_id > 0) else ""
    counts_params = (region_id,) if (region_id is not None and region_id > 0) else ()
    counts_rows = [
        dict(r)
        for r in db.query_all(
            "mkt", f"SELECT type, COUNT(*) AS cnt FROM public_contracts {counts_where} GROUP BY type", counts_params
        )
    ]
    counts = {str(r["type"]): int(r["cnt"]) for r in counts_rows if r.get("type")}
    return {"items": rows, "counts": counts}


@router.get("/contracts/{contract_id}/items")
def get_contract_items(contract_id: int, region: str = "Jita") -> dict[str, Any]:
    """查询单份公共合同包含的物品明细并附带参考市价。"""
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
            prices = item_valuation_service.get_price_snapshot(tids, hub=region)
            for r in rows:
                tid = int(r.get("type_id") or 0)
                info = meta.get(tid, {})
                p = prices.get(tid, {})
                unit_price = float(p.get("sell_price") or p.get("buy_price") or 0.0)
                qty = int(r.get("quantity") or 1)
                r["name"] = info.get("zh_name") or info.get("en_name") or str(tid)
                r["en_name"] = info.get("en_name") or ""
                r["volume"] = float(info.get("volume") or 0.0)
                r["unit_price"] = unit_price
                r["total_value"] = round(unit_price * qty, 2)
    return {"contract_id": contract_id, "items": rows}


@router.get("/trade/rank")
def trade_rank(
    src_region: str = "Jita",
    dst_region: str = "Amarr",
    from_side: str = "sell",
    to_side: str = "sell",
    min_profit: float = 0.0,
    hide_unprofitable: bool = False,
    category: str = "",
    q: str = "",
    limit: int = Query(default=200, ge=1, le=500),
) -> dict[str, Any]:
    """基于本地 market_prices 快照计算跨贸易中心套利价差排行（支持买/卖单方向与分类筛选）。"""
    db = get_db()
    src_id = _resolve_hub_region_id(src_region)
    dst_id = _resolve_hub_region_id(dst_region)
    a_col = "a.buy_price" if from_side == "buy" else "a.sell_price"
    b_col = "b.buy_price" if to_side == "buy" else "b.sell_price"
    effective_min = max(min_profit, 0.01) if hide_unprofitable else min_profit

    sql = f"""
        SELECT
            a.type_id,
            a.sell_price AS src_sell,
            a.buy_price AS src_buy,
            b.sell_price AS dst_sell,
            b.buy_price AS dst_buy,
            {a_col} AS src_price,
            {b_col} AS dst_price,
            ({b_col} - {a_col}) AS spread,
            CASE WHEN {a_col} > 0 THEN (({b_col} - {a_col}) / {a_col} * 100.0) ELSE 0 END AS margin_pct
        FROM market_prices a
        JOIN market_prices b ON a.type_id = b.type_id
        WHERE a.region_id = ? AND b.region_id = ?
          AND {a_col} > 0 AND {b_col} > 0
          AND ({b_col} - {a_col}) >= ?
        ORDER BY spread DESC
        LIMIT ?
    """
    fetch_limit = min(limit * 4, 2000) if (category.strip() or q.strip()) else limit
    rows = [dict(r) for r in db.query_all("mkt", sql, (src_id, dst_id, effective_min, fetch_limit))]
    ids = [int(r["type_id"]) for r in rows]
    name_map: dict[int, dict[str, Any]] = {}
    if ids:
        info = db.query_by_ids(
            "ref",
            "SELECT type_id, zh_name, en_name, zh_group_name, volume FROM item WHERE type_id IN ({placeholders})",
            ids,
        )
        name_map = {int(i["type_id"]): dict(i) for i in info}

    kw = q.strip().lower()
    cat = category.strip()
    out: list[dict[str, Any]] = []
    categories_set: set[str] = set()
    for r in rows:
        meta = name_map.get(int(r["type_id"]), {})
        zh = str(meta.get("zh_name") or "")
        en = str(meta.get("en_name") or "")
        grp = str(meta.get("zh_group_name") or "")
        if grp:
            categories_set.add(grp)
        r["name"] = zh or en or str(r["type_id"])
        r["en_name"] = en
        r["category"] = grp
        r["volume"] = float(meta.get("volume") or 0.0)
        if cat and grp != cat:
            continue
        if kw and kw not in r["name"].lower() and kw not in en.lower() and kw != str(r["type_id"]):
            continue
        out.append(r)
        if len(out) >= limit:
            break

    hub_by_rid = {int(v): k for k, v in TRADE_HUB_IDS.items()}
    ft_rows = db.query_all(
        "mkt",
        "SELECT region_id, MAX(fetch_time) AS ft FROM market_prices WHERE region_id IN (?, ?) GROUP BY region_id",
        (src_id, dst_id),
    )
    fetch_times = {
        hub_by_rid.get(int(r["region_id"]), str(r["region_id"])): r["ft"] for r in ft_rows if r["region_id"] is not None
    }
    return {
        "src_region": src_region,
        "dst_region": dst_region,
        "from_side": from_side,
        "to_side": to_side,
        "items": out,
        "categories": sorted(categories_set),
        "fetch_times": fetch_times,
    }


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
            target_tid = int(row["id"])
            target_from_hub = str(row.get("from_hub") or "")
            target_to_hub = str(row.get("to_hub") or "")
            target_from_mode = str(row.get("from_mode") or "sell")
            target_to_mode = str(row.get("to_mode") or "buy")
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
                    ):
                        _cart.set_qty(gi, ri, max(int(raw.get("qty") or 1), req_qty))
                        matched = True
                        break
                if matched:
                    break
    if ok:
        publish_event("trade_cart_changed", {"action": "add", "type_id": int(row.get("id") or 0)})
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
        raise HTTPException(status_code=404, detail="购物车条目不存在")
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
