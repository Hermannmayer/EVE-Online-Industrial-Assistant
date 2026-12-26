"""合同公开查询的 SQL 过滤、物品聚合与行数据补齐 helper。"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from core.logger import log
from core.sql_utils import chunked, in_placeholders
from domain import contract_analysis as ca
from services.infra import item_kind, name_resolver
from services.infra.database_manager import get_db
from services.market import contract_service
from services.market.logistics import compute_jumps

from .schemas import _icon_url, _table_exists


def _build_contract_where(
    *,
    region_id: int | None,
    contract_type: str,
    q: str = "",
    issuer: str = "",
    min_price: float | None = None,
    max_price: float | None = None,
    min_hours_left: float | None = None,
    blueprint_only: bool = False,
    hide_expired: bool = True,
) -> tuple[str, list[Any]]:
    """构造与 `contract_service._build_where` 同口径的 SQL WHERE 子句（先筛再 LIMIT）。"""
    where = ["type = ?"]
    params: list[Any] = [contract_type]

    if region_id is not None and region_id > 0:
        where.append("region_id = ?")
        params.append(int(region_id))
    if q.strip():
        like = f"%{q.strip()}%"
        where.append("(title LIKE ? OR CAST(contract_id AS TEXT) LIKE ?)")
        params.extend([like, like])
    if min_price is not None and min_price > 0:
        where.append("COALESCE(NULLIF(buyout, 0), price) >= ?")
        params.append(float(min_price))
    if max_price is not None and max_price > 0:
        where.append("COALESCE(NULLIF(buyout, 0), price) <= ?")
        params.append(float(max_price))
    if blueprint_only and contract_type == "item_exchange":
        where.append("volume <= ?")
        params.append(contract_service.BLUEPRINT_VOLUME_MAX)
    if issuer.strip():
        where.append("issuer_id IN (SELECT issuer_id FROM contract_issuers WHERE name LIKE ?)")
        params.append(f"%{issuer.strip()}%")
    if hide_expired:
        where.append("date_expired > ?")
        params.append(datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"))
    if min_hours_left is not None and min_hours_left > 0:
        floor = datetime.now(UTC) + timedelta(hours=float(min_hours_left))
        where.append("date_expired >= ?")
        params.append(floor.strftime("%Y-%m-%dT%H:%M:%SZ"))

    return " AND ".join(where), params


def _count_contracts_sql(clause: str, params: Sequence[Any]) -> int:
    db = get_db()
    with db.connect("mkt") as conn:
        try:
            row = conn.execute(f"SELECT COUNT(*) FROM public_contracts WHERE {clause}", tuple(params)).fetchone()
        except sqlite3.OperationalError as ex:
            if "contract_issuers" not in str(ex):
                raise
            log.warning("发布者表尚不存在（还没拉过合同），计数返回 0", exc_info=True)
            return 0
    return int(row[0]) if row else 0


def _query_contract_rows_sql(clause: str, params: Sequence[Any], limit: int) -> list[dict[str, Any]]:
    db = get_db()
    with db.connect("mkt") as conn:
        try:
            rows = conn.execute(
                f"SELECT * FROM public_contracts WHERE {clause} "
                f"ORDER BY COALESCE(NULLIF(buyout, 0), price) DESC LIMIT ?",
                (*params, int(limit)),
            ).fetchall()
        except sqlite3.OperationalError as ex:
            if "contract_issuers" not in str(ex):
                raise
            log.warning("发布者表尚不存在（还没拉过合同），查询返回空", exc_info=True)
            return []
    return [dict(r) for r in rows]


def _items_by_contract(contract_ids: Sequence[int]) -> dict[int, list[dict[str, Any]]]:
    ids = list(dict.fromkeys(int(cid) for cid in contract_ids if cid))
    if not ids or not _table_exists("mkt", "contract_items"):
        return {}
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
                out.setdefault(int(r["contract_id"]), []).append(name_resolver.localize_item_row(dict(r)))
    return out


def _blueprint_type_ids(type_ids: Iterable[int]) -> set[int]:
    ids = sorted({int(t) for t in type_ids if t})
    if not ids:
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
