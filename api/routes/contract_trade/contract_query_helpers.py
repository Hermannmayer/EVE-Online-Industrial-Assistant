"""合同公开查询的分类缓存、过滤 WHERE 拼装与计数/行查询辅助模块。"""

from __future__ import annotations

import re
import sqlite3
import threading
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from core.cache_generation import register_cache_invalidator
from core.logger import log
from core.sql_utils import chunked, in_placeholders
from services.infra.database_manager import get_db
from services.market import contract_service

from .schemas import _table_exists

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")

_TAXONOMY_LOCK = threading.RLock()
_TAXONOMY_CACHE: dict[str, Any] | None = None


def invalidate_item_taxonomy_cache() -> None:
    """清空合同分类与科技等级进程内缓存。"""
    global _TAXONOMY_CACHE
    with _TAXONOMY_LOCK:
        _TAXONOMY_CACHE = None


register_cache_invalidator(invalidate_item_taxonomy_cache)


def localized_tech_levels(meta_list: Sequence[dict[str, str]] | None = None) -> list[dict[str, str]]:
    """按当前界面语言返回科技等级定义（en-US 时将 `label` 切换为 `en_label`）。"""
    from services.infra.ui_text import is_english

    source = meta_list if meta_list is not None else _TECH_LEVEL_META
    use_en = is_english()
    return [
        {
            **item,
            "label": str(item.get("en_label") or item.get("label") or "")
            if use_en
            else str(item.get("label") or item.get("en_label") or ""),
        }
        for item in source
    ]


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
    """统计符合条件的公开合同总数（发布者表尚未初始化时降级返回 0）。"""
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
    """按 SQL WHERE 条件查询公开合同行（发布者表尚未初始化时降级返回空列表）。"""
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
