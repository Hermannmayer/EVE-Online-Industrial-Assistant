"""公共合同检索、后台任务与批量关注 API（Facade，挂载任务与详情子路由）。"""

from __future__ import annotations

import sqlite3
import threading
import time
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from core.constants import TRADE_HUB_IDS
from services.infra import name_resolver as name_resolver
from services.infra.database_manager import get_db
from services.infra.event_bus import EVENT_WATCHLIST_CHANGED, get_event_bus
from services.market import contract_service, watchlist_manager

from .._i18n_text import is_english
from .._i18n_text import text as t
from . import contracts_detail, contracts_tasks
from .contract_queries import (
    _abyssal_type_ids as _abyssal_type_ids,
)
from .contract_queries import (
    _attach_icon_fields,
    _build_contract_where,
    _count_contracts_sql,
    _enrich_arbitrage_fields,
    _enrich_contract_rows_multi_region,
    _query_contract_rows_sql,
    get_item_taxonomy_cache,
)
from .contract_queries import (
    _blueprint_type_ids as _blueprint_type_ids,
)
from .contract_queries import (
    _history_stats_for as _history_stats_for,
)
from .contract_queries import (
    _latest_bids_for as _latest_bids_for,
)
from .contract_queries import (
    _recipes_for as _recipes_for,
)
from .contracts_detail import (
    _BIDS_CACHE,
    _BIDS_CACHE_LOCK,
    _BIDS_CACHE_MAX,
    _BIDS_CACHE_TTL_S,
    _put_bounded_cache,
    _resolve_tax_profile,
    _resolve_token_char_id_by_name,
    get_contract_bids,
    get_contract_items,
    get_personal_contracts,
    open_contract_in_game_route,
)
from .contracts_tasks import (
    _ContractTaskTracker,
    _task_tracker,
    cancel_contracts_task,
    get_contracts_task_status,
    start_contracts_fetch,
    start_contracts_fill_items,
    start_contracts_smart_sync,
)
from .schemas import (
    _icon_url as _icon_url,
)
from .schemas import (
    _resolve_hub_region_id as _resolve_hub_region_id,
)
from .schemas import _table_exists, _validate_side

router = APIRouter()

_VALID_JUMP_MODES = frozenset(contract_service.JUMP_MODES)

_CONTRACT_TYPE_ALIASES = {
    "auction": "auction",
    "exchange": "item_exchange",
    "item_exchange": "item_exchange",
    "courier": "courier",
}

_LIST_CACHE_TTL_S = 120.0
_LIST_CACHE_MAX = 64
_LIST_CACHE_LOCK = threading.RLock()
_LIST_CACHE: dict[tuple[Any, ...], tuple[float, dict[str, Any]]] = {}
_LIST_CACHE_GEN = 0


def _normalize_contract_type(contract_type: str) -> str:
    key = contract_type.strip().lower()
    if key in _CONTRACT_TYPE_ALIASES:
        return _CONTRACT_TYPE_ALIASES[key]
    raise HTTPException(
        status_code=400,
        detail=t(f"不支持的合同类型: {contract_type}", f"Unsupported contract type: {contract_type}"),
    )


def _region_label(region_id: int | None) -> str:
    """星域标签：未指定 → 全部星域；en-US 用英文星域名，查不到保留中文名。"""
    if region_id is None:
        return t("全部星域", "All regions")
    name = contract_service.region_name(region_id)
    if not is_english():
        return name
    try:
        row = get_db().query_one("ref", "SELECT region_name FROM region WHERE region_id = ?", (region_id,))
    except sqlite3.OperationalError:
        row = None
    if row is not None and row["region_name"]:
        return str(row["region_name"])
    return name


def _invalidate_contract_cache() -> None:
    """清理合同列表内存缓存并递增代际计数。"""
    global _LIST_CACHE_GEN
    with _LIST_CACHE_LOCK:
        _LIST_CACHE.clear()
        _LIST_CACHE_GEN += 1


def _items_fill_progress(
    region_id: int | None,
    contract_type: str,
    region_ids: list[int] | None = None,
) -> tuple[int, int]:
    """统计指定星域（或星域集合）与合同类型下已补齐物品的合同数与总合同数。"""
    if contract_type not in ("item_exchange", "auction") or not _table_exists("mkt", "public_contracts"):
        return 0, 0
    where = ["type = ?"]
    params: list[Any] = [contract_type]
    clean_rids = sorted({int(r) for r in (region_ids or []) if r is not None and int(r) > 0})
    if len(clean_rids) > 1:
        ph = ",".join("?" for _ in clean_rids)
        where.append(f"region_id IN ({ph})")
        params.extend(clean_rids)
    elif len(clean_rids) == 1:
        where.append("region_id = ?")
        params.append(clean_rids[0])
    elif region_id is not None and region_id > 0:
        where.append("region_id = ?")
        params.append(int(region_id))
    clause = " AND ".join(where)
    row = get_db().query_one(
        "mkt",
        f"SELECT SUM(CASE WHEN items_fetched_at IS NOT NULL THEN 1 ELSE 0 END), COUNT(*) "
        f"FROM public_contracts WHERE {clause}",
        tuple(params),
    )
    if not row:
        return 0, 0
    return int(row[0] or 0), int(row[1] or 0)


def _sort_contract_rows(rows: list[dict[str, Any]], sort_by: str, sort_dir: str) -> list[dict[str, Any]]:
    """对合同行按指定字段安全排序，None 值始终排在末尾。"""
    key = sort_by.strip().lower()
    reverse = sort_dir.strip().lower() != "asc"
    field_map = {
        "instant_profit": "instant_profit",
        "retail_profit": "retail_profit",
        "mfg_profit": "mfg_profit",
        "bp_verdict_profit_retail": "bp_verdict_profit_retail",
        "bp_verdict_profit_instant": "bp_verdict_profit_instant",
        "instant_roi_pct": "instant_roi_pct",
        "retail_roi_pct": "retail_roi_pct",
        "effective_cost": "effective_cost",
        "price_diff": "price_diff",
        "diff_pct": "diff_pct",
        "remaining_seconds": "remaining_seconds",
        "bpc_mfg_value": "bpc_mfg_value",
        "bpo_market_value": "bpo_market_value",
        "market_value": "market_value",
        "entry_cost": "entry_cost",
        "buyout": "buyout",
        "current_bid": "current_bid",
    }
    col = field_map.get(key)
    if not col:
        return rows
    valid: list[tuple[float, dict[str, Any]]] = []
    missing: list[dict[str, Any]] = []
    for r in rows:
        v = r.get(col)
        if v is None or v == "":
            missing.append(r)
            continue
        try:
            valid.append((float(v), r))
        except (TypeError, ValueError):
            missing.append(r)
    valid.sort(key=lambda pair: pair[0], reverse=reverse)
    return [pair[1] for pair in valid] + missing


@router.get("/contracts/regions")
def search_contract_regions(
    q: str = "",
    limit: int = Query(default=30, ge=1, le=200),
) -> dict[str, Any]:
    """全宇宙星域模糊搜索（中英文名称均可匹配）。"""
    rows = contract_service.list_regions(query=q, limit=limit)
    return {"items": rows}


@router.get("/contracts/categories")
def get_contract_categories() -> dict[str, Any]:
    """返回合同筛选所需的物品大类/二级分类树与科技等级定义。"""
    taxonomy = get_item_taxonomy_cache()
    return {
        "categories": taxonomy["categories"],
        "tech_levels": taxonomy["tech_levels"],
    }


@router.post("/contracts/watchlist-batch")
def batch_add_contract_items_to_watchlist(payload: dict[str, Any]) -> dict[str, Any]:
    """将合同中的多个物品批量加入关注列表并发布 `EVENT_WATCHLIST_CHANGED`。"""
    try:
        raw_region = payload.get("region_id")
        if isinstance(raw_region, bool):
            raise ValueError("bool")
        region_id = int(raw_region) if raw_region is not None and int(raw_region) > 0 else int(TRADE_HUB_IDS["Jita"])
        contract_id = payload.get("contract_id")
        default_note = str(
            payload.get("note")
            or (t(f"来自合同 #{contract_id}", f"From contract #{contract_id}") if contract_id else "")
        )
        raw_ids = payload.get("type_ids")
        type_ids: list[int] = []
        if isinstance(raw_ids, list):
            for raw_t in raw_ids:
                if raw_t is None:
                    continue
                if isinstance(raw_t, bool):
                    raise ValueError("bool")
                tid = int(raw_t)
                if tid > 0:
                    type_ids.append(tid)
        raw_items = payload.get("items")
        if isinstance(raw_items, list):
            for it in raw_items:
                if isinstance(it, dict) and it.get("type_id") is not None:
                    if isinstance(it["type_id"], bool):
                        raise ValueError("bool")
                    tid = int(it["type_id"])
                    if tid > 0:
                        type_ids.append(tid)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=400, detail=t("region_id / type_id 必须为整数", "region_id / type_id must be integers")
        ) from exc

    unique_ids = list(dict.fromkeys(type_ids))
    if not unique_ids:
        raise HTTPException(
            status_code=400,
            detail=t("请至少提供一个有效的 type_id", "Provide at least one valid type_id"),
        )

    watchlist_ids: list[int] = []
    for tid in unique_ids:
        wid = watchlist_manager.add_to_watchlist(tid, region_id=region_id, note=default_note)
        if wid:
            watchlist_ids.append(int(wid))

    if watchlist_ids:
        get_event_bus().publish(
            EVENT_WATCHLIST_CHANGED,
            {"source": "contract", "count": len(watchlist_ids), "contract_id": contract_id},
        )
    return {
        "ok": True,
        "added": len(watchlist_ids),
        "region_id": region_id,
        "watchlist_ids": watchlist_ids,
    }


@router.get("/contracts")
def list_contracts(
    contract_type: str = "item_exchange",
    region_id: int | None = None,
    region_ids: str = "",
    q: str = "",
    issuer: str = "",
    min_price: float | None = None,
    max_price: float | None = None,
    min_hours_left: float | None = None,
    blueprint_only: bool = False,
    hide_expired: bool = True,
    price_type: str = "sell",
    jump_mode: str = "none",
    min_security: float = 0.45,
    char_name: str = "",
    arbitrage_only: bool = False,
    profit_mode: str = "all",
    composition: str = "all",
    category_id: int | None = None,
    group_id: int | None = None,
    tech_levels: str = "",
    bp_mode: str = "all",
    filter_scam: bool = True,
    min_profit: float | None = None,
    min_roi_pct: float | None = None,
    min_daily_isk: float = 5_000_000.0,
    max_deviation_pct: float = 50.0,
    sort_by: str = "instant_profit",
    sort_dir: str = "desc",
    limit: int = Query(default=contract_service.DEFAULT_LIMIT, ge=1, le=contract_service.DEFAULT_LIMIT),
) -> dict[str, Any]:
    """查询本地缓存的公共合同列表（双口径套利估值、防骗筛选、分类/构成/科技等级与内存缓存）。"""
    t0 = time.perf_counter()
    norm_type = _normalize_contract_type(contract_type)
    norm_price_type = _validate_side(price_type, "price_type")
    norm_bp_mode = bp_mode.strip().lower()
    if norm_bp_mode not in ("all", "any", "bpo", "bpc"):
        norm_bp_mode = "all"
    norm_profit_mode = profit_mode.strip().lower()
    if norm_profit_mode not in ("all", "any", "instant", "retail", "mfg"):
        norm_profit_mode = "all"
    if arbitrage_only and norm_profit_mode == "all":
        norm_profit_mode = "any"
    norm_composition = composition.strip().lower()
    if norm_composition not in ("all", "items_only", "blueprints_only", "mixed"):
        norm_composition = "all"
    norm_jump_mode = jump_mode.strip().lower()
    if norm_jump_mode not in _VALID_JUMP_MODES:
        raise HTTPException(
            status_code=400,
            detail=t(f"不支持的 jump_mode: {jump_mode}", f"Unsupported jump_mode: {jump_mode}"),
        )

    parsed_rids: list[int] = []
    if region_ids.strip():
        for part in region_ids.split(","):
            s = part.strip()
            if s.isdigit() and int(s) > 0:
                parsed_rids.append(int(s))
        parsed_rids = sorted(set(parsed_rids))
    if not parsed_rids and region_id is not None and region_id > 0:
        parsed_rids = [int(region_id)]
    single_rid: int | None = parsed_rids[0] if len(parsed_rids) == 1 else None

    tl_filter = tuple(sorted({p.strip().lower() for p in tech_levels.split(",") if p.strip()}))

    if not _table_exists("mkt", "public_contracts"):
        return {
            "items": [],
            "counts": {"auction": 0, "item_exchange": 0, "courier": 0},
            "contract_type": norm_type,
            "region_id": single_rid,
            "region_ids": parsed_rids,
            "region_label": "",
            "elapsed_ms": 0.0,
            "cached": False,
            "items_filled_count": 0,
            "items_total_count": 0,
        }

    kw = q.strip()
    effective_bp_only = bool(blueprint_only or norm_bp_mode in ("any", "bpo", "bpc"))
    cache_key = (
        _LIST_CACHE_GEN,
        norm_type,
        tuple(parsed_rids),
        kw,
        issuer.strip(),
        min_price,
        max_price,
        min_hours_left,
        effective_bp_only,
        norm_bp_mode,
        norm_profit_mode,
        norm_composition,
        category_id,
        group_id,
        tl_filter,
        hide_expired,
        norm_price_type,
        norm_jump_mode,
        round(float(min_security), 3),
        char_name.strip(),
        arbitrage_only,
        filter_scam,
        min_profit,
        min_roi_pct,
        float(min_daily_isk),
        float(max_deviation_pct),
        sort_by.strip().lower(),
        sort_dir.strip().lower(),
        int(limit),
    )
    now_m = time.monotonic()
    with _LIST_CACHE_LOCK:
        hit = _LIST_CACHE.get(cache_key)
        if hit and now_m - hit[0] < _LIST_CACHE_TTL_S:
            return {
                **hit[1],
                "cached": True,
                "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            }

    tax_profile = _resolve_tax_profile(single_rid, char_name)
    base_filters: dict[str, Any] = {
        "price_min": min_price if min_price is not None and min_price > 0 else None,
        "price_max": max_price if max_price is not None and max_price > 0 else None,
        "blueprint_only": False,
        "min_hours_left": min_hours_left if min_hours_left is not None and min_hours_left > 0 else None,
        "issuer": issuer.strip() or None,
        "hide_expired": hide_expired,
    }

    query_limit = min(max(int(limit) * 2, 500), 5000) if norm_type in ("item_exchange", "auction") else int(limit)
    preloaded_ctx: dict[str, Any] = {}
    if single_rid is not None and not kw:
        rid = single_rid
        if norm_type == "courier":
            rows = contract_service.load_courier_contracts(
                rid, norm_jump_mode, min_security, base_filters, limit=query_limit
            )
        elif norm_type == "auction":
            rows, preloaded_ctx = contract_service.load_auction_contracts(
                rid, norm_price_type, base_filters, limit=query_limit, return_context=True
            )
        else:
            rows, preloaded_ctx = contract_service.load_exchange_contracts(
                rid, norm_price_type, base_filters, limit=query_limit, return_context=True
            )
        _attach_icon_fields(rows)

        counts: dict[str, int] = {}
        count_filters = {**base_filters, "blueprint_only": bool(blueprint_only)}
        for tab_type in ("auction", "item_exchange", "courier"):
            counts[tab_type] = contract_service.count_tab(rid, tab_type, count_filters)
        region_label = _region_label(rid)
    else:
        clause, params = _build_contract_where(
            region_id=single_rid,
            region_ids=parsed_rids if len(parsed_rids) > 1 else None,
            contract_type=norm_type,
            q=kw,
            issuer=issuer,
            min_price=min_price,
            max_price=max_price,
            min_hours_left=min_hours_left,
            blueprint_only=False,
            hide_expired=hide_expired,
        )
        raw_rows = _query_contract_rows_sql(clause, params, query_limit)
        rows = _enrich_contract_rows_multi_region(
            rows=raw_rows,
            contract_type=norm_type,
            price_type=norm_price_type,
            jump_mode=norm_jump_mode,
            min_security=min_security,
        )
        counts = {}
        for tab_type in ("auction", "item_exchange", "courier"):
            c_clause, c_params = _build_contract_where(
                region_id=single_rid,
                region_ids=parsed_rids if len(parsed_rids) > 1 else None,
                contract_type=tab_type,
                q=kw,
                issuer=issuer,
                min_price=min_price,
                max_price=max_price,
                min_hours_left=min_hours_left,
                blueprint_only=bool(blueprint_only),
                hide_expired=hide_expired,
            )
            counts[tab_type] = _count_contracts_sql(c_clause, c_params)
        region_label = (
            t(f"{len(parsed_rids)} 个星域", f"{len(parsed_rids)} regions")
            if len(parsed_rids) > 1
            else _region_label(single_rid)
        )

    if norm_type in ("item_exchange", "auction") and rows:
        _enrich_arbitrage_fields(
            rows=rows,
            contract_type=norm_type,
            region_id=single_rid,
            sales_tax_rate=float(tax_profile["sales_tax_rate"]),
            broker_fee_rate=float(tax_profile["broker_fee_rate"]),
            min_daily_isk=float(min_daily_isk),
            max_price_deviation_pct=float(max_deviation_pct),
            preloaded_items=preloaded_ctx.get("items"),
            preloaded_bp_ids=preloaded_ctx.get("blueprint_ids"),
            preloaded_recipes=preloaded_ctx.get("recipes"),
            preloaded_price_map=preloaded_ctx.get("price_map"),
            preloaded_price_type=preloaded_ctx.get("price_type"),
        )
        filtered: list[dict[str, Any]] = []
        blocking = {"buyer_gives_items", "low_liquidity_inflated", "has_abyssal"}
        tl_set = set(tl_filter)
        for r in rows:
            if norm_bp_mode == "any" and not r.get("has_blueprint"):
                continue
            if norm_bp_mode == "bpo" and not r.get("has_bpo"):
                continue
            if norm_bp_mode == "bpc" and not r.get("has_bpc"):
                continue
            if (
                blueprint_only
                and norm_bp_mode == "all"
                and not r.get("has_blueprint")
                and not (
                    not r.get("items_loaded")
                    and 0.0 < float(r.get("volume") or 0.0) <= contract_service.BLUEPRINT_VOLUME_MAX
                )
            ):
                continue
            if norm_composition != "all" and str(r.get("composition") or "") != norm_composition:
                continue
            if category_id is not None and category_id > 0:
                cat_match = (int(category_id) in (r.get("top_cat_ids") or ())) or (
                    int(category_id) in (r.get("product_cat_ids") or ())
                )
                if not cat_match:
                    continue
            if group_id is not None and group_id > 0:
                if int(group_id) not in (r.get("sub_cat_ids") or ()):
                    continue
            if tl_set and not (tl_set & set(r.get("tech_levels") or ())):
                continue

            flags = set(r.get("risk_flags") or ())
            if filter_scam and (flags & blocking):
                continue
            if norm_profit_mode != "all":
                if r.get("status") != "ok":
                    continue
                if flags & {"buyer_gives_items", "has_abyssal"}:
                    continue
                ip = float(r["instant_profit"]) if r.get("instant_profit") is not None else -1.0
                rp = float(r["retail_profit"]) if r.get("retail_profit") is not None else -1.0
                mp = float(r["mfg_profit"]) if r.get("mfg_profit") is not None else -1.0
                if norm_profit_mode == "any" and not (ip > 0 or rp > 0 or mp > 0):
                    continue
                if norm_profit_mode == "instant" and not (ip > 0):
                    continue
                if norm_profit_mode == "retail" and not (rp > 0):
                    continue
                if norm_profit_mode == "mfg" and not (mp > 0):
                    continue
            if min_profit is not None:
                best_p = max(
                    float(r["instant_profit"]) if r.get("instant_profit") is not None else float("-inf"),
                    float(r["retail_profit"]) if r.get("retail_profit") is not None else float("-inf"),
                )
                if best_p < float(min_profit):
                    continue
            if min_roi_pct is not None:
                best_roi = max(
                    float(r["instant_roi_pct"]) if r.get("instant_roi_pct") is not None else float("-inf"),
                    float(r["retail_roi_pct"]) if r.get("retail_roi_pct") is not None else float("-inf"),
                )
                if best_roi < float(min_roi_pct):
                    continue
            filtered.append(r)
        rows = _sort_contract_rows(filtered, sort_by, sort_dir)[: int(limit)]

    filled_cnt, total_cnt = _items_fill_progress(single_rid, norm_type, parsed_rids)
    payload_out: dict[str, Any] = {
        "items": rows,
        "counts": counts,
        "contract_type": norm_type,
        "region_id": single_rid,
        "region_ids": parsed_rids,
        "region_label": region_label,
        "price_type": norm_price_type,
        "jump_mode": norm_jump_mode,
        "hide_expired": hide_expired,
        "limit": limit,
        "tax_profile": tax_profile,
        "items_filled_count": filled_cnt,
        "items_total_count": total_cnt,
    }
    with _LIST_CACHE_LOCK:
        _put_bounded_cache(_LIST_CACHE, cache_key, payload_out, _LIST_CACHE_MAX)
    return {
        **payload_out,
        "cached": False,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


router.include_router(contracts_tasks.router)
router.include_router(contracts_detail.router)

__all__ = [
    "router",
    "_VALID_JUMP_MODES",
    "_CONTRACT_TYPE_ALIASES",
    "_LIST_CACHE_TTL_S",
    "_LIST_CACHE_MAX",
    "_LIST_CACHE_LOCK",
    "_LIST_CACHE",
    "_LIST_CACHE_GEN",
    "_BIDS_CACHE_TTL_S",
    "_BIDS_CACHE_MAX",
    "_BIDS_CACHE_LOCK",
    "_BIDS_CACHE",
    "_ContractTaskTracker",
    "_task_tracker",
    "_normalize_contract_type",
    "_region_label",
    "_put_bounded_cache",
    "_invalidate_contract_cache",
    "_items_fill_progress",
    "_resolve_tax_profile",
    "_sort_contract_rows",
    "_resolve_token_char_id_by_name",
    "start_contracts_smart_sync",
    "get_personal_contracts",
    "get_contract_bids",
    "open_contract_in_game_route",
    "search_contract_regions",
    "get_contract_categories",
    "get_contracts_task_status",
    "start_contracts_fetch",
    "start_contracts_fill_items",
    "cancel_contracts_task",
    "batch_add_contract_items_to_watchlist",
    "list_contracts",
    "get_contract_items",
]


from core.cache_generation import register_cache_invalidator as _register_cache_inv  # noqa: E402

_register_cache_inv(_invalidate_contract_cache)
