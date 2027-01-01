"""物品查询域物品路由共享的市场树、分类筛选与可制造清单计算辅助函数。"""

from __future__ import annotations

import json
import threading
from collections.abc import Mapping, Sequence
from typing import Any, cast

from core.cache import TtlLRUCache
from core.constants import TRADE_HUB_IDS
from core.container import get_container
from core.formatting import fmt_tag
from core.logger import log
from services.esi import char_config_resolver
from services.industry.research_calculator import research_costs_batch
from services.infra import name_resolver
from services.infra.event_bus import (
    EVENT_CHAR_CONFIG_CHANGED,
    EVENT_HANGAR_CONFIG_CHANGED,
    EVENT_INVENTORY_CHANGED,
    EVENT_PLANS_CHANGED,
    EVENT_PRICES_UPDATED,
    get_event_bus,
)
from services.infra.terminology import term
from services.market import market_browser_service
from services.market.price_history import get_history_summary
from services.storage import inventory_manager
from services.storage.inventory_manager import (
    STATE_BPC_INVENTABLE,
    STATE_BPO,
    STATE_IN_PLAN,
    STATE_NO_BLUEPRINT,
    get_production_state_flags,
    get_stock_and_order_flags,
)

from .._i18n_text import text
from ._common import _icon_url
from .schemas import ManufacturableRequest

_MFG_STATUS_TEXT: dict[str, tuple[str, str]] = {
    "no_blueprint": ("无蓝图", "No blueprint"),
    "no_price": ("无价格", "No price"),
    "no_materials": ("无材料", "No materials"),
    "no_depth": ("市场无买单", "No market buy orders"),
}

_CATEGORY_LABELS: dict[str, tuple[str, str]] = {
    "all": (term.market_category("all"), "All categories"),
    "unmanufacturable": (term.market_category("unmanufacturable"), "Not manufacturable"),
    "t1_mfg": (term.market_category("t1_mfg"), "Blueprint manufacturing (T1)"),
    "t2_invention": (term.market_category("t2_invention"), "Invention manufacturing (T2)"),
    "faction": (term.market_category("faction"), "Faction blueprint manufacturing"),
    "reaction": (term.market_category("reaction"), "Reaction"),
    "planetary": (term.market_category("planetary"), "Planetary industry"),
    "all_manufacturable": (term.market_category("all_manufacturable"), "All manufacturable"),
}

_ALL_CATEGORIES: tuple[tuple[str, tuple[str, str]], ...] = (
    ("all", _CATEGORY_LABELS["all"]),
    ("unmanufacturable", _CATEGORY_LABELS["unmanufacturable"]),
    ("t1_mfg", _CATEGORY_LABELS["t1_mfg"]),
    ("t2_invention", _CATEGORY_LABELS["t2_invention"]),
    ("faction", _CATEGORY_LABELS["faction"]),
    ("reaction", _CATEGORY_LABELS["reaction"]),
    ("planetary", _CATEGORY_LABELS["planetary"]),
)

_MFG_CATEGORIES: tuple[tuple[str, tuple[str, str]], ...] = (
    ("all", _CATEGORY_LABELS["all_manufacturable"]),
    ("t1", _CATEGORY_LABELS["t1_mfg"]),
    ("t2", _CATEGORY_LABELS["t2_invention"]),
    ("faction", _CATEGORY_LABELS["faction"]),
    ("reaction", _CATEGORY_LABELS["reaction"]),
)

_STOCK_FILTER_LABELS: tuple[tuple[str, tuple[str, str]], ...] = (
    ("all", ("全部", "All")),
    ("in_stock", ("库中有", "In stock")),
    ("has_orders", ("有挂单", "Listed")),
    ("both", ("库中有且有挂单", "In stock and listed")),
    ("no_blueprint", ("无蓝图", "No blueprint")),
    ("has_bpo", ("有原图待拷贝", "BPO ready to copy")),
    ("has_bpc_inventable", ("有拷贝待发明", "BPC ready to invent")),
    ("in_plan", ("正在制造", "In production")),
)

_SALES_FILTER_LABELS: tuple[tuple[str, tuple[str, str], int], ...] = (
    ("all", ("全部", "All"), 0),
    ("1", ("≥1", "≥1"), 1),
    ("10", ("≥10", "≥10"), 10),
    ("100", ("≥100", "≥100"), 100),
    ("1000", ("≥1000", "≥1000"), 1000),
)

_STOCK_FILTER_STATE: dict[str, str] = {
    "no_blueprint": STATE_NO_BLUEPRINT,
    "has_bpo": STATE_BPO,
    "has_bpc_inventable": STATE_BPC_INVENTABLE,
    "in_plan": STATE_IN_PLAN,
}

_STOCK_FILTER_INDEX_KEYS: tuple[str, ...] = (
    "all",
    "in_stock",
    "has_orders",
    "both",
    "no_blueprint",
    "has_bpo",
    "has_bpc_inventable",
    "in_plan",
)

_score_cache = TtlLRUCache(max_size=2000, ttl_seconds=1800)
_mfg_tree_cache = TtlLRUCache(max_size=8, ttl_seconds=1800)
_mfg_cat_cache = TtlLRUCache(max_size=8, ttl_seconds=1800)
_mfg_response_cache = TtlLRUCache(max_size=64, ttl_seconds=600)
_mfg_cache_version = 0
_mfg_cache_version_lock = threading.Lock()


def invalidate_manufacturable_caches() -> None:
    """统一清理可制造清单、评分、分类集合与市场树进程内缓存。"""
    global _mfg_cache_version
    with _mfg_cache_version_lock:
        _mfg_cache_version += 1
    _score_cache.invalidate()
    _mfg_response_cache.invalidate()
    _mfg_tree_cache.invalidate()
    _mfg_cat_cache.invalidate()


def _on_mfg_invalidation_event(_payload: dict[str, Any]) -> None:
    invalidate_manufacturable_caches()


for _evt in (
    EVENT_PRICES_UPDATED,
    EVENT_INVENTORY_CHANGED,
    EVENT_HANGAR_CONFIG_CHANGED,
    EVENT_CHAR_CONFIG_CHANGED,
    EVENT_PLANS_CHANGED,
):
    get_event_bus().subscribe(_evt, _on_mfg_invalidation_event)


def _get_cached_flat_tree(manufacturable_only: bool) -> list[dict[str, Any]]:
    lang = name_resolver.current_item_language()
    cache_key = f"{'mfg' if manufacturable_only else 'all'}:{lang}"
    cached = _mfg_tree_cache.get(cache_key)
    if cached is not None:
        return cast(list[dict[str, Any]], cached)
    if manufacturable_only:
        raw_tree = get_container().blueprint_repo.get_manufacturable_market_tree()
    else:
        raw_tree = market_browser_service.fetch_market_tree()
    nodes = _flatten_market_tree(raw_tree)
    _mfg_tree_cache.set(cache_key, nodes)
    return nodes


def _flatten_market_tree(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """把 ``[{id, p, n}]`` 转为深度优先扁平节点列表。"""
    by_id = {d["id"]: d for d in items}
    children: dict[Any, list[dict[str, Any]]] = {}
    roots: list[dict[str, Any]] = []
    for d in items:
        parent = d.get("p")
        if parent is not None and parent in by_id:
            children.setdefault(parent, []).append(d)
        else:
            roots.append(d)

    out: list[dict[str, Any]] = []

    def _walk(node: dict[str, Any], depth: int, parent: Any) -> None:
        kids = children.get(node["id"], [])
        out.append(
            {
                "id": int(node["id"]),
                "parent": int(parent) if parent is not None else None,
                "name": str(node["n"]),
                "depth": depth,
                "has_children": bool(kids),
            }
        )
        for kid in kids:
            _walk(kid, depth + 1, node["id"])

    for root in roots:
        _walk(root, 0, None)
    return out


def _subtree_group_ids(flat_nodes: Sequence[Mapping[str, Any]], root_id: int) -> list[int]:
    start = next((i for i, r in enumerate(flat_nodes) if int(r["id"]) == int(root_id)), None)
    if start is None:
        return [int(root_id)]
    depth = int(flat_nodes[start]["depth"])
    out = [int(root_id)]
    for node in flat_nodes[start + 1 :]:
        if int(node["depth"]) <= depth:
            break
        out.append(int(node["id"]))
    return out


def _subtree_category_counts(
    flat_nodes: Sequence[Mapping[str, Any]],
    product_groups: Mapping[int, int],
    category_sets: Mapping[str, set[int]],
) -> dict[int, dict[str, int]]:
    counts: dict[int, dict[str, int]] = {int(node["id"]): {} for node in flat_nodes}
    for tid, gid in product_groups.items():
        bucket = counts.get(int(gid))
        if bucket is None:
            continue
        for cat_key, id_set in category_sets.items():
            if tid in id_set:
                bucket[cat_key] = bucket.get(cat_key, 0) + 1
    for node in reversed(flat_nodes):
        parent = node.get("parent")
        if parent is not None and int(parent) in counts:
            parent_bucket = counts[int(parent)]
            for cat_key, n in counts[int(node["id"])].items():
                parent_bucket[cat_key] = parent_bucket.get(cat_key, 0) + n
    return counts


def _mfg_category_sets() -> dict[str, set[int]]:
    cached = _mfg_cat_cache.get("mfg_cats")
    if cached is not None:
        return cast(dict[str, set[int]], cached)
    repo = get_container().blueprint_repo
    result = {
        "all": set(repo.get_all_product_ids("manufacturing")),
        "t1": set(repo.get_t1_manufacturable_product_ids()),
        "t2": set(repo.get_t2_manufacturable_product_ids()),
        "faction": set(repo.get_faction_manufacturable_product_ids()),
        "reaction": set(repo.get_all_product_ids("reaction")),
    }
    _mfg_cat_cache.set("mfg_cats", result)
    return result


def _resolve_prod_cat_key(category: str, category_index: int | None) -> str:
    if category_index is not None and 0 <= category_index < len(_ALL_CATEGORIES):
        return _ALL_CATEGORIES[category_index][0]
    raw = (category or "").strip()
    if raw.isdigit():
        idx = int(raw)
        if 0 <= idx < len(_ALL_CATEGORIES):
            return _ALL_CATEGORIES[idx][0]
    lowered = raw.lower()
    for key, labels in _ALL_CATEGORIES:
        if lowered == key or raw in labels:
            return key
    aliases = {
        "t1": "t1_mfg",
        "t2": "t2_invention",
        "unmfg": "unmanufacturable",
    }
    return aliases.get(lowered, "")


def _resolve_mfg_cat_key(category: str | int | None) -> str:
    if category is None:
        return "all"
    raw = str(category).strip()
    if raw.isdigit():
        idx = int(raw)
        if 0 <= idx < len(_MFG_CATEGORIES):
            return _MFG_CATEGORIES[idx][0]
    lowered = raw.lower()
    for key, labels in _MFG_CATEGORIES:
        if lowered == key or raw in labels:
            return key
    aliases = {"t1_mfg": "t1", "t2_invention": "t2", "all_manufacturable": "all"}
    return aliases.get(lowered, "all")


def _parse_sales_threshold(sales_filter: str | float | int | None) -> float:
    if sales_filter is None:
        return 0.0
    if isinstance(sales_filter, (int, float)):
        return max(0.0, float(sales_filter))
    raw = str(sales_filter).strip().lower().replace("≥", "").replace(">=", "")
    if not raw or raw == "all" or raw == "全部":
        return 0.0
    try:
        return max(0.0, float(raw))
    except ValueError:
        return 0.0


def _resolve_stock_filter_key(stock_filter: str | int | None) -> str:
    if stock_filter is None:
        return "all"
    raw = str(stock_filter).strip()
    if raw.isdigit():
        idx = int(raw)
        if 0 <= idx < len(_STOCK_FILTER_INDEX_KEYS):
            return _STOCK_FILTER_INDEX_KEYS[idx]
    lowered = raw.lower()
    zh_map = {
        "全部": "all",
        "库中有": "in_stock",
        "有挂单": "has_orders",
        "库中有且有挂单": "both",
        "无蓝图": "no_blueprint",
        "有原图待拷贝": "has_bpo",
        "有拷贝待发明": "has_bpc_inventable",
        "正在制造": "in_plan",
    }
    return zh_map.get(raw, lowered or "all")


def _run_manufacturable_query(req: ManufacturableRequest) -> dict[str, Any]:
    """执行可制造清单 5 维筛选与批量制造评分，输出 12 列完整数据并支持响应级缓存与自定义市场源。"""
    from services.market import market_source_registry as _ms_reg

    sp = req.score_params
    norm_sid = _ms_reg.resolve_source_id(sp.hub)
    is_builtin_src, builtin_rid = _ms_reg.is_builtin_region_source(norm_sid)
    if is_builtin_src:
        hub = _ms_reg.source_id_to_hub_name(norm_sid) or "Jita"
        region_id = int(builtin_rid)
    else:
        src_info = _ms_reg.get_source(norm_sid)
        if src_info is not None:
            hub = norm_sid
            region_id = int(src_info.get("region_id") or TRADE_HUB_IDS["Jita"])
        else:
            hub = "Jita"
            norm_sid = _ms_reg.BENCHMARK_SOURCE_ID
            region_id = int(TRADE_HUB_IDS["Jita"])
            is_builtin_src = True

    cat_key = _resolve_mfg_cat_key(req.category)
    stock_key = _resolve_stock_filter_key(req.stock_filter)
    sales_threshold = _parse_sales_threshold(req.sales_filter)
    min_margin = req.min_margin
    force_refresh = bool(req.force_refresh)

    from services.infra import user_settings as _us_cfg

    _mat_overrides = _us_cfg.get_material_price_overrides() or {}
    _overrides_sig = json.dumps(_mat_overrides, sort_keys=True, ensure_ascii=False)
    _score_params_sig = json.dumps(
        getattr(_us_cfg, "get_score_params", lambda: {})() or {}, sort_keys=True, ensure_ascii=False
    )

    resp_cache_key = json.dumps(
        [
            _mfg_cache_version,
            _overrides_sig,
            _score_params_sig,
            req.q.strip(),
            req.group_id,
            cat_key,
            stock_key,
            sales_threshold,
            min_margin,
            req.limit,
            bool(req.fetch_all),
            hub,
            sp.char_name,
            sp.tax,
            sp.bp_me,
            sp.bp_te,
            sp.price_type_mat,
            sp.price_type_prod,
            sp.system_id,
            name_resolver.current_item_language(),
        ],
        ensure_ascii=False,
    )
    if not force_refresh:
        cached_resp = _mfg_response_cache.get(resp_cache_key)
        if cached_resp is not None:
            return {**cached_resp, "cached": True}

    if req.q.strip():
        raw_items = market_browser_service.search_items(req.q.strip(), region_id)
    elif req.group_id is not None:
        flat = _get_cached_flat_tree(True)
        group_ids = _subtree_group_ids(flat, int(req.group_id))
        raw_items = market_browser_service.fetch_items(
            group_ids,
            region_id,
            manufacturable_only=True,
            fetch_all=req.fetch_all,
        )
    else:
        raw_items = market_browser_service.fetch_items(
            None,
            region_id,
            manufacturable_only=True,
            fetch_all=req.fetch_all,
        )

    cat_sets = _mfg_category_sets()
    allowed_ids = cat_sets.get(cat_key, cat_sets["all"])
    rows = [r for r in raw_items if int(r["id"]) in allowed_ids]

    if rows:
        tids = [int(r["id"]) for r in rows]
        stock_flags = get_stock_and_order_flags(tids, db=get_container().db)
        state_flags = get_production_state_flags(tids, db=get_container().db)
        filtered: list[dict[str, Any]] = []
        for r in rows:
            tid = int(r["id"])
            stocked, listed = stock_flags.get(tid, (False, False))
            states = state_flags.get(tid, frozenset())
            r["_stock"] = stocked
            r["_orders"] = listed
            r["_state"] = sorted(states)
            ok = True
            if stock_key == "in_stock":
                ok = stocked
            elif stock_key == "has_orders":
                ok = listed
            elif stock_key == "both":
                ok = stocked and listed
            elif stock_key in _STOCK_FILTER_STATE:
                ok = _STOCK_FILTER_STATE[stock_key] in states
            if ok:
                filtered.append(r)
        rows = filtered

    history_missing = False
    history_stale = False
    if rows:
        summary = get_history_summary([int(r["id"]) for r in rows], region_id=region_id, _db=get_container().db)
        for r in rows:
            hist = summary.get(int(r["id"]))
            r["oc"] = hist["oc"] if hist else None
            r["ocv"] = hist["vol"] if hist else None
        history_missing = all(r.get("ocv") is None for r in rows)
        history_stale = (
            bool(summary) and not history_missing and all(bool(item.get("stale")) for item in summary.values())
        )
        if sales_threshold > 0:
            rows = [r for r in rows if r.get("ocv") is not None and float(r["ocv"]) >= sales_threshold]

    total_matched = len(rows)
    target_rows = rows if req.fetch_all else rows[: req.limit]

    char_cfg = char_config_resolver.get_character(sp.char_name) if sp.char_name else None
    system_id = sp.system_id if sp.system_id is not None else inventory_manager.get_default_mat_hangar_system_id()
    use_tiered = sp.price_type_mat == "tiered"
    svc_mat_type = "sell" if use_tiered else sp.price_type_mat

    cache_keys: list[str] = []
    cached_scores: dict[int, Any] = {}
    missing_ids: list[int] = []
    for r in target_rows:
        tid = int(r["id"])
        ck = f"{tid}|mfg|{hub}|{sp.char_name}|{sp.tax}|{sp.bp_me}|{sp.bp_te}|{svc_mat_type}|{sp.price_type_prod}|{system_id or ''}"
        cache_keys.append(ck)
        hit = None if force_refresh else _score_cache.get(ck)
        if hit:
            cached_scores[tid] = hit
        else:
            missing_ids.append(tid)

    research_costs: dict[int, float | None] | None = None
    batch_market: dict[int, dict[str, float | int | None]] = {}
    if target_rows:
        target_ids = [int(r["id"]) for r in target_rows]
        if missing_ids:
            try:
                batch_market = (
                    get_container().market_repo.get_batch_market_snapshot(target_ids, region_id)
                    if is_builtin_src
                    else get_container().market_repo.get_batch_source_snapshot(
                        target_ids, norm_sid, allow_fallback=True
                    )
                )
            except Exception:
                log.warning("可制造清单批量市场快照读取失败 hub=%s", hub, exc_info=True)
            try:
                with get_container().db.connect("bp") as bp_conn:
                    research_costs = research_costs_batch(bp_conn, missing_ids, solar_system_id=system_id)
            except Exception:
                log.warning("可制造清单批量研究成本预计算失败，退回逐件计算", exc_info=True)
                research_costs = None
        else:
            try:
                batch_market = (
                    get_container().market_repo.get_batch_market_snapshot(target_ids, region_id)
                    if is_builtin_src
                    else get_container().market_repo.get_batch_source_snapshot(
                        target_ids, norm_sid, allow_fallback=True
                    )
                )
            except Exception:
                log.warning("可制造清单批量市场快照读取失败 hub=%s", hub, exc_info=True)

    scoring = get_container().scoring_service()
    has_any_prices = False
    try:
        has_any_prices = get_container().market_repo.has_any_prices()
    except Exception:
        log.debug("检查 market_prices 数据存在性失败", exc_info=True)

    # 第一遍：计算并缓存基础评分，收集全量材料 type_id 并集以消除 tiered 定价 N+1
    scored_rows: list[tuple[dict[str, Any], int, Any]] = []
    all_mat_ids: set[int] = set()
    for r, ck in zip(target_rows, cache_keys, strict=False):
        tid = int(r["id"])
        score_res = cached_scores.get(tid)
        if not score_res:
            try:
                score_res = scoring.calc_manufacturing_score(
                    tid,
                    char_cfg or {},
                    hub,
                    hub,
                    sp.tax,
                    price_type_mat=svc_mat_type,
                    price_type_prod=sp.price_type_prod,
                    bp_me=sp.bp_me,
                    bp_te=sp.bp_te,
                    system_id=system_id,
                    research_costs=research_costs,
                )
                _score_cache.set(ck, score_res)
            except Exception as exc:
                log.debug("计算制造评分失败 type_id=%s", tid, exc_info=True)
                score_res = {"status": text(f"错误: {exc}", f"Error: {exc}")}
        if use_tiered and isinstance(score_res, dict) and score_res.get("materials"):
            for m in score_res.get("materials") or []:
                if m.get("type_id"):
                    all_mat_ids.add(int(m["type_id"]))
        scored_rows.append((r, tid, score_res))

    tmap: dict[int, Any] = {}
    if use_tiered and all_mat_ids:
        from services.market import tiered_pricing

        c_inst = get_container()
        overrides = _mat_overrides
        tmap = (
            tiered_pricing.get_tiered_prices(
                c_inst.db,
                c_inst.pricing_service,
                sorted(all_mat_ids),
                hub=hub,
                global_mode="tiered",
                overrides=overrides,
            )
            or {}
        )

    output_items: list[dict[str, Any]] = []
    for r, tid, score_res in scored_rows:
        if use_tiered and tmap and isinstance(score_res, dict) and score_res.get("materials"):
            raw_mats = score_res.get("materials") or []
            eff_mat_cost = 0.0
            for m in raw_mats:
                mid = int(m.get("type_id") or 0)
                q = float(m.get("qty") or m.get("qty_per_run") or m.get("base_qty") or m.get("quantity") or 0.0)
                u = float(tmap[mid]["unit_price"]) if mid in tmap else float(m.get("unit_price") or 0.0)
                eff_mat_cost += q * u
            bd = dict(score_res.get("breakdown") or {})
            fees = float(score_res.get("fees_per_run") or bd.get("job_cost") or 0.0)
            research_cost = float(bd.get("research_cost") or 0.0)
            rev = float(score_res.get("revenue_per_run") or 0.0)
            out_qty = max(float(score_res.get("output_qty") or 1.0), 1.0)
            total_cost = eff_mat_cost + fees + research_cost
            profit_r = rev - total_cost
            score_res = dict(score_res)
            score_res["material_cost_per_run"] = eff_mat_cost
            score_res["cost_per_run"] = total_cost
            score_res["cost_per_unit"] = total_cost / out_qty
            score_res["profit_per_run"] = profit_r
            score_res["margin_pct"] = (profit_r / total_cost * 100.0) if total_cost > 0 else 0.0
            _hpr = float(score_res.get("hours_per_run") or 1.0) or 1.0
            score_res["isk_per_hour"] = profit_r / _hpr
            bd["material_cost"] = eff_mat_cost
            score_res["breakdown"] = bd

        margin_pct = score_res.get("margin_pct")
        if min_margin is not None:
            if margin_pct is None or float(margin_pct) < min_margin:
                continue

        hours_per_run = float(score_res.get("hours_per_run") or 1.0) or 1.0
        runs_per_day = 24.0 / hours_per_run
        runs_per_day_rounded = round(runs_per_day, 4)
        status_code = str(score_res.get("status") or "")
        cost_per_unit = score_res.get("cost_per_unit")
        revenue_per_unit = score_res.get("revenue_per_unit")
        profit_per_unit = (
            float(revenue_per_unit) - float(cost_per_unit)
            if isinstance(revenue_per_unit, (int, float)) and isinstance(cost_per_unit, (int, float))
            else None
        )
        mkt = batch_market.get(tid, {})
        bvol = float(mkt.get("bv") or 0.0)
        profit_per_run = float(score_res.get("profit_per_run") or 0.0)
        daily_profit = profit_per_run * min(runs_per_day, bvol)
        veto = status_code or (bvol == 0 and "no_depth")
        tag = fmt_tag(daily_profit, veto)

        output_items.append(
            name_resolver.localize_item_row(
                {
                    "type_id": tid,
                    "icon_url": _icon_url(tid),
                    "zh_name": r.get("z") or "",
                    "en_name": r.get("e") or "",
                    "buy_price": mkt.get("bp") if mkt.get("bp") is not None else r.get("bp"),
                    "sell_price": mkt.get("sp") if mkt.get("sp") is not None else r.get("sp"),
                    "cost_per_unit": cost_per_unit,
                    "revenue_per_unit": revenue_per_unit,
                    "profit_per_unit": profit_per_unit,
                    "profit_per_run": profit_per_run,
                    "runs_per_day": runs_per_day_rounded,
                    "daily_order_count": r.get("oc"),
                    "daily_volume": r.get("ocv"),
                    "status": status_code,
                    "status_text": (
                        text(*_MFG_STATUS_TEXT[status_code]) if status_code in _MFG_STATUS_TEXT else status_code
                    )
                    if status_code
                    else "",
                    "margin_pct": margin_pct,
                    "isk_per_hour": score_res.get("isk_per_hour"),
                    "daily_profit": round(daily_profit, 2),
                    "score": score_res.get("score"),
                    "tag": tag,
                    "in_stock": bool(r.get("_stock")),
                    "has_orders": bool(r.get("_orders")),
                    "state_flags": r.get("_state") or [],
                    "breakdown": score_res.get("breakdown") or {},
                    "mc": cost_per_unit,
                    "mr": profit_per_unit,
                    "mh": runs_per_day_rounded,
                    "oc": r.get("oc"),
                    "ocv": r.get("ocv"),
                    "ms": status_code,
                    "mm": margin_pct,
                }
            )
        )

    result = {
        "hub": hub,
        "region_id": region_id,
        "category": cat_key,
        "stock_filter": stock_key,
        "sales_threshold": sales_threshold,
        "min_margin": min_margin,
        "items": output_items,
        "count": len(output_items),
        "total_matched": total_matched,
        "has_any_prices": has_any_prices,
        "history_missing": history_missing,
        "history_stale": history_stale,
        "cached": False,
        "categories": [{"key": k, "label": text(*lbl)} for k, lbl in _MFG_CATEGORIES],
        "stock_filters": [{"key": k, "label": text(*lbl)} for k, lbl in _STOCK_FILTER_LABELS],
        "sales_filters": [{"key": k, "label": text(*lbl), "threshold": th} for k, lbl, th in _SALES_FILTER_LABELS],
    }
    _mfg_response_cache.set(resp_cache_key, result)
    return result
