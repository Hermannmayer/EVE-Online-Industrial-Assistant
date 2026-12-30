"""大盘指数的物化表读写、增量续算与进程内缓存。"""

from __future__ import annotations

import copy
import logging
import threading
import time
from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from typing import Any, cast

from services.infra.database_manager import get_db
from services.market.market_index_service.data_access import (
    _load_observations,
    _member_sets,
    _split_anchors,
    _table_exists,
)
from services.market.market_index_service.index_math import _append_missing_days, _build_index

from .constants import (
    _UNSET_ANCHOR,
    INDEX_KEYS,
    INDEX_MEMO_TTL_S,
    INDEX_TYPE_IDS,
    JITA_RID,
    LOAD_WINDOW_DAYS,
    MARKET_INDEX_DDL,
)
from .index_math import _IndexPoints

log = logging.getLogger(__name__)


def _resolve_split_anchors(
    conn_mgr,
    region_id: int,
    anchor: date | None,
    region_anchor: Any,
    plex_anchor: Any,
) -> tuple[date | None, date | None]:
    if region_anchor is _UNSET_ANCHOR and plex_anchor is _UNSET_ANCHOR:
        if anchor is None:
            return _split_anchors(conn_mgr, region_id)
        return anchor, anchor
    r_anc = anchor if region_anchor is _UNSET_ANCHOR else region_anchor
    p_anc = anchor if plex_anchor is _UNSET_ANCHOR else plex_anchor
    return r_anc, p_anc


def _build_for(
    conn_mgr,
    region_id: int,
    keys: Sequence[str],
    anchor: date | None = None,
    sets: Mapping[str, set[int]] | None = None,
    obs: Mapping[int, Sequence[tuple[str, float, int]]] | None = None,
    *,
    region_anchor: Any = _UNSET_ANCHOR,
    plex_anchor: Any = _UNSET_ANCHOR,
) -> dict[str, _IndexPoints]:
    """实时计算若干指数的点位（不写库）。

    四大区域指数严格受限于 ``region_anchor``，``plex`` 受限于 ``plex_anchor``。
    """
    empty = {key: _IndexPoints(points=[], weights={}) for key in keys}
    r_anc, p_anc = _resolve_split_anchors(conn_mgr, region_id, anchor, region_anchor, plex_anchor)
    overall_end = max((d for d in (r_anc, p_anc) if d is not None), default=None)
    if overall_end is None:
        return empty
    if sets is None:
        sets = _member_sets(conn_mgr, keys)
    if obs is None:
        union: set[int] = set()
        for key in keys:
            union |= sets[key]
        obs = _load_observations(
            conn_mgr,
            region_id,
            union,
            overall_end - timedelta(days=LOAD_WINDOW_DAYS - 1),
            overall_end,
            region_end=r_anc,
        )
    out: dict[str, _IndexPoints] = {}
    for key in keys:
        key_anchor = p_anc if key == "plex" else r_anc
        if key_anchor is None:
            out[key] = _IndexPoints(points=[], weights={})
            continue
        if key_anchor < overall_end:
            limit = key_anchor.isoformat()
            key_obs: Mapping[int, Sequence[tuple[str, float, int]]] = {
                tid: [row for row in obs[tid] if row[0] <= limit] for tid in sets[key] if tid in obs
            }
        else:
            key_obs = obs
        out[key] = _build_index(key_obs, sets[key])
    return out


def _read_materialized(conn_mgr, region_id: int, key: str) -> list[dict]:
    """读物化表里某指数的点位；没有表/没有行 → `[]`。"""
    tid = INDEX_TYPE_IDS.get(key)
    if tid is None:
        return []
    with conn_mgr.connect("mkt") as conn:
        if not _table_exists(conn, "market_index_daily"):
            return []
        rows = conn.execute(
            "SELECT date, price, volume FROM market_index_daily WHERE type_id = ? AND region_id = ? ORDER BY date",
            (tid, region_id),
        ).fetchall()
    return [{"date": str(day), "value": float(price), "volume": int(volume or 0)} for day, price, volume in rows]


def _persist_points(
    conn_mgr,
    region_id: int,
    key: str,
    points: Sequence[dict],
    *,
    replace: bool = False,
) -> None:
    """把点位写回 `market_index_daily` —— 读路径算出的增量结果也必须落库，否则下次打开又重算。

    `replace=True` 用于「整条指数重建」（初始化 / 缺口超出装载窗口的安全兜底）：先删本区域
    本指数的旧行再写；`replace=False` 只写增量日期（`INSERT OR REPLACE` 幂等）。
    """
    tid = INDEX_TYPE_IDS.get(key)
    if tid is None:
        return
    rows = [(tid, region_id, str(p["date"]), float(p["value"]), int(p.get("volume") or 0)) for p in points]
    with conn_mgr.connect("mkt") as conn:
        conn.execute(MARKET_INDEX_DDL)
        if replace:
            conn.execute("DELETE FROM market_index_daily WHERE type_id = ? AND region_id = ?", (tid, region_id))
        if rows:
            conn.executemany(
                "INSERT OR REPLACE INTO market_index_daily (type_id, region_id, date, price, volume) "
                "VALUES (?, ?, ?, ?, ?)",
                rows,
            )


def read_materialized_index_daily(region_id: int, key: str, *, _db=None) -> list[dict]:
    """公开 API：读取 `market_index_daily` 物化表里某星域某指数的逐日点位。"""
    return _read_materialized(_db or get_db(), region_id, key)


def upsert_materialized_index_daily(
    region_id: int,
    key: str,
    points: Sequence[dict],
    *,
    replace: bool = False,
    _db=None,
) -> int:
    """公开 API：幂等写入/更新 `market_index_daily` 物化表点位，返回写入行数。"""
    if INDEX_TYPE_IDS.get(key) is None:
        return 0
    _persist_points(_db or get_db(), region_id, key, points, replace=replace)
    return len(points)


def _resolve_points(
    conn_mgr,
    region_id: int,
    keys: Sequence[str],
    anchor: date | None = None,
    sets: Mapping[str, set[int]] | None = None,
    obs: Mapping[int, Sequence[tuple[str, float, int]]] | None = None,
    *,
    region_anchor: Any = _UNSET_ANCHOR,
    plex_anchor: Any = _UNSET_ANCHOR,
) -> dict[str, list[dict]]:
    """点位：**历史一律读已物化缓存、不重算**；只对「最后点位日 → 锚定日」的缺口做增量续算。

    四大区域指数严格受限于区域成交锚定日 ``region_anchor``，``plex`` 受限于 ``plex_anchor``。
    """
    r_anc, p_anc = _resolve_split_anchors(conn_mgr, region_id, anchor, region_anchor, plex_anchor)
    overall_end = max((d for d in (r_anc, p_anc) if d is not None), default=None)
    out: dict[str, list[dict]] = {}
    rebuild: list[str] = []
    rebuild_replace: set[str] = set()
    to_append: list[tuple[str, list[dict], date]] = []
    for key in keys:
        cached = _read_materialized(conn_mgr, region_id, key)
        out[key] = cached
        key_anchor = p_anc if key == "plex" else r_anc
        if key_anchor is None:
            continue
        horizon = key_anchor - timedelta(days=LOAD_WINDOW_DAYS - 1)
        if not cached:
            rebuild.append(key)
        else:
            last = date.fromisoformat(str(cached[-1]["date"]))
            if last < key_anchor:
                if last >= horizon:
                    to_append.append((key, cached, key_anchor))
                else:
                    rebuild.append(key)
                    rebuild_replace.add(key)
    if rebuild:
        for key, built in _build_for(
            conn_mgr,
            region_id,
            rebuild,
            overall_end,
            sets,
            obs,
            region_anchor=r_anc,
            plex_anchor=p_anc,
        ).items():
            out[key] = built.points
            if built.points:
                _persist_points(conn_mgr, region_id, key, built.points, replace=key in rebuild_replace)
    if to_append and overall_end is not None:
        append_keys = [key for key, _cached, _ka in to_append]
        if sets is None:
            sets = _member_sets(conn_mgr, append_keys)
        if obs is None:
            union: set[int] = set()
            for key in append_keys:
                union |= sets[key]
            obs = _load_observations(
                conn_mgr,
                region_id,
                union,
                overall_end - timedelta(days=LOAD_WINDOW_DAYS - 1),
                overall_end,
                region_end=r_anc,
            )
        for key, cached, key_anchor in to_append:
            out[key] = _append_missing_days(cached, obs, sets[key], key_anchor)
            _persist_points(conn_mgr, region_id, key, out[key][len(cached) :])
    return out


#: 进程内缓存：key → (过期 monotonic 时间, 值)。值只存**规范副本**，读出一律深拷贝。
_INDEX_MEMO: dict[tuple[Any, ...], tuple[float, Any]] = {}
_INDEX_MEMO_LOCK = threading.Lock()
_MEMO_MISS = object()


def _anchor_key(anchor: date | None) -> str | None:
    """锚定日 → 缓存 key 片段（`None` 表无数据）。"""
    return anchor.isoformat() if anchor is not None else None


def _cached_anchors(conn_mgr, region_id: int) -> tuple[date | None, date | None]:
    """分别缓存区域成交锚定日与 PLEX 锚定日，TTL 内复用。"""
    key = ("anchors", region_id)
    cached = _memo_lookup(key)
    if cached is not _MEMO_MISS:
        return cast("tuple[date | None, date | None]", cached)
    anchors = _split_anchors(conn_mgr, region_id)
    _memo_store(key, anchors)
    return anchors


def _cached_anchor(conn_mgr, region_id: int) -> date | None:
    """锚定日（`_last_day`）随指数结果一起缓存：TTL 内复用即可。"""
    region_anchor, plex_anchor = _cached_anchors(conn_mgr, region_id)
    if region_anchor is None:
        return plex_anchor
    if plex_anchor is None:
        return region_anchor
    return max(region_anchor, plex_anchor)


def _memo_lookup(key: tuple[Any, ...]) -> Any:
    """命中且未过期 → 返回深拷贝；未命中/已过期 → `_MEMO_MISS`。"""
    now = time.monotonic()
    with _INDEX_MEMO_LOCK:
        entry = _INDEX_MEMO.get(key)
        if entry is None:
            return _MEMO_MISS
        expires_at, value = entry
        if expires_at <= now:
            _INDEX_MEMO.pop(key, None)
            return _MEMO_MISS
    log.debug("大盘指数进程内缓存命中：%s", key)
    # 深拷贝：调用方（桥/测试）可能原地改返回的 list/dict，不能让它污染缓存规范值。
    return copy.deepcopy(value)


def _memo_store(key: tuple[Any, ...], value: Any) -> None:
    """写入缓存（值应视为不可变规范副本）；顺带清掉过期项，键数量有界。"""
    now = time.monotonic()
    with _INDEX_MEMO_LOCK:
        if len(_INDEX_MEMO) > 64:
            for stale in [k for k, (expires_at, _v) in _INDEX_MEMO.items() if expires_at <= now]:
                _INDEX_MEMO.pop(stale, None)
        _INDEX_MEMO[key] = (now + INDEX_MEMO_TTL_S, value)


def clear_index_memory_cache() -> None:
    """清空进程内指数缓存（`refresh_index_daily` 成功后自动调用；测试/价格刷新可显式调）。"""
    with _INDEX_MEMO_LOCK:
        _INDEX_MEMO.clear()


def refresh_index_daily(region_id: int = JITA_RID) -> int:
    """重建 `market.db.market_index_daily`（五个指数逐日点位），返回写入行数。

    成功重建后清空进程内指数缓存：物化点位已换新，旧缓存必须立即失效（不能等 TTL）。
    """
    conn_mgr = get_db()
    with conn_mgr.connect("mkt") as conn:
        conn.execute(MARKET_INDEX_DDL)

    built = _build_for(conn_mgr, region_id, INDEX_KEYS)
    rows: list[tuple[int, int, str, float, int]] = []
    for key in INDEX_KEYS:
        tid = INDEX_TYPE_IDS[key]
        for point in built[key].points:
            rows.append((tid, region_id, str(point["date"]), float(point["value"]), int(point["volume"])))

    with conn_mgr.connect("mkt") as conn:
        conn.execute("DELETE FROM market_index_daily WHERE region_id = ?", (region_id,))
        if rows:
            conn.executemany(
                "INSERT OR REPLACE INTO market_index_daily (type_id, region_id, date, price, volume) "
                "VALUES (?, ?, ?, ?, ?)",
                rows,
            )
    clear_index_memory_cache()
    return len(rows)


def rebuild_market_index_daily(region_id: int = JITA_RID) -> int:
    """公开 API：完整重建指定星域的 `market_index_daily` 物化表（委托 `refresh_index_daily`）。"""
    return refresh_index_daily(region_id=region_id)
