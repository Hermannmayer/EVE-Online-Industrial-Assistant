"""AI 只读工具：市场行情、历史趋势、跨区套利、产业链与 LP 汇率。"""

from __future__ import annotations

from typing import Any

from core.logger import log
from services.ai.tools.common import JITA_RID, TRADE_HUBS, _names
from services.infra.database_manager import get_db


def _h_market_price(args: dict[str, Any]) -> list[dict[str, Any]]:
    type_id = int(args["type_id"])
    region_id = int(args.get("region_id") or JITA_RID)
    with get_db().connect("mkt") as conn:
        row = conn.execute(
            "SELECT type_id, buy_price, sell_price, buy_volume, sell_volume, fetch_time"
            " FROM market_prices WHERE type_id = ? AND region_id = ?"
            " ORDER BY fetch_time DESC LIMIT 1",
            (type_id, region_id),
        ).fetchone()
    if not row:
        return []
    names = _names([type_id])
    return [
        {
            "type_id": int(row[0]),
            "name": names.get(type_id, str(type_id)),
            "buy_price": row[1],
            "sell_price": row[2],
            "buy_volume": row[3],
            "sell_volume": row[4],
            "fetch_time": row[5],
        }
    ]


def _h_market_history(args: dict[str, Any]) -> list[dict[str, Any]]:
    type_id = int(args["type_id"])
    region_id = int(args.get("region_id") or JITA_RID)
    days = max(1, min(180, int(args.get("days") or 30)))
    with get_db().connect("mkt") as conn:
        rows = conn.execute(
            "SELECT date, average, highest, lowest, volume, order_count"
            " FROM price_history WHERE type_id = ? AND region_id = ?"
            " ORDER BY date DESC LIMIT ?",
            (type_id, region_id, days),
        ).fetchall()
    return [
        {
            "date": row[0],
            "average": row[1],
            "highest": row[2],
            "lowest": row[3],
            "volume": row[4],
            "order_count": row[5],
        }
        for row in reversed(rows)
    ]


def _h_market_advice(args: dict[str, Any]) -> dict[str, Any]:
    from services.market.market_advice_service import get_trade_advice

    return dict(get_trade_advice(int(args["type_id"]), int(args.get("region_id") or JITA_RID)))


def _h_market_chain(args: dict[str, Any]) -> list[dict[str, Any]]:
    from services.market.market_chain_service import get_transmission_chain

    rows = get_transmission_chain(int(args["type_id"]))
    return [dict(row) for row in (rows or [])][: int(args.get("max_depth_rows") or 60)]


def _h_trade_arbitrage(args: dict[str, Any]) -> dict[str, Any]:
    """跨商贸枢纽价差对比（Jita / Amarr / Dodixie / Rens / Hek）。"""
    type_id = int(args["type_id"])
    hub_ids = tuple(TRADE_HUBS.keys())
    rows = get_db().query_by_ids(
        "mkt",
        "SELECT region_id, buy_price, sell_price, buy_volume, sell_volume, fetch_time"
        " FROM market_prices WHERE type_id = ? AND region_id IN ({placeholders})",
        hub_ids,
        prefix_params=(type_id,),
    )
    by_region: dict[int, dict[str, Any]] = {}
    for rid, buy_p, sell_p, buy_v, sell_v, ftime in rows:
        rid_i = int(rid)
        if rid_i not in by_region or str(ftime or "") > str(by_region[rid_i].get("fetch_time") or ""):
            by_region[rid_i] = {
                "region_id": rid_i,
                "hub": TRADE_HUBS.get(rid_i, str(rid_i)),
                "buy_price": buy_p,
                "sell_price": sell_p,
                "buy_volume": buy_v,
                "sell_volume": sell_v,
                "fetch_time": ftime,
            }
    hubs = list(by_region.values())
    sell_valid = [h for h in hubs if h["sell_price"] and float(h["sell_price"]) > 0]
    buy_valid = [h for h in hubs if h["buy_price"] and float(h["buy_price"]) > 0]
    best_buy_from = min(sell_valid, key=lambda h: float(h["sell_price"])) if sell_valid else None
    best_sell_to = max(sell_valid, key=lambda h: float(h["sell_price"])) if sell_valid else None
    best_instant_sell = max(buy_valid, key=lambda h: float(h["buy_price"])) if buy_valid else None

    spread_sell_pct = None
    if best_buy_from and best_sell_to and best_buy_from["region_id"] != best_sell_to["region_id"]:
        low = float(best_buy_from["sell_price"])
        high = float(best_sell_to["sell_price"])
        if low > 0:
            spread_sell_pct = round((high - low) / low * 100.0, 2)

    instant_margin_pct = None
    if best_buy_from and best_instant_sell and best_buy_from["region_id"] != best_instant_sell["region_id"]:
        low = float(best_buy_from["sell_price"])
        high = float(best_instant_sell["buy_price"])
        if low > 0:
            instant_margin_pct = round((high - low) / low * 100.0, 2)

    return {
        "type_id": type_id,
        "name": _names([type_id]).get(type_id, str(type_id)),
        "hubs": hubs,
        "cheapest_sell_hub": best_buy_from["hub"] if best_buy_from else None,
        "highest_sell_hub": best_sell_to["hub"] if best_sell_to else None,
        "sell_to_sell_spread_pct": spread_sell_pct,
        "highest_buy_hub": best_instant_sell["hub"] if best_instant_sell else None,
        "instant_buy_to_sell_spread_pct": instant_margin_pct,
    }


def _h_market_analyze(args: dict[str, Any]) -> dict[str, Any]:
    """单物品市场画像：趋势 / 波动 / 流动性 / 竞争度（算术在 services.ai.ai_market）。"""
    from services.ai.ai_market import analyze

    type_id = int(args["type_id"])
    region_id = int(args.get("region_id") or JITA_RID)
    days = max(3, min(90, int(args.get("days") or 30)))
    with get_db().connect("mkt") as conn:
        rows = conn.execute(
            "SELECT date, average, volume, order_count FROM price_history"
            " WHERE type_id = ? AND region_id = ? ORDER BY date DESC LIMIT ?",
            (type_id, region_id, days),
        ).fetchall()
        current = conn.execute(
            "SELECT sell_price, buy_price, sell_volume FROM market_prices"
            " WHERE type_id = ? AND region_id = ? ORDER BY fetch_time DESC LIMIT 1",
            (type_id, region_id),
        ).fetchone()

    history = [{"date": row[0], "average": row[1], "volume": row[2], "order_count": row[3]} for row in reversed(rows)]
    order_volume = float(current[2]) if (current and current[2]) else None
    result = analyze(history, order_volume=order_volume, days=days)
    result["type_id"] = type_id
    result["region_id"] = region_id
    result["name"] = _names([type_id]).get(type_id, str(type_id))
    if current:
        result["sell_price"] = current[0]
        result["buy_price"] = current[1]
    return result


def _h_watchlist_list(args: dict[str, Any]) -> list[dict[str, Any]]:
    from services.market import watchlist_manager

    return [dict(item) for item in watchlist_manager.get_watchlist()]


def _h_market_movers(args: dict[str, Any]) -> list[dict[str, Any]]:
    from services.market import market_movers_service

    days = max(1, min(30, int(args.get("days") or 3)))
    limit = max(1, min(100, int(args.get("limit") or 20)))
    region_id = int(args.get("region_id") or JITA_RID)
    qualified_only = bool(args.get("qualified_only") or False)
    return market_movers_service.get_movers(
        days=days,
        limit=limit,
        region_id=region_id,
        qualified_only=qualified_only,
    )


def _h_market_pulse_overview(args: dict[str, Any]) -> dict[str, Any]:
    """市场脉搏总览：三条动态产业链摘要 + 宏观晴雨表 + 受影响生产计划告警（不含长序列）。"""
    from services.market import market_chain_service

    region_id = int(args.get("region_id") or JITA_RID)
    days = max(7, min(180, int(args.get("days") or 90)))
    chains = market_chain_service.get_dynamic_chains(region_id=region_id, days=days)
    compact_chains = [
        {
            "key": c.get("key"),
            "name": c.get("name"),
            "subtitle": c.get("subtitle"),
            "product_chg_7d": c.get("product_chg_7d"),
            "cost_chg_7d": c.get("cost_chg_7d"),
            "spread_7d": c.get("spread_7d"),
            "spread_30d": c.get("spread_30d"),
            "daily_isk_turnover": c.get("daily_isk_turnover"),
            "member_count": c.get("member_count"),
            "top_movers": list(c.get("top_movers") or [])[:5],
        }
        for c in chains
    ]
    baro = market_chain_service.get_economic_barometer(region_id=region_id, days=days)
    compact_baro = {
        "plex_price": baro.get("plex_price"),
        "plex_chg_7d": baro.get("plex_chg_7d"),
        "extractor_price": baro.get("extractor_price"),
        "extractor_chg_7d": baro.get("extractor_chg_7d"),
        "injector_price": baro.get("injector_price"),
        "injector_chg_7d": baro.get("injector_chg_7d"),
        "brain_net_profit": baro.get("brain_net_profit"),
        "brain_margin_pct": baro.get("brain_margin_pct"),
        "sales_tax_pct": baro.get("sales_tax_pct"),
    }
    alerts = market_chain_service.get_affected_plan_alerts(region_id=region_id, days=7, limit=15)
    return {
        "region_id": region_id,
        "days": days,
        "chains": compact_chains,
        "barometer": compact_baro,
        "plan_alerts": alerts,
    }


def _h_market_industry_chain(args: dict[str, Any]) -> dict[str, Any]:
    """查询单条动态产业链的摘要与贡献前 15 的产品/材料。"""
    from services.market import market_chain_service

    chain_key = str(args["chain_key"])
    days = max(7, min(180, int(args.get("days") or 90)))
    region_id = int(args.get("region_id") or JITA_RID)
    chains = market_chain_service.get_dynamic_chains(region_id=region_id, days=days)
    for chain in chains:
        if chain.get("key") == chain_key:
            return {
                "key": chain.get("key"),
                "name": chain.get("name"),
                "subtitle": chain.get("subtitle"),
                "product_chg_7d": chain.get("product_chg_7d"),
                "cost_chg_7d": chain.get("cost_chg_7d"),
                "spread_7d": chain.get("spread_7d"),
                "spread_30d": chain.get("spread_30d"),
                "daily_isk_turnover": chain.get("daily_isk_turnover"),
                "member_count": chain.get("member_count"),
                "caliber": chain.get("caliber"),
                "top_movers": list(chain.get("top_movers") or [])[:15],
            }
    return {"error": f"未找到产业链：{chain_key}", "available_keys": [c.get("key") for c in chains]}


def _h_market_lp_rates(args: dict[str, Any]) -> dict[str, Any]:
    """读取 NPC 军团 LP 商店兑换比例榜（ISK/LP 降序，只读缓存）。"""
    from services.importers.getlpstore import get_lp_exchange_rates

    limit = max(1, min(100, int(args.get("limit") or 20)))
    region_id = int(args.get("region_id") or JITA_RID)
    raw_min = args.get("min_daily_isk")
    min_daily_isk = float(raw_min) if raw_min is not None else 50_000_000.0
    return get_lp_exchange_rates(limit=limit, region_id=region_id, min_daily_isk=min_daily_isk)


def _h_esi_sync_status(args: dict[str, Any]) -> dict[str, Any]:
    """查询各数据领域 ESI 同步新鲜度状态与最近同步时间。"""
    from services.esi import data_sync_service

    items = data_sync_service.get_sync_status(get_db())
    stale_keys = [str(it.get("key") or "") for it in items if not it.get("isFresh")]
    return {
        "total": len(items),
        "stale_count": len(stale_keys),
        "stale_keys": stale_keys,
        "domains": items,
    }


def _h_market_orders_live(args: dict[str, Any]) -> dict[str, Any]:
    """查询指定物品的盘口快照及本机活跃挂单（可选 fetch_live=true 尝试实时拉取 ESI 订单簿）。"""
    type_id = int(args["type_id"])
    region_id = int(args.get("region_id") or JITA_RID)
    fetch_live = bool(args.get("fetch_live") or False)
    limit = max(1, min(30, int(args.get("limit") or 10)))
    name = _names([type_id]).get(type_id, str(type_id))

    out: dict[str, Any] = {
        "type_id": type_id,
        "name": name,
        "region_id": region_id,
        "hub": TRADE_HUBS.get(region_id, str(region_id)),
        "source": "local_snapshot",
    }
    price_rows = _h_market_price({"type_id": type_id, "region_id": region_id})
    out["snapshot"] = price_rows[0] if price_rows else None

    try:
        with get_db().connect("user") as conn:
            my_rows = conn.execute(
                "SELECT order_id, is_buy_order, price, volume_remain, volume_total, issued, char_name"
                " FROM open_orders WHERE type_id = ? ORDER BY is_buy_order DESC, price DESC LIMIT ?",
                (type_id, limit),
            ).fetchall()
        out["my_open_orders"] = [
            {
                "order_id": int(r[0] or 0),
                "is_buy": bool(r[1]),
                "price": float(r[2] or 0.0),
                "volume_remain": int(r[3] or 0),
                "volume_total": int(r[4] or 0),
                "issued": str(r[5] or ""),
                "char_name": str(r[6] or ""),
            }
            for r in my_rows
        ]
    except Exception:
        log.debug("AI 查询我的挂单失败 (type_id=%s, region_id=%s)", type_id, region_id, exc_info=True)
        out["my_open_orders"] = []

    if fetch_live:
        import asyncio
        from concurrent.futures import ThreadPoolExecutor

        from services.market.live_orders_service import fetch_live_orders_async

        def _run_live() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
            try:
                asyncio.get_running_loop()
            except RuntimeError:
                return asyncio.run(fetch_live_orders_async(type_id, region_id))
            with ThreadPoolExecutor(max_workers=1) as pool:
                return pool.submit(asyncio.run, fetch_live_orders_async(type_id, region_id)).result()

        try:
            buy_orders, sell_orders = _run_live()
            out["source"] = "esi_live"
            out["buy_orders"] = buy_orders[:limit]
            out["sell_orders"] = sell_orders[:limit]
        except Exception as exc:
            log.debug("AI 拉取实时盘口失败 (type_id=%s, region_id=%s)", type_id, region_id, exc_info=True)
            out["live_error"] = f"实时盘口拉取失败，已回退本地快照（{type(exc).__name__}: {exc}）"
            out["buy_orders"] = []
            out["sell_orders"] = []
    return out
