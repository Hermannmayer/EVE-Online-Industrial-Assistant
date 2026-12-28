"""物品查询域价格路由共享的贸易中心报价与 ESI 实时订单拉取辅助函数。"""

from __future__ import annotations

import asyncio
import math
import threading
from collections.abc import Sequence
from typing import Any

from core.cache import TtlLRUCache
from core.constants import TRADE_HUB_IDS, TRADE_HUBS
from core.logger import log
from services.infra.database_manager import get_db
from services.infra.name_resolver import resolve_stations_by_ids

from .._i18n_text import text
from ._common import _table_exists

_ESI_BASE_URL = "https://esi.evetech.net/latest"

_ORDER_BOOK_ROWS = 10

_ORDER_CACHE_TTL_S = 300.0

_HUB_EMPIRE: dict[str, str] = {
    "Jita": "Caldari",
    "Amarr": "Amarr",
    "Dodixie": "Gallente",
    "Rens": "Minmatar",
    "Hek": "Minmatar",
}

_EMPIRE_ZH: dict[str, str] = {
    "Amarr": "艾玛",
    "Caldari": "加达里",
    "Gallente": "盖伦特",
    "Minmatar": "米玛塔尔",
}

_EMPIRE_TOKEN: dict[str, str] = {
    "Amarr": "ACCENT_YELLOW",
    "Caldari": "ACCENT_CYAN",
    "Gallente": "ACCENT_GREEN",
    "Minmatar": "ACCENT_RED",
}

_order_cache_lock = threading.Lock()

_order_book_cache = TtlLRUCache(max_size=256, ttl_seconds=int(_ORDER_CACHE_TTL_S))

_station_name_cache = TtlLRUCache(max_size=4096, ttl_seconds=3600)


def _best_index(values: Sequence[float], *, highest: bool) -> int:
    eligible = [v for v in values if v > 0]
    if not eligible:
        return -1
    target = max(eligible) if highest else min(eligible)
    for i, v in enumerate(values):
        if v > 0 and v == target:
            return i
    return -1


def _build_hub_prices(type_id: int) -> tuple[list[dict[str, Any]], str]:
    """查询 5 大贸易中心 ``MAX(fetch_time)`` 最新报价，计算归一化柱长与最优买卖标识。"""
    db = get_db()
    rows_by_rid: dict[int, dict[str, Any]] = {}
    if _table_exists("mkt", "market_prices"):
        rids = [int(TRADE_HUB_IDS[h]) for h in TRADE_HUBS if h in TRADE_HUB_IDS]
        if rids:
            ph = ",".join("?" * len(rids))
            raw_rows = db.query_all(
                "mkt",
                f"SELECT mp.region_id, mp.sell_price, mp.buy_price, mp.adjusted_price, "
                f"mp.buy_volume, mp.sell_volume, mp.fetch_time "
                f"FROM market_prices mp "
                f"JOIN ("
                f"  SELECT region_id, MAX(fetch_time) AS max_ft FROM market_prices "
                f"  WHERE type_id = ? AND region_id IN ({ph}) GROUP BY region_id"
                f") latest ON latest.region_id = mp.region_id AND COALESCE(mp.fetch_time, '') = COALESCE(latest.max_ft, '') "
                f"WHERE mp.type_id = ?",
                (type_id, *rids, type_id),
            )
            for raw in raw_rows:
                r = dict(raw)
                rows_by_rid[int(r.get("region_id") or 0)] = r

    buys: list[float] = []
    sells: list[float] = []
    hub_prices: list[dict[str, Any]] = []
    for hub in TRADE_HUBS:
        rid = int(TRADE_HUB_IDS[hub])
        hub_raw = rows_by_rid.get(rid, {})
        sp = float(hub_raw.get("sell_price") or 0.0)
        bp = float(hub_raw.get("buy_price") or 0.0)
        avg_p = (sp + bp) / 2.0 if (sp > 0 and bp > 0) else (sp or bp or float(hub_raw.get("adjusted_price") or 0.0))
        buys.append(bp)
        sells.append(sp)
        emp = _HUB_EMPIRE.get(hub, "")
        hub_prices.append(
            {
                "region_id": rid,
                "region_name": hub,
                "hub": hub,
                "empire": text(_EMPIRE_ZH.get(emp, emp), emp),
                "empire_token": _EMPIRE_TOKEN.get(emp, ""),
                "sell_price": sp,
                "buy_price": bp,
                "avg_price": avg_p,
                "buy_volume": int(hub_raw.get("buy_volume") or 0),
                "sell_volume": int(hub_raw.get("sell_volume") or 0),
                "fetch_time": str(hub_raw.get("fetch_time") or ""),
            }
        )

    max_buy = max(buys) if buys else 0.0
    max_sell = max(sells) if sells else 0.0
    best_buy_idx = _best_index(buys, highest=True)
    best_sell_idx = _best_index(sells, highest=False)
    for i, item in enumerate(hub_prices):
        item["buy_pos"] = (item["buy_price"] / max_buy) if max_buy > 0 else 0.0
        item["sell_pos"] = (item["sell_price"] / max_sell) if max_sell > 0 else 0.0
        item["best_buy"] = i == best_buy_idx
        item["best_sell"] = i == best_sell_idx

    parts: list[str] = []
    if best_buy_idx >= 0:
        b = hub_prices[best_buy_idx]
        parts.append(
            text(f"买价最高：{b['hub']} {b['buy_price']:,.2f}", f"Highest buy: {b['hub']} {b['buy_price']:,.2f}")
        )
    if best_sell_idx >= 0:
        s = hub_prices[best_sell_idx]
        parts.append(
            text(f"卖价最低：{s['hub']} {s['sell_price']:,.2f}", f"Lowest sell: {s['hub']} {s['sell_price']:,.2f}")
        )
    summary = (
        " · ".join(parts)
        if parts
        else text("该物品在 5 个贸易中心均无价格数据", "No price data for this item in any of the 5 trade hubs")
    )
    return hub_prices, summary


async def _fetch_esi_order_side(
    client: Any, url: str, type_id: int, order_type: str
) -> tuple[int | None, list[dict[str, Any]]]:
    base = f"{url}?type_id={type_id}&order_type={order_type}"
    status, first, headers = await client.fetch_state(f"{base}&page=1")
    if status is None:
        return None, []
    if status == 404:
        return 404, []
    try:
        pages = min(int(headers.get("X-Pages", 1)), 20)
    except (TypeError, ValueError):
        pages = 1
    rows: list[dict[str, Any]] = list(first or [])
    for page in range(2, pages + 1):
        st, chunk, _ = await client.fetch_state(f"{base}&page={page}")
        if st is None:
            return None, []
        rows.extend(chunk or [])
    return status, rows


async def _resolve_order_station_names(client: Any, location_ids: list[int]) -> None:
    need = [int(lid) for lid in location_ids if lid and _station_name_cache.get(str(int(lid))) is None]
    if not need:
        return
    try:
        local = resolve_stations_by_ids(set(need))
        for lid in need:
            name = (local.get(lid) or ("", ""))[0]
            if name:
                _station_name_cache.set(str(lid), str(name))
    except Exception:
        log.warning("本地空间站名解析失败 count=%s", len(need), exc_info=True)

    missing = [lid for lid in need if _station_name_cache.get(str(lid)) is None and lid < 1_000_000_000_000]
    if not missing:
        return
    url = f"{_ESI_BASE_URL}/universe/names/"
    for start in range(0, len(missing), 1000):
        chunk = missing[start : start + 1000]
        try:
            data = await client.post(url, json=chunk)
            if isinstance(data, list):
                for entry in data:
                    name = str(entry.get("name") or "")
                    if name and entry.get("id"):
                        _station_name_cache.set(str(int(entry["id"])), name)
        except Exception:
            log.debug("ESI /universe/names/ 批量解析空间站名失败", exc_info=True)


async def _fetch_live_orders_async(type_id: int, region_id: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    from services.esi.client import APIClient

    url = f"{_ESI_BASE_URL}/markets/{region_id}/orders/"
    async with APIClient(timeout=20) as client:
        (buy_status, buy_raw), (sell_status, sell_raw) = await asyncio.gather(
            _fetch_esi_order_side(client, url, type_id, "buy"),
            _fetch_esi_order_side(client, url, type_id, "sell"),
        )
        if buy_status is None or sell_status is None:
            raise RuntimeError(text("ESI 订单拉取失败（网络/限流）", "ESI order fetch failed (network/rate limit)"))

        def _order_price(o: dict[str, Any], fallback: float) -> float:
            raw_p = o.get("price")
            if raw_p is None or isinstance(raw_p, bool):
                return fallback
            try:
                fv = float(raw_p)
            except (TypeError, ValueError):
                return fallback
            return fv if math.isfinite(fv) else fallback

        def _order_id(o: dict[str, Any]) -> int:
            raw_id = o.get("order_id")
            if raw_id is None or isinstance(raw_id, bool):
                return 0
            try:
                return int(raw_id)
            except (TypeError, ValueError, OverflowError):
                return 0

        buy_top = sorted(buy_raw, key=lambda o: (-_order_price(o, -math.inf), _order_id(o)))[:_ORDER_BOOK_ROWS]
        sell_top = sorted(sell_raw, key=lambda o: (_order_price(o, math.inf), _order_id(o)))[:_ORDER_BOOK_ROWS]
        loc_ids = list({int(o.get("location_id") or 0) for o in buy_top + sell_top if o.get("location_id")})
        await _resolve_order_station_names(client, loc_ids)

    def _fmt(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for idx, o in enumerate(rows, start=1):
            lid = int(o.get("location_id") or 0)
            out.append(
                {
                    "rank": idx,
                    "order_id": int(o.get("order_id") or 0),
                    "price": float(o.get("price") or 0.0),
                    "volume_remain": int(o.get("volume_remain") or 0),
                    "volume_total": int(o.get("volume_total") or 0),
                    "location_id": lid,
                    "location_name": _station_name_cache.get(str(lid)) or str(lid),
                    "issued": str(o.get("issued") or ""),
                    "duration": int(o.get("duration") or 0),
                }
            )
        return out

    return _fmt(buy_top), _fmt(sell_top)
