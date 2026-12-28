"""合同公开查询的 SQL 过滤、物品聚合与行数据补齐 helper。"""

from __future__ import annotations

import re
import sqlite3
import threading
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

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")

_TAXONOMY_LOCK = threading.RLock()
_TAXONOMY_CACHE: dict[str, Any] | None = None

_TECH_LEVEL_META: tuple[dict[str, str], ...] = (
    {"id": "t1", "label": "T1", "en_label": "Tech I"},
    {"id": "t2", "label": "T2", "en_label": "Tech II"},
    {"id": "t3", "label": "T3", "en_label": "Tech III"},
    {"id": "faction", "label": "势力/故事线", "en_label": "Faction / Storyline"},
    {"id": "deadspace", "label": "死亡空间", "en_label": "Deadspace"},
    {"id": "officer", "label": "官员", "en_label": "Officer"},
)

_DEADSPACE_KEYWORDS = (
    "deadspace",
    "死亡空间",
    "gisti",
    "gistii",
    "gistum",
    "gistas",
    "pithi",
    "pithii",
    "pithum",
    "pithas",
    "corpi",
    "corpii",
    "corpum",
    "corpus",
    "centi",
    "centii",
    "centum",
    "centus",
    "coreli",
    "corelum",
    "corel",
)

_FACTION_KEYWORDS = (
    "faction",
    "势力",
    "storyline",
    "故事线",
    "navy",
    "海军",
    "fleet",
    "舰队",
    "domination",
    "dread guristas",
    "shadow serpentis",
    "dark blood",
    "true sansha",
    "caldari navy",
    "federation navy",
    "imperial navy",
    "republic fleet",
    "pirate",
    "海盗",
)


def _pick_zh_en(a: Any, b: Any) -> tuple[str, str]:
    """根据是否包含 CJK 字符判定 `(中文名, 英文名)`，兼容部分表中两列顺序对调。"""
    sa = str(a or "").strip()
    sb = str(b or "").strip()
    a_zh = bool(_CJK_RE.search(sa))
    b_zh = bool(_CJK_RE.search(sb))
    if a_zh and not b_zh:
        return sa, sb
    if b_zh and not a_zh:
        return sb, sa
    if sa and not sb:
        return sa, sa
    if sb and not sa:
        return sb, sb
    return sa, sb


def _infer_tech_level(meta_group_id: int, ancestor_text: str, name_text: str) -> str:
    """推断物品科技等级（`t1` / `t2` / `t3` / `faction` / `deadspace` / `officer`）。"""
    if meta_group_id == 1:
        return "t1"
    if meta_group_id == 2:
        return "t2"
    if meta_group_id == 14:
        return "t3"
    if meta_group_id in (3, 4):
        return "faction"
    if meta_group_id == 6:
        return "deadspace"
    if meta_group_id == 5:
        return "officer"

    hay = f"{ancestor_text} {name_text}".lower()
    if "officer" in hay or "官员" in hay:
        return "officer"
    if any(kw in hay for kw in _DEADSPACE_KEYWORDS):
        return "deadspace"
    if any(kw in hay for kw in _FACTION_KEYWORDS):
        return "faction"
    if (
        "tech iii" in hay
        or "t3" in hay
        or "strategic cruiser" in hay
        or "战略巡洋舰" in hay
        or "tactical destroyer" in hay
        or "战术驱逐舰" in hay
        or "subsystem" in hay
        or "子系统" in hay
    ):
        return "t3"
    if "tech ii" in hay or " ii " in hay or hay.endswith(" ii") or "t2" in hay:
        return "t2"
    return "t1"


def get_item_taxonomy_cache() -> dict[str, Any]:
    """进程级懒加载物品分类、科技等级与蓝图-成品映射缓存。"""
    global _TAXONOMY_CACHE
    with _TAXONOMY_LOCK:
        if _TAXONOMY_CACHE is not None:
            return _TAXONOMY_CACHE

        tree: dict[int, tuple[int | None, str, str]] = {}
        children_by_parent: dict[int, list[int]] = {}
        with get_db().connect("ref") as conn:
            if _table_exists("ref", "market_tree"):
                for mg_id, parent_id, en_col, zh_col in conn.execute(
                    "SELECT market_group_id, parent_group_id, en_name, zh_name FROM market_tree"
                ):
                    mid = int(mg_id)
                    pid = int(parent_id) if parent_id is not None else None
                    zh, en = _pick_zh_en(zh_col, en_col)
                    tree[mid] = (pid, zh, en)
                    if pid is not None:
                        children_by_parent.setdefault(pid, []).append(mid)

        bp_to_product: dict[int, int] = {}
        product_to_bps: dict[int, list[int]] = {}
        with get_db().connect("bp") as conn:
            if _table_exists("bp", "blueprint_products"):
                for bp_id, prod_id in conn.execute(
                    "SELECT blueprint_type_id, product_type_id FROM blueprint_products WHERE activity = 'manufacturing'"
                ):
                    bid = int(bp_id)
                    pid = int(prod_id)
                    if bid not in bp_to_product:
                        bp_to_product[bid] = pid
                    bps = product_to_bps.setdefault(pid, [])
                    if bid not in bps:
                        bps.append(bid)

        lineage_cache: dict[int, tuple[int | None, str, int | None, str, str]] = {}

        def _lineage(mg_id: int | None) -> tuple[int | None, str, int | None, str, str]:
            if mg_id is None or mg_id not in tree:
                return None, "", None, "", ""
            if mg_id in lineage_cache:
                return lineage_cache[mg_id]
            chain: list[int] = []
            seen: set[int] = set()
            cur: int | None = mg_id
            while cur is not None and cur in tree and cur not in seen:
                seen.add(cur)
                chain.append(cur)
                cur = tree[cur][0]
            chain.reverse()
            top_id = chain[0]
            top_zh, top_en = tree[top_id][1], tree[top_id][2]
            sub_id = chain[1] if len(chain) >= 2 else top_id
            sub_zh = tree[sub_id][1] if sub_id in tree else top_zh
            anc_text = " ".join(f"{tree[cid][1]} {tree[cid][2]}" for cid in chain)
            res = (top_id, top_zh or top_en, sub_id, sub_zh, anc_text)
            lineage_cache[mg_id] = res
            return res

        by_type: dict[int, dict[str, Any]] = {}
        with get_db().connect("ref") as conn:
            for tid, zh_col, en_col, grp_id, grp_zh_col, grp_en_col, mg_id, meta_gid in conn.execute(
                "SELECT type_id, zh_name, en_name, group_id, zh_group_name, en_group_name, "
                "market_group_id, meta_group_id FROM item"
            ):
                itid = int(tid)
                zh, en = _pick_zh_en(zh_col, en_col)
                g_zh, g_en = _pick_zh_en(grp_zh_col, grp_en_col)
                mg = int(mg_id) if mg_id is not None else None
                top_id, top_name, sub_id, sub_name, anc_text = _lineage(mg)
                tl = _infer_tech_level(int(meta_gid or 0), f"{anc_text} {g_zh} {g_en}", f"{zh} {en}")
                by_type[itid] = {
                    "top_cat_id": top_id,
                    "top_cat_name": top_name,
                    "sub_cat_id": sub_id,
                    "sub_cat_name": sub_name,
                    "group_id": int(grp_id) if grp_id is not None else None,
                    "group_name": g_zh or g_en,
                    "tech_level": tl,
                }

        for bp_id, prod_id in bp_to_product.items():
            bp_info = by_type.get(bp_id)
            prod_info = by_type.get(prod_id)
            if bp_info is not None and prod_info is not None:
                bp_info["product_top_cat_id"] = prod_info.get("top_cat_id")
                bp_info["product_sub_cat_id"] = prod_info.get("sub_cat_id")
                bp_info["product_top_cat_name"] = prod_info.get("top_cat_name") or ""

        root_ids = sorted(mid for mid, (pid, _, _) in tree.items() if pid is None)
        categories: list[dict[str, Any]] = []
        for rid in root_ids:
            _, r_zh, r_en = tree[rid]
            kids = []
            for cid in sorted(children_by_parent.get(rid, ())):
                _, c_zh, c_en = tree[cid]
                kids.append({"id": cid, "name": c_zh or c_en, "en_name": c_en or c_zh})
            categories.append(
                {
                    "id": rid,
                    "name": r_zh or r_en,
                    "en_name": r_en or r_zh,
                    "children": kids,
                }
            )

        _TAXONOMY_CACHE = {
            "by_type": by_type,
            "categories": categories,
            "tech_levels": [dict(x) for x in _TECH_LEVEL_META],
            "product_to_bps": product_to_bps,
            "bp_to_product": bp_to_product,
        }
        return _TAXONOMY_CACHE


def _latest_bids_for(contract_ids: Sequence[int]) -> dict[int, tuple[float, int]]:
    """批量查询拍卖合同的最新最高出价与出价次数：`{contract_id: (max_amount, bid_count)}`。"""
    ids = list(dict.fromkeys(int(cid) for cid in contract_ids if cid))
    if not ids or not _table_exists("mkt", "contract_bids"):
        return {}
    out: dict[int, tuple[float, int]] = {}
    with get_db().connect("mkt") as conn:
        for chunk in chunked(ids):
            ph = in_placeholders(len(chunk))
            rows = conn.execute(
                f"SELECT contract_id, MAX(amount), COUNT(*) FROM contract_bids "
                f"WHERE contract_id IN ({ph}) GROUP BY contract_id",
                tuple(chunk),
            ).fetchall()
            for r in rows:
                out[int(r[0])] = (float(r[1] or 0.0), int(r[2] or 0))
    return out


def _matching_type_ids_for_query(kw: str, limit: int = 2000) -> list[int]:
    """根据关键词匹配物品名与蓝图成品名，返回去重后的 `type_id` 列表（受上限保护）。"""
    like = f"%{kw}%"
    matched: list[int] = []
    seen: set[int] = set()
    with get_db().connect("ref") as conn:
        rows = conn.execute(
            "SELECT type_id FROM item WHERE zh_name LIKE ? OR en_name LIKE ? LIMIT ?",
            (like, like, int(limit)),
        ).fetchall()
        for r in rows:
            tid = int(r[0])
            if tid not in seen:
                seen.add(tid)
                matched.append(tid)
    if matched and len(matched) < limit:
        taxonomy = get_item_taxonomy_cache()
        product_to_bps: dict[int, list[int]] = taxonomy.get("product_to_bps") or {}
        for tid in list(matched):
            for bp_id in product_to_bps.get(tid, ()):
                if bp_id not in seen:
                    seen.add(bp_id)
                    matched.append(bp_id)
                    if len(matched) >= limit:
                        return matched
    return matched


def _build_contract_where(
    *,
    region_id: int | None,
    region_ids: Sequence[int] | None = None,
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

    clean_rids = sorted({int(r) for r in (region_ids or ()) if r is not None and int(r) > 0})
    if clean_rids:
        ph = in_placeholders(len(clean_rids))
        where.append(f"region_id IN ({ph})")
        params.extend(clean_rids)
    elif region_id is not None and region_id > 0:
        where.append("region_id = ?")
        params.append(int(region_id))
    kw = q.strip()
    if kw:
        like = f"%{kw}%"
        or_clauses = [
            "title LIKE ?",
            "CAST(contract_id AS TEXT) LIKE ?",
        ]
        or_params: list[Any] = [like, like]
        if _table_exists("mkt", "contract_issuers"):
            or_clauses.append("issuer_id IN (SELECT issuer_id FROM contract_issuers WHERE name LIKE ?)")
            or_params.append(like)
        if _table_exists("mkt", "contract_items"):
            matched_tids = _matching_type_ids_for_query(kw, limit=2000)
            if matched_tids:
                matched_cids: set[int] = set()
                with get_db().connect("mkt") as conn:
                    for tid_chunk in chunked(matched_tids, 500):
                        ph = in_placeholders(len(tid_chunk))
                        for r in conn.execute(
                            f"SELECT DISTINCT contract_id FROM contract_items WHERE type_id IN ({ph})",
                            tuple(tid_chunk),
                        ).fetchall():
                            matched_cids.add(int(r[0]))
                if matched_cids:
                    cids_sorted = sorted(matched_cids)[:2000]
                    if len(cids_sorted) <= 500:
                        ph = in_placeholders(len(cids_sorted))
                        or_clauses.append(f"contract_id IN ({ph})")
                        or_params.extend(cids_sorted)
                    else:
                        cid_literals = ",".join(str(c) for c in cids_sorted)
                        or_clauses.append(f"contract_id IN ({cid_literals})")
        where.append("(" + " OR ".join(or_clauses) + ")")
        params.extend(or_params)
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
) -> None:
    """为 `item_exchange` / `auction` 合同行附加双口径套利估值、蓝图区间与风险标记。"""
    if not rows or contract_type not in ("item_exchange", "auction"):
        return

    cids = [int(r["contract_id"]) for r in rows if r.get("contract_id")]
    items_map = _items_by_contract(cids)
    all_tids = {int(it["type_id"]) for its in items_map.values() for it in its if it.get("type_id")}
    if not all_tids:
        return

    blueprint_ids = _blueprint_type_ids(all_tids)
    recipes = _recipes_for(blueprint_ids) if blueprint_ids else {}
    abyssal_ids = _abyssal_type_ids(all_tids)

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

    buy_maps: dict[int, dict[int, float]] = {
        rid: contract_service.price_map_for(tids, rid, "buy") for rid, tids in by_region_needed.items() if tids
    }
    sell_maps: dict[int, dict[int, float]] = {
        rid: contract_service.price_map_for(tids, rid, "sell") for rid, tids in by_region_needed.items() if tids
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
        arb = ca.evaluate_contract_arbitrage(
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
