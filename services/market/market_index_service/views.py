"""大盘指数的卡片、折线、成员表与 dashboard 组装。"""

from __future__ import annotations

import copy
from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from typing import Any, cast

from services.infra.database_manager import get_db
from services.market.market_index_service.data_access import (
    _load_names,
    _load_observations,
    _member_sets,
    _split_anchors,
)
from services.market.market_index_service.index_math import _last_price, _price_change, _weights_at
from services.market.market_index_service.materialization import (
    _anchor_key,
    _cached_anchors,
    _memo_lookup,
    _memo_store,
    _resolve_points,
)

from .constants import (
    CHG_WINDOWS,
    INDEX_KEYS,
    INDEX_LABELS,
    INDEX_LABELS_EN,
    JITA_RID,
    LOAD_WINDOW_DAYS,
    MEMBER_SOURCES,
    REBALANCE_DAYS,
)
from .materialization import _MEMO_MISS


def _pct(value: float | None, base: float | None) -> float | None:
    """百分比涨幅；基数缺失/为 0 → `None`（不用 0 冒充）。"""
    if value is None or base is None or base <= 0:
        return None
    return (value / base - 1.0) * 100.0


def _value_before(points: Sequence[dict], days: int) -> float | None:
    """最后一个点往前 `days` 个日历天（含）之前最近一个点的点位；不够长 → `None`。"""
    if not points:
        return None
    cutoff = date.fromisoformat(str(points[-1]["date"])).toordinal() - days
    found: float | None = None
    for point in points:
        if date.fromisoformat(str(point["date"])).toordinal() <= cutoff:
            found = float(point["value"])
        else:
            break
    return found


def _cards_from_points(points_map: Mapping[str, Sequence[dict]]) -> list[dict]:
    """点位表 → 五张指数卡（`get_index_cards` / `get_dashboard` 共用这一份口径）。"""
    from services.infra.ui_text import text as t

    cards: list[dict] = []
    for key in INDEX_KEYS:
        points = points_map.get(key) or []
        card: dict = {
            "key": key,
            "label": t(INDEX_LABELS[key], INDEX_LABELS_EN.get(key, INDEX_LABELS[key])),
            "value": None,
            "chg1": None,
            "chg7": None,
            "chg30": None,
            "chg90": None,
            "chg180": None,
            "days": len(points),
            "base_date": str(points[0]["date"]) if points else None,
        }
        if len(points) >= 2:
            last = float(points[-1]["value"])
            card["value"] = last
            card["chg1"] = _pct(last, float(points[-2]["value"]))
            for name, days in CHG_WINDOWS[1:]:
                card[name] = _pct(last, _value_before(points, days))
        cards.append(card)
    return cards


def _series_from_points(
    conn_mgr,
    region_id: int,
    keys: Sequence[str],
    points_map: Mapping[str, Sequence[dict]],
    member_sets: Mapping[str, set[int]],
    obs: Mapping[int, Sequence[tuple[str, float, int]]] | None = None,
) -> list[dict]:
    """点位表 + 成分集 → 折线 + 篮子成员表（`get_index_series` / `get_dashboard` 共用）。

    成员字段与口径见 :func:`get_index_series` 的 docstring；`member_sets` 由调用方传入，
    于是成分集只算一遍。
    """
    from services.infra.ui_text import text as t

    anchors: dict[str, date] = {}
    for key in keys:
        points = points_map.get(key) or []
        if points:
            anchors[key] = date.fromisoformat(str(points[-1]["date"]))

    union: set[int] = set()
    for members in member_sets.values():
        union |= members
    if obs is None:
        loaded: dict[int, list[tuple[str, float, int]]] = {}
        if anchors and union:
            end = max(anchors.values())
            loaded = _load_observations(conn_mgr, region_id, union, end - timedelta(days=LOAD_WINDOW_DAYS - 1), end)
        obs = loaded
    names = _load_names(conn_mgr, union)

    out: list[dict] = []
    for key in keys:
        members_out: list[dict] = []
        anchor = anchors.get(key)
        weights = _weights_at(obs, member_sets[key], anchor) if anchor is not None else {}
        for tid, (weight, capped) in sorted(weights.items(), key=lambda item: -item[1][0]):
            members_out.append(_member_row(tid, weight, capped, names, obs, key, anchor))
        if MEMBER_SOURCES[key] == "fixed":
            listed = {row["typeId"] for row in members_out}
            for tid in sorted(member_sets[key] - listed):
                members_out.append(_member_row(tid, 0.0, False, names, obs, key, anchor))
        out.append(
            {
                "key": key,
                "label": t(INDEX_LABELS[key], INDEX_LABELS_EN.get(key, INDEX_LABELS[key])),
                "points": [{"date": str(p["date"]), "value": float(p["value"])} for p in (points_map.get(key) or [])],
                "members": members_out,
            }
        )
    return out


def get_index_cards(region_id: int = JITA_RID, _db=None) -> list[dict]:
    """五张指数卡：`[{key,label,value,chg1,chg7,chg30,chg90,chg180,days,base_date}]`。

    涨跌是百分比（`float`）；数据不足的窗口给 `None`（不用 0 冒充）。
    走进程内 TTL 缓存（`_db` 显式注入时不缓存，见模块 docstring「进程内缓存」）。
    """
    from services.infra.ui_text import language

    conn_mgr = _db or get_db()
    region_anchor, plex_anchor = (
        _cached_anchors(conn_mgr, region_id) if _db is None else _split_anchors(conn_mgr, region_id)
    )
    key: tuple[Any, ...] | None = None
    if _db is None:
        key = ("cards", region_id, _anchor_key(region_anchor), _anchor_key(plex_anchor), language())
        cached = _memo_lookup(key)
        if cached is not _MEMO_MISS:
            return cast("list[dict[Any, Any]]", cached)
    result = _cards_from_points(
        _resolve_points(
            conn_mgr,
            region_id,
            INDEX_KEYS,
            region_anchor=region_anchor,
            plex_anchor=plex_anchor,
        )
    )
    if key is not None:
        _memo_store(key, result)
        return copy.deepcopy(result)
    return result


def get_index_series(keys: Sequence[str] | None = None, region_id: int = JITA_RID, _db=None) -> list[dict]:
    """指数折线 + 篮子成员表：`[{key,label,points:[{date,value}],members:[...]}]`。

    成员字段：`{typeId,name,weight,capped,price,chg30,source}`；`weight` 是该指数**最后一个指数日**
    的近 30 天成交额权重（准入 + 25% 上限后归一化），`price` = 该成员在同一锚定日（含）之前最近一次
    成交均价（当日没成交则取此前最近一次；完全没有 → `None`）。固定篮子（MPI/PLEX）恒列出全部固定成员
    （不满足准入的权重 0），其余篮子只列当日有正权重的成员。未知 key 直接忽略。
    走进程内 TTL 缓存（`_db` 显式注入时不缓存，见模块 docstring「进程内缓存」）。
    """
    from services.infra.ui_text import language

    conn_mgr = _db or get_db()
    wanted = [key for key in (keys if keys is not None else INDEX_KEYS) if key in INDEX_LABELS]
    if not wanted:
        return []
    region_anchor, plex_anchor = (
        _cached_anchors(conn_mgr, region_id) if _db is None else _split_anchors(conn_mgr, region_id)
    )
    overall_end = max((d for d in (region_anchor, plex_anchor) if d is not None), default=None)
    key: tuple[Any, ...] | None = None
    if _db is None:
        key = (
            "series",
            region_id,
            tuple(wanted),
            _anchor_key(region_anchor),
            _anchor_key(plex_anchor),
            language(),
        )
        cached = _memo_lookup(key)
        if cached is not _MEMO_MISS:
            return cast("list[dict[Any, Any]]", cached)
    member_sets = _member_sets(conn_mgr, wanted)
    union: set[int] = set()
    for members in member_sets.values():
        union |= members
    obs: Mapping[int, Sequence[tuple[str, float, int]]] | None = None
    if overall_end is not None and union:
        obs = _load_observations(
            conn_mgr,
            region_id,
            union,
            overall_end - timedelta(days=LOAD_WINDOW_DAYS - 1),
            overall_end,
            region_end=region_anchor,
        )
    points_map = _resolve_points(
        conn_mgr,
        region_id,
        wanted,
        overall_end,
        member_sets,
        obs,
        region_anchor=region_anchor,
        plex_anchor=plex_anchor,
    )
    result = _series_from_points(conn_mgr, region_id, wanted, points_map, member_sets, obs)
    if key is not None:
        _memo_store(key, result)
        return copy.deepcopy(result)
    return result


def get_dashboard(region_id: int = JITA_RID, _db=None) -> dict:
    """卡片 + 序列**一次算完** → `{"cards": [...], "series": [...]}`。

    形状与值同分别调 :func:`get_index_cards` / :func:`get_index_series` **逐字段一致**，
    区别只在「只算一遍」：成分集（官方 MER 篮子）、观测装载、逐日累乘都只跑一次，
    两个返回值从同一份中间结果派生。大盘页原先分别调那两个函数 —— 同一套计算整跑两遍
    （真实库实测合计约 13s，虽在后台线程不卡 UI，但没必要）。
    结果进进程内 TTL 缓存（切页/重开大盘命中 ~ms；`refresh_index_daily` 成功后清空）。
    """
    from services.infra.ui_text import language

    conn_mgr = _db or get_db()
    region_anchor, plex_anchor = (
        _cached_anchors(conn_mgr, region_id) if _db is None else _split_anchors(conn_mgr, region_id)
    )
    overall_end = max((d for d in (region_anchor, plex_anchor) if d is not None), default=None)
    key: tuple[Any, ...] | None = None
    if _db is None:
        key = (
            "dashboard",
            region_id,
            _anchor_key(region_anchor),
            _anchor_key(plex_anchor),
            language(),
        )
        cached = _memo_lookup(key)
        if cached is not _MEMO_MISS:
            return cast("dict[Any, Any]", cached)
    member_sets = _member_sets(conn_mgr, INDEX_KEYS)
    union: set[int] = set()
    for members in member_sets.values():
        union |= members
    obs: Mapping[int, Sequence[tuple[str, float, int]]] | None = None
    if overall_end is not None and union:
        obs = _load_observations(
            conn_mgr,
            region_id,
            union,
            overall_end - timedelta(days=LOAD_WINDOW_DAYS - 1),
            overall_end,
            region_end=region_anchor,
        )
    points_map = _resolve_points(
        conn_mgr,
        region_id,
        INDEX_KEYS,
        overall_end,
        member_sets,
        obs,
        region_anchor=region_anchor,
        plex_anchor=plex_anchor,
    )
    result = {
        "cards": _cards_from_points(points_map),
        "series": _series_from_points(conn_mgr, region_id, INDEX_KEYS, points_map, member_sets, obs),
    }
    if key is not None:
        _memo_store(key, result)
        return copy.deepcopy(result)
    return result


def _member_row(
    tid: int,
    weight: float,
    capped: bool,
    names: Mapping[int, str],
    obs: Mapping[int, Sequence[tuple[str, float, int]]],
    key: str,
    anchor: date | None,
) -> dict:
    rows = obs.get(tid) or []
    return {
        "typeId": tid,
        "name": names.get(tid, f"#{tid}"),
        "weight": weight,
        "capped": capped,
        "price": _last_price(rows, anchor),
        "chg30": _price_change(rows, REBALANCE_DAYS),
        "source": MEMBER_SOURCES[key],
    }
