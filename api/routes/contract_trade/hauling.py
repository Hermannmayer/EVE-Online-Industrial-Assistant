"""跨区跑商扫描与实时订单簿深度撮合验真 API。"""

from __future__ import annotations

import asyncio
import math
import threading
import time
from typing import Any

from fastapi import APIRouter, Query

from core.cache_generation import register_cache_invalidator
from core.constants import TRADE_HUB_SYSTEM_IDS
from services.esi.character_trade_profile import resolve_character_trade_profile
from services.infra import name_resolver
from services.infra.database_manager import get_db
from services.market import logistics
from services.market.system_kills_service import get_system_kill_map
from services.market.trade_math import (
    calc_fill_bias,
    calc_fill_ease,
    calc_price_deviation_pct,
    calc_unit_net_profit,
    infer_meta_group_id,
    satellite_hub_for_region,
)

from .schemas import _icon_url, _resolve_hub_region_id
from .station_trading import (
    _parse_int_list,
    fetch_region_type_orders_cached,
    get_region_7d_history_cached,
    has_db_meta_groups,
)

router = APIRouter()

_HAULING_CACHE_TTL_S = 120.0
_HAULING_CACHE_MAX = 64
_HAULING_CACHE_LOCK = threading.RLock()
_HAULING_CACHE: dict[tuple[Any, ...], tuple[float, dict[str, Any], list[dict[str, Any]]]] = {}


def _put_hauling_cache(key: tuple[Any, ...], meta: dict[str, Any], rows: list[dict[str, Any]]) -> None:
    with _HAULING_CACHE_LOCK:
        if len(_HAULING_CACHE) >= _HAULING_CACHE_MAX:
            oldest_key = min(_HAULING_CACHE.items(), key=lambda kv: kv[1][0])[0]
            _HAULING_CACHE.pop(oldest_key, None)
        _HAULING_CACHE[key] = (time.monotonic(), meta, rows)


def invalidate_hauling_cache() -> None:
    """清空跨区跑商扫描内存缓存。"""
    with _HAULING_CACHE_LOCK:
        _HAULING_CACHE.clear()


register_cache_invalidator(invalidate_hauling_cache)


_HUB_SYS_BY_REGION: dict[int, int] = {
    10000002: TRADE_HUB_SYSTEM_IDS["Jita"],
    10000043: TRADE_HUB_SYSTEM_IDS["Amarr"],
    10000032: TRADE_HUB_SYSTEM_IDS["Dodixie"],
    10000030: TRADE_HUB_SYSTEM_IDS["Rens"],
    10000042: TRADE_HUB_SYSTEM_IDS["Hek"],
}

_STRATEGY_SIDES: dict[str, tuple[str, str, bool, bool]] = {
    # strategy: (src_col, dst_col, src_is_maker, dst_is_maker)
    "instant_flip": ("sell_price", "buy_price", False, False),
    "hub_seeding": ("sell_price", "sell_price", False, True),
    "slow_buy": ("buy_price", "sell_price", True, True),
}


def _sort_hauling_rows(rows: list[dict[str, Any]], key: str, reverse: bool) -> list[dict[str, Any]]:
    valid: list[tuple[float, dict[str, Any]]] = []
    missing: list[dict[str, Any]] = []
    for x in rows:
        v = x.get(key)
        if v is None:
            missing.append(x)
        else:
            valid.append((float(v), x))
    valid.sort(key=lambda pair: pair[0], reverse=reverse)
    return [pair[1] for pair in valid] + missing


_SORT_KEYS = frozenset(
    {
        "turnover_score",
        "isk_per_jump",
        "trip_net_profit",
        "isk_per_m3_jump",
        "net_margin_pct",
        "unit_net_profit",
        "src_price",
        "dst_price",
        "suggested_qty",
        "cargo_m3",
        "total_cost_isk",
        "est_days_to_sell",
        "dst_daily_orders",
        "dst_backlog_days",
    }
)


@router.get("/hauling/scan")
async def scan_hauling(
    src_region: str = "Jita",
    dst_region: str = "Amarr",
    strategy: str = "hub_seeding",
    ship_capacity_m3: float = Query(default=62500.0, gt=0.0),
    max_collateral_isk: float = Query(default=1_500_000_000.0, gt=0.0),
    budget_isk: float = Query(default=1_000_000_000.0, gt=0.0),
    max_single_item_budget_pct: float = Query(default=25.0, gt=0.0, le=100.0),
    target_sell_days: float = Query(default=3.0, gt=0.0, le=30.0),
    max_sell_days: float = Query(default=7.0, ge=0.0, le=365.0),
    courier_isk_per_m3: float = Query(default=0.0, ge=0.0),
    courier_isk_per_jump: float = Query(default=0.0, ge=0.0),
    courier_collateral_pct: float = Query(default=0.0, ge=0.0, le=10.0),
    avoid_lowsec: bool = True,
    avoid_gank_systems: bool = True,
    filter_anomalies: bool = True,
    max_price_deviation_pct: float = Query(default=35.0, ge=5.0, le=500.0),
    character_id: int | None = None,
    char_name: str | None = None,
    meta_groups: str = "",
    group_ids: str = "",
    min_daily_isk: float = Query(default=10_000_000.0, ge=0.0),
    min_dst_daily_orders: float = Query(default=3.0, ge=0.0),
    min_dst_daily_vol: float = Query(default=0.0, ge=0.0),
    max_backlog_days: float = Query(default=0.0, ge=0.0),
    min_trip_profit: float = Query(default=0.0, ge=0.0),
    max_unit_volume: float = Query(default=0.0, ge=0.0),
    min_net_margin_pct: float = 0.0,
    q: str = "",
    sort_by: str = "turnover_score",
    sort_dir: str = "desc",
    limit: int = Query(default=500, ge=1, le=5000),
) -> dict[str, Any]:
    """跨区跑商全品类扫描（绝不估算耗时，仅输出精确 jumps / ISK/跳 / ISK/(m³·跳)）。"""
    t0 = time.perf_counter()
    from core.cache_generation import get_cache_generation

    src_id = _resolve_hub_region_id(src_region)
    dst_id = _resolve_hub_region_id(dst_region)
    strat = strategy if strategy in _STRATEGY_SIDES else "hub_seeding"
    src_col, dst_col, src_maker, dst_maker = _STRATEGY_SIDES[strat]
    src_vol_col = "sell_volume" if src_col == "sell_price" else "buy_volume"
    dst_vol_col = "sell_volume" if dst_col == "sell_price" else "buy_volume"

    profile = await resolve_character_trade_profile(character_id=character_id, char_name=char_name, region_id=dst_id)
    sales_tax = float(profile["sales_tax_rate"])
    broker = float(profile["npc_broker_rate"])
    buy_broker = broker if src_maker else 0.0
    sell_broker = broker if dst_maker else 0.0

    meta_filter = _parse_int_list(meta_groups)
    grp_filter = _parse_int_list(group_ids)
    kw = q.strip().lower()
    sk = sort_by if sort_by in _SORT_KEYS else "turnover_score"
    reverse = str(sort_dir).lower() != "asc"

    cache_key = (
        get_cache_generation(),
        src_id,
        dst_id,
        strat,
        round(sales_tax, 6),
        round(buy_broker, 6),
        round(sell_broker, 6),
        float(ship_capacity_m3),
        float(max_collateral_isk),
        float(budget_isk),
        float(max_single_item_budget_pct),
        float(target_sell_days),
        float(max_sell_days),
        float(courier_isk_per_m3),
        float(courier_isk_per_jump),
        float(courier_collateral_pct),
        bool(avoid_lowsec),
        bool(avoid_gank_systems),
        bool(filter_anomalies),
        float(max_price_deviation_pct),
        float(min_daily_isk),
        float(min_dst_daily_orders),
        float(min_dst_daily_vol),
        float(max_backlog_days),
        float(min_trip_profit),
        float(max_unit_volume),
        float(min_net_margin_pct),
        tuple(meta_filter),
        tuple(grp_filter),
        kw,
    )
    with _HAULING_CACHE_LOCK:
        cached_hit = _HAULING_CACHE.get(cache_key)
    if cached_hit and (time.monotonic() - cached_hit[0]) < _HAULING_CACHE_TTL_S:
        sorted_rows = _sort_hauling_rows(cached_hit[2], sk, reverse)
        return {
            **cached_hit[1],
            "profile": profile,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "cached": True,
            "items": sorted_rows[:limit],
        }

    def _compute_sync() -> dict[str, Any]:
        src_sys = _HUB_SYS_BY_REGION.get(src_id, TRADE_HUB_SYSTEM_IDS["Jita"])
        dst_sys = _HUB_SYS_BY_REGION.get(dst_id, TRADE_HUB_SYSTEM_IDS["Amarr"])
        kill_map = get_system_kill_map() if avoid_gank_systems else {}
        route = logistics.compute_safe_route(
            src_sys,
            dst_sys,
            highsec_only=avoid_lowsec,
            gank_kill_threshold=5 if avoid_gank_systems else 0,
            kill_map=kill_map,
        )
        raw_jumps = route.get("jumps")
        route_unreachable = raw_jumps is None
        jumps: int | None = int(raw_jumps) if raw_jumps is not None else None
        if route_unreachable:
            meta_unreachable = {
                "src_region": src_region,
                "dst_region": dst_region,
                "src_region_id": src_id,
                "dst_region_id": dst_id,
                "strategy": strat,
                "jumps": None,
                "route_unreachable": True,
                "high_risk_systems": route.get("high_risk_systems") or [],
                "dst_history_coverage": 0,
                "total_matched": 0,
            }
            return {
                **meta_unreachable,
                "profile": profile,
                "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "cached": False,
                "items": [],
            }

        history_map = get_region_7d_history_cached(dst_id)
        use_sql_meta = bool(meta_filter and has_db_meta_groups())
        meta_filter_set = set(meta_filter)

        cte = ""
        join_grp = ""
        params: list[Any] = [src_id, dst_id]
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

        where = [
            f"COALESCE(a.{src_col}, 0) > 0",
            f"COALESCE(b.{dst_col}, 0) > 0",
            "COALESCE(i.volume, 0) > 0",
        ]
        if use_sql_meta:
            ph = ",".join("?" for _ in meta_filter)
            where.append(f"i.meta_group_id IN ({ph})")
            params.extend(meta_filter)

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
            f"SELECT i.type_id, i.zh_name, i.en_name, i.meta_group_id, i.volume, "
            f"a.{src_col}, b.{dst_col}, a.{src_vol_col}, b.{dst_vol_col} "
            "FROM item i "
            f"{join_grp}"
            "JOIN mkt.market_prices a ON a.type_id = i.type_id AND a.region_id = ? "
            "JOIN mkt.market_prices b ON b.type_id = i.type_id AND b.region_id = ? "
            "WHERE " + " AND ".join(where)
        )

        with get_db().connect("ref", "mkt") as conn:
            raw_rows = conn.execute(sql, params).fetchall()

        cap_isk = min(budget_isk, max_collateral_isk)
        single_cap_isk = max(1.0, cap_isk * (max_single_item_budget_pct / 100.0))
        col_rate = courier_collateral_pct / 100.0
        is_instant = strat == "instant_flip"
        lang = name_resolver.current_item_language()
        items: list[dict[str, Any]] = []

        for r in raw_rows:
            src_p = float(r[5] or 0.0)
            dst_p = float(r[6] or 0.0)
            if dst_p <= src_p:
                continue
            zh = str(r[1] or "")
            en = str(r[2] or "")
            raw_meta_id = int(r[3]) if r[3] is not None else None
            if meta_filter_set and not use_sql_meta:
                if infer_meta_group_id(raw_meta_id, en, zh) not in meta_filter_set:
                    continue
            meta_id = raw_meta_id if raw_meta_id is not None else infer_meta_group_id(None, en, zh)
            tid = int(r[0])
            h_info = history_map.get(tid)
            if h_info:
                h_avg, h_high, h_low, total_vol, total_orders, h_days = h_info
                window_days = float(max(1, h_days))
                dst_daily_vol = total_vol / window_days
                dst_daily_orders = total_orders / window_days
                dst_7d_avg = h_avg if h_avg > 0 else dst_p
                dst_daily_isk = dst_daily_vol * dst_7d_avg
                dst_fill_bias, _ = calc_fill_bias(
                    dst_7d_avg,
                    h_high if h_high > 0 else dst_p,
                    h_low if h_low > 0 else src_p,
                    avg_daily_isk=dst_daily_isk,
                    avg_daily_orders=dst_daily_orders,
                    min_daily_isk=min_daily_isk,
                )
                _, dst_fill_ease = calc_fill_ease(
                    dst_fill_bias,
                    dst_daily_orders,
                    avg_daily_isk=dst_daily_isk,
                    min_daily_isk=min_daily_isk,
                )
            else:
                dst_daily_vol = 0.0
                dst_daily_orders = 0.0
                dst_7d_avg = 0.0
                dst_daily_isk = 0.0
                dst_fill_bias = 0.5
                dst_fill_ease = "slow"

            if not is_instant:
                if min_daily_isk > 0 and dst_daily_isk < min_daily_isk:
                    continue
                if min_dst_daily_orders > 0 and dst_daily_orders < min_dst_daily_orders:
                    continue
                if min_dst_daily_vol > 0 and dst_daily_vol < min_dst_daily_vol:
                    continue

            unit_vol = float(r[4] or 0.0)
            if unit_vol > ship_capacity_m3:
                continue
            if max_unit_volume > 0 and unit_vol > max_unit_volume:
                continue
            src_avail = max(0, int(r[7] or 0))
            dst_avail = max(0, int(r[8] or 0))

            if is_instant and dst_avail <= 0:
                continue

            # 价格偏离度：检测扫空卖单挂天价的操纵钓鱼单
            price_dev_pct = calc_price_deviation_pct(dst_p, dst_7d_avg) if dst_7d_avg > 0 else 0.0
            avg_profit_check = (
                calc_unit_net_profit(
                    src_p,
                    dst_7d_avg,
                    sales_tax=sales_tax,
                    buy_broker_rate=buy_broker,
                    sell_broker_rate=sell_broker,
                )
                if (not is_instant and dst_7d_avg > 0)
                else 1.0
            )
            is_price_spike = (not is_instant) and (
                price_dev_pct > max_price_deviation_pct or (dst_7d_avg > 0 and avg_profit_check <= 0)
            )
            if filter_anomalies and is_price_spike:
                continue

            # 运费折算：初算按舱容估算用于确定数量，最终按实际装载体积（cargo_m3）精确分摊固定跳费
            eff_jumps = max(1, jumps) if jumps is not None else 1
            per_m3_from_jump = (courier_isk_per_jump * eff_jumps) / max(1.0, ship_capacity_m3)
            freight_unit = unit_vol * (courier_isk_per_m3 + per_m3_from_jump) + src_p * col_rate
            unit_profit = calc_unit_net_profit(
                src_p,
                dst_p,
                sales_tax=sales_tax,
                buy_broker_rate=buy_broker,
                sell_broker_rate=sell_broker,
                extra_unit_cost=freight_unit,
            )
            if unit_profit <= 0:
                continue
            net_margin = (unit_profit / src_p * 100.0) if src_p > 0 else 0.0
            if net_margin < min_net_margin_pct:
                continue

            cap_vol_qty = math.floor(ship_capacity_m3 / unit_vol) if unit_vol > 0 else 1
            cap_isk_qty = math.floor(single_cap_isk / src_p) if src_p > 0 else 1
            if cap_vol_qty < 1 or cap_isk_qty < 1:
                continue
            avail_cap = src_avail if (not src_maker and src_avail > 0) else cap_isk_qty

            if is_instant:
                suggested_qty = max(1, min(dst_avail, avail_cap, cap_vol_qty, cap_isk_qty))
                est_days = 0.0
                dst_backlog_days = 0.0
            else:
                demand_qty = math.floor(dst_daily_vol * 0.25 * target_sell_days) if dst_daily_vol > 0 else 1
                suggested_qty = max(1, min(max(1, demand_qty), avail_cap, cap_vol_qty, cap_isk_qty))
                est_days = round(suggested_qty / max(0.1, dst_daily_vol * 0.25), 1) if dst_daily_vol > 0 else 99.0
                if max_sell_days > 0 and est_days > max_sell_days:
                    continue
                dst_backlog_days = round(dst_avail / max(0.1, dst_daily_vol), 1) if dst_daily_vol > 0 else 99.0
                if max_backlog_days > 0 and dst_backlog_days > max_backlog_days:
                    continue

            cargo_m3 = suggested_qty * unit_vol
            if courier_isk_per_jump > 0 and jumps is not None and jumps > 0 and cargo_m3 > 0:
                per_m3_from_jump_actual = (courier_isk_per_jump * jumps) / cargo_m3
                freight_unit_actual = unit_vol * (courier_isk_per_m3 + per_m3_from_jump_actual) + src_p * col_rate
                unit_profit = calc_unit_net_profit(
                    src_p,
                    dst_p,
                    sales_tax=sales_tax,
                    buy_broker_rate=buy_broker,
                    sell_broker_rate=sell_broker,
                    extra_unit_cost=freight_unit_actual,
                )
                if unit_profit <= 0:
                    continue
                net_margin = (unit_profit / src_p * 100.0) if src_p > 0 else 0.0
                if net_margin < min_net_margin_pct:
                    continue

            trip_net_profit = suggested_qty * unit_profit
            if min_trip_profit > 0 and trip_net_profit < min_trip_profit:
                continue
            isk_per_jump: float | None = (trip_net_profit / eff_jumps) if jumps is not None else None
            isk_per_m3_jump: float | None = (
                (unit_profit / max(0.01, unit_vol * eff_jumps)) if jumps is not None else None
            )

            # 实战周转推荐分：兼顾单趟净利、日均成交热度与清仓速度
            if is_instant:
                turnover_score = trip_net_profit * 1.5
            else:
                velocity_mult = min(3.0, math.sqrt(max(1.0, dst_daily_orders)) / max(1.0, est_days + 0.5))
                turnover_score = trip_net_profit * velocity_mult

            risk_flags: list[str] = []
            if is_price_spike:
                risk_flags.append("price_spike")
            if not is_instant and dst_backlog_days > 30.0:
                risk_flags.append("high_backlog")
            if dst_avail <= 0 or (not src_maker and src_avail < suggested_qty):
                risk_flags.append("thin_book")

            items.append(
                {
                    "type_id": tid,
                    "zh_name": zh,
                    "en_name": en,
                    "name": name_resolver.pick_item_name(zh, en, language=lang) or str(tid),
                    "icon_url": _icon_url(tid),
                    "meta_group_id": meta_id,
                    "unit_volume": unit_vol,
                    "src_price": src_p,
                    "dst_price": dst_p,
                    "dst_7d_avg": round(dst_7d_avg, 2),
                    "price_deviation_pct": price_dev_pct,
                    "src_avail_vol": src_avail,
                    "dst_avail_vol": dst_avail,
                    "dst_daily_vol": round(dst_daily_vol, 1),
                    "dst_daily_orders": round(dst_daily_orders, 1),
                    "dst_daily_isk": round(dst_daily_isk, 0),
                    "dst_backlog_days": dst_backlog_days,
                    "dst_fill_ease": "fast" if is_instant else dst_fill_ease,
                    "unit_net_profit": round(unit_profit, 2),
                    "net_margin_pct": round(net_margin, 2),
                    "suggested_qty": suggested_qty,
                    "cargo_m3": round(cargo_m3, 2),
                    "total_cost_isk": round(suggested_qty * src_p, 0),
                    "trip_net_profit": round(trip_net_profit, 0),
                    "jumps": jumps,
                    "isk_per_jump": round(isk_per_jump, 0) if isk_per_jump is not None else None,
                    "isk_per_m3_jump": round(isk_per_m3_jump, 2) if isk_per_m3_jump is not None else None,
                    "est_days_to_sell": est_days,
                    "turnover_score": round(turnover_score, 0),
                    "risk_flags": risk_flags,
                }
            )

        meta_resp = {
            "src_region": src_region,
            "dst_region": dst_region,
            "src_region_id": src_id,
            "dst_region_id": dst_id,
            "strategy": strat,
            "jumps": jumps,
            "route_unreachable": False,
            "high_risk_systems": route["high_risk_systems"],
            "dst_history_coverage": len(history_map),
            "total_matched": len(items),
        }
        _put_hauling_cache(cache_key, meta_resp, items)

        sorted_rows = _sort_hauling_rows(items, sk, reverse)
        return {
            **meta_resp,
            "profile": profile,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "cached": False,
            "items": sorted_rows[:limit],
        }

    return await asyncio.to_thread(_compute_sync)


@router.post("/hauling/verify-depth")
async def verify_hauling_depth(payload: dict[str, Any]) -> dict[str, Any]:
    """对最多 20 个选中物品并发拉取起终点实时订单簿并逐档撮合验真。"""
    src_id = _resolve_hub_region_id(payload.get("src_region") or "Jita")
    dst_id = _resolve_hub_region_id(payload.get("dst_region") or "Amarr")
    strat = str(payload.get("strategy") or "hub_seeding")
    if strat not in _STRATEGY_SIDES:
        strat = "hub_seeding"
    _src_col, _dst_col, src_maker, dst_maker = _STRATEGY_SIDES[strat]
    target_qty = max(1, int(payload.get("target_qty") or 1))
    type_ids = [int(x) for x in (payload.get("type_ids") or []) if int(x) > 0][:20]
    character_id = payload.get("character_id")
    char_name = str(payload.get("char_name") or "").strip() or None

    avoid_lowsec = bool(payload.get("avoid_lowsec", True))
    avoid_gank_systems = bool(payload.get("avoid_gank_systems", True))
    src_sys = _HUB_SYS_BY_REGION.get(src_id, TRADE_HUB_SYSTEM_IDS["Jita"])
    dst_sys = _HUB_SYS_BY_REGION.get(dst_id, TRADE_HUB_SYSTEM_IDS["Amarr"])

    def _compute_route_sync() -> dict[str, Any]:
        kill_map = get_system_kill_map() if avoid_gank_systems else {}
        return logistics.compute_safe_route(
            src_sys,
            dst_sys,
            highsec_only=avoid_lowsec,
            gank_kill_threshold=5 if avoid_gank_systems else 0,
            kill_map=kill_map,
        )

    route = await asyncio.to_thread(_compute_route_sync)
    jumps: int | None = int(route["jumps"]) if route.get("jumps") is not None else None
    route_unreachable = jumps is None
    profile = await resolve_character_trade_profile(
        character_id=int(character_id) if character_id else None,
        char_name=char_name,
        region_id=dst_id,
    )
    sales_tax = float(profile["sales_tax_rate"])
    broker = float(profile["npc_broker_rate"])
    buy_broker = broker if src_maker else 0.0
    sell_broker = broker if dst_maker else 0.0

    sem = asyncio.Semaphore(6)

    async def _verify_one(tid: int) -> dict[str, Any]:
        async with sem:
            src_orders, dst_orders = await asyncio.gather(
                fetch_region_type_orders_cached(src_id, tid),
                fetch_region_type_orders_cached(dst_id, tid),
            )
        # 过滤非主星系（买单侧放行配置的一跳卫星星系如 Perimeter）/ 陷阱单（min_volume > target_qty）
        src_allowed_sys = {0, src_sys}
        if src_maker:
            sat_src = satellite_hub_for_region(src_id)
            if sat_src and sat_src.get("system_id"):
                src_allowed_sys.add(int(sat_src["system_id"]))
        dst_allowed_sys = {0, dst_sys}
        if not dst_maker:
            sat_dst = satellite_hub_for_region(dst_id)
            if sat_dst and sat_dst.get("system_id"):
                dst_allowed_sys.add(int(sat_dst["system_id"]))

        warnings: list[str] = []
        src_side = [
            o
            for o in src_orders
            if (o.get("is_buy_order") if src_maker else not o.get("is_buy_order"))
            and int(o.get("system_id") or 0) in src_allowed_sys
            and int(o.get("min_volume") or 1) <= target_qty
        ]
        dst_side = [
            o
            for o in dst_orders
            if (not o.get("is_buy_order") if dst_maker else o.get("is_buy_order"))
            and int(o.get("system_id") or 0) in dst_allowed_sys
            and int(o.get("min_volume") or 1) <= target_qty
        ]
        src_side.sort(key=lambda o: float(o.get("price") or 0.0), reverse=src_maker)
        dst_side.sort(key=lambda o: float(o.get("price") or 0.0), reverse=not dst_maker)

        if not src_side:
            warnings.append("src_empty")
        if not dst_side:
            warnings.append("dst_empty")

        def _walk(orders: list[dict[str, Any]], qty_limit: int) -> tuple[int, float]:
            remain = qty_limit
            total_val = 0.0
            filled = 0
            for o in orders:
                if int(o.get("min_volume") or 1) > remain:
                    continue
                v = int(o.get("volume_remain") or 0)
                take = min(remain, v)
                if take <= 0:
                    continue
                total_val += take * float(o.get("price") or 0.0)
                filled += take
                remain -= take
                if remain <= 0:
                    break
            return filled, (total_val / filled) if filled > 0 else 0.0

        src_fill, w_buy = _walk(src_side, target_qty)
        dst_fill, w_sell = _walk(dst_side, target_qty)
        max_exec = min(src_fill, dst_fill) if (not src_maker and not dst_maker) else src_fill
        if max_exec < target_qty:
            warnings.append("insufficient_depth")
        unit_profit = (
            calc_unit_net_profit(
                w_buy,
                w_sell,
                sales_tax=sales_tax,
                buy_broker_rate=buy_broker,
                sell_broker_rate=sell_broker,
            )
            if (w_buy > 0 and w_sell > 0)
            else 0.0
        )
        net_profit = unit_profit * max_exec
        return {
            "type_id": tid,
            "max_executable_qty": max_exec,
            "weighted_buy_price": round(w_buy, 2),
            "weighted_sell_price": round(w_sell, 2),
            "verified_unit_profit": round(unit_profit, 2),
            "verified_net_profit": round(net_profit, 0),
            "verified_isk_per_jump": (round(net_profit / max(1, jumps), 0) if jumps is not None else None),
            "warnings": warnings,
        }

    results = await asyncio.gather(*(_verify_one(t) for t in type_ids))
    return {"jumps": jumps, "route_unreachable": route_unreachable, "items": list(results)}
