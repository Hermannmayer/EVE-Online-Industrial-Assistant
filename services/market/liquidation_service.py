"""ESI 滞销清仓与盈亏比核算服务 — 识别被压价/滞销/破发卖单，输出三档透明报价与 7/30 日 KPI。"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

import aiohttp

from core.logger import log
from services.esi.character_trade_profile import resolve_character_trade_profile
from services.esi.client import APIClient
from services.esi.esi_oauth_service import (
    ESI_BASE,
    EsiAuthRevoked,
    EsiScopeMissing,
    _get_json,
    get_valid_access_token,
    list_token_rows,
)
from services.infra import name_resolver
from services.infra.database_manager import get_db
from services.market.trade_math import calc_breakeven_sell_price, next_sell_price


async def _fetch_paginated_json(
    client: APIClient,
    url: str,
    token: str,
    *,
    scope_hint: str,
    max_pages: int = 10,
) -> list[dict[str, Any]]:
    """按 X-Pages 分页拉取 ESI 列表接口（如钱包流水与日志），避免只取第一页。"""
    headers = {"Authorization": f"Bearer {token}"}
    out: list[dict[str, Any]] = []
    sep = "&" if "?" in url else "?"
    if client.session is None:
        raise RuntimeError("APIClient session 未初始化")
    await client.limiter.acquire()
    async with client.session.get(
        f"{url}{sep}page=1", headers=headers, timeout=aiohttp.ClientTimeout(total=20)
    ) as resp:
        if resp.status == 401:
            raise EsiAuthRevoked("授权已失效，请重新授权")
        if resp.status == 403:
            raise EsiScopeMissing(f"授权缺少{scope_hint}权限，请在开发者应用勾选对应 scope 后重新授权")
        resp.raise_for_status()
        raw_pages = resp.headers.get("X-Pages") or resp.headers.get("x-pages") or "1"
        try:
            total_pages = max(1, min(int(str(raw_pages).strip()), max_pages))
        except (TypeError, ValueError):
            total_pages = 1
        data = await resp.json()
        if isinstance(data, list):
            out.extend(x for x in data if isinstance(x, dict))

    for page in range(2, total_pages + 1):
        try:
            page_data = await _get_json(client, f"{url}{sep}page={page}", token, scope_hint=scope_hint)
            if isinstance(page_data, list):
                out.extend(x for x in page_data if isinstance(x, dict))
        except (EsiAuthRevoked, EsiScopeMissing):
            raise
        except Exception:
            log.warning("拉取 %s 第 %d/%d 页失败，保留已获取数据", scope_hint, page, total_pages, exc_info=True)
            break
    return out


async def _fetch_character_orders_and_wallet(
    character_id: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], bool]:
    """拉取角色活跃订单、成交流水与钱包日志；403/离线优雅降级。"""
    orders: list[dict[str, Any]] = []
    txns: list[dict[str, Any]] = []
    journal: list[dict[str, Any]] = []
    needs_reauth = False

    try:
        access, cid, _name = await get_valid_access_token(character_id)
        async with APIClient(timeout=20) as client:
            try:
                raw_orders = await _get_json(client, f"{ESI_BASE}/characters/{cid}/orders/", access, scope_hint="挂单")
                orders = [o for o in (raw_orders or []) if isinstance(o, dict)]
            except (EsiScopeMissing, EsiAuthRevoked):
                needs_reauth = True
            try:
                txns = await _fetch_paginated_json(
                    client, f"{ESI_BASE}/characters/{cid}/wallet/transactions/", access, scope_hint="钱包流水"
                )
            except (EsiScopeMissing, EsiAuthRevoked):
                needs_reauth = True
            try:
                journal = await _fetch_paginated_json(
                    client, f"{ESI_BASE}/characters/{cid}/wallet/journal/", access, scope_hint="钱包日志"
                )
            except (EsiScopeMissing, EsiAuthRevoked):
                needs_reauth = True
    except (EsiAuthRevoked, EsiScopeMissing):
        needs_reauth = True
    except Exception:
        log.warning("拉取角色 %s 滞销清仓 ESI 数据失败，回退本地缓存", character_id, exc_info=True)

    return orders, txns, journal, needs_reauth


def _load_liquidation_metadata(
    tids: list[int],
) -> tuple[dict[int, tuple[str, str]], dict[tuple[int, int], tuple[float, float]]]:
    """同步批量读取物品中英文名与市场买卖价，供事件循环卸载执行。"""
    name_map: dict[int, tuple[str, str]] = {}
    price_map: dict[tuple[int, int], tuple[float, float]] = {}
    if not tids:
        return name_map, price_map
    for row in get_db().query_by_ids(
        "ref",
        "SELECT type_id, zh_name, en_name FROM item WHERE type_id IN ({placeholders})",
        tids,
    ):
        name_map[int(row["type_id"])] = (str(row["zh_name"] or ""), str(row["en_name"] or ""))
    for row in get_db().query_by_ids(
        "mkt",
        "SELECT type_id, region_id, buy_price, sell_price FROM market_prices WHERE type_id IN ({placeholders})",
        tids,
    ):
        price_map[(int(row["type_id"]), int(row["region_id"]))] = (
            float(row["buy_price"] or 0.0),
            float(row["sell_price"] or 0.0),
        )
    return name_map, price_map


def _resolve_region_ids_by_location(location_ids: list[int]) -> dict[int, int]:
    """从 reference.db 反查空间站所属真实星域 ID。"""
    station_ids = sorted({int(lid) for lid in location_ids if 0 < int(lid) < 1_000_000_000_000})
    if not station_ids:
        return {}
    out: dict[int, int] = {}
    try:
        rows = get_db().query_by_ids(
            "ref",
            "SELECT s.station_id, ss.region_id FROM station s "
            "JOIN solar_system ss ON ss.solar_system_id = s.solar_system_id "
            "WHERE s.station_id IN ({placeholders})",
            station_ids,
        )
        for r in rows:
            if r["region_id"]:
                out[int(r["station_id"])] = int(r["region_id"])
    except Exception:
        log.debug("反查挂单空间站所属星域失败", exc_info=True)
    return out


def _fallback_local_orders(character_id: int) -> list[dict[str, Any]]:
    rows = get_db().query_all(
        "user",
        "SELECT order_id, is_buy, price, volume_total, volume_remain, location_id, type_id, issued, duration "
        "FROM open_orders WHERE char_id = ? AND is_buy = 0",
        (int(character_id),),
    )
    loc_region_map = _resolve_region_ids_by_location([int(r["location_id"] or 0) for r in rows])
    return [
        {
            "order_id": int(r["order_id"]),
            "is_buy_order": bool(r["is_buy"]),
            "price": float(r["price"] or 0.0),
            "volume_total": int(r["volume_total"] or 0),
            "volume_remain": int(r["volume_remain"] or 0),
            "location_id": int(r["location_id"] or 0),
            "type_id": int(r["type_id"] or 0),
            "issued": str(r["issued"] or ""),
            "duration": int(r["duration"] or 90),
            "region_id": loc_region_map.get(int(r["location_id"] or 0), 10000002),
        }
        for r in rows
    ]


async def analyze_liquidation(
    character_id: int | None = None,
    *,
    stale_days: int = 7,
    period_days: int = 30,
) -> dict[str, Any]:
    """分析指定角色滞销卖单与近 `period_days` 天盈亏比。"""
    resolved_cid = int(character_id) if character_id else None
    if resolved_cid is None:
        tokens = list_token_rows()
        if tokens and tokens[0].get("character_id"):
            resolved_cid = int(tokens[0]["character_id"])

    if resolved_cid is None:
        return {
            "character_id": None,
            "needs_reauth": True,
            "source": "none",
            "kpi": {
                "period_days": period_days,
                "realized_net_profit": 0.0,
                "net_cash_flow": 0.0,
                "profit_basis": "none",
                "avg_roi_pct": 0.0,
                "total_sales": 0.0,
                "total_purchases": 0.0,
                "total_broker_fees": 0.0,
                "total_sales_taxes": 0.0,
                "relist_fee_to_gross_pct": 0.0,
                "over_competitive_warning": False,
            },
            "items": [],
        }

    profile = await resolve_character_trade_profile(character_id=resolved_cid)
    sales_tax = float(profile["sales_tax_rate"])
    sell_broker = float(profile["npc_broker_rate"])

    orders, txns, journal, needs_reauth = await _fetch_character_orders_and_wallet(resolved_cid)
    source = "esi"
    if not orders:
        orders = _fallback_local_orders(resolved_cid)
        source = "local_cache" if orders else "empty"

    # 按时间正序以移动加权平均成本核对已实现盈亏，并与净现金流区分开
    buy_cost_sum: dict[int, float] = {}
    buy_qty_sum: dict[int, int] = {}
    pool_qty: dict[int, int] = {}
    pool_cost: dict[int, float] = {}
    now = datetime.now(UTC)
    cutoff = now - timedelta(days=max(1, period_days))
    total_sales = 0.0
    total_purchases = 0.0
    matched_sales_rev = 0.0
    matched_cogs = 0.0
    sorted_txns = sorted(txns, key=lambda tx: str(tx.get("date") or ""))
    for tx in sorted_txns:
        tid = int(tx.get("type_id") or 0)
        qty = int(tx.get("quantity") or 0)
        price = float(tx.get("unit_price") or 0.0)
        if tid <= 0 or qty <= 0:
            continue
        is_buy = bool(tx.get("is_buy"))
        if is_buy:
            buy_cost_sum[tid] = buy_cost_sum.get(tid, 0.0) + qty * price
            buy_qty_sum[tid] = buy_qty_sum.get(tid, 0) + qty
            pool_qty[tid] = pool_qty.get(tid, 0) + qty
            pool_cost[tid] = pool_cost.get(tid, 0.0) + qty * price
        dt_str = str(tx.get("date") or "")
        in_period = True
        if dt_str:
            try:
                dt = datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=UTC)
                in_period = dt >= cutoff
            except ValueError:
                in_period = True
        if not is_buy:
            cur_q = pool_qty.get(tid, 0)
            if cur_q > 0:
                avg_c = pool_cost.get(tid, 0.0) / cur_q
                take = min(qty, cur_q)
                pool_qty[tid] = cur_q - take
                pool_cost[tid] = max(0.0, pool_cost.get(tid, 0.0) - take * avg_c)
                if in_period:
                    matched_sales_rev += take * price
                    matched_cogs += take * avg_c
        if in_period:
            if is_buy:
                total_purchases += qty * price
            else:
                total_sales += qty * price

    total_broker_fees = 0.0
    total_sales_taxes = 0.0
    for j in journal:
        dt_str = str(j.get("date") or "")
        if dt_str:
            try:
                dt = datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=UTC)
                if dt < cutoff:
                    continue
            except ValueError:
                pass
        rtype = str(j.get("ref_type") or "")
        raw_amt = float(j.get("amount") or 0.0)
        # 负数代表费用支出，正数（如退税/返还）冲减费用
        expense = -raw_amt
        if rtype == "brokers_fee":
            total_broker_fees += expense
        elif rtype == "transaction_tax":
            total_sales_taxes += expense
    total_broker_fees = max(0.0, total_broker_fees)
    total_sales_taxes = max(0.0, total_sales_taxes)

    net_cash_flow = (total_sales - total_purchases) - total_broker_fees - total_sales_taxes
    if matched_cogs > 0:
        gross_profit = matched_sales_rev - matched_cogs
        matched_ratio = min(1.0, matched_sales_rev / total_sales) if total_sales > 0 else 1.0
        effective_broker_fees = total_broker_fees * matched_ratio
        realized_net = gross_profit - (total_broker_fees + total_sales_taxes) * matched_ratio
        avg_roi = realized_net / matched_cogs * 100.0
        profit_basis = "weighted_avg_cost"
    else:
        gross_profit = total_sales - total_purchases
        effective_broker_fees = total_broker_fees
        realized_net = net_cash_flow
        avg_roi = (realized_net / total_purchases * 100.0) if total_purchases > 0 else 0.0
        profit_basis = "cash_flow_fallback"
    # ESI 钱包流水将首单中介费与改单费统一记作 brokers_fee，此处按同口径毛利分母计算总中介费占比
    broker_fee_ratio = (
        (effective_broker_fees / gross_profit * 100.0)
        if gross_profit > 0
        else (100.0 if effective_broker_fees > 0 else 0.0)
    )

    sell_orders = [o for o in orders if not o.get("is_buy_order")]
    tids = sorted({int(o.get("type_id") or 0) for o in sell_orders if int(o.get("type_id") or 0) > 0})
    name_map, price_map = await asyncio.to_thread(_load_liquidation_metadata, tids)

    lang = name_resolver.current_item_language()
    items: list[dict[str, Any]] = []
    for o in sell_orders:
        tid = int(o.get("type_id") or 0)
        rid = int(o.get("region_id") or 10000002)
        my_price = float(o.get("price") or 0.0)
        remain = int(o.get("volume_remain") or 0)
        zh, en = name_map.get(tid, ("", ""))
        best_buy, best_sell = price_map.get((tid, rid), price_map.get((tid, 10000002), (0.0, 0.0)))

        issued_str = str(o.get("issued") or "")
        age_days = 0.0
        if issued_str:
            try:
                dt = datetime.fromisoformat(issued_str.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=UTC)
                age_days = max(0.0, (now - dt).total_seconds() / 86400.0)
            except ValueError:
                age_days = 0.0

        if pool_qty.get(tid, 0) > 0:
            has_cost = True
            cost_basis = pool_cost[tid] / pool_qty[tid]
        else:
            has_cost = tid in buy_qty_sum and buy_qty_sum[tid] > 0
            cost_basis = (buy_cost_sum[tid] / buy_qty_sum[tid]) if has_cost else 0.0
        breakeven_price = (
            calc_breakeven_sell_price(cost_basis, sales_tax=sales_tax, sell_broker_rate=sell_broker)
            if has_cost
            else 0.0
        )
        match_sell_price = next_sell_price(best_sell) if best_sell > 0 else my_price
        dump_buy_price = best_buy

        match_sell_net_pnl = (
            (match_sell_price * (1.0 - sales_tax - sell_broker) - cost_basis) * remain
            if (has_cost and match_sell_price > 0)
            else 0.0
        )
        dump_buy_net_pnl = (
            (dump_buy_price * (1.0 - sales_tax) - cost_basis) * remain if (has_cost and dump_buy_price > 0) else 0.0
        )

        flags: list[str] = []
        if best_sell > 0 and best_sell < my_price - 1e-6:
            flags.append("undercut")
        if age_days >= stale_days:
            flags.append("stale")
        if has_cost and best_sell > 0 and best_sell < breakeven_price:
            flags.append("underwater")

        items.append(
            {
                "order_id": int(o.get("order_id") or 0),
                "type_id": tid,
                "region_id": rid,
                "zh_name": zh,
                "en_name": en,
                "name": name_resolver.pick_item_name(zh, en, language=lang) or str(tid),
                "icon_url": f"/api/icons/{tid}.png" if tid > 0 else "",
                "my_price": my_price,
                "volume_remain": remain,
                "age_days": round(age_days, 1),
                "best_buy": best_buy,
                "best_sell": best_sell,
                "cost_basis": round(cost_basis, 2),
                "cost_basis_source": "wallet_transactions" if has_cost else "unknown",
                "breakeven_price": breakeven_price,
                "match_sell_price": match_sell_price,
                "match_sell_net_pnl": round(match_sell_net_pnl, 0),
                "dump_buy_price": dump_buy_price,
                "dump_buy_net_pnl": round(dump_buy_net_pnl, 0),
                "flags": flags,
            }
        )

    items.sort(key=lambda x: (len(x["flags"]) > 0, x["age_days"], x["my_price"] * x["volume_remain"]), reverse=True)
    return {
        "character_id": resolved_cid,
        "character_name": profile["character_name"],
        "needs_reauth": needs_reauth,
        "source": source,
        "kpi": {
            "period_days": period_days,
            "realized_net_profit": round(realized_net, 0),
            "net_cash_flow": round(net_cash_flow, 0),
            "profit_basis": profit_basis,
            "avg_roi_pct": round(avg_roi, 2),
            "total_sales": round(total_sales, 0),
            "total_purchases": round(total_purchases, 0),
            "total_broker_fees": round(total_broker_fees, 0),
            "total_sales_taxes": round(total_sales_taxes, 0),
            "relist_fee_to_gross_pct": round(broker_fee_ratio, 1),
            "broker_fee_to_gross_pct": round(broker_fee_ratio, 1),
            "broker_fee_includes_initial": True,
            "over_competitive_warning": broker_fee_ratio > 30.0,
        },
        "items": items,
    }
