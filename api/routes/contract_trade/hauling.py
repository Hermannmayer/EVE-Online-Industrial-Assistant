"""跨区跑商扫描与实时订单簿深度撮合验真 API。"""

from __future__ import annotations

import asyncio
import math
import time
from typing import Any

from fastapi import APIRouter, Query

from core.constants import TRADE_HUB_SYSTEM_IDS
from services.esi.character_trade_profile import resolve_character_trade_profile
from services.infra import name_resolver
from services.infra.database_manager import get_db
from services.market import logistics
from services.market.system_kills_service import get_system_kill_map
from services.market.trade_math import calc_unit_net_profit

from .schemas import _icon_url, _resolve_hub_region_id
from .station_trading import _parse_int_list, fetch_region_type_orders_cached, get_region_7d_history_cached

router = APIRouter()

_HUB_SYS_BY_REGION: dict[int, int] = {
    10000002: TRADE_HUB_SYSTEM_IDS["Jita"],
    10000043: TRADE_HUB_SYSTEM_IDS["Amarr"],
    10000032: TRADE_HUB_SYSTEM_IDS["Dodixie"],
    10000030: TRADE_HUB_SYSTEM_IDS["Rens"],
    10000028: TRADE_HUB_SYSTEM_IDS["Hek"],
}

_STRATEGY_SIDES: dict[str, tuple[str, str, bool, bool]] = {
    # strategy: (src_col, dst_col, src_is_maker, dst_is_maker)
    "instant_flip": ("sell_price", "buy_price", False, False),
    "hub_seeding": ("sell_price", "sell_price", False, True),
    "slow_buy": ("buy_price", "sell_price", True, True),
}

_SORT_KEYS = frozenset(
    {
        "isk_per_jump",
        "trip_net_profit",
        "isk_per_m3_jump",
        "net_margin_pct",
        "unit_net_profit",
        "est_days_to_sell",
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
    target_sell_days: float = Query(default=3.0, gt=0.0, le=30.0),
    courier_isk_per_m3: float = Query(default=0.0, ge=0.0),
    courier_collateral_pct: float = Query(default=0.0, ge=0.0, le=10.0),
    avoid_lowsec: bool = True,
    avoid_gank_systems: bool = True,
    character_id: int | None = None,
    meta_groups: str = "",
    group_ids: str = "",
    min_daily_isk: float = Query(default=0.0, ge=0.0),
    min_net_margin_pct: float = 0.0,
    q: str = "",
    sort_by: str = "isk_per_jump",
    limit: int = Query(default=500, ge=1, le=5000),
) -> dict[str, Any]:
    """跨区跑商全品类扫描（绝不估算耗时，仅输出精确 jumps / ISK/跳 / ISK/(m³·跳)）。"""
    t0 = time.perf_counter()
    src_id = _resolve_hub_region_id(src_region)
    dst_id = _resolve_hub_region_id(dst_region)
    strat = strategy if strategy in _STRATEGY_SIDES else "hub_seeding"
    src_col, dst_col, src_maker, dst_maker = _STRATEGY_SIDES[strat]
    src_vol_col = "sell_volume" if src_col == "sell_price" else "buy_volume"
    dst_vol_col = "sell_volume" if dst_col == "sell_price" else "buy_volume"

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
    jumps = int(route["jumps"]) if route["jumps"] is not None else 0

    profile = await resolve_character_trade_profile(character_id=character_id, region_id=dst_id)
    sales_tax = float(profile["sales_tax_rate"])
    broker = float(profile["npc_broker_rate"])
    buy_broker = broker if src_maker else 0.0
    sell_broker = broker if dst_maker else 0.0

    history_map = get_region_7d_history_cached(dst_id)
    meta_filter = _parse_int_list(meta_groups)
    grp_filter = _parse_int_list(group_ids)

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
    if meta_filter:
        ph = ",".join("?" for _ in meta_filter)
        where.append(f"i.meta_group_id IN ({ph})")
        params.extend(meta_filter)

    kw = q.strip().lower()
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
    col_rate = courier_collateral_pct / 100.0
    lang = name_resolver.current_item_language()
    items: list[dict[str, Any]] = []

    # 粗筛避免对无价差行调用冗余计算
    for r in raw_rows:
        src_p = float(r[5] or 0.0)
        dst_p = float(r[6] or 0.0)
        if dst_p <= src_p:
            continue
        tid = int(r[0])
        h_info = history_map.get(tid)
        if h_info:
            h_avg, _h_high, _h_low, total_vol, _total_orders, h_days = h_info
            days_cnt = max(1, h_days)
            dst_daily_vol = total_vol / days_cnt
            dst_daily_isk = dst_daily_vol * (h_avg if h_avg > 0 else dst_p)
        else:
            dst_daily_vol = 0.0
            dst_daily_isk = 0.0
        if min_daily_isk > 0 and dst_daily_isk < min_daily_isk:
            continue
        zh = str(r[1] or "")
        en = str(r[2] or "")
        meta_id = int(r[3]) if r[3] is not None else None
        unit_vol = float(r[4] or 0.0)
        src_avail = max(0, int(r[7] or 0))
        dst_avail = max(0, int(r[8] or 0))

        freight_unit = unit_vol * courier_isk_per_m3 + src_p * col_rate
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
        cap_isk_qty = math.floor(cap_isk / src_p) if src_p > 0 else 1
        demand_qty = math.floor(dst_daily_vol * 0.25 * target_sell_days) if dst_daily_vol > 0 else 1
        avail_cap = src_avail if (not src_maker and src_avail > 0) else max(1, cap_isk_qty)
        suggested_qty = max(1, min(max(1, demand_qty), avail_cap, max(1, cap_vol_qty), max(1, cap_isk_qty)))

        trip_net_profit = suggested_qty * unit_profit
        cargo_m3 = suggested_qty * unit_vol
        isk_per_jump = trip_net_profit / max(1, jumps)
        isk_per_m3_jump = unit_profit / max(0.01, unit_vol * max(1, jumps))
        est_days = round(suggested_qty / max(0.1, dst_daily_vol * 0.25), 1) if dst_daily_vol > 0 else 99.0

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
                "src_avail_vol": src_avail,
                "dst_avail_vol": dst_avail,
                "dst_daily_vol": round(dst_daily_vol, 1),
                "unit_net_profit": round(unit_profit, 2),
                "net_margin_pct": round(net_margin, 2),
                "suggested_qty": suggested_qty,
                "cargo_m3": round(cargo_m3, 2),
                "total_cost_isk": round(suggested_qty * src_p, 0),
                "trip_net_profit": round(trip_net_profit, 0),
                "jumps": jumps,
                "isk_per_jump": round(isk_per_jump, 0),
                "isk_per_m3_jump": round(isk_per_m3_jump, 2),
                "est_days_to_sell": est_days,
            }
        )

    sk = sort_by if sort_by in _SORT_KEYS else "isk_per_jump"
    if sk == "est_days_to_sell":
        items.sort(key=lambda x: float(x.get(sk) or 999.0))
    else:
        items.sort(key=lambda x: float(x.get(sk) or 0.0), reverse=True)

    return {
        "src_region": src_region,
        "dst_region": dst_region,
        "src_region_id": src_id,
        "dst_region_id": dst_id,
        "strategy": strat,
        "jumps": jumps,
        "high_risk_systems": route["high_risk_systems"],
        "profile": profile,
        "total_matched": len(items),
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "items": items[:limit],
    }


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

    src_sys = _HUB_SYS_BY_REGION.get(src_id, TRADE_HUB_SYSTEM_IDS["Jita"])
    dst_sys = _HUB_SYS_BY_REGION.get(dst_id, TRADE_HUB_SYSTEM_IDS["Amarr"])
    jumps = logistics.compute_jumps(src_sys, dst_sys, mode="highsec") or 0
    profile = await resolve_character_trade_profile(
        character_id=int(character_id) if character_id else None,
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
        # 过滤非主星系 / 陷阱单（min_volume > target_qty）
        warnings: list[str] = []
        src_side = [
            o
            for o in src_orders
            if (o.get("is_buy_order") if src_maker else not o.get("is_buy_order"))
            and int(o.get("system_id") or 0) in (0, src_sys)
            and int(o.get("min_volume") or 1) <= target_qty
        ]
        dst_side = [
            o
            for o in dst_orders
            if (not o.get("is_buy_order") if dst_maker else o.get("is_buy_order"))
            and int(o.get("system_id") or 0) in (0, dst_sys)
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
            "verified_isk_per_jump": round(net_profit / max(1, jumps), 0),
            "warnings": warnings,
        }

    results = await asyncio.gather(*(_verify_one(t) for t in type_ids))
    return {"jumps": jumps, "items": list(results)}
