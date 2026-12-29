"""关注列表本地查询与条目 enrich 的私有 helper。"""

from __future__ import annotations

from typing import Any

from .schemas import (
    _DEFAULT_REGION_ID,
    _REGION_NAME_BY_ID,
    _latest_prices_map,
    _parse_pos_float_opt,
    _resolve_region_id,
    _table_exists,
)


def _watchlist_table_name() -> str | None:
    if _table_exists("user", "watchlist_items"):
        return "watchlist_items"
    if _table_exists("user", "watchlist"):
        return "watchlist"
    return None


def _resolve_added_price(type_id: int, region_id: int) -> float | None:
    candidates = [int(region_id)]
    if _DEFAULT_REGION_ID not in candidates:
        candidates.append(_DEFAULT_REGION_ID)
    for rid in candidates:
        prices = _latest_prices_map([int(type_id)], rid)
        sell = prices.get(int(type_id), {}).get("sell_price")
        if sell is not None and float(sell) > 0:
            return float(sell)
    return None


def _find_watchlist_row(db: Any, table: str, item_id: int) -> dict[str, Any] | None:
    row = db.query_one("user", f"SELECT * FROM {table} WHERE id = ? LIMIT 1", (int(item_id),))
    return dict(row) if row is not None else None


def _enrich_watchlist_row(
    r: dict[str, Any],
    names: dict[int, str],
    prices_by_region: dict[int, dict[int, dict[str, Any]]],
    default_rid: int,
) -> dict[str, Any]:
    tid = int(r.get("type_id") or 0)
    rid = int(r.get("region_id") or _resolve_region_id(r.get("region"), None) or default_rid)
    p = prices_by_region.get(rid, {}).get(tid, {})
    buy_th = _parse_pos_float_opt(r.get("price_threshold_buy", r.get("buy_threshold")))
    sell_th = _parse_pos_float_opt(r.get("price_threshold_sell", r.get("sell_threshold")))
    last_buy = _parse_pos_float_opt(p.get("buy_price", r.get("last_buy_price")))
    last_sell = _parse_pos_float_opt(p.get("sell_price", r.get("last_sell_price")))
    added_price = _parse_pos_float_opt(r.get("added_price"))

    added_chg_pct: float | None = None
    if added_price and added_price > 0 and last_sell and last_sell > 0:
        added_chg_pct = round((last_sell - added_price) / added_price * 100.0, 2)

    buy_trigger_mode = str(r.get("buy_trigger_mode") or "sell").strip().lower()
    if buy_trigger_mode not in ("sell", "buy"):
        buy_trigger_mode = "sell"
    buy_ref_price = last_sell if buy_trigger_mode == "sell" else last_buy

    buy_dist_pct: float | None = None
    if buy_th and buy_th > 0 and buy_ref_price and buy_ref_price > 0:
        buy_dist_pct = round((buy_ref_price - buy_th) / buy_th * 100.0, 2)

    sell_dist_pct: float | None = None
    if sell_th and sell_th > 0 and last_sell and last_sell > 0:
        sell_dist_pct = round((sell_th - last_sell) / sell_th * 100.0, 2)

    buy_hit = bool(
        buy_th is not None
        and buy_th > 0
        and buy_ref_price is not None
        and buy_ref_price > 0
        and buy_ref_price <= buy_th
    )
    sell_hit = bool(
        sell_th is not None and sell_th > 0 and last_sell is not None and last_sell > 0 and last_sell >= sell_th
    )
    alert_triggered = buy_hit or sell_hit
    if buy_hit and sell_hit:
        alert_side = "both"
    elif buy_hit:
        alert_side = "buy"
    elif sell_hit:
        alert_side = "sell"
    else:
        alert_side = None

    note_val = str(r.get("note") or "")
    return {
        **r,
        "name": names.get(tid, f"Type #{tid}"),
        "icon_url": f"/api/icons/{tid}.png" if tid > 0 else "",
        "region": r.get("region") or _REGION_NAME_BY_ID.get(rid, str(rid)),
        "region_id": rid,
        "note": note_val,
        "notes": note_val,
        "price_threshold_buy": buy_th,
        "price_threshold_sell": sell_th,
        "buy_trigger_mode": buy_trigger_mode,
        "buy_threshold": buy_th,
        "sell_threshold": sell_th,
        "added_price": added_price,
        "added_chg_pct": added_chg_pct,
        "last_buy_price": last_buy,
        "last_sell_price": last_sell,
        "buy_dist_pct": buy_dist_pct,
        "sell_dist_pct": sell_dist_pct,
        "alert_triggered": alert_triggered,
        "alert_side": alert_side,
    }
