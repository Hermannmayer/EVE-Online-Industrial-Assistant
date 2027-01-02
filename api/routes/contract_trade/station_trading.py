"""蹲站做市扫描、角色分站税率配置与实盘订单簿验真 API。"""

from __future__ import annotations

import asyncio
import threading
import time
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Query

from core.cache_generation import get_cache_generation, register_cache_invalidator
from core.logger import log
from services.esi.character_trade_profile import resolve_character_trade_profile
from services.esi.client import APIClient
from services.esi.esi_oauth_service import ESI_BASE
from services.infra import name_resolver
from services.infra.database_manager import get_db
from services.market.trade_math import (
    calc_breakeven_relists,
    calc_fill_bias,
    calc_fill_ease,
    calc_price_deviation_pct,
    calc_unit_net_profit,
    infer_meta_group_id,
    next_buy_price,
    next_sell_price,
    satellite_hub_for_region,
    upwell_broker_rate,
)

from .schemas import _icon_url

router = APIRouter()

_ORDERBOOK_TTL_S = 90.0
_ORDERBOOK_CACHE_MAX = 256
_ORDERBOOK_CACHE: dict[tuple[int, int], tuple[float, list[dict[str, Any]]]] = {}
_ORDERBOOK_INFLIGHT: dict[tuple[int, int], asyncio.Task[list[dict[str, Any]]]] = {}
_ORDERBOOK_LOCK = asyncio.Lock()

_HISTORY_7D_TTL_S = 300.0
_HISTORY_7D_CACHE_MAX = 32
_HISTORY_7D_CACHE: dict[
    tuple[int, int, str], tuple[float, dict[int, tuple[float, float, float, float, float, int]]]
] = {}

_SCAN_CACHE_TTL_S = 120.0
_SCAN_CACHE_MAX = 64
_SCAN_CACHE: dict[tuple[Any, ...], tuple[float, dict[str, Any], list[dict[str, Any]]]] = {}
_HAS_DB_META_GROUPS: tuple[int, bool] | None = None


def has_db_meta_groups() -> bool:
    """探测 `reference.db.item.meta_group_id` 是否已填充（随数据同步代际自动失效）。"""
    global _HAS_DB_META_GROUPS
    gen = get_cache_generation()
    if _HAS_DB_META_GROUPS is not None and _HAS_DB_META_GROUPS[0] == gen:
        return _HAS_DB_META_GROUPS[1]
    row = get_db().query_one(
        "ref", "SELECT COUNT(*) AS cnt FROM item WHERE meta_group_id IS NOT NULL AND meta_group_id > 0"
    )
    val = bool(row and int(row["cnt"] or 0) > 0)
    _HAS_DB_META_GROUPS = (gen, val)
    return val


_ST_CACHE_LOCK = threading.RLock()


def _put_scan_cache(key: tuple[Any, ...], meta: dict[str, Any], rows: list[dict[str, Any]]) -> None:
    with _ST_CACHE_LOCK:
        if len(_SCAN_CACHE) >= _SCAN_CACHE_MAX:
            oldest_key = min(_SCAN_CACHE.items(), key=lambda kv: kv[1][0])[0]
            _SCAN_CACHE.pop(oldest_key, None)
        _SCAN_CACHE[key] = (time.monotonic(), meta, rows)


def invalidate_station_trading_caches() -> None:
    """清空蹲站做市扫描、7d 历史聚合、实时订单簿与 meta_group 探测缓存。"""
    global _HAS_DB_META_GROUPS
    with _ST_CACHE_LOCK:
        _SCAN_CACHE.clear()
        _HISTORY_7D_CACHE.clear()
        _HAS_DB_META_GROUPS = None
    _ORDERBOOK_CACHE.clear()


register_cache_invalidator(invalidate_station_trading_caches)


def get_region_7d_history_cached(region_id: int) -> dict[int, tuple[float, float, float, float, float, int]]:
    """按星域缓存 `price_history` 聚合结果（5 分钟 TTL + 数据同步代际失效）。

    优先使用相对该星域最新历史日期的近 7 天统计；若某物品近 7 天无记录，自动回退使用近 30 天记录，
    避免非吉他中心（如艾玛/多迪谢）因近 7 天覆盖不足被大量误截断。
    返回 `{type_id: (avg_price, max_high, min_low, total_vol, total_orders, days_cnt)}`。
    """
    from core.cache_generation import get_cache_generation

    rid = int(region_id)
    gen = get_cache_generation()
    now = time.monotonic()
    db = get_db()
    max_row = db.query_one("mkt", "SELECT MAX(date) AS max_d FROM price_history WHERE region_id = ?", (rid,))
    anchor_str = (
        str(max_row["max_d"])[:10] if (max_row and max_row["max_d"]) else datetime.now(UTC).strftime("%Y-%m-%d")
    )
    key = (rid, gen, anchor_str)
    with _ST_CACHE_LOCK:
        cached = _HISTORY_7D_CACHE.get(key)
    if cached and now - cached[0] < _HISTORY_7D_TTL_S:
        return cached[1]

    try:
        anchor_dt = datetime.strptime(anchor_str, "%Y-%m-%d").replace(tzinfo=UTC)
    except ValueError:
        anchor_dt = datetime.now(UTC)
    since_7d = (anchor_dt - timedelta(days=7)).strftime("%Y-%m-%d")
    since_30d = (anchor_dt - timedelta(days=30)).strftime("%Y-%m-%d")

    def _agg(since_date: str, window_days: int) -> dict[int, tuple[float, float, float, float, float, int]]:
        rows = db.query_all(
            "mkt",
            "SELECT type_id, "
            "       SUM(average * volume) / NULLIF(SUM(volume), 0) AS avg_price, "
            "       MAX(highest) AS max_high, "
            "       MIN(lowest) AS min_low, "
            "       SUM(volume) AS total_vol, "
            "       SUM(order_count) AS total_orders "
            "FROM price_history "
            "WHERE region_id = ? AND date >= ? "
            "GROUP BY type_id",
            (rid, since_date),
        )
        return {
            int(r["type_id"]): (
                float(r["avg_price"] or 0.0),
                float(r["max_high"] or 0.0),
                float(r["min_low"] or 0.0),
                float(r["total_vol"] or 0.0),
                float(r["total_orders"] or 0.0),
                window_days,
            )
            for r in rows
        }

    # 先加载近 30 天作为回退底表（除以 30），再以近 7 天覆盖（除以 7）
    out = _agg(since_30d, 30)
    out.update(_agg(since_7d, 7))
    with _ST_CACHE_LOCK:
        if len(_HISTORY_7D_CACHE) >= _HISTORY_7D_CACHE_MAX:
            oldest_key = min(_HISTORY_7D_CACHE.items(), key=lambda kv: kv[1][0])[0]
            _HISTORY_7D_CACHE.pop(oldest_key, None)
        _HISTORY_7D_CACHE[key] = (now, out)
    return out


_SORT_KEYS = frozenset(
    {
        "daily_net_profit",
        "net_margin_pct",
        "unit_net_profit",
        "daily_isk",
        "daily_volume",
        "daily_orders",
        "breakeven_relists",
        "rec_buy_price",
        "rec_sell_price",
        "fill_bias",
    }
)


def _parse_int_list(raw: str) -> list[int]:
    out: list[int] = []
    for part in (raw or "").split(","):
        s = part.strip()
        if s.isdigit():
            val = int(s)
            if val > 0:
                out.append(val)
    return sorted(set(out))


async def _fetch_orders_raw(region_id: int, type_id: int) -> list[dict[str, Any]]:
    url = f"{ESI_BASE}/markets/{region_id}/orders/?order_type=all&type_id={int(type_id)}"
    try:
        async with APIClient(timeout=15) as client:
            data = await client.fetch_raw(url)
    except Exception:
        log.warning("拉取实时订单簿失败 region=%s type=%s", region_id, type_id, exc_info=True)
        return []
    return [o for o in (data or []) if isinstance(o, dict)]


async def fetch_region_type_orders_cached(region_id: int, type_id: int) -> list[dict[str, Any]]:
    """按 `(region_id, type_id)` 拉取实时 ESI 订单簿，90s 内存 TTL + singleflight 并发去重。"""
    key = (int(region_id), int(type_id))
    now = time.monotonic()
    async with _ORDERBOOK_LOCK:
        cached = _ORDERBOOK_CACHE.get(key)
        if cached and now - cached[0] < _ORDERBOOK_TTL_S:
            return cached[1]
        task = _ORDERBOOK_INFLIGHT.get(key)
        if task is None:
            task = asyncio.create_task(_fetch_orders_raw(*key))
            _ORDERBOOK_INFLIGHT[key] = task
    try:
        orders = await task
    finally:
        async with _ORDERBOOK_LOCK:
            if _ORDERBOOK_INFLIGHT.get(key) is task:
                _ORDERBOOK_INFLIGHT.pop(key, None)
    if orders:
        async with _ORDERBOOK_LOCK:
            if len(_ORDERBOOK_CACHE) >= _ORDERBOOK_CACHE_MAX:
                oldest_key = min(_ORDERBOOK_CACHE.items(), key=lambda kv: kv[1][0])[0]
                _ORDERBOOK_CACHE.pop(oldest_key, None)
            _ORDERBOOK_CACHE[key] = (time.monotonic(), orders)
    return orders


@router.get("/trade/profile")
async def get_trade_profile(
    character_id: int | None = None,
    char_name: str | None = None,
    station_id: int | None = None,
    region_id: int | None = None,
) -> dict[str, Any]:
    """返回角色在指定空间站/星域的真实贸易税率、声望状态与卫星星城信息。"""
    return await resolve_character_trade_profile(
        character_id=character_id,
        char_name=char_name,
        station_id=station_id,
        region_id=region_id,
    )


@router.get("/station-trading/scan")
async def scan_station_trading(
    region_id: int = 10000002,
    source_id: str | None = None,
    character_id: int | None = None,
    char_name: str | None = None,
    use_satellite_buy: bool = False,
    satellite_owner_tax_pct: float = 0.0,
    buy_relists: int = Query(default=2, ge=0, le=50),
    sell_relists: int = Query(default=2, ge=0, le=50),
    max_position_isk: float = Query(default=100_000_000.0, ge=0.0),
    min_daily_isk: float = Query(default=50_000_000.0, ge=0.0),
    min_daily_orders: float = Query(default=5.0, ge=0.0),
    min_daily_volume: float = Query(default=0.0, ge=0.0),
    min_buy_price: float = Query(default=0.0, ge=0.0),
    max_buy_price: float = Query(default=0.0, ge=0.0),
    min_breakeven_relists: int = Query(default=0, ge=0),
    min_net_margin_pct: float = 3.0,
    filter_anomalies: bool = True,
    max_price_deviation_pct: float = Query(default=45.0, ge=5.0, le=500.0),
    max_margin_anomaly_pct: float = Query(default=60.0, ge=10.0, le=500.0),
    meta_groups: str = "",
    group_ids: str = "",
    balance_filter: str = "",
    q: str = "",
    sort_by: str = "daily_net_profit",
    sort_dir: str = "desc",
    limit: int = Query(default=500, ge=1, le=5000),
) -> dict[str, Any]:
    """纯本地蹲站做市扫描（强制 `manufacturable_only=False`，`< 100ms` 响应）。"""
    t0 = time.perf_counter()
    from core.cache_generation import get_cache_generation

    profile = await resolve_character_trade_profile(character_id=character_id, char_name=char_name, region_id=region_id)
    sales_tax = float(profile["sales_tax_rate"])
    npc_broker = float(profile["npc_broker_rate"])
    custom_fee_pct: float | None = None
    if source_id:
        from services.market.market_source_registry import get_source_broker_fee_pct

        custom_fee_pct = await asyncio.to_thread(get_source_broker_fee_pct, source_id)
    effective_base_broker = (custom_fee_pct / 100.0) if custom_fee_pct is not None else npc_broker
    abr_level = int(profile["advanced_broker_relations_level"])
    sat_hub = satellite_hub_for_region(region_id)
    buy_broker = (
        upwell_broker_rate(satellite_owner_tax_pct / 100.0)
        if (use_satellite_buy and sat_hub and custom_fee_pct is None)
        else effective_base_broker
    )
    sell_broker = effective_base_broker

    meta_filter = _parse_int_list(meta_groups)
    grp_filter = _parse_int_list(group_ids)
    kw = q.strip().lower()
    bf = balance_filter.strip().lower()
    sk = sort_by if sort_by in _SORT_KEYS else "daily_net_profit"
    reverse = str(sort_dir).lower() != "asc"

    cache_key = (
        get_cache_generation(),
        int(region_id),
        round(sales_tax, 6),
        round(buy_broker, 6),
        round(sell_broker, 6),
        abr_level,
        bool(use_satellite_buy and sat_hub),
        int(buy_relists),
        int(sell_relists),
        float(max_position_isk),
        float(min_daily_isk),
        float(min_daily_orders),
        float(min_daily_volume),
        float(min_buy_price),
        float(max_buy_price),
        int(min_breakeven_relists),
        float(min_net_margin_pct),
        bool(filter_anomalies),
        float(max_price_deviation_pct),
        float(max_margin_anomaly_pct),
        tuple(meta_filter),
        tuple(grp_filter),
        bf,
        kw,
    )
    with _ST_CACHE_LOCK:
        cached_hit = _SCAN_CACHE.get(cache_key)
    if cached_hit and (time.monotonic() - cached_hit[0]) < _SCAN_CACHE_TTL_S:
        sorted_rows = sorted(cached_hit[2], key=lambda x: float(x.get(sk) or 0.0), reverse=reverse)
        return {
            **cached_hit[1],
            "profile": profile,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "cached": True,
            "items": sorted_rows[:limit],
        }

    def _compute_sync() -> dict[str, Any]:
        history_map = get_region_7d_history_cached(region_id)
        use_sql_meta = bool(meta_filter and has_db_meta_groups())
        meta_filter_set = set(meta_filter)

        where = [
            "COALESCE(mp.buy_price, 0) > 0",
            "COALESCE(mp.sell_price, 0) > COALESCE(mp.buy_price, 0)",
        ]
        params: list[Any] = [int(region_id)]

        if use_sql_meta:
            ph = ",".join("?" for _ in meta_filter)
            where.append(f"i.meta_group_id IN ({ph})")
            params.extend(meta_filter)

        cte = ""
        join_grp = ""
        if grp_filter:
            ph = ",".join("?" for _ in grp_filter)
            cte = (
                f"WITH RECURSIVE grp(id) AS ("
                f"SELECT market_group_id FROM market_tree WHERE market_group_id IN ({ph}) "
                f"UNION SELECT m.market_group_id FROM market_tree m JOIN grp ON m.parent_group_id = grp.id"
                f") "
            )
            join_grp = "JOIN grp ON grp.id = i.market_group_id "
            params = [*grp_filter, *params]

        if kw:
            if kw.isdigit():
                where.append(
                    "(i.type_id = ? OR LOWER(COALESCE(i.zh_name,'')) LIKE ? OR LOWER(COALESCE(i.en_name,'')) LIKE ?)"
                )
                params.extend([int(kw), f"%{kw}%", f"%{kw}%"])
            else:
                where.append("(LOWER(COALESCE(i.zh_name,'')) LIKE ? OR LOWER(COALESCE(i.en_name,'')) LIKE ?)")
                params.extend([f"%{kw}%", f"%{kw}%"])

        sql = (
            f"{cte}"
            "SELECT i.type_id, i.zh_name, i.en_name, i.meta_group_id, i.volume, "
            "mp.buy_price, mp.sell_price, mp.buy_volume, mp.sell_volume "
            "FROM item i "
            f"{join_grp}"
            "JOIN mkt.market_prices mp ON mp.type_id = i.type_id AND mp.region_id = ? "
            "WHERE " + " AND ".join(where)
        )

        with get_db().connect("ref", "mkt") as conn:
            raw_rows = conn.execute(sql, params).fetchall()

        # 先用快速日成交额过滤，再做四位有效数字规整与盈利计算
        lang = name_resolver.current_item_language()
        results: list[dict[str, Any]] = []
        for r in raw_rows:
            tid = int(r[0])
            zh = str(r[1] or "")
            en = str(r[2] or "")
            raw_meta_id = int(r[3]) if r[3] is not None else None
            if meta_filter_set and not use_sql_meta:
                inferred_meta = infer_meta_group_id(raw_meta_id, en, zh)
                if inferred_meta not in meta_filter_set:
                    continue
            meta_id = raw_meta_id if raw_meta_id is not None else infer_meta_group_id(None, en, zh)
            h_info = history_map.get(tid)
            if not h_info:
                if min_daily_isk > 0:
                    continue
                daily_vol = 0.0
                daily_orders = 0.0
                buy_p = float(r[5] or 0.0)
                sell_p = float(r[6] or 0.0)
                avg_p = (buy_p + sell_p) / 2.0
                high_p = sell_p
                low_p = buy_p
            else:
                h_avg, h_high, h_low, total_vol, total_orders, h_days = h_info
                window_days = float(max(1, h_days))
                daily_vol = total_vol / window_days
                daily_orders = total_orders / window_days
                buy_p = float(r[5] or 0.0)
                sell_p = float(r[6] or 0.0)
                avg_p = h_avg if h_avg > 0 else ((buy_p + sell_p) / 2.0)
                high_p = h_high if h_high > 0 else sell_p
                low_p = h_low if h_low > 0 else buy_p
            daily_isk = daily_vol * avg_p
            if daily_isk < min_daily_isk:
                continue
            if daily_orders < min_daily_orders:
                continue
            if min_daily_volume > 0 and daily_vol < min_daily_volume:
                continue
            buy_vol = int(r[7] or 0)
            sell_vol = int(r[8] or 0)

            rec_buy = next_buy_price(buy_p)
            rec_sell = next_sell_price(sell_p)
            if rec_sell <= rec_buy:
                continue
            if min_buy_price > 0 and rec_buy < min_buy_price:
                continue
            if max_buy_price > 0 and rec_buy > max_buy_price:
                continue

            price_dev_pct = calc_price_deviation_pct(sell_p, avg_p) if h_info else 0.0
            unit_profit = calc_unit_net_profit(
                rec_buy,
                rec_sell,
                sales_tax=sales_tax,
                buy_broker_rate=buy_broker,
                sell_broker_rate=sell_broker,
                buy_relists=buy_relists,
                sell_relists=sell_relists,
                abr_level=abr_level,
            )
            net_margin = (unit_profit / rec_buy * 100.0) if rec_buy > 0 else 0.0
            if net_margin < min_net_margin_pct:
                continue
            if filter_anomalies and (net_margin > max_margin_anomaly_pct or price_dev_pct > max_price_deviation_pct):
                continue

            breakeven_r = calc_breakeven_relists(
                rec_buy,
                rec_sell,
                sales_tax=sales_tax,
                buy_broker_rate=buy_broker,
                sell_broker_rate=sell_broker,
                abr_level=abr_level,
            )
            if min_breakeven_relists > 0 and breakeven_r < min_breakeven_relists:
                continue
            fill_bias, balance_tag = calc_fill_bias(
                avg_p,
                high_p,
                low_p,
                avg_daily_isk=daily_isk,
                avg_daily_orders=daily_orders,
                min_daily_isk=min_daily_isk,
            )
            buy_fill_ease, sell_fill_ease = calc_fill_ease(
                fill_bias,
                daily_orders,
                avg_daily_isk=daily_isk,
                min_daily_isk=min_daily_isk,
            )
            if bf == "balanced" and balance_tag != "balanced":
                continue
            if bf == "easy_buy" and buy_fill_ease != "fast":
                continue
            if bf == "easy_sell" and sell_fill_ease != "fast":
                continue

            # 估计个人可吃到的日交易量（按总日均量 15% 与单品仓位上限双重约束，超预算直接跳过）
            if max_position_isk > 0 and rec_buy > 0:
                cap_qty = int(max_position_isk / rec_buy)
                if cap_qty < 1:
                    continue
            else:
                cap_qty = max(1, int(daily_vol * 0.15))
            suggested_qty = max(1, min(cap_qty, max(1, int(daily_vol * 0.15))))
            daily_net_profit = unit_profit * min(daily_vol * 0.15, max(1, suggested_qty))

            risk_flags: list[str] = []
            if breakeven_r < buy_relists + sell_relists + 2:
                risk_flags.append("low_breakeven_relists")
            if net_margin > max_margin_anomaly_pct or price_dev_pct > max_price_deviation_pct:
                risk_flags.append("wide_spread_anomaly")
            if balance_tag == "sell_heavy":
                risk_flags.append("sell_heavy")
            elif balance_tag == "buy_heavy":
                risk_flags.append("buy_heavy")
            if min(buy_vol, sell_vol) <= 0:
                risk_flags.append("thin_book")

            results.append(
                {
                    "type_id": tid,
                    "zh_name": zh,
                    "en_name": en,
                    "name": name_resolver.pick_item_name(zh, en, language=lang) or str(tid),
                    "icon_url": _icon_url(tid),
                    "meta_group_id": meta_id,
                    "buy_price": buy_p,
                    "sell_price": sell_p,
                    "rec_buy_price": rec_buy,
                    "rec_sell_price": rec_sell,
                    "unit_net_profit": round(unit_profit, 2),
                    "net_margin_pct": round(net_margin, 2),
                    "breakeven_relists": breakeven_r,
                    "daily_volume": round(daily_vol, 1),
                    "daily_orders": round(daily_orders, 1),
                    "daily_isk": round(daily_isk, 0),
                    "daily_net_profit": round(daily_net_profit, 0),
                    "fill_bias": fill_bias,
                    "buy_fill_ease": buy_fill_ease,
                    "sell_fill_ease": sell_fill_ease,
                    "price_deviation_pct": price_dev_pct,
                    "balance_tag": balance_tag,
                    "suggested_qty": suggested_qty,
                    "volume": float(r[4] or 0.0),
                    "risk_flags": risk_flags,
                }
            )

        meta_resp = {
            "region_id": int(region_id),
            "use_satellite_buy": bool(use_satellite_buy and sat_hub),
            "effective_buy_broker_rate": round(buy_broker, 6),
            "effective_sell_broker_rate": round(sell_broker, 6),
            "total_matched": len(results),
        }
        _put_scan_cache(cache_key, meta_resp, results)

        sorted_rows = sorted(results, key=lambda x: float(x.get(sk) or 0.0), reverse=reverse)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        return {
            **meta_resp,
            "profile": profile,
            "elapsed_ms": elapsed_ms,
            "cached": False,
            "items": sorted_rows[:limit],
        }

    return await asyncio.to_thread(_compute_sync)


@router.get("/station-trading/orderbook/{region_id}/{type_id}")
async def get_station_orderbook(region_id: int, type_id: int) -> dict[str, Any]:
    """按需拉取实时 ESI 订单簿（90s TTL + singleflight），返回买卖前 8 档与近 1h 竞争热度。"""
    raw_orders = await fetch_region_type_orders_cached(region_id, type_id)
    now = datetime.now(UTC)

    buys = [o for o in raw_orders if o.get("is_buy_order")]
    sells = [o for o in raw_orders if not o.get("is_buy_order")]
    buys.sort(key=lambda o: float(o.get("price") or 0.0), reverse=True)
    sells.sort(key=lambda o: float(o.get("price") or 0.0))

    def _fmt_side(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
        out: list[dict[str, Any]] = []
        recent_1h = 0
        for idx, o in enumerate(rows[:8]):
            issued_str = str(o.get("issued") or "")
            mins_ago: int | None = None
            if issued_str:
                try:
                    dt = datetime.fromisoformat(issued_str.replace("Z", "+00:00"))
                    mins_ago = max(0, int((now - dt).total_seconds() // 60))
                    if idx < 5 and mins_ago <= 60:
                        recent_1h += 1
                except ValueError:
                    mins_ago = None
            loc_id = int(o.get("location_id") or 0)
            out.append(
                {
                    "order_id": int(o.get("order_id") or 0),
                    "price": float(o.get("price") or 0.0),
                    "volume_remain": int(o.get("volume_remain") or 0),
                    "min_volume": int(o.get("min_volume") or 1),
                    "location_id": loc_id,
                    "is_structure": loc_id >= 1_000_000_000_000,
                    "range": str(o.get("range") or "station"),
                    "issued": issued_str,
                    "updated_minutes_ago": mins_ago,
                }
            )
        return out, recent_1h

    top_buys, buy_comp_1h = _fmt_side(buys)
    top_sells, sell_comp_1h = _fmt_side(sells)
    comp_total = buy_comp_1h + sell_comp_1h
    comp_tag = "mild" if comp_total <= 2 else ("active" if comp_total <= 6 else "fierce")

    best_buy = top_buys[0]["price"] if top_buys else 0.0
    best_sell = top_sells[0]["price"] if top_sells else 0.0

    return {
        "region_id": int(region_id),
        "type_id": int(type_id),
        "best_buy": best_buy,
        "best_sell": best_sell,
        "rec_buy_price": next_buy_price(best_buy) if best_buy > 0 else 0.0,
        "rec_sell_price": next_sell_price(best_sell) if best_sell > 0 else 0.0,
        "buy_order_count": len(buys),
        "sell_order_count": len(sells),
        "competition_1h": comp_total,
        "buy_competition_1h": buy_comp_1h,
        "sell_competition_1h": sell_comp_1h,
        "competition_tag": comp_tag,
        "buys": top_buys,
        "sells": top_sells,
    }
