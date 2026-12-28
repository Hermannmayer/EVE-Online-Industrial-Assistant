"""市场脉冲概览、产业链、异动、单品详情与 K 线路由。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from core.logger import log
from services.infra.database_manager import get_db
from services.market.multibuy_helper import format_multibuy
from services.storage import history_parquet_store

from .._i18n_text import is_english, language, pick, text
from .schemas import (
    _ALERT_SOURCE_LABELS,
    _BOM_MAX_DEPTH,
    _DEFAULT_REGION_ID,
    _MOVER_CAP,
    _PLEX_REGION_ID,
    _PLEX_TYPE_ID,
    _PULSE_CHAIN_CACHE,
    _PULSE_MOVERS_CACHE,
    _build_candles_with_ma,
    _calc_tax_rates,
    _latest_prices_map,
    _overview_cache,
    _pulse_cache_gen,
    _read_item_history,
    _resolve_type_names,
    _strip_multibuy_text,
    _table_exists,
)

router = APIRouter()


@router.get("/overview")
def pulse_overview(
    region_id: int = Query(default=_DEFAULT_REGION_ID),
    days: int = Query(default=90, ge=7, le=365),
    chain_key: str = Query(default=""),
    catalog_query: str = Query(default=""),
    catalog_role: str = Query(default="product"),
) -> dict[str, Any]:
    """市场脉冲概览：指数卡片、动态产业链剪刀差曲线与产业链目录表（带 30 秒 TTL 缓存）。"""
    rid = int(region_id)
    req_key = (chain_key or "").strip()
    cat_q = (catalog_query or "").strip()
    cat_role = (catalog_role or "product").strip() or "product"
    cache_gen = 0
    try:
        from services.esi.data_sync_service import get_cache_generation

        cache_gen = int(get_cache_generation())
    except Exception:
        log.debug("读取缓存代际失败，退回 0", exc_info=True)
    cache_key = f"{rid}|{int(days)}|{req_key}|{cat_q}|{cat_role}|{cache_gen}|{language()}"
    cached = _overview_cache.get(cache_key)
    if isinstance(cached, dict):
        return cached

    pq_ready = history_parquet_store.has_parquet_history()
    latest = history_parquet_store.query_latest_history_date() if pq_ready else None

    index_cards: list[dict[str, Any]] = []
    try:
        from services.market.market_index_service import get_index_cards

        index_cards = list(get_index_cards(region_id=rid) or [])
    except Exception:
        log.debug("获取 index_cards 失败", exc_info=True)

    chains: list[dict[str, Any]] = []
    try:
        from services.market.market_chain_service import get_dynamic_chains

        chains = list(get_dynamic_chains(region_id=rid, days=int(days)) or [])
    except Exception:
        log.warning("调用 get_dynamic_chains 失败", exc_info=True)

    active_chain = None
    if chains:
        req_key = (chain_key or "").strip()
        active_chain = next((c for c in chains if str(c.get("key") or "") == req_key), None) or chains[0]

    catalog: list[dict[str, Any]] = []
    selected_key = str(active_chain.get("key") or "") if isinstance(active_chain, dict) else ""
    if selected_key:
        try:
            from services.market.market_chain_service import search_chain_catalog

            catalog = list(
                search_chain_catalog(
                    selected_key,
                    region_id=rid,
                    query=(catalog_query or "").strip(),
                    role=(catalog_role or "product").strip() or "product",
                )
                or []
            )
        except Exception:
            log.debug("调用 search_chain_catalog 失败 key=%s", selected_key, exc_info=True)
            if isinstance(active_chain, dict):
                catalog = list(active_chain.get("components") or [])

    raw_indices: list[dict[str, Any]] = []
    if _table_exists("mkt", "market_index_daily"):
        try:
            raw_indices = [
                dict(r)
                for r in get_db().query_all(
                    "mkt",
                    "SELECT * FROM market_index_daily WHERE region_id = ? ORDER BY date DESC LIMIT 60",
                    (rid,),
                )
            ]
        except Exception:
            log.debug("读取 market_index_daily 失败", exc_info=True)

    result: dict[str, Any] = {
        "region_id": rid,
        "days": int(days),
        "parquet_ready": pq_ready,
        "latest_date": latest,
        "selected_chain_key": selected_key,
        "index_cards": index_cards,
        "indices": raw_indices,
        "chains": chains,
        "active_chain": active_chain,
        "catalog": catalog,
    }
    _overview_cache.set(cache_key, result)
    return result


@router.get("/chain/{chain_key}")
def pulse_single_chain(
    chain_key: str,
    region_id: int = Query(default=_DEFAULT_REGION_ID),
    days: int = Query(default=90, ge=7, le=365),
    catalog_query: str = Query(default=""),
    catalog_role: str = Query(default="product"),
) -> dict[str, Any]:
    """轻量单链查询：仅读取/计算指定产业链与目录，不重算 MER 与其他链。"""
    rid = int(region_id)
    req_key = (chain_key or "").strip()
    if not req_key:
        raise HTTPException(status_code=400, detail=text("chain_key 不能为空", "chain_key cannot be empty"))
    cat_q = (catalog_query or "").strip()
    cat_role = (catalog_role or "product").strip() or "product"
    cache_key = f"{rid}|{int(days)}|{req_key}|{cat_q}|{cat_role}|{_pulse_cache_gen()}|{language()}"
    cached = _PULSE_CHAIN_CACHE.get(cache_key)
    if isinstance(cached, dict):
        return cached

    active_chain = None
    try:
        from services.market.market_chain_service import get_dynamic_chains

        chains = list(get_dynamic_chains(region_id=rid, days=int(days)) or [])
        active_chain = next((c for c in chains if str(c.get("key") or "") == req_key), None)
    except Exception:
        log.warning("查询单链失败 chain_key=%s", req_key, exc_info=True)

    if active_chain is None:
        raise HTTPException(status_code=404, detail=text(f"未找到产业链：{req_key}", f"Chain not found: {req_key}"))

    catalog: list[dict[str, Any]] = []
    try:
        from services.market.market_chain_service import search_chain_catalog

        catalog = list(
            search_chain_catalog(
                req_key,
                region_id=rid,
                query=(catalog_query or "").strip(),
                role=(catalog_role or "product").strip() or "product",
            )
            or []
        )
    except Exception:
        log.debug("查询单链 catalog 失败 chain_key=%s", req_key, exc_info=True)
        catalog = list(active_chain.get("components") or [])

    payload = {"ok": True, "chain": active_chain, "catalog": catalog}
    _PULSE_CHAIN_CACHE.set(cache_key, payload)
    return payload


@router.get("/movers")
def pulse_movers(
    region_id: int = Query(default=_DEFAULT_REGION_ID),
    min_daily_isk: float = Query(default=500_000_000.0, ge=0.0),
    accounting_level: int = Query(default=5, ge=0, le=5),
    broker_level: int = Query(default=5, ge=0, le=5),
    limit: int = Query(default=_MOVER_CAP, ge=1, le=100),
) -> dict[str, Any]:
    """市场异动：3 类核心交易信号表 + 涨跌/价差桶 + 影响我的生产计划成本异动表。"""
    rid = int(region_id)
    sales_tax_pct, broker_fee_pct = _calc_tax_rates(accounting_level, broker_level)
    plan_sig = ""
    try:
        with get_db().connect("user") as uconn:
            r = uconn.execute("SELECT COUNT(*), COALESCE(MAX(id), 0) FROM production_plans").fetchone()
            if r:
                plan_sig = f"{r[0]}:{r[1]}"
    except Exception:
        log.debug("读取市场异动计划签名失败", exc_info=True)
    movers_key = (
        f"{rid}|{float(min_daily_isk):.0f}|{int(accounting_level)}|{int(broker_level)}|{int(limit)}|"
        f"{plan_sig}|{_pulse_cache_gen()}|{language()}"
    )
    cached_movers = _PULSE_MOVERS_CACHE.get(movers_key)
    if isinstance(cached_movers, dict):
        return cached_movers
    filtered: dict[str, Any] = {
        "gainers": [],
        "losers": [],
        "spread_expanders": [],
        "pullback_materials": [],
        "volume_spikes": [],
        "net_spread_ops": [],
        "min_daily_isk": float(min_daily_isk),
        "sales_tax_pct": sales_tax_pct,
        "broker_fee_pct": broker_fee_pct,
    }
    try:
        from services.market.market_chain_service import get_filtered_movers

        res = get_filtered_movers(
            region_id=rid,
            min_daily_isk=float(min_daily_isk),
            sales_tax_pct=sales_tax_pct,
            broker_fee_pct=broker_fee_pct,
            limit=int(limit),
        )
        if isinstance(res, dict):
            filtered.update(res)
    except Exception:
        log.warning("调用 get_filtered_movers 失败", exc_info=True)

    plan_cost_impacts: list[dict[str, Any]] = []
    try:
        from services.market.market_chain_service import get_plan_cost_impacts

        plan_cost_impacts = list(get_plan_cost_impacts(region_id=rid, limit=int(limit)) or [])
    except Exception:
        log.debug("调用 get_plan_cost_impacts 失败", exc_info=True)

    affected_alerts: list[dict[str, Any]] = []
    try:
        from services.market.market_chain_service import get_affected_plan_alerts

        raw_alerts = list(get_affected_plan_alerts(region_id=rid, days=7, limit=int(limit)) or [])
        for a in raw_alerts:
            if not isinstance(a, dict):
                continue
            src = str(a.get("source") or "")
            affected_alerts.append(
                {
                    **a,
                    "source_label": pick(
                        _ALERT_SOURCE_LABELS, src, src or text("产线/机库", "Production lines / hangars")
                    ),
                }
            )
    except Exception:
        log.debug("调用 get_affected_plan_alerts 失败", exc_info=True)

    movers_payload = {
        "region_id": rid,
        "min_daily_isk": float(min_daily_isk),
        "sales_tax_pct": sales_tax_pct,
        "broker_fee_pct": broker_fee_pct,
        "signals": {
            "pullback_materials": filtered.get("pullback_materials", []),
            "volume_spikes": filtered.get("volume_spikes", []),
            "net_spread_ops": filtered.get("net_spread_ops", []),
        },
        "gainers": filtered.get("gainers", []),
        "losers": filtered.get("losers", []),
        "spread_expanders": filtered.get("spread_expanders", []),
        "pullback_materials": filtered.get("pullback_materials", []),
        "volume_spikes": filtered.get("volume_spikes", []),
        "net_spread_ops": filtered.get("net_spread_ops", []),
        "plan_cost_impacts": plan_cost_impacts,
        "affected_alerts": affected_alerts,
    }
    _PULSE_MOVERS_CACHE.set(movers_key, movers_payload)
    return movers_payload


@router.get("/item/{type_id}/detail")
def pulse_item_detail(
    type_id: int,
    region_id: int = Query(default=_DEFAULT_REGION_ID),
    days: int = Query(default=90, ge=7, le=365),
    accounting_level: int = Query(default=5, ge=0, le=5),
    broker_level: int = Query(default=5, ge=0, le=5),
    hangar_id: int | None = Query(default=None),
) -> dict[str, Any]:
    """单品详情抽屉：价格带、工业锚点 pills、1-tick 市场建议、7 列上游 BOM 传导表与 K 线均线。"""
    tid = int(type_id)
    rid = int(region_id)
    sales_tax_pct, broker_fee_pct = _calc_tax_rates(accounting_level, broker_level)

    kline_raw: dict[str, Any] = {}
    try:
        from services.market.market_chain_service import get_item_kline

        kline_raw = dict(get_item_kline(tid, region_id=rid, days=int(days)) or {})
    except Exception:
        log.debug("调用 get_item_kline 失败 type_id=%s", tid, exc_info=True)

    raw_candles = list(kline_raw.get("candles") or [])
    if not raw_candles:
        eff_rid = _PLEX_REGION_ID if (tid == _PLEX_TYPE_ID and rid == _DEFAULT_REGION_ID) else rid
        hist_rows, source = _read_item_history(tid, eff_rid, int(days))
        candles = _build_candles_with_ma(hist_rows)
    else:
        source = "market_chain"
        candles = _build_candles_with_ma(raw_candles)

    price_band = [{"date": c["date"], "low": c["low"], "high": c["high"], "average": c["average"]} for c in candles]
    volume_bars = [{"date": c["date"], "volume": c["volume"]} for c in candles]

    names = _resolve_type_names([tid])
    item_name = str(
        (names.get(tid) if is_english() else None) or kline_raw.get("name") or names.get(tid) or f"Type #{tid}"
    )
    if item_name.isdigit():
        item_name = names.get(tid, f"Type #{tid}")

    anchors: list[dict[str, Any]] = []
    try:
        from services.market.market_chain_service import get_item_industrial_anchors

        anchors = list(get_item_industrial_anchors(tid, region_id=rid, hangar_id=hangar_id) or [])
    except Exception:
        log.debug("调用 get_item_industrial_anchors 失败 type_id=%s", tid, exc_info=True)

    advice: dict[str, Any] = {}
    try:
        from services.market.market_advice_service import get_trade_advice

        advice = dict(
            get_trade_advice(
                tid,
                region_id=rid,
                broker_pct=broker_fee_pct,
                sales_tax_pct=sales_tax_pct,
            )
            or {}
        )
    except Exception:
        log.warning("调用 get_trade_advice 失败 type_id=%s", tid, exc_info=True)

    transmission_chain: list[dict[str, Any]] = []
    try:
        from services.market.market_chain_service import get_transmission_chain

        transmission_chain = list(get_transmission_chain(tid, depth=_BOM_MAX_DEPTH, region_id=rid) or [])
    except Exception:
        log.debug("调用 get_transmission_chain 失败 type_id=%s", tid, exc_info=True)

    latest_quote = _latest_prices_map([tid], rid).get(tid, {})
    return {
        "type_id": tid,
        "name": item_name,
        "icon_url": f"/api/icons/{tid}.png",
        "region_id": rid,
        "source": source,
        "latest_buy_price": kline_raw.get("buy_price", latest_quote.get("buy_price")),
        "latest_sell_price": kline_raw.get("sell_price", latest_quote.get("sell_price")),
        "price_band": price_band,
        "volume_bars": volume_bars,
        "anchors": anchors,
        "ref_lines": anchors,
        "advice": advice,
        "transmission_chain": transmission_chain,
        "candles": candles,
        "intraday": list(kline_raw.get("intraday") or []),
        "multibuy_text": _strip_multibuy_text(format_multibuy([{"name": item_name, "quantity": 1}])),
    }


@router.get("/item/{type_id}/kline")
def item_kline(
    type_id: int,
    days: int = Query(default=120, ge=7, le=365),
    region_id: int = Query(default=_DEFAULT_REGION_ID),
) -> dict[str, Any]:
    """读取单品日线（优先 DuckDB Parquet，回退 SQLite）并计算 MA5/MA10/MA20。"""
    eff_region_id = (
        _PLEX_REGION_ID if (int(type_id) == _PLEX_TYPE_ID and int(region_id) == _DEFAULT_REGION_ID) else int(region_id)
    )
    rows, source = _read_item_history(int(type_id), eff_region_id, int(days))
    if not rows and eff_region_id != int(region_id):
        rows, source = _read_item_history(int(type_id), int(region_id), int(days))
    candles = _build_candles_with_ma(rows)
    names = _resolve_type_names([int(type_id)])
    latest_price = _latest_prices_map([int(type_id)], int(region_id)).get(int(type_id), {})
    return {
        "type_id": int(type_id),
        "name": names.get(int(type_id), f"Type #{type_id}"),
        "region_id": int(region_id),
        "source": source,
        "latest_buy_price": latest_price.get("buy_price"),
        "latest_sell_price": latest_price.get("sell_price"),
        "items": candles,
    }
