"""物品查询域价格路由：单品详情、实时订单、精炼、材料展开与市场建议。"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Path, Query

from core.constants import TRADE_HUB_IDS
from core.container import get_container
from core.logger import log
from services.esi import char_config_resolver
from services.industry.bom_expander import get_flat_materials
from services.infra import name_resolver
from services.infra.database_manager import get_db
from services.market import item_valuation_service, market_advice_service
from services.storage import history_parquet_store

from .._i18n_text import pick, text
from ._common import _JITA_RID, _icon_url, _table_exists
from ._prices_helpers import (
    _ORDER_CACHE_TTL_S,
    _build_hub_prices,
    _fetch_live_orders_async,
    _order_book_cache,
    _order_cache_lock,
)

router = APIRouter()

_ADVICE_TITLES: dict[str, tuple[str, str]] = {
    "two_sided": ("两侧挂单划算", "Posting both sides is worthwhile"),
    "take_orders": ("直接吃单更划算", "Taking existing orders is better"),
    "avoid_thin": ("薄市场：别挂大单", "Thin market: avoid large orders"),
    "no_data": ("本地没有这只物品的挂单/成交数据", "No local order or trade data for this item"),
}

_ADVICE_TOKENS: dict[str, str] = {
    "two_sided": "ACCENT_GREEN",
    "take_orders": "PRIMARY",
    "avoid_thin": "ACCENT_YELLOW",
    "no_data": "TEXT_SECONDARY",
}


@router.get("/item/{type_id}")
def get_item_detail(type_id: int = Path(..., ge=1), region: str = "Jita") -> dict[str, Any]:
    """返回单个物品四宫格详情：基础属性、5 大中心最新报价（含最优标识）、精炼/BOM 材料与 90 日历史。"""
    db = get_db()
    item = db.query_one("ref", "SELECT * FROM item WHERE type_id = ?", (type_id,))
    if not item:
        raise HTTPException(
            status_code=404, detail=text(f"未找到物品 type_id={type_id}", f"Item not found: type_id={type_id}")
        )

    hub_prices, hub_summary = _build_hub_prices(type_id)
    if region not in item_valuation_service.TRADE_HUB_IDS:
        region = "Jita"
    target_rid = int(item_valuation_service.TRADE_HUB_IDS[region])
    if history_parquet_store.has_parquet_history():
        history = history_parquet_store.query_item_history(type_id, region_id=target_rid, days=90)
    else:
        history = [
            dict(r)
            for r in db.query_all(
                "mkt",
                "SELECT date, average, highest, lowest, volume, order_count FROM price_history "
                "WHERE type_id = ? AND region_id = ? ORDER BY date DESC LIMIT 90",
                (type_id, target_rid),
            )
        ]
        history.reverse()

    snap_map = item_valuation_service.get_price_snapshot([type_id], hub=region)
    snap = snap_map.get(type_id, {})
    try:
        mfg = item_valuation_service.evaluate_item_manufacturing(type_id, hub=region)
    except Exception:
        log.debug("物品制造评估失败 type_id=%s", type_id, exc_info=True)
        mfg = None

    refine_materials: list[dict[str, Any]] = []
    for tbl in ("reprocessing_materials", "type_materials", "inv_type_materials"):
        if _table_exists("ref", tbl):
            rows = [
                dict(r)
                for r in db.query_all(
                    "ref",
                    f"SELECT material_type_id, quantity FROM {tbl} WHERE type_id = ?",
                    (type_id,),
                )
            ]
            if rows:
                mtids = [int(r["material_type_id"]) for r in rows]
                mnames = {
                    int(m["type_id"]): (name_resolver.pick_item_name(m["zh_name"], m["en_name"]) or str(m["type_id"]))
                    for m in db.query_by_ids(
                        "ref",
                        "SELECT type_id, zh_name, en_name FROM item WHERE type_id IN ({placeholders})",
                        mtids,
                    )
                }
                mprices = item_valuation_service.get_price_snapshot(mtids, hub=region)
                for r in rows:
                    mtid = int(r["material_type_id"])
                    qty = int(r["quantity"] or 0)
                    mp = mprices.get(mtid, {})
                    sell_p = float(mp.get("sell_price") or 0.0)
                    buy_p = float(mp.get("buy_price") or 0.0)
                    refine_materials.append(
                        {
                            "type_id": mtid,
                            "name": mnames.get(mtid, str(mtid)),
                            "quantity": qty,
                            "sell_price": sell_p,
                            "buy_price": buy_p,
                            "sell_total": sell_p * qty,
                            "buy_total": buy_p * qty,
                            "icon_url": _icon_url(mtid),
                        }
                    )
            break

    bom_materials: list[dict[str, Any]] = []
    if _table_exists("bp", "blueprint_products") and _table_exists("bp", "blueprint_materials"):
        bp_row = db.query_one(
            "bp",
            "SELECT blueprint_type_id, quantity FROM blueprint_products WHERE product_type_id = ? AND activity = 'manufacturing' LIMIT 1",
            (type_id,),
        )
        if bp_row:
            bpid = int(bp_row["blueprint_type_id"])
            mrows = [
                dict(r)
                for r in db.query_all(
                    "bp",
                    "SELECT material_type_id, quantity FROM blueprint_materials WHERE blueprint_type_id = ? AND activity = 'manufacturing'",
                    (bpid,),
                )
            ]
            if mrows:
                mtids = [int(r["material_type_id"]) for r in mrows]
                mnames = {
                    int(m["type_id"]): (name_resolver.pick_item_name(m["zh_name"], m["en_name"]) or str(m["type_id"]))
                    for m in db.query_by_ids(
                        "ref",
                        "SELECT type_id, zh_name, en_name FROM item WHERE type_id IN ({placeholders})",
                        mtids,
                    )
                }
                mprices = item_valuation_service.get_price_snapshot(mtids, hub=region)
                for r in mrows:
                    mtid = int(r["material_type_id"])
                    qty = int(r["quantity"] or 0)
                    mp = mprices.get(mtid, {})
                    sell_p = float(mp.get("sell_price") or 0.0)
                    buy_p = float(mp.get("buy_price") or 0.0)
                    bom_materials.append(
                        {
                            "type_id": mtid,
                            "name": mnames.get(mtid, str(mtid)),
                            "quantity": qty,
                            "sell_price": sell_p,
                            "buy_price": buy_p,
                            "sell_total": sell_p * qty,
                            "buy_total": buy_p * qty,
                            "icon_url": _icon_url(mtid),
                        }
                    )

    item_dict = dict(item)
    item_dict["icon_url"] = _icon_url(type_id)
    name_resolver.localize_item_row(item_dict)
    return {
        "item": item_dict,
        "region": region,
        "price_snapshot": snap,
        "hub_prices": hub_prices,
        "hub_summary": hub_summary,
        "history": history,
        "manufacturing": mfg,
        "refine_materials": refine_materials,
        "bom_materials": bom_materials,
    }


@router.get("/item/{type_id}/orders")
async def get_item_live_orders(
    type_id: int = Path(..., ge=1), region: str = "Jita", force: bool = False
) -> dict[str, Any]:
    """实时 10 档买卖 ESI 挂单（5 分钟内存缓存；支持五大中心名、纯数字 region_id 与自定义 source_id）。"""
    from services.market import market_source_registry as _ms_reg

    def _resolve_region_id_sync() -> int:
        norm_sid = _ms_reg.resolve_source_id(region)
        is_builtin, builtin_rid = _ms_reg.is_builtin_region_source(norm_sid)
        if is_builtin:
            return int(builtin_rid)
        if str(region).strip().isdigit():
            return int(str(region).strip())
        src = _ms_reg.get_source(norm_sid)
        return int(src["region_id"]) if src and src.get("region_id") else int(_JITA_RID)

    region_id = await asyncio.to_thread(_resolve_region_id_sync)
    cache_key = f"{int(type_id)}:{region_id}"
    now = time.time()

    if not force:
        with _order_cache_lock:
            cached = _order_book_cache.get(cache_key)
        if cached and now - cached[2] < _ORDER_CACHE_TTL_S:
            buy_orders, sell_orders, fetched_ts = cached
            best_buy = max((float(o["price"]) for o in buy_orders), default=0.0)
            best_sell = min((float(o["price"]) for o in sell_orders if float(o["price"]) > 0), default=0.0)
            return {
                "ok": True,
                "type_id": type_id,
                "region": region,
                "region_id": region_id,
                "source": "cache",
                "cached": True,
                "status": text("订单数据已加载（5 分钟缓存）", "Order data loaded (5-minute cache)"),
                "error": "",
                "fetched_at": datetime.fromtimestamp(fetched_ts).strftime("%Y-%m-%d %H:%M:%S"),
                "best_buy": best_buy,
                "best_sell": best_sell,
                "buy_orders": buy_orders,
                "sell_orders": sell_orders,
            }

    try:
        buy_orders, sell_orders = await _fetch_live_orders_async(int(type_id), region_id)
    except Exception as exc:
        log.warning("实时 ESI 订单拉取失败 type_id=%s region=%s", type_id, region, exc_info=True)
        return {
            "ok": False,
            "type_id": type_id,
            "region": region,
            "region_id": region_id,
            "source": "esi_error",
            "cached": False,
            "status": text(f"获取订单失败（已降级）：{exc}", f"Failed to fetch orders (degraded): {exc}"),
            "error": str(exc),
            "fetched_at": "",
            "best_buy": 0.0,
            "best_sell": 0.0,
            "buy_orders": [],
            "sell_orders": [],
        }

    with _order_cache_lock:
        _order_book_cache.set(cache_key, (buy_orders, sell_orders, now))

    best_buy = max((float(o["price"]) for o in buy_orders), default=0.0)
    best_sell = min((float(o["price"]) for o in sell_orders if float(o["price"]) > 0), default=0.0)
    has_orders = bool(buy_orders or sell_orders)
    return {
        "ok": True,
        "type_id": type_id,
        "region": region,
        "region_id": region_id,
        "source": "esi",
        "cached": False,
        "status": (
            text("实时订单数据已加载", "Live order data loaded")
            if has_orders
            else text("该物品当前无挂单", "No orders currently listed for this item")
        ),
        "error": "",
        "fetched_at": datetime.fromtimestamp(now).strftime("%Y-%m-%d %H:%M:%S"),
        "best_buy": best_buy,
        "best_sell": best_sell,
        "buy_orders": buy_orders,
        "sell_orders": sell_orders,
    }


@router.get("/item/{type_id}/refine")
def get_item_refine(
    type_id: int = Path(..., ge=1),
    region: str = "Jita",
    char_name: str = "",
    qty: int = Query(default=1, ge=1),
    facility: bool = False,
    station_eff: float | None = Query(default=None, gt=0.0, le=100.0),
) -> dict[str, Any]:
    """复用 ``RefiningService`` 计算精炼产出、产率、矿石技能说明与利润。"""
    svc = get_container().refining_service
    char_names = char_config_resolver.get_character_list()
    selected_char = char_name.strip() if char_name.strip() in char_names else (char_names[0] if char_names else "")
    skills: dict[str, Any] = {}
    if selected_char:
        try:
            skills = dict((char_config_resolver.resolve_char_config(char_name=selected_char) or {}).get("skills") or {})
        except Exception:
            log.debug("读取角色精炼技能失败 char=%s", selected_char, exc_info=True)

    try:
        ore_is_ore, ore_skill_name = svc.ore_skill_info(type_id)
    except Exception:
        log.warning("解析矿石专精技能失败 type_id=%s", type_id, exc_info=True)
        ore_is_ore, ore_skill_name = False, ""
    ore_skill_level = int(skills.get(ore_skill_name, 0) or 0) if ore_skill_name else 0

    yield_override: float | None = None
    if station_eff is not None and station_eff > 0:
        yield_override = station_eff / 100.0 if station_eff > 1.0 else station_eff

    result = svc.calc_value(
        type_id,
        quantity=qty,
        skills=skills,
        is_player_facility=facility,
        price_hub=region if region in TRADE_HUB_IDS else "Jita",
        yield_override=yield_override,
        ore_skill=ore_skill_level,
    )

    outputs = [
        {
            "type_id": int(o["type_id"]),
            "name": str(o["name"]),
            "qty": float(o["qty"]),
            "price": float(o["price"]),
            "total": float(o["total"]),
            "icon_url": _icon_url(int(o["type_id"])),
        }
        for o in (result.get("output") or [])
    ]

    if not ore_is_ore:
        ore_note = text("矿石专精：非矿石物品，不适用", "Ore specialization: not an ore item, not applicable")
    elif not ore_skill_name:
        ore_note = text(
            "矿石专精：该矿种未映射到处理技术（按 0 级计）",
            "Ore specialization: this ore has no mapped processing skill (treated as level 0)",
        )
    elif not ore_skill_level:
        ore_note = text(
            f"矿石专精：{ore_skill_name} 未填（按 0 级计）",
            f"Ore specialization: {ore_skill_name} not set (treated as level 0)",
        )
    else:
        ore_note = text(
            f"矿石专精：{ore_skill_name} {ore_skill_level} 级",
            f"Ore specialization: {ore_skill_name} level {ore_skill_level}",
        )

    refinable = bool(outputs)
    return {
        "type_id": type_id,
        "region": region,
        "char_name": selected_char,
        "char_names": char_names,
        "qty": qty,
        "facility": facility,
        "station_eff": station_eff,
        "refinable": refinable,
        "yield_rate": float(result.get("yield_rate") or 0.0),
        "yield_pct": round(float(result.get("yield_rate") or 0.0) * 100.0, 2),
        "input_value": float(result.get("input_value") or 0.0),
        "total_output_value": float(result.get("total_value") or 0.0),
        "total_profit": float(result.get("profit") or 0.0),
        "margin_pct": float(result.get("margin_pct") or 0.0),
        "ore_is_ore": ore_is_ore,
        "ore_skill_name": ore_skill_name,
        "ore_skill_level": ore_skill_level,
        "ore_note": ore_note if refinable else "",
        "outputs": outputs,
        "summary": text(
            (
                f"总计：产出 {float(result.get('total_value') or 0.0):,.2f} ISK / "
                f"投入 {float(result.get('input_value') or 0.0):,.2f} ISK / "
                f"利润 {float(result.get('profit') or 0.0):+,.2f} ISK"
                if refinable
                else "该物品不可精炼"
            ),
            (
                f"Total: output {float(result.get('total_value') or 0.0):,.2f} ISK / "
                f"input {float(result.get('input_value') or 0.0):,.2f} ISK / "
                f"profit {float(result.get('profit') or 0.0):+,.2f} ISK"
                if refinable
                else "This item cannot be refined"
            ),
        ),
    }


@router.get("/item/{type_id}/materials")
def get_item_materials(
    type_id: int = Path(..., ge=1),
    region: str = "Jita",
    qty: int = Query(default=1, ge=1),
    bp_me: int = Query(default=0, ge=0, le=10),
) -> dict[str, Any]:
    """复用 ``bom_expander.get_flat_materials`` 计算买卖双价展平材料清单与总计。"""
    hub = region if region in TRADE_HUB_IDS else "Jita"
    try:
        sell_mats = get_flat_materials(type_id, quantity=qty, bp_me=bp_me, price_hub=hub, price_type="sell")
        buy_mats = get_flat_materials(type_id, quantity=qty, bp_me=bp_me, price_hub=hub, price_type="buy")
    except Exception:
        log.warning("BOM 材料展开失败 type_id=%s hub=%s", type_id, hub, exc_info=True)
        return {
            "type_id": type_id,
            "region": hub,
            "qty": qty,
            "bp_me": bp_me,
            "has_recipe": False,
            "materials": [],
            "sell_total": 0.0,
            "buy_total": 0.0,
            "summary": text("该物品没有制造配方", "This item has no manufacturing recipe"),
        }

    if sell_mats and all(int(m.get("type_id") or 0) == int(type_id) for m in sell_mats):
        return {
            "type_id": type_id,
            "region": hub,
            "qty": qty,
            "bp_me": bp_me,
            "has_recipe": False,
            "materials": [],
            "sell_total": 0.0,
            "buy_total": 0.0,
            "summary": text(
                "该物品没有制造配方（基础材料 / 无蓝图）",
                "This item has no manufacturing recipe (base material / no blueprint)",
            ),
        }

    buy_by_id = {int(m.get("type_id") or 0): m for m in buy_mats}
    materials: list[dict[str, Any]] = []
    for m in sell_mats:
        mtid = int(m.get("type_id") or 0)
        bm = buy_by_id.get(mtid, {})
        materials.append(
            {
                "type_id": mtid,
                "name": str(m.get("name") or ""),
                "total_qty": float(m.get("total_qty") or 0.0),
                "buy_price": float(bm.get("unit_price") or 0.0),
                "sell_price": float(m.get("unit_price") or 0.0),
                "buy_total": float(bm.get("subtotal") or 0.0),
                "sell_total": float(m.get("subtotal") or 0.0),
                "icon_url": _icon_url(mtid),
            }
        )

    sell_total = round(sum(float(m.get("subtotal") or 0.0) for m in sell_mats), 2)
    buy_total = round(sum(float(m.get("subtotal") or 0.0) for m in buy_mats), 2)
    return {
        "type_id": type_id,
        "region": hub,
        "qty": qty,
        "bp_me": bp_me,
        "has_recipe": bool(materials),
        "materials": materials,
        "sell_total": sell_total,
        "buy_total": buy_total,
        "summary": text(
            (
                f"共 {len(materials)} 种材料 · 合计（卖价）{sell_total:,.2f} ISK / 合计（买价）{buy_total:,.2f} ISK"
                if materials
                else "该物品没有制造配方（基础材料 / 无蓝图）"
            ),
            (
                f"{len(materials)} materials · total (sell) {sell_total:,.2f} ISK / total (buy) {buy_total:,.2f} ISK"
                if materials
                else "This item has no manufacturing recipe (base material / no blueprint)"
            ),
        ),
    }


@router.get("/item/{type_id}/advice")
def get_item_market_advice(
    type_id: int = Path(..., ge=1),
    region: str = "Jita",
    trend_30d: float | None = Query(default=None, ge=-100.0, le=10000.0),
    broker_pct: float | None = Query(default=None, ge=0.0, le=50.0),
    sales_tax_pct: float | None = Query(default=None, ge=0.0, le=50.0),
    min_daily_volume: float = Query(default=10.0, ge=0.0),
) -> dict[str, Any]:
    """复用 ``market_advice_service.get_trade_advice`` 返回单品 1-tick 市场建议与 UI 指标卡。"""
    from services.market import market_source_registry as _ms_reg

    norm_sid = _ms_reg.resolve_source_id(region)
    is_builtin, builtin_rid = _ms_reg.is_builtin_region_source(norm_sid)
    if is_builtin:
        region_id = int(builtin_rid)
        region_label = _ms_reg.source_id_to_hub_name(norm_sid) or region
    else:
        src = _ms_reg.get_source(norm_sid)
        region_id = int(src["region_id"]) if src and src.get("region_id") else int(market_advice_service.JITA_RID)
        region_label = str(src["short_label"]) if src and src.get("short_label") else region
    raw = market_advice_service.get_trade_advice(
        type_id,
        region_id=region_id,
        trend_30d=trend_30d,
        broker_pct=broker_pct,
        sales_tax_pct=sales_tax_pct,
        min_daily_volume=min_daily_volume,
    )
    verdict = str(raw.get("verdict") or "")
    spread_pct = raw.get("spreadPct")
    fee_pct = raw.get("roundTripFeePct")
    day_vol = raw.get("dayVolume")
    order_vol = raw.get("orderVolume")
    turn_days = raw.get("turnDays")

    queue_text = "—"
    if order_vol is not None:
        queue_text = text(
            f"{int(order_vol):,} 件" if turn_days is None else f"{int(order_vol):,} 件 ≈ {float(turn_days):,.1f} 天",
            f"{int(order_vol):,} units"
            if turn_days is None
            else f"{int(order_vol):,} units ≈ {float(turn_days):,.1f} days",
        )
    day_vol_text = "—"
    if day_vol is not None:
        fv = float(day_vol)
        day_vol_text = f"{int(fv):,}" if fv == int(fv) else f"{fv:,.2f}"

    return {
        **raw,
        "region": region_label,
        "source_id": norm_sid,
        "region_id": region_id,
        "title": pick(_ADVICE_TITLES, verdict, "—"),
        "token": _ADVICE_TOKENS.get(verdict, "TEXT_SECONDARY"),
        "metrics": [
            {
                "label": text("价差（卖−买）", "Spread (sell−buy)"),
                "value": "—" if spread_pct is None else f"{float(spread_pct):,.2f}%",
            },
            {
                "label": text("来回费用（买+卖+税）", "Round-trip cost (buy+sell+tax)"),
                "value": "—" if fee_pct is None else f"{float(fee_pct):,.2f}%",
            },
            {"label": text("近 7 天日均成交", "Avg daily volume (7d)"), "value": day_vol_text},
            {"label": text("卖单队列", "Sell order queue"), "value": queue_text},
        ],
    }


@router.post("/open-market-in-game")
def open_market_in_game_route(payload: dict[str, Any]) -> dict[str, Any]:
    """通过 ESI `POST /ui/openwindow/marketdetails/` 在游戏客户端打开指定物品市场详情。"""
    from services.esi import esi_oauth_service

    raw_tid = payload.get("type_id")
    if isinstance(raw_tid, bool):
        raise HTTPException(status_code=400, detail=text("type_id 必须为正整数", "type_id must be a positive integer"))
    try:
        type_id = int(raw_tid or 0)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=400, detail=text("type_id 必须为正整数", "type_id must be a positive integer")
        ) from exc
    if type_id <= 0:
        raise HTTPException(status_code=400, detail=text("type_id 必须为正整数", "type_id must be a positive integer"))

    raw_cid = payload.get("character_id")
    char_id: int | None = None
    if isinstance(raw_cid, bool):
        raise HTTPException(status_code=400, detail=text("character_id 必须为整数", "character_id must be an integer"))
    if raw_cid not in (None, "", 0):
        try:
            char_id = int(raw_cid)
        except (TypeError, ValueError) as exc:
            raise HTTPException(
                status_code=400, detail=text("character_id 必须为整数", "character_id must be an integer")
            ) from exc

    tokens = esi_oauth_service.list_token_rows()
    if not tokens:
        msg = text("尚未绑定任何 ESI 角色，请先在人物设置中完成授权", "No ESI character authorized yet")
        return {"ok": False, "code": "not_authorized", "message": msg, "error": msg}

    if char_id is None or char_id <= 0:
        char_id = int(tokens[0].get("character_id") or 0)

    return esi_oauth_service.open_market_in_game(char_id, type_id)
