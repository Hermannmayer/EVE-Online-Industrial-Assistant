"""物品查询域物品路由：搜索建议、市场树、全物品、可制造清单与多物品对比。"""

from __future__ import annotations

import csv
import io
from typing import Any, cast

from fastapi import APIRouter, HTTPException, Query

from core.constants import TRADE_HUB_IDS
from core.container import get_container
from core.logger import log
from services.esi import char_config_resolver
from services.infra import name_resolver
from services.infra.database_manager import get_db
from services.infra.ui_data_service import _JUNK_CATEGORY_IDS, _NOT_JUNK, query_suggest_items
from services.market import market_browser_service
from services.storage import inventory_manager

from .._i18n_text import text
from ._common import _icon_url
from ._items_helpers import (
    _ALL_CATEGORIES,
    _MFG_CATEGORIES,
    _flatten_market_tree,
    _get_cached_flat_tree,
    _mfg_category_sets,
    _mfg_tree_cache,
    _resolve_prod_cat_key,
    _run_manufacturable_query,
    _subtree_category_counts,
    _subtree_group_ids,
)
from .schemas import CompareRequest, ManufacturableRequest, ScoreParams

router = APIRouter()

_COMPARE_COLS_MFG: list[tuple[str, int, str]] = [
    ("物品", 160, "name"),
    ("成本", 100, "cost"),
    ("收入", 100, "revenue"),
    ("利润", 100, "profit"),
    ("利润率%", 70, "margin"),
    ("评分", 60, "score"),
    ("时均ISK/h", 100, "isk_per_hour"),
    ("产能/天", 70, "runs_per_day"),
    ("状态", 90, "status"),
]

_COMPARE_COLS_TRADE: list[tuple[str, int, str]] = [
    ("物品", 160, "name"),
    ("买入", 100, "buy_cost"),
    ("卖出", 100, "sell_revenue"),
    ("毛利", 100, "gross_profit"),
    ("利润率%", 70, "margin"),
    ("评分", 60, "score"),
    ("每方利率", 90, "profit_per_m3"),
    ("状态", 90, "status"),
]

_COMPARE_COLUMN_EN: dict[str, str] = {
    "name": "Item",
    "cost": "Cost",
    "revenue": "Revenue",
    "profit": "Profit",
    "margin": "Margin %",
    "score": "Score",
    "isk_per_hour": "ISK/h",
    "runs_per_day": "Runs/day",
    "status": "Status",
    "buy_cost": "Buy",
    "sell_revenue": "Sell",
    "gross_profit": "Gross profit",
    "profit_per_m3": "Profit/m³",
}


@router.get("/suggest")
def suggest_items(q: str = "", limit: int = Query(default=50, ge=1, le=2000)) -> list[dict[str, Any]]:
    """前缀匹配物品候选（非数字无前缀结果时回退包含匹配）、排除无用类别并同名去重。"""
    kw = q.strip()
    if not kw:
        return []
    cap = max(1, min(int(limit or 50), 200))
    db = get_db()

    rows = query_suggest_items(kw, db=db)
    if not rows and not kw.isdigit():
        like = f"%{kw}%"
        rows = db.query_all(
            "ref",
            f"SELECT type_id, en_name, zh_name FROM item "
            f"WHERE (en_name LIKE ? OR zh_name LIKE ?){_NOT_JUNK} "
            f"ORDER BY LENGTH(en_name), type_id LIMIT ?",
            (like, like, *_JUNK_CATEGORY_IDS, cap * 3),
        )

    deduped: list[tuple[int, str, str]] = []
    seen_names: set[str] = set()
    for row in rows:
        tid = int(row[0])
        en = str(row[1] or "")
        zh = str(row[2] or "")
        display = zh or en or str(tid)
        if display in seen_names:
            continue
        seen_names.add(display)
        deduped.append((tid, en, zh))
        if len(deduped) >= cap:
            break

    tids = [item[0] for item in deduped]
    vol_map: dict[int, float] = {}
    if tids:
        try:
            for r in db.query_by_ids(
                "ref",
                "SELECT type_id, volume FROM item WHERE type_id IN ({placeholders})",
                tids,
            ):
                vol_map[int(r["type_id"])] = float(r["volume"] or 0.0)
        except Exception:
            log.debug("读取候选物品体积失败", exc_info=True)

    result: list[dict[str, Any]] = []
    for tid, en, zh in deduped:
        display = zh or en or str(tid)
        result.append(
            name_resolver.localize_item_row(
                {
                    "type_id": tid,
                    "zh_name": zh,
                    "en_name": en,
                    "name": display,
                    "text": display,
                    "query": display,
                    "volume": vol_map.get(tid, 0.0),
                    "icon_url": _icon_url(tid),
                }
            )
        )
    return result


@router.get("/market-tree")
def get_market_tree(manufacturable_only: bool = False) -> dict[str, Any]:
    """返回市场分类树扁平深度优先节点（可选可制造子树与 5 类产物计数，带进程内缓存）。"""
    resp_key = f"tree_resp:{'mfg' if manufacturable_only else 'all'}:{name_resolver.current_item_language()}"
    cached_resp = _mfg_tree_cache.get(resp_key)
    if cached_resp is not None:
        return cast(dict[str, Any], cached_resp)

    if manufacturable_only:
        repo = get_container().blueprint_repo
        nodes = [dict(n) for n in _get_cached_flat_tree(True)]
        cat_sets = _mfg_category_sets()
        all_ids = cat_sets["all"] | cat_sets["reaction"]
        prod_groups = repo.get_product_market_groups(all_ids)
        counts = _subtree_category_counts(nodes, prod_groups, cat_sets)
        for node in nodes:
            node["counts"] = counts.get(int(node["id"]), {})
        categories = [{"key": k, "label": text(*lbl)} for k, lbl in _MFG_CATEGORIES]
    else:
        nodes = _get_cached_flat_tree(False)
        categories = [{"key": k, "label": text(*lbl)} for k, lbl in _ALL_CATEGORIES]

    resp = {
        "manufacturable_only": manufacturable_only,
        "nodes": nodes,
        "count": len(nodes),
        "categories": categories,
    }
    _mfg_tree_cache.set(resp_key, resp)
    return resp


@router.get("/all-items")
def list_all_items(
    q: str = "",
    category: str = "",
    category_index: int | None = None,
    group_id: int | None = None,
    region: str = "Jita",
    limit: int = Query(default=500, ge=1, le=2000),
) -> dict[str, Any]:
    """查询全物品目录（支持市场树节点、7 大生产分类筛选与兼容中文 group_name，返回 7 列完整数据）。"""
    hub = region if region in TRADE_HUB_IDS else "Jita"
    region_id = int(TRADE_HUB_IDS[hub])
    cap = max(1, min(int(limit or 500), 2000))
    db = get_db()

    prod_cat_key = _resolve_prod_cat_key(category, category_index)
    use_group_name = bool(category.strip()) and not prod_cat_key
    name_order = (
        "COALESCE(NULLIF(en_name, ''), zh_name)" if name_resolver.current_item_language() == "en-US" else "zh_name"
    )

    if use_group_name:
        params: list[Any] = ["market_group_id IS NOT NULL"]
        bind: list[Any] = []
        if q.strip():
            like = f"%{q.strip()}%"
            params.append("(zh_name LIKE ? OR en_name LIKE ?)")
            bind.extend([like, like])
        params.append("zh_group_name = ?")
        bind.append(category.strip())
        sql = (
            "SELECT type_id, market_group_id, zh_name, en_name, zh_group_name AS group_name, "
            "zh_category_name AS category_name, volume "
            f"FROM item WHERE {' AND '.join(params)} ORDER BY {name_order} LIMIT ?"
        )
        bind.append(cap)
        raw_rows = [dict(r) for r in db.query_all("ref", sql, tuple(bind))]
        tids = [int(r["type_id"]) for r in raw_rows]
        snap_map = get_container().market_repo.get_batch_market_snapshot(tids, region_id) if tids else {}
        items = []
        for r in raw_rows:
            tid = int(r["type_id"])
            sp = snap_map.get(tid, {})
            bp = sp.get("bp")
            sell = sp.get("sp")
            avg_p = ((float(bp or 0) + float(sell or 0)) / 2.0) if (bp and sell) else (bp or sell or 0.0)
            items.append(
                name_resolver.localize_item_row(
                    {
                        "type_id": tid,
                        "icon_url": _icon_url(tid),
                        "market_group_id": r.get("market_group_id"),
                        "zh_name": r.get("zh_name") or "",
                        "en_name": r.get("en_name") or "",
                        "buy_price": float(bp) if bp is not None else 0.0,
                        "sell_price": float(sell) if sell is not None else 0.0,
                        "avg_price": float(avg_p or 0.0),
                        "buy_volume": int(sp.get("bv") or 0),
                        "sell_volume": int(sp.get("sv") or 0),
                        "volume": float(r.get("volume") or 0.0),
                        "group_name": r.get("group_name") or "",
                        "category": r.get("group_name") or "",
                        "category_name": r.get("category_name") or "",
                    }
                )
            )
    else:
        if q.strip():
            raw_list = market_browser_service.search_items(q.strip(), region_id)
        elif group_id is not None:
            flat = _flatten_market_tree(market_browser_service.fetch_market_tree())
            gids = _subtree_group_ids(flat, int(group_id))
            raw_list = market_browser_service.fetch_items(gids, region_id, manufacturable_only=False)
        else:
            raw_list = market_browser_service.fetch_items(None, region_id, manufacturable_only=False)

        if prod_cat_key and prod_cat_key != "all" and raw_list:
            bp_repo = get_container().blueprint_repo
            if prod_cat_key == "unmanufacturable":
                bp_ids = bp_repo.get_all_blueprint_product_ids()
                raw_list = [r for r in raw_list if int(r["id"]) not in bp_ids]
            elif prod_cat_key == "t1_mfg":
                ids = bp_repo.get_t1_manufacturable_product_ids()
                raw_list = [r for r in raw_list if int(r["id"]) in ids]
            elif prod_cat_key == "t2_invention":
                ids = bp_repo.get_t2_manufacturable_product_ids()
                raw_list = [r for r in raw_list if int(r["id"]) in ids]
            elif prod_cat_key == "faction":
                ids = bp_repo.get_faction_manufacturable_product_ids()
                raw_list = [r for r in raw_list if int(r["id"]) in ids]
            elif prod_cat_key == "reaction":
                ids = set(bp_repo.get_all_product_ids("reaction"))
                raw_list = [r for r in raw_list if int(r["id"]) in ids]
            elif prod_cat_key == "planetary":
                pi_ids = get_container().item_repo.get_planetary_product_ids()
                raw_list = [r for r in raw_list if int(r["id"]) in pi_ids]

        raw_list = raw_list[:cap]
        tids = [int(r["id"]) for r in raw_list]
        meta_map: dict[int, dict[str, Any]] = {}
        if tids:
            try:
                for m in db.query_by_ids(
                    "ref",
                    "SELECT type_id, zh_group_name, zh_category_name FROM item WHERE type_id IN ({placeholders})",
                    tids,
                ):
                    meta_map[int(m["type_id"])] = dict(m)
            except Exception:
                log.debug("读取全物品分类元数据失败", exc_info=True)

        items = []
        for r in raw_list:
            tid = int(r["id"])
            meta = meta_map.get(tid, {})
            gname = str(meta.get("zh_group_name") or "")
            items.append(
                name_resolver.localize_item_row(
                    {
                        "type_id": tid,
                        "icon_url": _icon_url(tid),
                        "market_group_id": r.get("mg"),
                        "zh_name": r.get("z") or "",
                        "en_name": r.get("e") or "",
                        "buy_price": float(r["bp"]) if r.get("bp") is not None else 0.0,
                        "sell_price": float(r["sp"]) if r.get("sp") is not None else 0.0,
                        "avg_price": float(r["ap"]) if r.get("ap") is not None else 0.0,
                        "buy_volume": int(r.get("bv") or 0),
                        "sell_volume": int(r.get("sv") or 0),
                        "volume": float(r.get("v") or 0.0),
                        "group_name": gname,
                        "category": gname,
                        "category_name": str(meta.get("zh_category_name") or ""),
                    }
                )
            )

    cat_rows = db.query_all(
        "ref",
        "SELECT DISTINCT zh_group_name FROM item WHERE market_group_id IS NOT NULL "
        "AND zh_group_name IS NOT NULL AND zh_group_name != '' ORDER BY zh_group_name LIMIT 200",
    )
    group_categories = [str(r["zh_group_name"]) for r in cat_rows if r["zh_group_name"]]
    return {
        "items": items,
        "count": len(items),
        "region": hub,
        "production_category": prod_cat_key or "all",
        "production_categories": [{"key": k, "label": text(*lbl)} for k, lbl in _ALL_CATEGORIES],
        "categories": group_categories,
    }


@router.get("/manufacturable")
def list_manufacturable_get(
    q: str = "",
    group_id: int | None = None,
    category: str = "all",
    stock_filter: str = "all",
    sales_filter: str = "all",
    min_margin: float | None = None,
    hub: str = "Jita",
    char_name: str = "",
    tax: float = Query(default=0.0, ge=0.0, le=100.0),
    bp_me: int = Query(default=0, ge=0, le=10),
    bp_te: int = Query(default=0, ge=0, le=20),
    limit: int = Query(default=500, ge=1, le=2000),
    fetch_all: bool = False,
) -> dict[str, Any]:
    """查询可制造清单 12 列（GET 简易版，支持市场树节点、5 维筛选与基础评分参数）。"""
    req = ManufacturableRequest(
        q=q,
        group_id=group_id,
        category=category,
        stock_filter=stock_filter,
        sales_filter=sales_filter,
        min_margin=min_margin,
        limit=limit,
        fetch_all=fetch_all,
        score_params=ScoreParams(hub=hub, char_name=char_name, tax=tax, bp_me=bp_me, bp_te=bp_te),
    )
    return _run_manufacturable_query(req)


@router.post("/manufacturable")
def list_manufacturable_post(req: ManufacturableRequest) -> dict[str, Any]:
    """查询可制造清单 12 列（POST 完整评分参数版）。"""
    return _run_manufacturable_query(req)


@router.post("/compare")
def compare_items(req: CompareRequest) -> dict[str, Any]:
    """多物品 3 模式对比（``manufacturing`` / ``trade`` / ``reaction``），同时返回 CSV 导出数据。"""
    raw_mode = (req.mode or "manufacturing").strip().lower()
    if raw_mode in ("mfg", "manufacturing"):
        mode = "manufacturing"
        cols = _COMPARE_COLS_MFG
    elif raw_mode == "trade":
        mode = "trade"
        cols = _COMPARE_COLS_TRADE
    elif raw_mode == "reaction":
        mode = "reaction"
        cols = _COMPARE_COLS_MFG
    else:
        raise HTTPException(
            status_code=400,
            detail=text(f"不支持的对比模式: {req.mode}", f"Unsupported comparison mode: {req.mode}"),
        )

    hub = req.hub if req.hub in TRADE_HUB_IDS else "Jita"
    buy_hub = req.buy_hub if (req.buy_hub and req.buy_hub in TRADE_HUB_IDS) else hub
    sell_hub = req.sell_hub if (req.sell_hub and req.sell_hub in TRADE_HUB_IDS) else hub
    char_cfg = char_config_resolver.get_character(req.char_name) if req.char_name else {}
    system_id = inventory_manager.get_default_mat_hangar_system_id()
    scoring = get_container().scoring_service()
    item_repo = get_container().item_repo

    seen: set[int] = set()
    rows: list[dict[str, Any]] = []
    for entry in req.items:
        tid = int(entry) if isinstance(entry, int) else int(entry.type_id)
        if tid <= 0 or tid in seen:
            continue
        seen.add(tid)
        name = (None if isinstance(entry, int) else entry.name) or item_repo.get_name(tid)
        row: dict[str, Any] = {"type_id": tid, "name": str(name), "icon_url": _icon_url(tid)}
        try:
            if mode == "manufacturing":
                r = scoring.calc_manufacturing_score(
                    tid,
                    char_cfg or {},
                    hub,
                    hub,
                    req.tax,
                    bp_me=req.me,
                    bp_te=req.te,
                    system_id=system_id,
                )
                hours = float(r.get("hours_per_run") or 1.0) or 1.0
                row.update(
                    {
                        "cost": r.get("cost_per_unit", 0),
                        "revenue": r.get("revenue_per_unit", 0),
                        "profit": r.get("profit_per_run", 0),
                        "margin": r.get("margin_pct", 0),
                        "score": r.get("score", 0),
                        "isk_per_hour": r.get("isk_per_hour", 0),
                        "runs_per_day": round(24.0 / hours, 2),
                        "status": str(r.get("status") or ""),
                    }
                )
            elif mode == "trade":
                r = scoring.calc_trade_score(
                    tid,
                    buy_hub,
                    sell_hub,
                    req.buy_side,
                    req.sell_side,
                    char_cfg or {},
                )
                row.update(
                    {
                        "buy_cost": r.get("buy_cost", 0),
                        "sell_revenue": r.get("sell_revenue", 0),
                        "gross_profit": r.get("gross_profit", 0),
                        "margin": r.get("margin_pct", 0),
                        "score": r.get("score", 0),
                        "profit_per_m3": r.get("profit_per_m3", 0),
                        "status": str(r.get("status") or ""),
                    }
                )
            else:
                r = scoring.calc_reaction_score(
                    tid,
                    char_cfg or {},
                    hub,
                    hub,
                    req.tax,
                    system_id=system_id,
                )
                hours = float(r.get("hours_per_run") or 1.0) or 1.0
                row.update(
                    {
                        "cost": r.get("cost_per_unit", 0),
                        "revenue": r.get("revenue_per_unit", 0),
                        "profit": r.get("profit_per_run", 0),
                        "margin": r.get("margin_pct", 0),
                        "score": r.get("score", 0),
                        "isk_per_hour": r.get("isk_per_hour", 0),
                        "runs_per_day": round(24.0 / hours, 2),
                        "status": str(r.get("status") or ""),
                    }
                )
        except Exception as exc:
            log.warning("对比计算失败 mode=%s type_id=%s", mode, tid, exc_info=True)
            row["status"] = text(f"错误: {exc}", f"Error: {exc}")
        rows.append(row)

    valid = [r for r in rows if not r.get("status")]
    best: dict[str, Any] | None = None
    if valid:
        metric_key = "gross_profit" if mode == "trade" else "profit"
        best = max(valid, key=lambda x: float(x.get(metric_key) or 0.0))

    csv_headers = [text(c[0], _COMPARE_COLUMN_EN.get(c[2], c[0])) for c in cols]
    csv_rows: list[list[str]] = []
    for r in rows:
        line: list[str] = []
        for _title, _width, key in cols:
            val = r.get(key)
            if val is None:
                line.append("")
            elif isinstance(val, float):
                line.append(f"{val:.2f}")
            else:
                line.append(str(val))
        csv_rows.append(line)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(csv_headers)
    writer.writerows(csv_rows)

    return {
        "mode": mode,
        "hub": hub,
        "columns": [{"title": text(t, _COMPARE_COLUMN_EN.get(k, t)), "width": w, "key": k} for t, w, k in cols],
        "rows": rows,
        "valid_count": len(valid),
        "best": best,
        "csv_headers": csv_headers,
        "csv_rows": csv_rows,
        "csv_text": buf.getvalue(),
    }
