"""合同公开查询的 SQL 过滤、物品聚合与行数据补齐 helper。"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta
from typing import Any

from core.logger import log
from core.sql_utils import chunked, in_placeholders
from domain import contract_analysis as ca
from services.infra import item_kind, name_resolver
from services.infra.database_manager import get_db
from services.market import contract_service
from services.market.logistics import compute_jumps

from .contract_query_helpers import (
    _CJK_RE,
    _DEADSPACE_KEYWORDS,
    _FACTION_KEYWORDS,
    _TAXONOMY_CACHE,
    _TAXONOMY_LOCK,
    _TECH_LEVEL_META,
    _build_contract_where,
    _count_contracts_sql,
    _infer_tech_level,
    _latest_bids_for,
    _matching_type_ids_for_query,
    _pick_zh_en,
    _query_contract_rows_sql,
    get_item_taxonomy_cache,
)
from .schemas import _icon_url, _table_exists


def _items_by_contract(contract_ids: Sequence[int]) -> dict[int, list[dict[str, Any]]]:
    ids = list(dict.fromkeys(int(cid) for cid in contract_ids if cid))
    if not ids or not _table_exists("mkt", "contract_items"):
        return {}
    lang = name_resolver.current_item_language()
    out: dict[int, list[dict[str, Any]]] = {}
    with get_db().connect("mkt", "ref") as conn:
        for chunk in chunked(ids):
            ph = in_placeholders(len(chunk))
            rows = conn.execute(
                f"SELECT ci.*, r.zh_name, r.en_name FROM contract_items ci "
                f"LEFT JOIN ref.item r ON ci.type_id = r.type_id "
                f"WHERE ci.contract_id IN ({ph}) ORDER BY ci.record_id",
                tuple(chunk),
            ).fetchall()
            for r in rows:
                out.setdefault(int(r["contract_id"]), []).append(
                    name_resolver.localize_item_row(dict(r), language=lang)
                )
    return out


def _blueprint_type_ids(type_ids: Iterable[int]) -> set[int]:
    ids = sorted({int(t) for t in type_ids if t})
    if not ids or not _table_exists("ref", "item"):
        return set()
    found: set[int] = set()
    with get_db().connect("ref") as conn:
        for chunk in chunked(ids):
            found |= item_kind.blueprint_type_ids(conn, chunk)
    return found


def _recipes_for(blueprint_ids: Iterable[int]) -> dict[int, dict[str, Any]]:
    ids = sorted({int(b) for b in blueprint_ids if b})
    if not ids:
        return {}
    recipes: dict[int, dict[str, Any]] = {b: {"materials": []} for b in ids}
    with get_db().connect("bp") as conn:
        for chunk in chunked(ids):
            ph = in_placeholders(len(chunk))
            for bp_id, product_id, qty in conn.execute(
                f"SELECT blueprint_type_id, product_type_id, quantity FROM blueprint_products "
                f"WHERE activity = 'manufacturing' AND blueprint_type_id IN ({ph})",
                tuple(chunk),
            ):
                recipes[int(bp_id)]["product_type_id"] = int(product_id)
                recipes[int(bp_id)]["output_qty"] = int(qty or 1)
            for bp_id, mat_id, qty in conn.execute(
                f"SELECT blueprint_type_id, material_type_id, quantity FROM blueprint_materials "
                f"WHERE activity = 'manufacturing' AND blueprint_type_id IN ({ph})",
                tuple(chunk),
            ):
                recipes[int(bp_id)]["materials"].append((int(mat_id), int(qty)))
    return {b: r for b, r in recipes.items() if r.get("product_type_id")}


def _station_lookup(location_ids: Iterable[int]) -> dict[int, dict[str, Any]]:
    ids = sorted({int(x) for x in location_ids if x})
    if not ids:
        return {}
    out: dict[int, dict[str, Any]] = {}
    with get_db().connect("ref") as conn:
        for chunk in chunked(ids):
            ph = in_placeholders(len(chunk))
            rows = conn.execute(
                f"SELECT s.station_id, s.station_name, ss.solar_system_id, ss.solar_system_name, ss.security "
                f"FROM station s LEFT JOIN solar_system ss ON ss.solar_system_id = s.solar_system_id "
                f"WHERE s.station_id IN ({ph})",
                tuple(chunk),
            ).fetchall()
            for r in rows:
                out[int(r[0])] = {
                    "station": r[1] or "",
                    "system_id": int(r[2]) if r[2] else None,
                    "system": r[3] or "",
                    "security": r[4],
                }
    return out


def _attach_places_and_issuers(rows: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    places = _station_lookup(lid for r in rows for lid in (r.get("start_location_id"), r.get("end_location_id")) if lid)
    issuer_ids = sorted({int(r["issuer_id"]) for r in rows if r.get("issuer_id")})
    names: dict[int, str] = {}
    if issuer_ids:
        with get_db().connect("mkt") as conn:
            for chunk in chunked(issuer_ids):
                ph = in_placeholders(len(chunk))
                try:
                    found = conn.execute(
                        f"SELECT issuer_id, name FROM contract_issuers WHERE issuer_id IN ({ph})",
                        tuple(chunk),
                    ).fetchall()
                except sqlite3.OperationalError as ex:
                    if "contract_issuers" in str(ex):
                        log.debug("发布者表尚不存在，跳过名字回填", exc_info=True)
                        break
                    raise
                names.update({int(r[0]): str(r[1]) for r in found})

    for row in rows:
        for prefix, key in (("start", "start_location_id"), ("end", "end_location_id")):
            info = places.get(int(row.get(key) or 0))
            row[f"{prefix}_station"] = info["station"] if info else ""
            row[f"{prefix}_system"] = info["system"] if info else ""
            row[f"{prefix}_security"] = info["security"] if info else None
        row["issuer_name"] = names.get(int(row.get("issuer_id") or 0), "")
    return places


def _attach_icon_fields(rows: list[dict[str, Any]]) -> None:
    """为合同列表行补充 `icon_urls` 字段（供 Web 直接渲染物品图标）。"""
    for row in rows:
        ids = row.get("icon_type_ids") or []
        row["icon_urls"] = [_icon_url(tid) for tid in ids if tid]


def _abyssal_type_ids(type_ids: Iterable[int]) -> set[int]:
    """识别深渊突触/随机属性装备（`meta_group_id=15` 或名称含 Abyssal/深渊/Mutaplasmid）。"""
    ids = sorted({int(t) for t in type_ids if t})
    if not ids or not _table_exists("ref", "item"):
        return set()
    found: set[int] = set()
    with get_db().connect("ref") as conn:
        for chunk in chunked(ids):
            ph = in_placeholders(len(chunk))
            rows = conn.execute(
                f"SELECT type_id, meta_group_id, zh_name, en_name FROM item WHERE type_id IN ({ph})",
                tuple(chunk),
            ).fetchall()
            for r in rows:
                tid = int(r[0])
                mg = int(r[1] or 0)
                zh = str(r[2] or "")
                en = str(r[3] or "").lower()
                if mg == 15 or "深渊" in zh or "abyssal" in en or "mutaplasmid" in en:
                    found.add(tid)
    return found


def _history_stats_for(type_ids: Iterable[int], region_id: int) -> dict[int, dict[str, float]]:
    """批量查询近 30 天历史成交统计（日均量、日均额、均价）；目标星域缺失时回退吉他。"""
    ids = sorted({int(t) for t in type_ids if t})
    if not ids or not _table_exists("mkt", "price_history"):
        return {}
    out: dict[int, dict[str, float]] = {}

    def _query(target_ids: list[int], rid: int) -> dict[int, dict[str, float]]:
        res: dict[int, dict[str, float]] = {}
        with get_db().connect("mkt") as conn:
            row_max = conn.execute(
                "SELECT MAX(date) FROM price_history WHERE region_id = ?",
                (int(rid),),
            ).fetchone()
            latest = str(row_max[0]) if row_max and row_max[0] else ""
            if not latest:
                return res
            try:
                cutoff = (datetime.fromisoformat(latest) - timedelta(days=30)).strftime("%Y-%m-%d")
            except ValueError:
                return res
            for chunk in chunked(target_ids):
                ph = in_placeholders(len(chunk))
                rows = conn.execute(
                    f"SELECT type_id, SUM(volume) / 30.0, SUM(average * volume) / 30.0, AVG(average) "
                    f"FROM price_history "
                    f"WHERE region_id = ? AND date >= ? AND type_id IN ({ph}) "
                    f"GROUP BY type_id",
                    (int(rid), cutoff, *chunk),
                ).fetchall()
                for r in rows:
                    res[int(r[0])] = {
                        "daily_vol": float(r[1] or 0.0),
                        "daily_isk": float(r[2] or 0.0),
                        "avg_price": float(r[3] or 0.0),
                    }
        return res

    out = _query(ids, region_id)
    missing = [tid for tid in ids if tid not in out]
    if missing and int(region_id) != contract_service.FALLBACK_REGION_ID:
        out.update(_query(missing, contract_service.FALLBACK_REGION_ID))
    return out


def _enrich_arbitrage_fields(
    *,
    rows: list[dict[str, Any]],
    contract_type: str,
    region_id: int | None,
    sales_tax_rate: float,
    broker_fee_rate: float,
    min_daily_isk: float,
    max_price_deviation_pct: float,
    preloaded_items: dict[int, list[dict[str, Any]]] | None = None,
    preloaded_bp_ids: frozenset[int] | set[int] | None = None,
    preloaded_recipes: dict[int, dict[str, Any]] | None = None,
    preloaded_price_map: dict[int, float] | None = None,
    preloaded_price_type: str | None = None,
) -> None:
    """为 `item_exchange` / `auction` 合同行附加双口径套利估值、蓝图区间与风险标记。"""
    if not rows or contract_type not in ("item_exchange", "auction"):
        return

    cids = [int(r["contract_id"]) for r in rows if r.get("contract_id")]
    items_map = preloaded_items if preloaded_items is not None else _items_by_contract(cids)
    all_tids = {int(it["type_id"]) for its in items_map.values() for it in its if it.get("type_id")}
    if not all_tids:
        return

    blueprint_ids = (
        frozenset(preloaded_bp_ids) if preloaded_bp_ids is not None else frozenset(_blueprint_type_ids(all_tids))
    )
    recipes = (
        preloaded_recipes if preloaded_recipes is not None else (_recipes_for(blueprint_ids) if blueprint_ids else {})
    )
    abyssal_ids = frozenset(_abyssal_type_ids(all_tids))

    by_region_needed: dict[int, set[int]] = {}
    for row in rows:
        rid = int(row.get("region_id") or region_id or contract_service.FALLBACK_REGION_ID)
        bucket = by_region_needed.setdefault(rid, set())
        for it in items_map.get(int(row["contract_id"]), []):
            tid = int(it.get("type_id") or 0)
            if not tid:
                continue
            bucket.add(tid)
            recipe = recipes.get(tid)
            if recipe:
                bucket.add(int(recipe["product_type_id"]))
                bucket.update(int(mid) for mid, _ in recipe["materials"])

    reuse_buy = preloaded_price_map if (preloaded_price_type == "buy" and preloaded_price_map is not None) else None
    reuse_sell = preloaded_price_map if (preloaded_price_type == "sell" and preloaded_price_map is not None) else None
    buy_maps: dict[int, dict[int, float]] = {
        rid: (
            reuse_buy
            if (reuse_buy is not None and region_id is not None and rid == int(region_id))
            else contract_service.price_map_for(tids, rid, "buy")
        )
        for rid, tids in by_region_needed.items()
        if tids
    }
    sell_maps: dict[int, dict[int, float]] = {
        rid: (
            reuse_sell
            if (reuse_sell is not None and region_id is not None and rid == int(region_id))
            else contract_service.price_map_for(tids, rid, "sell")
        )
        for rid, tids in by_region_needed.items()
        if tids
    }
    stats_maps: dict[int, dict[int, dict[str, float]]] = {
        rid: _history_stats_for(tids, rid) for rid, tids in by_region_needed.items() if tids
    }
    bids_map = _latest_bids_for(cids) if contract_type == "auction" else {}
    by_type = get_item_taxonomy_cache()["by_type"]

    for row in rows:
        cid = int(row["contract_id"])
        rid = int(row.get("region_id") or region_id or contract_service.FALLBACK_REGION_ID)
        c_items = items_map.get(cid, [])
        bid_info = bids_map.get(cid)
        current_bid_override = bid_info[0] if bid_info else None
        from domain.contract_arbitrage import evaluate_contract_arbitrage

        arb = evaluate_contract_arbitrage(
            row,
            c_items,
            buy_maps.get(rid, {}),
            sell_maps.get(rid, {}),
            recipes=recipes,
            blueprint_type_ids=blueprint_ids,
            history_stats_map=stats_maps.get(rid, {}),
            abyssal_type_ids=abyssal_ids,
            sales_tax_rate=sales_tax_rate,
            broker_fee_rate=broker_fee_rate,
            current_bid_override=current_bid_override,
            min_daily_isk=min_daily_isk,
            max_price_deviation_pct=max_price_deviation_pct,
        )
        row.update(arb)
        if contract_type == "auction":
            row["bid_count"] = bid_info[1] if bid_info else 0

        top_cat_ids: set[int] = set()
        sub_cat_ids: set[int] = set()
        tech_levels: set[str] = set()
        product_cat_ids: set[int] = set()
        for it in c_items:
            if it.get("is_included", True) in (0, False):
                continue
            tid = int(it.get("type_id") or 0)
            tinfo = by_type.get(tid)
            if not tinfo:
                continue
            if tinfo.get("top_cat_id") is not None:
                top_cat_ids.add(int(tinfo["top_cat_id"]))
            if tinfo.get("sub_cat_id") is not None:
                sub_cat_ids.add(int(tinfo["sub_cat_id"]))
            tl = tinfo.get("tech_level")
            if tl:
                tech_levels.add(str(tl))
            if tinfo.get("product_top_cat_id") is not None:
                product_cat_ids.add(int(tinfo["product_top_cat_id"]))
        row["top_cat_ids"] = sorted(top_cat_ids)
        row["sub_cat_ids"] = sorted(sub_cat_ids)
        row["tech_levels"] = sorted(tech_levels)
        row["product_cat_ids"] = sorted(product_cat_ids)


def _enrich_contract_rows_multi_region(
    *,
    rows: list[dict[str, Any]],
    contract_type: str,
    price_type: str,
    jump_mode: str,
    min_security: float,
) -> list[dict[str, Any]]:
    """按每份合同各自所属星域计价或计算跳数（用于全星域查询或含关键词下推查询）。"""
    if not rows:
        return []

    if contract_type == "courier":
        places = _attach_places_and_issuers(rows)
        compute = jump_mode in ("shortest", "highsec", "custom")
        for row in rows:
            jumps: int | None = None
            status = contract_service.JUMP_NOT_COMPUTED
            if compute:
                start_info = places.get(int(row.get("start_location_id") or 0))
                end_info = places.get(int(row.get("end_location_id") or 0))
                origin = start_info["system_id"] if start_info else None
                dest = end_info["system_id"] if end_info else None
                if not origin or not dest:
                    status = contract_service.JUMP_UNKNOWN_ENDPOINT
                else:
                    jumps = compute_jumps(origin, dest, jump_mode, min_security)
                    status = contract_service.JUMP_OK if jumps is not None else contract_service.JUMP_UNROUTABLE
            row.update(ca.courier_metrics(row, jumps))
            row["jumps_status"] = status
        return rows

    items_map = _items_by_contract([int(r["contract_id"]) for r in rows])
    all_type_ids = {int(it["type_id"]) for its in items_map.values() for it in its if it.get("type_id")}

    blueprint_ids: set[int] = set()
    recipes: dict[int, dict[str, Any]] = {}
    if contract_type == "item_exchange":
        blueprint_ids = _blueprint_type_ids(all_type_ids)
        recipes = _recipes_for(blueprint_ids)

    by_region_needed: dict[int, set[int]] = {}
    for row in rows:
        rid = int(row.get("region_id") or contract_service.FALLBACK_REGION_ID)
        bucket = by_region_needed.setdefault(rid, set())
        for it in items_map.get(int(row["contract_id"]), []):
            tid = int(it.get("type_id") or 0)
            if tid:
                bucket.add(tid)
                recipe = recipes.get(tid)
                if recipe:
                    bucket.add(int(recipe["product_type_id"]))
                    bucket.update(int(mid) for mid, _ in recipe["materials"])

    price_maps: dict[int, dict[int, float]] = {
        rid: contract_service.price_map_for(tids, rid, price_type) for rid, tids in by_region_needed.items() if tids
    }

    for row in rows:
        cid = int(row["contract_id"])
        rid = int(row.get("region_id") or contract_service.FALLBACK_REGION_ID)
        c_items = items_map.get(cid, [])
        pmap = price_maps.get(rid, {})
        if contract_type == "auction":
            row.update(ca.auction_metrics(row, c_items, pmap))
        else:
            has_bp = any(int(it.get("type_id") or 0) in blueprint_ids for it in c_items)
            metrics = (
                ca.blueprint_exchange_metrics(row, c_items, pmap, recipes, blueprint_ids)
                if has_bp
                else ca.exchange_metrics(row, c_items, pmap)
            )
            row.update(metrics)
            row["has_blueprint"] = has_bp
        ranked = ca.icon_type_ids(c_items, pmap)
        names = {
            int(it.get("type_id") or 0): (
                name_resolver.pick_item_name(it.get("zh_name"), it.get("en_name")) or f"ID:{it.get('type_id')}"
            )
            for it in c_items
        }
        row["icon_type_ids"] = ranked
        row["top_item_name"] = names.get(ranked[0], "") if ranked else ""
        row["item_count"] = len(c_items)

    _attach_places_and_issuers(rows)
    _attach_icon_fields(rows)
    return rows


__all__ = [
    "_CJK_RE",
    "_DEADSPACE_KEYWORDS",
    "_FACTION_KEYWORDS",
    "_TAXONOMY_CACHE",
    "_TAXONOMY_LOCK",
    "_TECH_LEVEL_META",
    "_build_contract_where",
    "_count_contracts_sql",
    "_infer_tech_level",
    "_latest_bids_for",
    "_matching_type_ids_for_query",
    "_pick_zh_en",
    "_query_contract_rows_sql",
    "get_item_taxonomy_cache",
]
