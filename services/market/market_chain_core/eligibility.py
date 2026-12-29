"""产业链资格分类、缓存与成交额篮子选择。"""

from __future__ import annotations

import threading
from datetime import date

from core.logger import log
from services.market.market_chain_core.constants import (
    _CAPITAL_SHIP_GROUP_IDS,
    _FACTION_NAME_MARKERS,
    _FACTION_SHIP_MARKET_GROUP_IDS,
    _SPECIAL_SHIP_MARKET_GROUP_IDS,
    _SPECIAL_SHIP_TYPE_IDS,
    _T1_REGULAR_SHIP_GROUP_IDS,
    _T2_SHIP_GROUP_IDS,
)
from services.market.market_chain_core.data_access import (
    _item_columns,
    _load_turnover_rows,
    _table_exists_in,
)

_ELIGIBLE_CACHE_LOCK = threading.Lock()


_ELIGIBLE_CACHE: dict[tuple[int, str], dict[str, set[int]]] = {}


def _eligible_cache_key(conn) -> tuple[int, str] | None:
    """生成 (cache_generation, ref_db_path) 缓存键；内存/临时库无法取路径时返回 None（不缓存）。"""
    try:
        gen = 0
        try:
            from services.esi.data_sync_service import get_cache_generation

            gen = int(get_cache_generation())
        except Exception:
            log.debug("获取 cache_generation 失败，回退 0", exc_info=True)
            gen = 0
        ref_path = ""
        for _seq, name, path in conn.execute("PRAGMA database_list").fetchall():
            if str(name) == "ref":
                ref_path = str(path or "")
                break
        if not ref_path:
            return None
        return (gen, ref_path)
    except Exception:
        log.debug("services/market_chain_core.py:581 suppressed exception", exc_info=True)
        return None


def _classify_chain_eligible(conn) -> dict[str, set[int]] | None:
    """按优先级（特殊 → 旗舰 → 势力 → T2 → T1 常规）互斥划分 5 条产业链候选物品集合（按 cache_generation 记忆化）。"""
    cache_key = _eligible_cache_key(conn)
    if cache_key is not None:
        with _ELIGIBLE_CACHE_LOCK:
            cached = _ELIGIBLE_CACHE.get(cache_key)
            if cached is not None:
                return cached

    cols = _item_columns(conn)
    if "category_id" not in cols or not _table_exists_in(conn, "ref", "item"):
        return None

    has_meta = "meta_group_id" in cols
    has_group = "group_id" in cols
    has_mgrp = "market_group_id" in cols
    has_en = "en_name" in cols
    has_zh = "zh_name" in cols

    invention_products: set[int] = set()
    if _table_exists_in(conn, "bp", "blueprint_products"):
        try:
            # 两跳映射：invention 产出 T2 蓝图，再关联 manufacturing 得到最终 T2 成品 type_id
            for (pid,) in conn.execute(
                """SELECT DISTINCT m.product_type_id
                   FROM bp.blueprint_products inv
                   JOIN bp.blueprint_products m
                     ON m.blueprint_type_id = inv.product_type_id
                    AND m.activity = 'manufacturing'
                   WHERE inv.activity = 'invention'"""
            ).fetchall():
                if pid is not None:
                    invention_products.add(int(pid))
        except Exception:
            log.debug("读取 invention 两跳成品集合失败", exc_info=True)
            invention_products = set()

    select_cols = [
        "type_id",
        "category_id",
        "meta_group_id" if has_meta else "NULL",
        "group_id" if has_group else "NULL",
        "market_group_id" if has_mgrp else "NULL",
        "en_name" if has_en else "''",
        "zh_name" if has_zh else "''",
    ]
    rows = conn.execute(f"SELECT {', '.join(select_cols)} FROM ref.item WHERE category_id IN (6, 7, 32)").fetchall()

    cap_groups = set(_CAPITAL_SHIP_GROUP_IDS)
    t1_groups = set(_T1_REGULAR_SHIP_GROUP_IDS)
    t2_groups = set(_T2_SHIP_GROUP_IDS)
    special_mgroups = set(_SPECIAL_SHIP_MARKET_GROUP_IDS)
    special_tids = set(_SPECIAL_SHIP_TYPE_IDS)
    faction_mgroups = set(_FACTION_SHIP_MARKET_GROUP_IDS)
    faction_markers_lower = tuple(m.lower() for m in _FACTION_NAME_MARKERS)

    buckets: dict[str, set[int]] = {
        "t1_ships": set(),
        "t2_ships_gear": set(),
        "t3_ships": set(),
        "faction_ships_gear": set(),
        "capital_ships": set(),
        "special_ships": set(),
    }

    for tid_raw, cat_raw, meta_raw, grp_raw, mgrp_raw, en_raw, zh_raw in rows:
        tid_i = int(tid_raw)
        cat_i = int(cat_raw) if cat_raw is not None else -1
        meta_i = int(meta_raw) if meta_raw is not None else None
        grp_i = int(grp_raw) if grp_raw is not None else None
        mgrp_i = int(mgrp_raw) if mgrp_raw is not None else None
        en_s = str(en_raw or "")
        zh_s = str(zh_raw or "")

        if cat_i == 6 and (mgrp_i in special_mgroups or tid_i in special_tids):
            buckets["special_ships"].add(tid_i)
            continue

        if cat_i == 6 and grp_i in cap_groups:
            buckets["capital_ships"].add(tid_i)
            continue

        if cat_i == 6 and grp_i in (963, 1305):
            buckets["t3_ships"].add(tid_i)
            continue

        if cat_i == 32:
            buckets["t3_ships"].add(tid_i)
            continue

        if cat_i == 6 and mgrp_i in faction_mgroups:
            buckets["faction_ships_gear"].add(tid_i)
            continue

        en_lower = en_s.lower()
        is_faction_marker = meta_i == 4 or any(
            (m in zh_s) or (m_low in en_lower)
            for m, m_low in zip(_FACTION_NAME_MARKERS, faction_markers_lower, strict=True)
        )
        # 势力链剥离 LP 直兑装备（cat_i == 7），仅保留真实制造的势力舰船（cat_i == 6）
        if is_faction_marker:
            if cat_i == 6:
                buckets["faction_ships_gear"].add(tid_i)
            continue

        is_t2 = (
            meta_i == 2
            or grp_i in t2_groups
            or en_s.endswith(" II")
            or zh_s.endswith(" II")
            or tid_i in invention_products
        )
        if is_t2:
            buckets["t2_ships_gear"].add(tid_i)
            continue

        if cat_i == 6 and grp_i in t1_groups and meta_i in (None, 0, 1):
            buckets["t1_ships"].add(tid_i)

    if cache_key is not None:
        with _ELIGIBLE_CACHE_LOCK:
            for stale_key in [k for k in _ELIGIBLE_CACHE if k[1] == cache_key[1] and k[0] != cache_key[0]]:
                _ELIGIBLE_CACHE.pop(stale_key, None)
            if len(_ELIGIBLE_CACHE) >= 16 and cache_key not in _ELIGIBLE_CACHE:
                _ELIGIBLE_CACHE.pop(next(iter(_ELIGIBLE_CACHE)), None)
            _ELIGIBLE_CACHE[cache_key] = buckets

    return buckets


def _select_basket(
    conn,
    chain_key: str,
    region_id: int,
    anchor_date: date,
    *,
    top_n: int = 15,
    min_daily_isk: float | None = None,
    turnover_rows: list[tuple[int, float]] | None = None,
    eligible_ids: set[int] | None = None,
) -> list[tuple[int, float]]:
    """从近 30 天 `price_history` 中按 ISK 成交额选出某条链的 Top N 产品。"""
    rows = turnover_rows if turnover_rows is not None else _load_turnover_rows(conn, region_id, anchor_date)
    if not rows:
        return []

    if min_daily_isk is None:
        min_daily_isk = 500_000_000.0 if len(rows) > 500 else 0.0

    if eligible_ids is None:
        buckets = _classify_chain_eligible(conn)
        if buckets is not None:
            eligible_ids = buckets.get(chain_key, set())

    min_total_30 = min_daily_isk * 30.0
    selected: list[tuple[int, float]] = []
    fallback: list[tuple[int, float]] = []
    for tid_i, turn_f in rows:
        if eligible_ids is not None and tid_i not in eligible_ids:
            continue
        fallback.append((tid_i, turn_f))
        if turn_f >= min_total_30:
            selected.append((tid_i, turn_f))
            if len(selected) >= top_n:
                break

    if not selected:
        selected = fallback[:top_n]
    return selected
