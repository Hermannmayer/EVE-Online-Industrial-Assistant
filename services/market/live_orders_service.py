"""ESI 实时盘口订单拉取与空间站名称解析服务（供查询路由与 AI 工具共享）。"""

from __future__ import annotations

import asyncio
import math
from typing import Any

from core.cache import TtlLRUCache
from core.logger import log
from services.infra.name_resolver import resolve_stations_by_ids

_ESI_BASE_URL = "https://esi.evetech.net/latest"
_ORDER_BOOK_ROWS = 10
_station_name_cache = TtlLRUCache(max_size=2048, ttl_seconds=3600)


def invalidate_station_name_cache() -> None:
    """清空空间站名称内存缓存。"""
    _station_name_cache.invalidate()


async def fetch_esi_order_side(
    client: Any, url: str, type_id: int, order_type: str
) -> tuple[int | None, list[dict[str, Any]]]:
    """拉取单侧（buy/sell）ESI 市场订单，最多翻页 20 页。"""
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


async def resolve_order_station_names(client: Any, location_ids: list[int]) -> None:
    """优先从本地静态库解析空间站名，未命中的 NPC 空间站批量回查 ESI `/universe/names/`。"""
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


async def fetch_live_orders_async(
    type_id: int,
    region_id: int,
    *,
    error_message: str = "ESI 订单拉取失败（网络/限流）",
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """并发拉取指定物品在星域内的实时买卖盘口并附带空间站名。"""
    from services.esi.client import APIClient

    url = f"{_ESI_BASE_URL}/markets/{region_id}/orders/"
    async with APIClient(timeout=20) as client:
        (buy_status, buy_raw), (sell_status, sell_raw) = await asyncio.gather(
            fetch_esi_order_side(client, url, type_id, "buy"),
            fetch_esi_order_side(client, url, type_id, "sell"),
        )
        if buy_status is None or sell_status is None:
            raise RuntimeError(error_message)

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
        await resolve_order_station_names(client, loc_ids)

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


__all__ = [
    "fetch_esi_order_side",
    "fetch_live_orders_async",
    "invalidate_station_name_cache",
    "resolve_order_station_names",
]
