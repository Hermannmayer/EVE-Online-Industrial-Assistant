"""BOM 传导链 —— 从某个产物逐级下钻：用量、成本占比、30/90/180 天涨跌、「未跟涨度」。

完整说明见 docs/dev/module-notes.md 的 services/market_chain_service.py 一节。
"""

from __future__ import annotations

import math
import threading
import time
from collections import OrderedDict
from collections.abc import Iterator
from datetime import date, timedelta
from typing import Any

from core.logger import log
from services.bom_expander import expand_bom
from services.database_manager import get_db
from services.name_resolver import resolve_item_names_batch

#: 吉他（The Forge）—— 与 `services.price_history.REGION_ID` 同值
JITA_RID = 10000002

#: 每行给出的涨幅窗口（天）
CHG_WINDOWS = (30, 90, 180)

#: `IN (...)` 分批上限（SQLite 变量上限的保守取值，与 blueprint_repository 同口径）
_SQL_PARAM_CHUNK = 900

#: 价格序列的一个点：(日期, 价格, 加权权重)
_Point = tuple[str, float, float]


def _table_exists(conn, name: str, schema: str = "main") -> bool:
    """检查指定 schema 里有没有这张表（`connect("mkt", ...)` 主库是 `main`，`connect("ref", "mkt", ...)` 时才传 `schema="mkt"`）。"""
    try:
        return (
            conn.execute(
                f"SELECT 1 FROM {schema}.sqlite_master WHERE type='table' AND name=?",
                (name,),
            ).fetchone()
            is not None
        )
    except Exception:
        return False


def _chunks(ids: list[int]) -> Iterator[list[int]]:
    for start in range(0, len(ids), _SQL_PARAM_CHUNK):
        yield ids[start : start + _SQL_PARAM_CHUNK]


def _fetch_series(
    conn,
    ids: list[int],
    region_id: int,
    lookback_start: str,
    schema: str = "main",
) -> dict[int, tuple[str, list[_Point]]]:
    """`{type_id: (source, [(date, price, weight)])}` —— 成交均价优先，挂单价兜底。

    `weight` 是窗口加权用的权重：成交均价用成交量；挂单价没有成交量，权重固定 0（= 算术平均）。
    """
    prefix = "" if schema == "main" else f"{schema}."
    out: dict[int, tuple[str, list[_Point]]] = {}
    if _table_exists(conn, "price_history", schema=schema):
        history: dict[int, list[_Point]] = {}
        for chunk in _chunks(ids):
            ph = ",".join("?" * len(chunk))
            for tid, day, avg, vol in conn.execute(
                f"SELECT type_id, date, average, volume FROM {prefix}price_history "
                f"WHERE region_id = ? AND type_id IN ({ph}) AND date >= ? ORDER BY type_id, date",
                (region_id, *chunk, lookback_start),
            ).fetchall():
                history.setdefault(int(tid), []).append((str(day), float(avg), float(vol or 0)))
        out.update({tid: ("history", rows) for tid, rows in history.items()})

    missing = [tid for tid in ids if tid not in out]
    if missing and _table_exists(conn, "market_volume_snapshots", schema=schema):
        snapshots: dict[int, list[_Point]] = {}
        for chunk in _chunks(missing):
            ph = ",".join("?" * len(chunk))
            for tid, day, sell in conn.execute(
                f"SELECT type_id, date, sell_price FROM {prefix}market_volume_snapshots "
                f"WHERE region_id = ? AND type_id IN ({ph}) AND date >= ? AND sell_price > 0 "
                f"ORDER BY type_id, date",
                (region_id, *chunk, lookback_start),
            ).fetchall():
                snapshots.setdefault(int(tid), []).append((str(day), float(sell), 0.0))
        out.update({tid: ("snapshot", rows) for tid, rows in snapshots.items()})
    return out


def _window_price(points: list[_Point], start: str, end: str) -> float | None:
    """窗口均价：有权重就加权，权重全 0（挂单价）就算术平均，窗口内无记录给 None。"""
    selected = [(price, weight) for day, price, weight in points if start <= day <= end]
    if not selected:
        return None
    total_weight = sum(weight for _, weight in selected)
    if total_weight > 0:
        return sum(price * weight for price, weight in selected) / total_weight
    return sum(price for price, _ in selected) / len(selected)


def _change_pct(points: list[_Point], window: int, today: date) -> float | None:
    """近 `window` 天均价 vs 前一个等长窗口均价的涨幅（%）；缺任一窗口给 None。"""
    recent = _window_price(points, (today - timedelta(days=window - 1)).isoformat(), today.isoformat())
    base = _window_price(
        points,
        (today - timedelta(days=2 * window - 1)).isoformat(),
        (today - timedelta(days=window)).isoformat(),
    )
    if recent is None or base is None or base <= 0:
        return None
    return round((recent / base - 1.0) * 100.0, 2)


def get_transmission_chain(
    type_id: int,
    depth: int = 2,
    region_id: int = JITA_RID,
    _db=None,
) -> list[dict]:
    """把 `type_id` 的 BOM 逐级展开成传导链。

    返回 `[{level, parent_type_id, typeId, name, qty, price, cost_share, chg30, chg90,
    chg180, not_caught_up, source, occurs}]`，`level` 从 1（直接材料）开始，只到 `depth` 层：

    - `qty`：该材料在**父项**制造蓝图里的原始用量（`activity='manufacturing'`，取不到退回
      `'reaction'`）；查不到给 `None`（**不是** `expand_bom` 那把已含 ME 损耗的用量）
    - `cost_share`：`qty × 材料价 ÷ 父项材料成本合计`（同级子项之和为 1）；父项任何一个
      子项缺价、或父项成本为 0 → `None`
    - `not_caught_up`：父项 30 天涨幅 − Σ(子项 `cost_share` × 子项 30 天涨幅)；算不出给 `None`

    说明：BOM 展开由 `expand_bom` 完成（它自己从容器取 ref/mkt/bp 库与定价服务），
    `_db` 只影响本模块自己的 SQL —— 测试里要同时 patch `services.bom_expander._default_db`。
    """
    levels = max(1, int(depth))
    root_id = int(type_id)
    tree = expand_bom(root_id, quantity=1, bp_me=0, max_depth=levels)["tree"]
    if tree is None:
        return []

    # 全部父子边（含 depth+1 层：第 depth 层节点的 cost_share 要用到它们的孩子价）
    edges: list[tuple[int, int, int]] = []

    def _walk(node) -> None:
        for child in node.children:
            edges.append((node.type_id, child.type_id, child.depth))
            _walk(child)

    _walk(tree)
    visible = [edge for edge in edges if 1 <= edge[2] <= levels]
    if not visible:
        return []

    today = date.today()
    lookback_start = (today - timedelta(days=2 * max(CHG_WINDOWS) - 1)).isoformat()
    involved = sorted({root_id} | {child for _, child, _ in edges} | {parent for parent, _, _ in edges})

    conn_mgr = _db or get_db()
    with conn_mgr.connect("ref", "mkt", "bp") as conn:
        # 1) 原始用量：manufacturing 优先，取不到（没有该活动的材料行）退回 reaction。
        #    蓝图查找必须走 `blueprint_reader.get_blueprint_products`（`bom_expander` 那条
        #    展开链也走它）：同一个产物可能挂多张蓝图（实测制造 4 个、反应 1 个），
        #    两边查不同的蓝图就会拿到与展开树不一致的用量；而且 SDE 里有两张 CCP **测试蓝图**
        #    （碳化钨 16672 同时挂 45732「Test Reaction Blueprint」20/轮 与 46207 真实配方
        #    10000/轮），手写 `... LIMIT 1` 无排序会命中测试蓝图。
        from services.blueprint_reader import get_blueprint_products

        qty: dict[tuple[int, int], float] = {}
        for parent_id in {parent for parent, _, _ in edges}:
            for activity in ("manufacturing", "reaction"):
                bp_row = get_blueprint_products(conn, parent_id, activity)
                if not bp_row:
                    continue
                materials = conn.execute(
                    "SELECT material_type_id, quantity FROM bp.blueprint_materials "
                    "WHERE blueprint_type_id = ? AND activity = ?",
                    (int(bp_row[0]), activity),
                ).fetchall()
                if materials:
                    for mat_id, quantity in materials:
                        qty[(parent_id, int(mat_id))] = float(quantity)
                    break

        # 2) 价格来源与 30/90/180 天涨幅
        series = _fetch_series(conn, involved, region_id, lookback_start, schema="mkt")
        price: dict[int, float | None] = {}
        source: dict[int, str | None] = {}
        change: dict[int, dict[int, float | None]] = {}
        for tid in involved:
            entry = series.get(tid)
            if not entry:
                price[tid], source[tid] = None, None
                change[tid] = dict.fromkeys(CHG_WINDOWS)
                continue
            src, points = entry
            source[tid] = src
            price[tid] = round(points[-1][1], 2)
            change[tid] = {window: _change_pct(points, window, today) for window in CHG_WINDOWS}

        # 3) 每个父项的「子项成本占比」与「未跟涨度」
        children: dict[int, list[tuple[int, float | None]]] = {}
        for parent_id, child_id, _level in edges:
            children.setdefault(parent_id, []).append((child_id, qty.get((parent_id, child_id))))

        shares_of: dict[int, dict[int, float] | None] = {}
        for parent_id, kids in children.items():
            known: list[tuple[int, float, float]] = []
            for child, quantity in kids:
                unit = price.get(child)
                if quantity is None or unit is None:
                    break  # 有一个子项缺价 → 父项成本算不全 → 整组 cost_share 都给 None
                known.append((child, quantity, unit))
            if not known or len(known) != len(kids):
                shares_of[parent_id] = None
                continue
            cost = sum(quantity * unit for _, quantity, unit in known)
            shares_of[parent_id] = (
                {child: quantity * unit / cost for child, quantity, unit in known} if cost > 0 else None
            )

        residual_of: dict[int, float | None] = {}
        for parent_id, kids in children.items():
            shares = shares_of[parent_id]
            parent_chg = change.get(parent_id, {}).get(30)
            child_changes = {child: change.get(child, {}).get(30) for child, _ in kids}
            if shares is None or parent_chg is None or any(value is None for value in child_changes.values()):
                residual_of[parent_id] = None
                continue
            weighted = sum(shares[child] * value for child, value in child_changes.items() if value is not None)
            residual_of[parent_id] = round(parent_chg - weighted, 2)

        # 4) 按 typeId 合并 DAG 重复，`occurs` 记总出现次数
        rows: dict[int, dict] = {}
        occurs: dict[int, int] = {}
        for parent_id, child_id, level in visible:
            occurs[child_id] = occurs.get(child_id, 0) + 1
            previous = rows.get(child_id)
            if previous is not None and (previous["level"], previous["parent_type_id"]) <= (level, parent_id):
                continue  # 已有更浅/更靠前的出现，保留它
            shares = shares_of.get(parent_id)
            rows[child_id] = {
                "level": level,
                "parent_type_id": parent_id,
                "typeId": child_id,
                "name": "",
                "qty": qty.get((parent_id, child_id)),
                "price": price.get(child_id),
                "cost_share": round(shares[child_id], 4) if shares else None,
                "chg30": change.get(child_id, {}).get(30),
                "chg90": change.get(child_id, {}).get(90),
                "chg180": change.get(child_id, {}).get(180),
                "not_caught_up": residual_of.get(parent_id),
                "source": source.get(child_id),
            }

        # 展示顺序：先按 level，再按该 typeId **第一次**出现的位置（DAG 重复时不能取后面的位置，
        # 否则被合并的那一行会被挪到别的支路后面 —— 这里踩过：300 取到第 4 条边的下标，
        # 于是排到了 400 后面）
        rank: dict[int, int] = {}
        for index, (_, child_id, _) in enumerate(visible):
            rank.setdefault(child_id, index)
        out = sorted(rows.values(), key=lambda row: (row["level"], rank[row["typeId"]]))
        for row in out:
            row["occurs"] = occurs[row["typeId"]]
        names = resolve_item_names_batch(conn, [row["typeId"] for row in out])
        for row in out:
            row["name"] = names.get(row["typeId"], str(row["typeId"]))
        return out


# ════════════════════════════════════════════════════════════════
#  Market Pulse：动态产业链、宏观晴雨表、受影响计划告警
# ════════════════════════════════════════════════════════════════

#: market.db 可重建缓存表（不进 schema_migrations.py）
MARKET_CHAIN_DAILY_DDL = """
CREATE TABLE IF NOT EXISTS market_chain_daily (
    chain_key TEXT NOT NULL,
    region_id INTEGER NOT NULL,
    date TEXT NOT NULL,
    product_idx REAL,
    cost_idx REAL,
    turnover_isk REAL,
    member_count INTEGER,
    PRIMARY KEY (chain_key, region_id, date)
)
"""

MARKET_CHAIN_MEMBERS_DDL = """
CREATE TABLE IF NOT EXISTS market_chain_members (
    chain_key TEXT NOT NULL,
    region_id INTEGER NOT NULL,
    type_id INTEGER NOT NULL,
    role TEXT NOT NULL,
    chg_7d REAL,
    daily_isk REAL,
    contribution REAL,
    updated_at TEXT,
    PRIMARY KEY (chain_key, region_id, type_id, role)
)
"""

#: 5 条动态产业链定义
_CHAIN_DEFS: tuple[dict[str, str], ...] = (
    {
        "key": "t1_ships",
        "name": "T1 常规舰船链",
        "subtitle": "常规 T1 帝国舰船（不含旗舰/特殊/势力）· 30日成交额 Top 15",
    },
    {
        "key": "t2_ships_gear",
        "name": "T2 舰船与装备链",
        "subtitle": "T2 舰船与核心装备（不含特殊/T3）· 30日成交额 Top 15",
    },
    {
        "key": "faction_ships_gear",
        "name": "势力舰船与装备链",
        "subtitle": "海军/海盗/三神裔/EDENCOM/死亡无畏 · 30日成交额 Top 15",
    },
    {
        "key": "capital_ships",
        "name": "旗舰级舰船链",
        "subtitle": "泰坦/无畏/航母/超航/力辅/货舰/工业指挥 · 30日成交额 Top 15",
    },
    {
        "key": "special_ships",
        "name": "特殊舰船链",
        "subtitle": "实践/元帅/SoCT/AT 等特殊限定舰船 · 30日成交额 Top 15",
    },
)

#: 旗舰级舰船 group_id（含工业指挥舰 941：逆戟鲸/海豚/弓头鲸，货舰/跳货 513/902）
_CAPITAL_SHIP_GROUP_IDS: tuple[int, ...] = (30, 485, 513, 547, 659, 883, 902, 941, 1538, 4594)

#: T1 常规帝国舰船允许的 group_id（排除太空舱 29、穿梭机 31、轻型护卫 237、考察原型 1022、公民船 2001）
_T1_REGULAR_SHIP_GROUP_IDS: tuple[int, ...] = (25, 26, 27, 28, 419, 420, 463, 1201)

#: T2 舰船 group_id（排除 T3 战略巡洋 963 与战术驱逐 1305）
_T2_SHIP_GROUP_IDS: tuple[int, ...] = (
    324,
    358,
    380,
    540,
    541,
    543,
    830,
    831,
    832,
    833,
    834,
    893,
    894,
    898,
    900,
    906,
    1202,
    1283,
    1527,
    1534,
)

#: 特殊舰船 market_group_id（实践级/元帅级/巨蟒级/帝国型/政府型/部族型/AT 限定/奢华游艇等）
_SPECIAL_SHIP_MARKET_GROUP_IDS: tuple[int, ...] = (
    1614,
    1618,
    1619,
    1620,
    1621,
    1623,
    1624,
    1631,
    1698,
    1699,
    1837,
    1838,
    1932,
    2702,
)

#: 势力舰船 market_group_id（海军/舰队/海盗/死亡无畏/三神裔/EDENCOM/新势力船体）
_FACTION_SHIP_MARKET_GROUP_IDS: tuple[int, ...] = (
    1365,
    1366,
    1370,
    1371,
    1379,
    1380,
    1390,
    1392,
    1704,
    2426,
    2428,
    2430,
    2523,
    2525,
    2526,
    3481,
    3483,
    3531,
    3534,
    3536,
    3537,
    3538,
    3577,
    3578,
    3580,
)

#: 势力舰船与势力装备名称特征词（中英文）
_FACTION_NAME_MARKERS: tuple[str, ...] = (
    "海军型",
    "舰队型",
    "共和国舰队",
    "加达里海军",
    "联邦海军",
    "帝国海军",
    "姐妹会",
    "古斯塔斯",
    "天蛇",
    "天使",
    "血袭者",
    "萨沙",
    "莫德团",
    "元帅级",
    "响尾蛇级",
    "毒蜥级",
    "吉拉级",
    "马克瑞级",
    "巴戈龙级",
    "噩梦级",
    "巴盖斯级",
    "奥苏斯级",
    "加姆级",
    "阿斯特罗级",
    "斯特修斯级",
    "涅斯托级",
    "Navy Issue",
    "Fleet Issue",
    "Sisters",
    "Dread Guristas",
    "Shadow Serpentis",
    "Domination",
    "Dark Blood",
    "True Sansha",
)

#: 宏观晴雨表锚点物品
PLEX_TYPE_ID = 44992
PLEX_REGION_ID = 19000001
SKILL_EXTRACTOR_TYPE_ID = 40519
SKILL_INJECTOR_TYPE_ID = 40520
SMALL_INJECTOR_TYPE_ID = 45635
ALPHA_INJECTOR_TYPE_ID = 46375

#: 单成分权重上限（25%）
_MEMBER_WEIGHT_CAP = 0.25


def _item_columns(conn) -> set[str]:
    try:
        rows = conn.execute("PRAGMA ref.table_info(item)").fetchall()
        return {str(r[1]) for r in rows}
    except Exception:
        return set()


def _table_exists_in(conn, schema: str, name: str) -> bool:
    try:
        return (
            conn.execute(
                f"SELECT 1 FROM {schema}.sqlite_master WHERE type='table' AND name=?",
                (name,),
            ).fetchone()
            is not None
        )
    except Exception:
        return False


def _latest_history_date(conn, region_id: int, schema: str = "main") -> date | None:
    if not _table_exists(conn, "price_history", schema=schema):
        return None
    prefix = "" if schema == "main" else f"{schema}."
    row = conn.execute(f"SELECT MAX(date) FROM {prefix}price_history WHERE region_id = ?", (region_id,)).fetchone()
    if not row or not row[0]:
        return None
    try:
        return date.fromisoformat(str(row[0])[:10])
    except ValueError:
        return None


def _daily_chg_series(product_series: list[float | None]) -> list[float]:
    """根据指数序列计算日涨跌幅（%），首日或缺失/零基值为 0.0。"""
    out: list[float] = []
    prev: float | None = None
    for val in product_series:
        if prev is None or val is None or prev <= 0:
            out.append(0.0)
        else:
            out.append(round((val / prev - 1.0) * 100.0, 2))
        if val is not None and val > 0:
            prev = val
    return out


def _build_candles(rows: list[tuple[Any, ...]]) -> list[dict[str, Any]]:
    """把 `(date, average, highest, lowest, volume, order_count)` 升序行转为股票级 K 线列表。"""
    candles: list[dict[str, Any]] = []
    prev_close: float | None = None
    for r in rows:
        day_s = str(r[0])[:10]
        close = float(r[1] or 0.0)
        if close <= 0:
            continue
        open_p = prev_close if (prev_close is not None and prev_close > 0) else close
        high_raw = float(r[2] or close)
        high = max(high_raw, open_p, close)
        low_raw = float(r[3] or 0.0)
        low = min(low_raw, open_p, close) if low_raw > 0 else min(open_p, close)
        vol = float(r[4] or 0.0)
        turnover = round(close * vol, 2)
        chg_pct = round((close / open_p - 1.0) * 100.0, 2) if open_p > 0 else 0.0
        candles.append(
            {
                "date": day_s,
                "open": round(open_p, 2),
                "close": round(close, 2),
                "high": round(high, 2),
                "low": round(low, 2),
                "volume": vol,
                "turnover": turnover,
                "chg_pct": chg_pct,
            }
        )
        prev_close = close
    return candles


def _load_turnover_rows(conn, region_id: int, anchor_date: date) -> list[tuple[int, float]]:
    """一次查询近 30 天成交额排行（供多条产业链共享）。"""
    if not _table_exists(conn, "price_history"):
        return []
    start_30 = (anchor_date - timedelta(days=29)).isoformat()
    end_30 = anchor_date.isoformat()
    return [
        (int(tid), float(turn or 0.0))
        for tid, turn in conn.execute(
            """SELECT type_id, SUM(volume * average) AS turnover
               FROM price_history
               WHERE region_id = ? AND date BETWEEN ? AND ? AND average > 0 AND volume > 0
               GROUP BY type_id
               ORDER BY turnover DESC""",
            (region_id, start_30, end_30),
        ).fetchall()
    ]


_ELIGIBLE_CACHE_LOCK = threading.Lock()
_ELIGIBLE_CACHE: dict[tuple[int, str], dict[str, set[int]]] = {}


def _eligible_cache_key(conn) -> tuple[int, str] | None:
    """生成 (cache_generation, ref_db_path) 缓存键；内存/临时库无法取路径时返回 None（不缓存）。"""
    try:
        gen = 0
        try:
            from services.data_sync_service import get_cache_generation

            gen = int(get_cache_generation())
        except Exception:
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
            for (pid,) in conn.execute(
                "SELECT product_type_id FROM bp.blueprint_products WHERE activity = 'invention'"
            ).fetchall():
                if pid is not None:
                    invention_products.add(int(pid))
        except Exception:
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
    rows = conn.execute(f"SELECT {', '.join(select_cols)} FROM ref.item WHERE category_id IN (6, 7)").fetchall()

    cap_groups = set(_CAPITAL_SHIP_GROUP_IDS)
    t1_groups = set(_T1_REGULAR_SHIP_GROUP_IDS)
    t2_groups = set(_T2_SHIP_GROUP_IDS)
    special_mgroups = set(_SPECIAL_SHIP_MARKET_GROUP_IDS)
    faction_mgroups = set(_FACTION_SHIP_MARKET_GROUP_IDS)
    faction_markers_lower = tuple(m.lower() for m in _FACTION_NAME_MARKERS)

    buckets: dict[str, set[int]] = {
        "t1_ships": set(),
        "t2_ships_gear": set(),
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

        if cat_i == 6 and mgrp_i in special_mgroups:
            buckets["special_ships"].add(tid_i)
            continue

        if cat_i == 6 and grp_i in cap_groups:
            buckets["capital_ships"].add(tid_i)
            continue

        if cat_i == 6 and mgrp_i in faction_mgroups:
            buckets["faction_ships_gear"].add(tid_i)
            continue

        en_lower = en_s.lower()
        is_faction_marker = meta_i == 4 or any(
            (m in zh_s) or (m_low in en_lower)
            for m, m_low in zip(_FACTION_NAME_MARKERS, faction_markers_lower, strict=True)
        )
        if is_faction_marker:
            buckets["faction_ships_gear"].add(tid_i)
            continue

        if cat_i == 6 and grp_i in (963, 1305):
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


def _cap_weights(raw_weights: dict[int, float], cap: float = _MEMBER_WEIGHT_CAP) -> dict[int, float]:
    """将权重归一化并施加单成分上限（如 25%）。"""
    total = sum(v for v in raw_weights.values() if v > 0)
    if total <= 0:
        return {}
    weights = {k: v / total for k, v in raw_weights.items() if v > 0}
    if len(weights) * cap < 1.0 - 1e-9:
        # 成分数不足以同时满足上限与和为 1（例如 ≤3 个成分）时直接均权或保持归一化
        return weights
    for _ in range(10):
        capped_keys = [k for k, w in weights.items() if w > cap]
        if not capped_keys:
            break
        free_keys = [k for k in weights if k not in capped_keys]
        if not free_keys:
            break
        excess = sum(weights[k] - cap for k in capped_keys)
        for k in capped_keys:
            weights[k] = cap
        free_sum = sum(weights[k] for k in free_keys)
        if free_sum <= 0:
            break
        for k in free_keys:
            weights[k] += excess * (weights[k] / free_sum)
    s = sum(weights.values())
    return {k: v / s for k, v in weights.items()} if s > 0 else {}


def _pct_change_from_series(date_price: dict[str, float], anchor: date, window_days: int) -> float | None:
    if not date_price:
        return None
    end_s = anchor.isoformat()
    start_s = (anchor - timedelta(days=window_days - 1)).isoformat()
    base_start_s = (anchor - timedelta(days=2 * window_days - 1)).isoformat()
    base_end_s = (anchor - timedelta(days=window_days)).isoformat()
    recent = [p for d, p in date_price.items() if start_s <= d <= end_s and p > 0]
    base = [p for d, p in date_price.items() if base_start_s <= d <= base_end_s and p > 0]
    if recent and base:
        b_avg = sum(base) / len(base)
        if b_avg > 0:
            return round((sum(recent) / len(recent) / b_avg - 1.0) * 100.0, 2)
    # 兜底：窗口点不足时取区间首尾
    in_win = sorted((d, p) for d, p in date_price.items() if start_s <= d <= end_s and p > 0)
    if len(in_win) >= 2 and in_win[0][1] > 0:
        return round((in_win[-1][1] / in_win[0][1] - 1.0) * 100.0, 2)
    return None


def _resolve_names_ref(conn_mgr, tids: list[int]) -> dict[int, str]:
    """用 ref 为主库的连接解析物品名，避免在 `connect('mkt', 'ref')` 下报 `no such table: item`。"""
    if not tids:
        return {}
    try:
        with conn_mgr.connect("ref") as rconn:
            return resolve_item_names_batch(rconn, tids)
    except Exception:
        return {}


def _batch_blueprint_products(
    conn,
    product_ids: list[int],
    activity: str = "manufacturing",
) -> dict[int, tuple[int, int]]:
    """批量预加载 `product_type_id -> (blueprint_type_id, output_qty)`（优先非测试蓝图、确定性排序）。"""
    unique_pids = sorted({int(pid) for pid in product_ids if int(pid) > 0})
    if not unique_pids or not _table_exists_in(conn, "bp", "blueprint_products"):
        return {}
    has_item = _table_exists_in(conn, "ref", "item")
    best: dict[int, tuple[int, int, int]] = {}  # pid -> (is_test, bp_tid, out_qty)
    for chunk in _chunks(unique_pids):
        ph = ",".join("?" * len(chunk))
        if has_item:
            sql = f"""SELECT bp.product_type_id, bp.blueprint_type_id, bp.quantity,
                             CASE WHEN COALESCE(i.en_name, '') LIKE 'Test %'
                                       OR COALESCE(i.zh_name, '') LIKE '%测试%'
                                  THEN 1 ELSE 0 END AS is_test
                      FROM bp.blueprint_products bp
                      LEFT JOIN ref.item i ON i.type_id = bp.blueprint_type_id
                      WHERE bp.activity = ? AND bp.product_type_id IN ({ph})"""
        else:
            sql = f"""SELECT bp.product_type_id, bp.blueprint_type_id, bp.quantity, 0 AS is_test
                      FROM bp.blueprint_products bp
                      WHERE bp.activity = ? AND bp.product_type_id IN ({ph})"""
        try:
            rows = conn.execute(sql, (activity, *chunk)).fetchall()
        except Exception:
            rows = []
        for pid_raw, bp_raw, qty_raw, is_test_raw in rows:
            if pid_raw is None or bp_raw is None:
                continue
            pid_i = int(pid_raw)
            cand = (int(is_test_raw or 0), int(bp_raw), max(1, int(qty_raw or 1)))
            prev = best.get(pid_i)
            if prev is None or (cand[0], cand[1]) < (prev[0], prev[1]):
                best[pid_i] = cand
    return {pid: (bp_tid, out_qty) for pid, (_is_test, bp_tid, out_qty) in best.items()}


def _batch_manufacturing_margins(
    conn,
    product_ids: list[int],
    region_id: int,
    sell_prices: dict[int, float | None],
    *,
    me_factor: float = 0.9,
    tax_rate: float | None = None,
) -> dict[int, tuple[float | None, float | None]]:
    """批量估算产品制造单件成本（ME 10 = 0.9）与销售毛利率（%）。

    缺少蓝图、材料或任一材料卖价时，对应项返回 `(None, None)`。
    """
    unique_pids = sorted({int(pid) for pid in product_ids if int(pid) > 0})
    if not unique_pids:
        return {}
    if not (
        _table_exists_in(conn, "bp", "blueprint_products")
        and _table_exists_in(conn, "bp", "blueprint_materials")
        and _table_exists(conn, "market_prices")
    ):
        return {}

    from core.eve_formulas import SALES_TAX_BASE

    eff_tax = (float(SALES_TAX_BASE) / 100.0) if tax_rate is None else max(0.0, float(tax_rate))

    pid_to_bp = _batch_blueprint_products(conn, unique_pids, "manufacturing")

    if not pid_to_bp:
        return {}

    bp_ids = sorted({bp_tid for bp_tid, _ in pid_to_bp.values()})
    bp_mats: dict[int, list[tuple[int, float]]] = {}
    mat_ids: set[int] = set()
    for chunk in _chunks(bp_ids):
        ph = ",".join("?" * len(chunk))
        for bp_tid, mat_tid, mqty in conn.execute(
            f"""SELECT blueprint_type_id, material_type_id, quantity
                FROM bp.blueprint_materials
                WHERE activity = 'manufacturing' AND blueprint_type_id IN ({ph})""",
            chunk,
        ).fetchall():
            if bp_tid is None or mat_tid is None:
                continue
            mid = int(mat_tid)
            qty_f = float(mqty or 0.0)
            if qty_f > 0:
                bp_mats.setdefault(int(bp_tid), []).append((mid, qty_f))
                mat_ids.add(mid)

    if not mat_ids:
        return {}

    mat_sell: dict[int, float] = {}
    for chunk in _chunks(sorted(mat_ids)):
        ph = ",".join("?" * len(chunk))
        for tid_raw, sell_raw in conn.execute(
            f"SELECT type_id, sell_price FROM market_prices WHERE region_id = ? AND type_id IN ({ph})",
            (region_id, *chunk),
        ).fetchall():
            sf = float(sell_raw or 0.0)
            if sf > 0:
                mat_sell[int(tid_raw)] = sf

    out: dict[int, tuple[float | None, float | None]] = {}
    for pid, (bp_tid, out_qty) in pid_to_bp.items():
        mats = bp_mats.get(bp_tid)
        if not mats:
            out[pid] = (None, None)
            continue
        total_cost = 0.0
        missing = False
        for mid, qty_f in mats:
            mp = mat_sell.get(mid)
            if mp is None or mp <= 0:
                missing = True
                break
            total_cost += qty_f * me_factor * mp
        if missing or total_cost <= 0:
            out[pid] = (None, None)
            continue
        unit_cost = round(total_cost / out_qty, 2)
        sp = sell_prices.get(pid)
        margin: float | None = None
        if sp is not None and sp > 0:
            margin = round((sp * (1.0 - eff_tax) - unit_cost) / sp * 100.0, 2)
        out[pid] = (unit_cost, margin)
    return out


def _build_components(
    conn,
    raw_members: list[tuple[int, str, float]],
    region_id: int,
    anchor_date: date,
    *,
    limit: int = 20,
    conn_mgr=None,
) -> list[dict[str, Any]]:
    """构造股票板块式成分股表格行：`{type_id, name, role, price, chg_1d, chg_7d, chg_30d, daily_isk, vol_ratio, build_cost, margin_pct}`。"""
    if not raw_members:
        return []
    sliced = raw_members[: max(0, int(limit))]
    tids = sorted({int(tid) for tid, _, _ in sliced})
    start_60 = (anchor_date - timedelta(days=59)).isoformat()
    end_s = anchor_date.isoformat()

    hist_p: dict[int, list[tuple[str, float, float]]] = {}
    if _table_exists(conn, "price_history"):
        for chunk in _chunks(tids):
            ph = ",".join("?" * len(chunk))
            for tid, day, avg, vol in conn.execute(
                f"""SELECT type_id, date, average, volume FROM price_history
                    WHERE region_id = ? AND type_id IN ({ph}) AND date BETWEEN ? AND ? AND average > 0
                    ORDER BY type_id, date""",
                (region_id, *chunk, start_60, end_s),
            ).fetchall():
                hist_p.setdefault(int(tid), []).append((str(day)[:10], float(avg or 0.0), float(vol or 0.0)))

    prod_ids = [int(tid) for tid, role, _ in sliced if str(role) == "product"]
    mp_sell: dict[int, float | None] = {}
    if prod_ids and _table_exists(conn, "market_prices"):
        for chunk in _chunks(sorted(set(prod_ids))):
            ph = ",".join("?" * len(chunk))
            for tid_raw, sell_raw in conn.execute(
                f"SELECT type_id, sell_price FROM market_prices WHERE region_id = ? AND type_id IN ({ph})",
                (region_id, *chunk),
            ).fetchall():
                sf = float(sell_raw or 0.0)
                if sf > 0:
                    mp_sell[int(tid_raw)] = sf
    for pid in prod_ids:
        if pid not in mp_sell:
            pts_p = hist_p.get(pid, [])
            mp_sell[pid] = float(pts_p[-1][1]) if pts_p else None
    margin_map = _batch_manufacturing_margins(conn, prod_ids, region_id, mp_sell) if prod_ids else {}

    names = _resolve_names_ref(conn_mgr, tids) if conn_mgr is not None else {}
    rows: list[dict[str, Any]] = []
    for tid, role, daily_isk in sliced:
        tid_i = int(tid)
        role_s = str(role)
        pts = hist_p.get(tid_i, [])
        price_val: float | None = round(pts[-1][1], 2) if pts else None
        chg_1d: float | None = None
        if len(pts) >= 2 and pts[-2][1] > 0:
            chg_1d = round((pts[-1][1] / pts[-2][1] - 1.0) * 100.0, 2)
        dp_map = {d: p for d, p, _ in pts}
        chg_7d = _pct_change_from_series(dp_map, anchor_date, 7)
        chg_30d = _pct_change_from_series(dp_map, anchor_date, 30)
        vol_ratio: float | None = None
        if len(pts) >= 2:
            vols = [v for _, _, v in pts[-30:] if v > 0]
            if vols:
                avg_v = sum(vols) / len(vols)
                if avg_v > 0:
                    vol_ratio = round(pts[-1][2] / avg_v, 2)
        build_cost: float | None = None
        margin_pct: float | None = None
        if role_s == "product":
            build_cost, margin_pct = margin_map.get(tid_i, (None, None))
        rows.append(
            {
                "type_id": tid_i,
                "name": names.get(tid_i, str(tid_i)),
                "role": role_s,
                "price": price_val,
                "chg_1d": chg_1d,
                "chg_7d": chg_7d,
                "chg_30d": chg_30d,
                "daily_isk": round(float(daily_isk or 0.0), 2),
                "vol_ratio": vol_ratio,
                "build_cost": build_cost,
                "margin_pct": margin_pct,
            }
        )
    return rows


def _compute_chain_data(
    conn,
    chain_def: dict[str, str],
    region_id: int,
    days: int,
    anchor_date: date,
    conn_mgr=None,
    turnover_rows: list[tuple[int, float]] | None = None,
    eligible_ids: set[int] | None = None,
) -> tuple[dict[str, Any], list[tuple[Any, ...]]]:
    """计算单条动态产业链的时间序列与成分贡献。"""
    chain_key = chain_def["key"]
    basket = _select_basket(
        conn,
        chain_key,
        region_id,
        anchor_date,
        turnover_rows=turnover_rows,
        eligible_ids=eligible_ids,
    )
    if not basket:
        empty: dict[str, Any] = {
            "key": chain_key,
            "name": chain_def["name"],
            "subtitle": chain_def["subtitle"],
            "product_chg_7d": None,
            "cost_chg_7d": None,
            "spread_7d": None,
            "spread_30d": None,
            "daily_isk_turnover": 0.0,
            "member_count": 0,
            "dates": [],
            "product_series": [],
            "cost_series": [],
            "turnover_series": [],
            "daily_chg_series": [],
            "top_movers": [],
            "components": [],
            "caliber": "Jita 30日成交额动态篮子（25%权重上限，基准=100）",
        }
        return empty, []

    prod_ids = [tid for tid, _ in basket]
    prod_weights = _cap_weights(dict(basket))

    # 收集蓝图直接材料（manufacturing 优先，否则 reaction —— 批量预加载消除 N+1）
    mat_weights_raw: dict[int, float] = {}
    if _table_exists_in(conn, "bp", "blueprint_products") and _table_exists_in(conn, "bp", "blueprint_materials"):
        from services.bom_cost_engine import batch_load_product_materials

        pm_map = batch_load_product_materials(
            conn, prod_ids, activities=("manufacturing", "reaction"), bp_schema="bp", ref_schema="ref"
        )
        for pid in prod_ids:
            pw = prod_weights.get(pid, 0.0)
            entry = pm_map.get(pid)
            if not entry:
                continue
            _bp_tid, _out_qty, _act, mats = entry
            for mat_id, qty in mats:
                mat_weights_raw[int(mat_id)] = mat_weights_raw.get(int(mat_id), 0.0) + float(qty or 0.0) * pw

        if chain_key == "t1_ships" and mat_weights_raw and _table_exists_in(conn, "ref", "item"):
            cols = _item_columns(conn)
            sel_cols = [
                "type_id",
                "group_id" if "group_id" in cols else "NULL",
                "zh_name" if "zh_name" in cols else "''",
                "en_name" if "en_name" in cols else "''",
            ]
            cap_comp_ids: set[int] = set()
            for chunk in _chunks(list(mat_weights_raw.keys())):
                ph = ",".join("?" * len(chunk))
                for tid_raw, grp_raw, zh_raw, en_raw in conn.execute(
                    f"SELECT {', '.join(sel_cols)} FROM ref.item WHERE type_id IN ({ph})",
                    chunk,
                ).fetchall():
                    grp_i = int(grp_raw) if grp_raw is not None else None
                    zh_s = str(zh_raw or "")
                    en_s = str(en_raw or "")
                    if grp_i == 873 or zh_s.startswith("旗舰级") or en_s.startswith("Capital "):
                        cap_comp_ids.add(int(tid_raw))
            for cid in cap_comp_ids:
                mat_weights_raw.pop(cid, None)

    all_ids = sorted(set(prod_ids) | set(mat_weights_raw.keys()))
    start_date = (anchor_date - timedelta(days=max(1, int(days)) - 1)).isoformat()
    end_date = anchor_date.isoformat()

    price_by_tid: dict[int, dict[str, float]] = {}
    turn_by_tid: dict[int, dict[str, float]] = {}
    for chunk in _chunks(all_ids):
        ph = ",".join("?" * len(chunk))
        for tid, day, avg, vol in conn.execute(
            f"""SELECT type_id, date, average, volume FROM price_history
                WHERE region_id = ? AND type_id IN ({ph}) AND date BETWEEN ? AND ?
                ORDER BY date""",
            (region_id, *chunk, start_date, end_date),
        ).fetchall():
            avg_f = float(avg or 0.0)
            vol_f = float(vol or 0.0)
            if avg_f <= 0:
                continue
            tid_i = int(tid)
            day_s = str(day)[:10]
            price_by_tid.setdefault(tid_i, {})[day_s] = avg_f
            turn_by_tid.setdefault(tid_i, {})[day_s] = avg_f * vol_f

    # 以每个材料最新均价折算材料权重
    mat_isk_weights: dict[int, float] = {}
    for mid, w_qty in mat_weights_raw.items():
        series = price_by_tid.get(mid)
        if not series:
            continue
        last_price = series[max(series.keys())]
        if last_price > 0 and w_qty > 0:
            mat_isk_weights[mid] = w_qty * last_price
    mat_weights = _cap_weights(mat_isk_weights)

    dates = sorted({d for pid in prod_ids for d in price_by_tid.get(pid, {})})
    if not dates:
        dates = []

    prod_base: dict[int, float] = {}
    for pid in prod_ids:
        s = price_by_tid.get(pid)
        if s:
            prod_base[pid] = s[min(s.keys())]

    mat_base: dict[int, float] = {}
    for mid in mat_weights:
        s = price_by_tid.get(mid)
        if s:
            mat_base[mid] = s[min(s.keys())]

    product_series: list[float | None] = []
    cost_series: list[float | None] = []
    turnover_series: list[float] = []
    last_prod_val: dict[int, float] = dict(prod_base)
    last_mat_val: dict[int, float] = dict(mat_base)

    for d in dates:
        p_num = 0.0
        p_den = 0.0
        turn_sum = 0.0
        for pid in prod_ids:
            w = prod_weights.get(pid, 0.0)
            p = price_by_tid.get(pid, {}).get(d)
            if p is not None:
                last_prod_val[pid] = p
            turn_sum += turn_by_tid.get(pid, {}).get(d, 0.0)
            if w > 0 and pid in prod_base and prod_base[pid] > 0 and pid in last_prod_val:
                p_num += w * (last_prod_val[pid] / prod_base[pid] * 100.0)
                p_den += w
        product_series.append(round(p_num / p_den, 2) if p_den > 0 else None)

        c_num = 0.0
        c_den = 0.0
        for mid, w in mat_weights.items():
            p = price_by_tid.get(mid, {}).get(d)
            if p is not None:
                last_mat_val[mid] = p
            if w > 0 and mid in mat_base and mat_base[mid] > 0 and mid in last_mat_val:
                c_num += w * (last_mat_val[mid] / mat_base[mid] * 100.0)
                c_den += w
        cost_series.append(round(c_num / c_den, 2) if c_den > 0 else None)
        turnover_series.append(round(turn_sum, 2))

    # 计算 7d/30d 指数变化
    def _idx_chg(series: list[float | None], step: int) -> float | None:
        valid = [v for v in series if v is not None]
        if len(valid) < 2:
            return None
        base_idx = max(0, len(valid) - 1 - step)
        base_val = valid[base_idx]
        if not base_val or base_val <= 0:
            return None
        return round((valid[-1] / base_val - 1.0) * 100.0, 2)

    prod_chg_30 = _idx_chg(product_series, 30)
    cost_chg_30 = _idx_chg(cost_series, 30)
    spread_30 = round(prod_chg_30 - cost_chg_30, 2) if (prod_chg_30 is not None and cost_chg_30 is not None) else None

    daily_isk_turnover = round(sum(turn for _, turn in basket) / 30.0, 2)
    member_rows: list[tuple[Any, ...]] = []
    top_movers: list[dict[str, Any]] = []
    raw_members_for_comp: list[tuple[int, str, float]] = []

    # 精确加性分解（产物侧）：仅在拥有有效 7d 涨跌的篮子成员上重新归一化权重
    prod_chg_map: dict[int, float | None] = {
        pid: _pct_change_from_series(price_by_tid.get(pid, {}), anchor_date, 7) for pid, _ in basket
    }
    valid_p_wsum = sum(
        prod_weights.get(pid, 0.0)
        for pid, c in prod_chg_map.items()
        if c is not None and prod_weights.get(pid, 0.0) > 0
    )
    norm_p_weights: dict[int, float] = (
        {
            pid: prod_weights[pid] / valid_p_wsum
            for pid, c in prod_chg_map.items()
            if c is not None and prod_weights.get(pid, 0.0) > 0
        }
        if valid_p_wsum > 0
        else {}
    )
    p_terms: list[float] = []
    for pid, w in norm_p_weights.items():
        c_val = prod_chg_map[pid]
        if c_val is not None:
            p_terms.append(w * c_val)
    prod_chg_7: float | None = round(sum(p_terms), 2) if p_terms else _idx_chg(product_series, 7)

    for pid, turn in basket:
        chg_7 = prod_chg_map.get(pid)
        contrib = round(norm_p_weights[pid] * float(chg_7), 2) if (chg_7 is not None and pid in norm_p_weights) else 0.0
        d_isk = round(turn / 30.0, 2)
        member_rows.append((chain_key, region_id, pid, "product", chg_7, d_isk, contrib))
        raw_members_for_comp.append((pid, "product", d_isk))
        top_movers.append(
            {
                "type_id": pid,
                "name": str(pid),
                "role": "product",
                "chg_7d": chg_7,
                "daily_isk": d_isk,
                "contribution": contrib,
            }
        )

    # 精确加性分解（原料侧）：活跃加权原料 Top 20，在有效 7d 成员上重新归一化权重
    top_mats = sorted(mat_weights.items(), key=lambda kv: -kv[1])[:20]
    mat_chg_map: dict[int, float | None] = {
        mid: _pct_change_from_series(price_by_tid.get(mid, {}), anchor_date, 7) for mid, _ in top_mats
    }
    mat_w_map = dict(top_mats)
    valid_m_wsum = sum(
        mat_w_map.get(mid, 0.0) for mid, c in mat_chg_map.items() if c is not None and mat_w_map.get(mid, 0.0) > 0
    )
    norm_m_weights: dict[int, float] = (
        {
            mid: mat_w_map[mid] / valid_m_wsum
            for mid, c in mat_chg_map.items()
            if c is not None and mat_w_map.get(mid, 0.0) > 0
        }
        if valid_m_wsum > 0
        else {}
    )
    m_terms: list[float] = []
    for mid, w in norm_m_weights.items():
        c_val = mat_chg_map[mid]
        if c_val is not None:
            m_terms.append(w * c_val)
    cost_chg_7: float | None = round(sum(m_terms), 2) if m_terms else _idx_chg(cost_series, 7)
    spread_7 = round(prod_chg_7 - cost_chg_7, 2) if (prod_chg_7 is not None and cost_chg_7 is not None) else None

    for mid, _w in top_mats:
        chg_7 = mat_chg_map.get(mid)
        contrib = round(norm_m_weights[mid] * float(chg_7), 2) if (chg_7 is not None and mid in norm_m_weights) else 0.0
        m_turn_30 = sum(
            v for d, v in turn_by_tid.get(mid, {}).items() if d >= (anchor_date - timedelta(days=29)).isoformat()
        )
        d_isk = round(m_turn_30 / 30.0, 2)
        member_rows.append((chain_key, region_id, mid, "material", chg_7, d_isk, contrib))
        raw_members_for_comp.append((mid, "material", d_isk))
        top_movers.append(
            {
                "type_id": mid,
                "name": str(mid),
                "role": "material",
                "chg_7d": chg_7,
                "daily_isk": d_isk,
                "contribution": contrib,
            }
        )

    top_movers.sort(key=lambda r: (-abs(float(r["contribution"] or 0.0)), int(r["type_id"])))
    names = (
        _resolve_names_ref(conn_mgr, [int(r["type_id"]) for r in top_movers])
        if (top_movers and conn_mgr is not None)
        else {}
    )
    for row in top_movers:
        row["name"] = names.get(int(row["type_id"]), str(row["type_id"]))

    components = _build_components(conn, raw_members_for_comp, region_id, anchor_date, limit=60, conn_mgr=conn_mgr)
    payload = {
        "key": chain_key,
        "name": chain_def["name"],
        "subtitle": chain_def["subtitle"],
        "product_chg_7d": prod_chg_7,
        "cost_chg_7d": cost_chg_7,
        "spread_7d": spread_7,
        "spread_30d": spread_30,
        "daily_isk_turnover": daily_isk_turnover,
        "member_count": len(prod_ids),
        "dates": dates,
        "product_series": product_series,
        "cost_series": cost_series,
        "turnover_series": turnover_series,
        "daily_chg_series": _daily_chg_series(product_series),
        "top_movers": top_movers,
        "components": components,
        "caliber": "Jita 30日成交额动态篮子（25%权重上限，基准=100）",
    }
    return payload, member_rows


def refresh_chain_daily(region_id: int = JITA_RID, days: int = 180, _db=None) -> dict[str, Any]:
    """计算并物化 3 条动态产业链的日度指数与成员贡献到 `market.db`。"""
    from datetime import UTC, datetime

    now_iso = datetime.now(UTC).isoformat()
    conn_mgr = _db or get_db()
    with conn_mgr.connect("mkt", "ref", "bp") as conn:
        conn.execute(MARKET_CHAIN_DAILY_DDL)
        conn.execute(MARKET_CHAIN_MEMBERS_DDL)

        anchor_date = _latest_history_date(conn, region_id) or date.today()
        turnover_rows = _load_turnover_rows(conn, region_id, anchor_date)
        eligible_buckets = _classify_chain_eligible(conn)
        daily_rows_total = 0
        member_rows_total = 0

        for chain_def in _CHAIN_DEFS:
            chain_key = chain_def["key"]
            payload, member_rows = _compute_chain_data(
                conn,
                chain_def,
                region_id,
                days,
                anchor_date,
                conn_mgr=conn_mgr,
                turnover_rows=turnover_rows,
                eligible_ids=eligible_buckets.get(chain_key, set()) if eligible_buckets is not None else None,
            )
            conn.execute(
                "DELETE FROM market_chain_daily WHERE chain_key = ? AND region_id = ?",
                (chain_key, region_id),
            )
            conn.execute(
                "DELETE FROM market_chain_members WHERE chain_key = ? AND region_id = ?",
                (chain_key, region_id),
            )
            d_batch = [
                (
                    chain_key,
                    region_id,
                    day,
                    p_idx,
                    c_idx,
                    turn,
                    int(payload["member_count"]),
                )
                for day, p_idx, c_idx, turn in zip(
                    payload["dates"],
                    payload["product_series"],
                    payload["cost_series"],
                    payload["turnover_series"],
                    strict=True,
                )
            ]
            if d_batch:
                conn.executemany(
                    """INSERT OR REPLACE INTO market_chain_daily
                       (chain_key, region_id, date, product_idx, cost_idx, turnover_isk, member_count)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    d_batch,
                )
                daily_rows_total += len(d_batch)

            m_batch = [(*mr, now_iso) for mr in member_rows]
            if m_batch:
                conn.executemany(
                    """INSERT OR REPLACE INTO market_chain_members
                       (chain_key, region_id, type_id, role, chg_7d, daily_isk, contribution, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    m_batch,
                )
                member_rows_total += len(m_batch)
        conn.commit()

    return {
        "region_id": region_id,
        "days": days,
        "chains_refreshed": len(_CHAIN_DEFS),
        "daily_rows": daily_rows_total,
        "member_rows": member_rows_total,
        "updated_at": now_iso,
    }


def get_dynamic_chains(region_id: int = JITA_RID, days: int = 90, _db=None) -> list[dict[str, Any]]:
    """优先从 `market_chain_daily` 物化表快读；表不存在/空时内存实时计算（不写库）。"""
    conn_mgr = _db or get_db()
    with conn_mgr.connect("mkt", "ref", "bp") as conn:
        if _table_exists(conn, "market_chain_daily") and _table_exists(conn, "market_chain_members"):
            cnt = int(
                conn.execute(
                    "SELECT COUNT(*) FROM market_chain_daily WHERE region_id = ?",
                    (region_id,),
                ).fetchone()[0]
                or 0
            )
            if cnt > 0:
                anchor_date = _latest_history_date(conn, region_id) or date.today()
                day_limit = max(1, int(days))
                daily_by_chain: dict[str, list[tuple[Any, ...]]] = {}
                for row in conn.execute(
                    """SELECT chain_key, date, product_idx, cost_idx, turnover_isk, member_count
                       FROM market_chain_daily
                       WHERE region_id = ?
                       ORDER BY chain_key ASC, date DESC""",
                    (region_id,),
                ).fetchall():
                    ck_r = str(row[0])
                    bucket = daily_by_chain.setdefault(ck_r, [])
                    if len(bucket) < day_limit:
                        bucket.append(row[1:])
                for bucket in daily_by_chain.values():
                    bucket.reverse()

                members_by_chain: dict[str, list[tuple[Any, ...]]] = {}
                all_member_tids: list[int] = []
                for row in conn.execute(
                    """SELECT chain_key, type_id, role, chg_7d, daily_isk, contribution
                       FROM market_chain_members
                       WHERE region_id = ?
                       ORDER BY chain_key ASC, ABS(COALESCE(contribution, 0)) DESC, type_id ASC""",
                    (region_id,),
                ).fetchall():
                    ck_r = str(row[0])
                    members_by_chain.setdefault(ck_r, []).append(row[1:])
                    all_member_tids.append(int(row[1]))

                all_names = (
                    _resolve_names_ref(conn_mgr, list(dict.fromkeys(all_member_tids))) if all_member_tids else {}
                )

                def _idx_chg(series: list[float | None], step: int) -> float | None:
                    valid = [v for v in series if v is not None]
                    if len(valid) < 2:
                        return None
                    base_val = valid[max(0, len(valid) - 1 - step)]
                    if not base_val or base_val <= 0:
                        return None
                    return round((valid[-1] / base_val - 1.0) * 100.0, 2)

                out: list[dict[str, Any]] = []
                for chain_def in _CHAIN_DEFS:
                    ck = chain_def["key"]
                    rows = daily_by_chain.get(ck, [])
                    dates = [str(r[0]) for r in rows]
                    p_series = [float(r[1]) if r[1] is not None else None for r in rows]
                    c_series = [float(r[2]) if r[2] is not None else None for r in rows]
                    t_series = [float(r[3] or 0.0) for r in rows]
                    member_count = int(rows[-1][4] or 0) if rows else 0

                    m_rows = members_by_chain.get(ck, [])
                    prod_contribs = [
                        float(contrib or 0.0)
                        for _t, role, c7_m, _d, contrib in m_rows
                        if str(role) == "product" and c7_m is not None
                    ]
                    mat_contribs = [
                        float(contrib or 0.0)
                        for _t, role, c7_m, _d, contrib in m_rows
                        if str(role) == "material" and c7_m is not None
                    ]
                    p7 = round(sum(prod_contribs), 2) if prod_contribs else _idx_chg(p_series, 7)
                    c7 = round(sum(mat_contribs), 2) if mat_contribs else _idx_chg(c_series, 7)
                    p30 = _idx_chg(p_series, 30)
                    c30 = _idx_chg(c_series, 30)
                    s7 = round(p7 - c7, 2) if (p7 is not None and c7 is not None) else None
                    s30 = round(p30 - c30, 2) if (p30 is not None and c30 is not None) else None
                    daily_isk = round(sum(t_series[-30:]) / len(t_series[-30:]), 2) if t_series else 0.0

                    top_movers = [
                        {
                            "type_id": int(tid),
                            "name": all_names.get(int(tid), str(tid)),
                            "role": str(role),
                            "chg_7d": float(c7_m) if c7_m is not None else None,
                            "daily_isk": float(d_isk or 0.0),
                            "contribution": float(contrib or 0.0),
                        }
                        for tid, role, c7_m, d_isk, contrib in m_rows
                    ]
                    raw_members = [(int(tid), str(role), float(d_isk or 0.0)) for tid, role, _c7, d_isk, _c in m_rows]
                    components = _build_components(
                        conn, raw_members, region_id, anchor_date, limit=60, conn_mgr=conn_mgr
                    )
                    out.append(
                        {
                            "key": ck,
                            "name": chain_def["name"],
                            "subtitle": chain_def["subtitle"],
                            "product_chg_7d": p7,
                            "cost_chg_7d": c7,
                            "spread_7d": s7,
                            "spread_30d": s30,
                            "daily_isk_turnover": daily_isk,
                            "member_count": member_count,
                            "dates": dates,
                            "product_series": p_series,
                            "cost_series": c_series,
                            "turnover_series": t_series,
                            "daily_chg_series": _daily_chg_series(p_series),
                            "top_movers": top_movers,
                            "components": components,
                            "caliber": "Jita 30日成交额动态篮子（25%权重上限，基准=100）",
                        }
                    )
                return out

        if not _table_exists(conn, "price_history"):
            return []
        anchor_date = _latest_history_date(conn, region_id) or date.today()
        turnover_rows = _load_turnover_rows(conn, region_id, anchor_date)
        eligible_buckets = _classify_chain_eligible(conn)
        return [
            _compute_chain_data(
                conn,
                cd,
                region_id,
                days,
                anchor_date,
                conn_mgr=conn_mgr,
                turnover_rows=turnover_rows,
                eligible_ids=eligible_buckets.get(cd["key"], set()) if eligible_buckets is not None else None,
            )[0]
            for cd in _CHAIN_DEFS
        ]


def get_item_kline(
    type_id: int,
    region_id: int = JITA_RID,
    days: int = 90,
    _db=None,
) -> dict[str, Any]:
    """查询单个物品的股票级 K 线、当前盘口参考价与日内分时快照。"""
    tid = int(type_id)
    conn_mgr = _db or get_db()
    candles: list[dict[str, Any]] = []
    dates: list[str] = []
    buy_price: float | None = None
    sell_price: float | None = None
    item_name = str(tid)
    intraday: list[dict[str, Any]] = []

    with conn_mgr.connect("mkt", "ref") as conn:
        if _table_exists_in(conn, "ref", "item"):
            names = _resolve_names_ref(conn_mgr, [tid])
            item_name = names.get(tid, str(tid))

        if _table_exists(conn, "price_history"):
            query_rid = region_id
            anchor = _latest_history_date(conn, query_rid)
            rows: list[tuple[Any, ...]] = []
            if anchor is not None:
                start_s = (anchor - timedelta(days=max(1, int(days)) - 1)).isoformat()
                end_s = anchor.isoformat()
                rows = conn.execute(
                    """SELECT date, average, highest, lowest, volume, order_count
                       FROM price_history
                       WHERE region_id = ? AND type_id = ? AND date BETWEEN ? AND ? AND average > 0
                       ORDER BY date ASC""",
                    (query_rid, tid, start_s, end_s),
                ).fetchall()
            if not rows and tid == PLEX_TYPE_ID and query_rid != PLEX_REGION_ID:
                query_rid = PLEX_REGION_ID
                anchor = _latest_history_date(conn, query_rid)
                if anchor is not None:
                    start_s = (anchor - timedelta(days=max(1, int(days)) - 1)).isoformat()
                    end_s = anchor.isoformat()
                    rows = conn.execute(
                        """SELECT date, average, highest, lowest, volume, order_count
                           FROM price_history
                           WHERE region_id = ? AND type_id = ? AND date BETWEEN ? AND ? AND average > 0
                           ORDER BY date ASC""",
                        (query_rid, tid, start_s, end_s),
                    ).fetchall()
            candles = _build_candles(rows)
            dates = [c["date"] for c in candles]

        if _table_exists(conn, "market_prices"):
            mp = conn.execute(
                "SELECT buy_price, sell_price FROM market_prices WHERE region_id = ? AND type_id = ?",
                (region_id, tid),
            ).fetchone()
            if (not mp or (not mp[0] and not mp[1])) and tid == PLEX_TYPE_ID and region_id != PLEX_REGION_ID:
                mp = conn.execute(
                    "SELECT buy_price, sell_price FROM market_prices WHERE region_id = ? AND type_id = ?",
                    (PLEX_REGION_ID, tid),
                ).fetchone()
            if mp:
                buy_price = float(mp[0]) if mp[0] is not None and float(mp[0]) > 0 else None
                sell_price = float(mp[1]) if mp[1] is not None and float(mp[1]) > 0 else None

    try:
        with conn_mgr.connect("user") as uconn:
            if _table_exists(uconn, "price_snapshots"):
                srows = uconn.execute(
                    """SELECT fetched_at, sell_price, buy_price
                       FROM price_snapshots
                       WHERE type_id = ? AND region_id = ?
                       ORDER BY fetched_at DESC LIMIT 96""",
                    (tid, region_id),
                ).fetchall()
                srows.reverse()
                intraday = [
                    {
                        "time": str(r[0]),
                        "sell": float(r[1]) if r[1] is not None else None,
                        "buy": float(r[2]) if r[2] is not None else None,
                    }
                    for r in srows
                ]
    except Exception:
        intraday = []

    return {
        "type_id": tid,
        "name": item_name,
        "dates": dates,
        "candles": candles,
        "intraday": intraday,
        "buy_price": buy_price,
        "sell_price": sell_price,
    }


#: 脑部加速器属性加成与基础时长查找表（匹配项按顺序由高到低优先）
_ACCELERATOR_SPECS: tuple[tuple[tuple[str, ...], int, float], ...] = (
    (("天才", "genius"), 12, 24.0),
    (("大师", "master-at-arms", "master at arms"), 10, 24.0),
    (("专精", "specialist"), 10, 48.0),
    (("专家", "expert"), 8, 48.0),
    (("高级", "advanced"), 8, 24.0),
    (("强效", "potent"), 6, 24.0),
    (("延长", "extended"), 6, 48.0),
    (("标准", "standard"), 4, 24.0),
    (("基础", "basic"), 4, 24.0),
    (("原型", "prototype"), 2, 24.0),
)


def _estimate_accelerator_specs(name: str) -> tuple[int, float] | None:
    """估算脑部加速器的 `(属性加成, 基础持续小时)`；非加速器返回 None。"""
    s = str(name or "").strip()
    if not s:
        return None
    s_low = s.lower()
    for markers, bonus, hours in _ACCELERATOR_SPECS:
        if any((m in s) or (m in s_low) for m in markers):
            return (bonus, hours)
    if "脑部加速器" in s or "cerebral accelerator" in s_low:
        return (4, 24.0)
    return None


_ACCEL_TYPE_CACHE: list[tuple[int, str, str]] | None = None


def _get_cached_accelerator_types(conn) -> list[tuple[int, str, str]]:
    """进程级缓存脑部加速器 type_id，避免每次查询对 4.5 万行 ref.item 做 LIKE '%...%' 全表扫。"""
    global _ACCEL_TYPE_CACHE
    if _ACCEL_TYPE_CACHE is not None:
        return _ACCEL_TYPE_CACHE
    rows: list[tuple[int, str, str]] = []
    try:
        if _table_exists_in(conn, "ref", "item"):
            for tid, zh, en in conn.execute(
                """SELECT type_id,
                          COALESCE(NULLIF(zh_name, ''), NULLIF(en_name, ''), CAST(type_id AS TEXT)),
                          COALESCE(en_name, '')
                   FROM ref.item
                   WHERE zh_name LIKE '%脑部加速器%' OR en_name LIKE '%Cerebral Accelerator%'
                   LIMIT 20"""
            ).fetchall():
                rows.append((int(tid), str(zh), str(en)))
    except Exception:
        pass
    _ACCEL_TYPE_CACHE = rows
    return rows


def get_economic_barometer(
    region_id: int = JITA_RID,
    days: int = 365,
    remap_mode: str = "optimal",
    implant_bonus: int = 5,
    biology_level: int = 5,
    sp_tier: str = "50m_80m",
    sales_tax_pct: float | None = None,
    monthly_plex: float = 500.0,
    _db=None,
) -> dict[str, Any]:
    """宏观晴雨表：PLEX、技能提取器、技能注入器、Omega 月卡与真实 EVE 技能点经济学模型。"""
    from core.eve_formulas import SALES_TAX_BASE

    tax_pct = float(SALES_TAX_BASE) if sales_tax_pct is None else max(0.0, float(sales_tax_pct))
    tax_rate = tax_pct / 100.0
    m_plex = max(50.0, min(1000.0, float(monthly_plex)))
    price_basis_text = (
        f"脑抽/脑浆按吉他历史均价（无历史时回退实时卖价）· 销售税 {tax_pct:.2f}% · 基准 {int(m_plex)} PLEX/月"
    )
    conn_mgr = _db or get_db()

    remap_raw = str(remap_mode or "").strip().lower()
    remap_key = "balanced" if remap_raw in ("balanced", "unremapped") else "optimal"
    prim, sec = (20, 20) if remap_key == "balanced" else (27, 21)
    imp = max(0, min(5, int(implant_bonus)))
    bio = max(0, min(5, int(biology_level)))
    tier_key = str(sp_tier or "50m_80m").strip().lower()
    tier_alias = {"lt5m": "under_5m", "lt_5m": "under_5m", "gt80m": "over_80m", "gt_80m": "over_80m"}
    tier_key = tier_alias.get(tier_key, tier_key)
    if tier_key not in ("under_5m", "5m_50m", "50m_80m", "over_80m"):
        tier_key = "50m_80m"

    sp_per_hour = 60.0 * ((prim + imp) + 0.5 * (sec + imp))
    monthly_sp = int(round(sp_per_hour * 24.0 * 30.0))
    monthly_extractions = round(monthly_sp / 500_000.0, 2)
    training_profile: dict[str, Any] = {
        "remap_mode": remap_key,
        "implant_bonus": imp,
        "biology_level": bio,
        "sp_tier": tier_key,
        "sp_per_hour": round(sp_per_hour, 1),
        "monthly_sp": monthly_sp,
        "monthly_extractions": monthly_extractions,
        "monthly_plex": m_plex,
    }

    def _mp_fallback_price(conn, tid: int, rids: tuple[int, ...]) -> float | None:
        if not _table_exists(conn, "market_prices"):
            return None
        for rid in rids:
            row = conn.execute(
                "SELECT sell_price, buy_price FROM market_prices WHERE region_id = ? AND type_id = ?",
                (rid, tid),
            ).fetchone()
            if not row:
                continue
            sell_v = float(row[0] or 0.0)
            buy_v = float(row[1] or 0.0)
            if sell_v > 0:
                return round(sell_v, 2)
            if buy_v > 0:
                return round(buy_v, 2)
        return None

    def _sp_cost_row(
        method: str,
        sp_gain: int | None,
        unit_price: float | None,
        note: str = "",
        *,
        is_user_tier: bool = False,
        time_1m_sp: str = "—",
    ) -> dict[str, Any]:
        isk_per_100k: float | None = None
        cost_1m_sp: float | None = None
        if unit_price is not None and unit_price > 0 and sp_gain is not None and sp_gain > 0:
            isk_per_100k = round(unit_price / (sp_gain / 100_000.0), 2)
            cost_1m_sp = round(unit_price * (1_000_000.0 / sp_gain), 2)
        return {
            "method": method,
            "sp_gain": sp_gain,
            "unit_price": round(unit_price, 2) if unit_price is not None else None,
            "isk_per_100k_sp": isk_per_100k,
            "cost_1m_sp": cost_1m_sp,
            "time_1m_sp": time_1m_sp,
            "note": note,
            "is_user_tier": is_user_tier,
            "recommended": False,
        }

    with conn_mgr.connect("mkt", "ref") as conn:
        has_history = _table_exists(conn, "price_history")
        has_mp = _table_exists(conn, "market_prices")
        if not has_history and not has_mp:
            return {
                "region_id": region_id,
                "days": days,
                "plex_price": None,
                "plex_chg_7d": None,
                "extractor_price": None,
                "extractor_chg_7d": None,
                "injector_price": None,
                "injector_chg_7d": None,
                "small_injector_price": None,
                "brain_net_profit": None,
                "brain_margin_pct": None,
                "omega_monthly_isk": None,
                "skill_farm_monthly_net": None,
                "single_slot_monthly_gross": None,
                "breakeven_plex_isk": None,
                "breakeven_plex_500": None,
                "price_basis_text": price_basis_text,
                "training_profile": training_profile,
                "sp_cost_table": [],
                "sales_tax_pct": tax_pct,
                "dates": [],
                "plex_series": [],
                "brain_spread_series": [],
                "brain_profit_bars": [],
                "brain_margin_series": [],
                "plex_candles": [],
            }

        anchor = (
            (_latest_history_date(conn, region_id) or _latest_history_date(conn, PLEX_REGION_ID) or date.today())
            if has_history
            else date.today()
        )
        start_s = (anchor - timedelta(days=max(1, int(days)) - 1)).isoformat()
        end_s = anchor.isoformat()

        tids = (PLEX_TYPE_ID, SKILL_EXTRACTOR_TYPE_ID, SKILL_INJECTOR_TYPE_ID, SMALL_INJECTOR_TYPE_ID)
        ph = ",".join("?" * len(tids))
        series_map: dict[int, dict[str, float]] = {tid: {} for tid in tids}
        plex_rows: list[tuple[Any, ...]] = []
        if has_history:
            for tid, day, avg, high, low, vol, cnt in conn.execute(
                f"""SELECT type_id, date, average, highest, lowest, volume, order_count
                    FROM price_history
                    WHERE region_id = ? AND type_id IN ({ph}) AND date BETWEEN ? AND ? AND average > 0
                    ORDER BY date""",
                (region_id, *tids, start_s, end_s),
            ).fetchall():
                tid_i = int(tid)
                series_map[tid_i][str(day)[:10]] = float(avg)
                if tid_i == PLEX_TYPE_ID:
                    plex_rows.append((day, avg, high, low, vol, cnt))

            # PLEX 2025-07 起迁移至 Global PLEX Market (19000001)
            if not plex_rows and region_id != PLEX_REGION_ID:
                for day, avg, high, low, vol, cnt in conn.execute(
                    """SELECT date, average, highest, lowest, volume, order_count
                       FROM price_history
                       WHERE region_id = ? AND type_id = ? AND date BETWEEN ? AND ? AND average > 0
                       ORDER BY date""",
                    (PLEX_REGION_ID, PLEX_TYPE_ID, start_s, end_s),
                ).fetchall():
                    series_map[PLEX_TYPE_ID][str(day)[:10]] = float(avg)
                    plex_rows.append((day, avg, high, low, vol, cnt))

        plex_candles = _build_candles(plex_rows)

        def _latest(tid: int) -> float | None:
            s = series_map.get(tid, {})
            if s:
                return round(s[max(s.keys())], 2)
            rids = (
                (region_id, PLEX_REGION_ID) if (tid == PLEX_TYPE_ID and region_id != PLEX_REGION_ID) else (region_id,)
            )
            return _mp_fallback_price(conn, tid, rids)

        plex_p = _latest(PLEX_TYPE_ID)
        ext_p = _latest(SKILL_EXTRACTOR_TYPE_ID)
        inj_p = _latest(SKILL_INJECTOR_TYPE_ID)
        small_inj_p = _latest(SMALL_INJECTOR_TYPE_ID)

        brain_profit: float | None = None
        brain_margin: float | None = None
        if ext_p is not None and inj_p is not None and ext_p > 0:
            brain_profit = round(inj_p * (1.0 - tax_rate) - ext_p, 2)
            brain_margin = round(brain_profit / ext_p * 100.0, 2)

        omega_monthly_isk: float | None = round(m_plex * plex_p, 2) if plex_p is not None else None
        single_slot_monthly_gross: float | None = (
            round(monthly_extractions * brain_profit, 2) if brain_profit is not None else None
        )
        breakeven_plex_isk: float | None = (
            round(single_slot_monthly_gross / m_plex, 2) if single_slot_monthly_gross is not None else None
        )
        breakeven_plex_500: float | None = (
            round(single_slot_monthly_gross / 500.0, 2) if single_slot_monthly_gross is not None else None
        )
        skill_farm_monthly_net: float | None = (
            round(single_slot_monthly_gross - omega_monthly_isk, 2)
            if (single_slot_monthly_gross is not None and omega_monthly_isk is not None)
            else None
        )

        remap_label = "优化洗点 27/21" if remap_key == "optimal" else "均衡属性 20/20"
        omega_time_1m = f"约 {1_000_000.0 / sp_per_hour / 24.0:.1f} 天"
        sp_cost_table: list[dict[str, Any]] = [
            _sp_cost_row(
                f"{int(m_plex)} PLEX 月卡自然训练（+{imp}脑插 · {remap_label}）",
                monthly_sp,
                omega_monthly_isk,
                f"约 {monthly_extractions:.2f} 管/月 · {sp_per_hour:.0f} SP/h",
                is_user_tier=True,
                time_1m_sp=omega_time_1m,
            ),
            _sp_cost_row(
                "大型技能注入器（50万SP 档，<500万SP）",
                500_000,
                inj_p,
                "新号无衰减",
                is_user_tier=(tier_key == "under_5m"),
                time_1m_sp="瞬间完成",
            ),
            _sp_cost_row(
                "大型技能注入器（40万SP 档，500万~5000万SP）",
                400_000,
                inj_p,
                "常规主力号",
                is_user_tier=(tier_key == "5m_50m"),
                time_1m_sp="瞬间完成",
            ),
            _sp_cost_row(
                "大型技能注入器（30万SP 档，5000万~8000万SP）",
                300_000,
                inj_p,
                "进阶老号",
                is_user_tier=(tier_key == "50m_80m"),
                time_1m_sp="瞬间完成",
            ),
            _sp_cost_row(
                "大型技能注入器（15万SP 档，>8000万SP）",
                150_000,
                inj_p,
                "老号重衰减",
                is_user_tier=(tier_key == "over_80m"),
                time_1m_sp="瞬间完成",
            ),
        ]
        if small_inj_p is not None and small_inj_p > 0:
            tier_small_sp = {
                "under_5m": 100_000,
                "5m_50m": 80_000,
                "50m_80m": 60_000,
                "over_80m": 30_000,
            }[tier_key]
            sp_cost_table.append(
                _sp_cost_row(
                    f"小型技能注入器（{tier_small_sp // 10_000}万SP 档）",
                    tier_small_sp,
                    small_inj_p,
                    "等价 1/5 大脑浆",
                    is_user_tier=True,
                    time_1m_sp="瞬间完成",
                )
            )

        raw_accelerators: list[dict[str, Any]] = []
        if has_mp:
            try:
                cached_acc = _get_cached_accelerator_types(conn)
                accel_rows: list[tuple[int, str, str, float]] = []
                if cached_acc:
                    acc_map = {t[0]: (t[1], t[2]) for t in cached_acc}
                    aph = ",".join("?" * len(acc_map))
                    for atid, asell in conn.execute(
                        f"""SELECT type_id, sell_price FROM market_prices
                            WHERE region_id = ? AND type_id IN ({aph}) AND sell_price > 0
                            LIMIT 25""",
                        (region_id, *acc_map.keys()),
                    ).fetchall():
                        nm, en = acc_map[int(atid)]
                        accel_rows.append((int(atid), nm, en, float(asell)))
                scored_accel: list[tuple[int, float, dict[str, Any], dict[str, Any]]] = []
                for _atid, aname, aen, asell in accel_rows:
                    specs = _estimate_accelerator_specs(str(aname)) or _estimate_accelerator_specs(str(aen))
                    accel_time_1m = "—"
                    isk_per_10k_sp: float | None = None
                    if specs is not None:
                        bonus, hours = specs
                        sp_gain = int(round(90.0 * bonus * hours * (1.0 + 0.2 * bio)))
                        note = f"+{bonus}属性 · {int(hours)}h × 生物学Lv{bio}"
                        if sp_gain > 0:
                            isk_per_10k_sp = float(asell) / (sp_gain / 10_000.0)
                            accel_days = 1_000_000.0 / sp_gain * hours * (1.0 + 0.2 * bio) / 24.0
                            accel_cnt = math.ceil(1_000_000.0 / sp_gain)
                            accel_time_1m = f"约 {accel_days:.1f} 天（需 {accel_cnt} 颗）"
                    else:
                        sp_gain = None
                        note = "当前吉他卖价（收益取决于生物技能）"
                    raw_item = {
                        "type_id": int(_atid),
                        "name": str(aname),
                        "en_name": str(aen),
                        "sell_price": float(asell),
                        "isk_per_10k_sp": round(isk_per_10k_sp, 2) if isk_per_10k_sp is not None else None,
                    }
                    sp_row = _sp_cost_row(
                        str(aname),
                        sp_gain,
                        float(asell),
                        note,
                        time_1m_sp=accel_time_1m,
                    )
                    scored_accel.append(
                        (
                            0 if isk_per_10k_sp is not None else 1,
                            isk_per_10k_sp if isk_per_10k_sp is not None else float(asell),
                            raw_item,
                            sp_row,
                        )
                    )
                scored_accel.sort(key=lambda item: (item[0], item[1]))
                for _rank_g, _rank_v, raw_item, sp_row in scored_accel[:8]:
                    raw_accelerators.append(raw_item)
                    sp_cost_table.append(sp_row)
            except Exception:
                pass

        # 按 ISK / 10万SP 升序排序（无值放末尾），并标记最划算行 recommended=True
        sp_cost_table.sort(
            key=lambda r: (
                0 if r["isk_per_100k_sp"] is not None else 1,
                float(r["isk_per_100k_sp"]) if r["isk_per_100k_sp"] is not None else float("inf"),
            )
        )
        for row in sp_cost_table:
            if row["isk_per_100k_sp"] is not None:
                row["recommended"] = True
                break

        dates = sorted({d for s in series_map.values() for d in s})
        plex_series: list[float | None] = []
        brain_spread_series: list[float | None] = []
        brain_profit_bars: list[float] = []
        brain_margin_series: list[float] = []
        for d in dates:
            plex_series.append(round(series_map[PLEX_TYPE_ID][d], 2) if d in series_map[PLEX_TYPE_ID] else None)
            ep = series_map[SKILL_EXTRACTOR_TYPE_ID].get(d)
            ip = series_map[SKILL_INJECTOR_TYPE_ID].get(d)
            if ep is not None and ip is not None and ep > 0:
                spread = round(ip * (1.0 - tax_rate) - ep, 2)
                brain_spread_series.append(spread)
                brain_profit_bars.append(spread)
                brain_margin_series.append(round(spread / ep * 100.0, 2))
            else:
                brain_spread_series.append(None)
                brain_profit_bars.append(0.0)
                brain_margin_series.append(0.0)

        return {
            "region_id": region_id,
            "days": days,
            "plex_price": plex_p,
            "plex_chg_7d": _pct_change_from_series(series_map[PLEX_TYPE_ID], anchor, 7),
            "extractor_price": ext_p,
            "extractor_chg_7d": _pct_change_from_series(series_map[SKILL_EXTRACTOR_TYPE_ID], anchor, 7),
            "injector_price": inj_p,
            "injector_chg_7d": _pct_change_from_series(series_map[SKILL_INJECTOR_TYPE_ID], anchor, 7),
            "small_injector_price": small_inj_p,
            "brain_net_profit": brain_profit,
            "brain_margin_pct": brain_margin,
            "omega_monthly_isk": omega_monthly_isk,
            "skill_farm_monthly_net": skill_farm_monthly_net,
            "single_slot_monthly_gross": single_slot_monthly_gross,
            "breakeven_plex_isk": breakeven_plex_isk,
            "breakeven_plex_500": breakeven_plex_500,
            "price_basis_text": price_basis_text,
            "training_profile": training_profile,
            "sp_cost_table": sp_cost_table,
            "sales_tax_pct": tax_pct,
            "dates": dates,
            "plex_series": plex_series,
            "brain_spread_series": brain_spread_series,
            "brain_profit_bars": brain_profit_bars,
            "brain_margin_series": brain_margin_series,
            "plex_candles": plex_candles,
            "_raw_accelerators": raw_accelerators,
            "_raw_series": {
                "dates": dates,
                "plex": [series_map[PLEX_TYPE_ID].get(d) for d in dates],
                "extractor": [series_map[SKILL_EXTRACTOR_TYPE_ID].get(d) for d in dates],
                "injector": [series_map[SKILL_INJECTOR_TYPE_ID].get(d) for d in dates],
                "plex_candles": plex_candles,
                "max_days": int(days),
            },
        }


def recompute_economic_barometer_in_memory(
    base: dict[str, Any],
    *,
    days: int | None = None,
    remap_mode: str = "optimal",
    implant_bonus: int = 5,
    biology_level: int = 5,
    sp_tier: str = "50m_80m",
    sales_tax_pct: float | None = None,
    monthly_plex: float = 500.0,
) -> dict[str, Any] | None:
    """纯内存重算经济晴雨表画像（零 SQLite 查询，<1ms）。

    若 `base` 缺少缓存原始序列或请求天数超过已缓存窗口，返回 None 由调用方回退查库。
    """
    if not isinstance(base, dict) or not base:
        return None
    raw_series = base.get("_raw_series")
    if not isinstance(raw_series, dict):
        return None
    max_days = int(raw_series.get("max_days") or base.get("days") or 365)
    target_days = int(days or base.get("days") or max_days)
    if target_days > max_days:
        return None

    from core.eve_formulas import SALES_TAX_BASE

    tax_pct = float(SALES_TAX_BASE) if sales_tax_pct is None else max(0.0, float(sales_tax_pct))
    tax_rate = tax_pct / 100.0
    m_plex = max(50.0, min(1000.0, float(monthly_plex)))
    price_basis_text = (
        f"脑抽/脑浆按吉他历史均价（无历史时回退实时卖价）· 销售税 {tax_pct:.2f}% · 基准 {int(m_plex)} PLEX/月"
    )

    remap_raw = str(remap_mode or "").strip().lower()
    remap_key = "balanced" if remap_raw in ("balanced", "unremapped") else "optimal"
    prim, sec = (20, 20) if remap_key == "balanced" else (27, 21)
    imp = max(0, min(5, int(implant_bonus)))
    bio = max(0, min(5, int(biology_level)))
    tier_key = str(sp_tier or "50m_80m").strip().lower()
    tier_key = {"lt5m": "under_5m", "lt_5m": "under_5m", "gt80m": "over_80m", "gt_80m": "over_80m"}.get(
        tier_key, tier_key
    )
    if tier_key not in ("under_5m", "5m_50m", "50m_80m", "over_80m"):
        tier_key = "50m_80m"

    sp_per_hour = 60.0 * ((prim + imp) + 0.5 * (sec + imp))
    monthly_sp = int(round(sp_per_hour * 24.0 * 30.0))
    monthly_extractions = round(monthly_sp / 500_000.0, 2)
    training_profile: dict[str, Any] = {
        "remap_mode": remap_key,
        "implant_bonus": imp,
        "biology_level": bio,
        "sp_tier": tier_key,
        "sp_per_hour": round(sp_per_hour, 1),
        "monthly_sp": monthly_sp,
        "monthly_extractions": monthly_extractions,
        "monthly_plex": m_plex,
    }

    plex_p = base.get("plex_price")
    ext_p = base.get("extractor_price")
    inj_p = base.get("injector_price")
    small_inj_p = base.get("small_injector_price")

    brain_profit: float | None = None
    brain_margin: float | None = None
    if ext_p is not None and inj_p is not None and float(ext_p) > 0:
        brain_profit = round(float(inj_p) * (1.0 - tax_rate) - float(ext_p), 2)
        brain_margin = round(brain_profit / float(ext_p) * 100.0, 2)

    omega_monthly_isk = round(m_plex * float(plex_p), 2) if plex_p is not None else None
    single_slot_monthly_gross = round(monthly_extractions * brain_profit, 2) if brain_profit is not None else None
    breakeven_plex_isk = round(single_slot_monthly_gross / m_plex, 2) if single_slot_monthly_gross is not None else None
    breakeven_plex_500 = round(single_slot_monthly_gross / 500.0, 2) if single_slot_monthly_gross is not None else None
    skill_farm_monthly_net = (
        round(single_slot_monthly_gross - omega_monthly_isk, 2)
        if (single_slot_monthly_gross is not None and omega_monthly_isk is not None)
        else None
    )

    def _sp_row(
        method: str,
        sp_gain: int | None,
        unit_price: float | None,
        note: str = "",
        *,
        is_user_tier: bool = False,
        time_1m_sp: str = "—",
    ) -> dict[str, Any]:
        isk_per_100k: float | None = None
        cost_1m_sp: float | None = None
        if unit_price is not None and unit_price > 0 and sp_gain is not None and sp_gain > 0:
            isk_per_100k = round(unit_price / (sp_gain / 100_000.0), 2)
            cost_1m_sp = round(unit_price * (1_000_000.0 / sp_gain), 2)
        return {
            "method": method,
            "sp_gain": sp_gain,
            "unit_price": round(unit_price, 2) if unit_price is not None else None,
            "isk_per_100k_sp": isk_per_100k,
            "cost_1m_sp": cost_1m_sp,
            "time_1m_sp": time_1m_sp,
            "note": note,
            "is_user_tier": is_user_tier,
            "recommended": False,
        }

    remap_label = "优化洗点 27/21" if remap_key == "optimal" else "均衡属性 20/20"
    omega_time_1m = f"约 {1_000_000.0 / sp_per_hour / 24.0:.1f} 天"
    sp_cost_table: list[dict[str, Any]] = [
        _sp_row(
            f"{int(m_plex)} PLEX 月卡自然训练（+{imp}脑插 · {remap_label}）",
            monthly_sp,
            omega_monthly_isk,
            f"约 {monthly_extractions:.2f} 管/月 · {sp_per_hour:.0f} SP/h",
            is_user_tier=True,
            time_1m_sp=omega_time_1m,
        ),
        _sp_row(
            "大型技能注入器（50万SP 档，<500万SP）",
            500_000,
            inj_p,
            "新号无衰减",
            is_user_tier=(tier_key == "under_5m"),
            time_1m_sp="瞬间完成",
        ),
        _sp_row(
            "大型技能注入器（40万SP 档，500万~5000万SP）",
            400_000,
            inj_p,
            "常规主力号",
            is_user_tier=(tier_key == "5m_50m"),
            time_1m_sp="瞬间完成",
        ),
        _sp_row(
            "大型技能注入器（30万SP 档，5000万~8000万SP）",
            300_000,
            inj_p,
            "进阶老号",
            is_user_tier=(tier_key == "50m_80m"),
            time_1m_sp="瞬间完成",
        ),
        _sp_row(
            "大型技能注入器（15万SP 档，>8000万SP）",
            150_000,
            inj_p,
            "老号重衰减",
            is_user_tier=(tier_key == "over_80m"),
            time_1m_sp="瞬间完成",
        ),
    ]
    if small_inj_p is not None and float(small_inj_p) > 0:
        tier_small_sp = {
            "under_5m": 100_000,
            "5m_50m": 80_000,
            "50m_80m": 60_000,
            "over_80m": 30_000,
        }[tier_key]
        sp_cost_table.append(
            _sp_row(
                f"小型技能注入器（{tier_small_sp // 10_000}万SP 档）",
                tier_small_sp,
                float(small_inj_p),
                "等价 1/5 大脑浆",
                is_user_tier=True,
                time_1m_sp="瞬间完成",
            )
        )

    for acc in list(base.get("_raw_accelerators") or []):
        aname = str(acc.get("name") or "")
        aen = str(acc.get("en_name") or "")
        asell = float(acc.get("sell_price") or 0.0)
        if asell <= 0:
            continue
        specs = _estimate_accelerator_specs(aname) or _estimate_accelerator_specs(aen)
        accel_time_1m = "—"
        if specs is not None:
            bonus, hours = specs
            sp_gain = int(round(90.0 * bonus * hours * (1.0 + 0.2 * bio)))
            note = f"+{bonus}属性 · {int(hours)}h × 生物学Lv{bio}"
            if sp_gain > 0:
                accel_days = 1_000_000.0 / sp_gain * hours * (1.0 + 0.2 * bio) / 24.0
                accel_cnt = math.ceil(1_000_000.0 / sp_gain)
                accel_time_1m = f"约 {accel_days:.1f} 天（需 {accel_cnt} 颗）"
        else:
            sp_gain = None
            note = "当前吉他卖价（收益取决于生物技能）"
        sp_cost_table.append(_sp_row(aname, sp_gain, asell, note, time_1m_sp=accel_time_1m))

    sp_cost_table.sort(
        key=lambda r: (
            0 if r["isk_per_100k_sp"] is not None else 1,
            float(r["isk_per_100k_sp"]) if r["isk_per_100k_sp"] is not None else float("inf"),
        )
    )
    for row in sp_cost_table:
        if row["isk_per_100k_sp"] is not None:
            row["recommended"] = True
            break

    all_dates = list(raw_series.get("dates") or [])
    all_plex = list(raw_series.get("plex") or [])
    all_ext = list(raw_series.get("extractor") or [])
    all_inj = list(raw_series.get("injector") or [])
    all_candles = list(raw_series.get("plex_candles") or [])

    if all_dates and target_days < max_days:
        try:
            anchor_d = date.fromisoformat(str(all_dates[-1])[:10])
            cutoff = (anchor_d - timedelta(days=max(1, target_days) - 1)).isoformat()
            keep_idx = [i for i, d in enumerate(all_dates) if str(d)[:10] >= cutoff]
        except Exception:
            keep_idx = list(range(max(0, len(all_dates) - target_days), len(all_dates)))
        dates = [all_dates[i] for i in keep_idx]
        plex_vals = [all_plex[i] if i < len(all_plex) else None for i in keep_idx]
        ext_vals = [all_ext[i] if i < len(all_ext) else None for i in keep_idx]
        inj_vals = [all_inj[i] if i < len(all_inj) else None for i in keep_idx]
        cutoff_d = dates[0] if dates else ""
        plex_candles = [c for c in all_candles if str(c.get("date") or "")[:10] >= cutoff_d]
    else:
        dates = all_dates
        plex_vals = all_plex
        ext_vals = all_ext
        inj_vals = all_inj
        plex_candles = all_candles

    plex_series: list[float | None] = []
    brain_spread_series: list[float | None] = []
    brain_profit_bars: list[float] = []
    brain_margin_series: list[float] = []
    for pv, ep, ip in zip(plex_vals, ext_vals, inj_vals, strict=False):
        plex_series.append(round(float(pv), 2) if pv is not None else None)
        if ep is not None and ip is not None and float(ep) > 0:
            spread = round(float(ip) * (1.0 - tax_rate) - float(ep), 2)
            brain_spread_series.append(spread)
            brain_profit_bars.append(spread)
            brain_margin_series.append(round(spread / float(ep) * 100.0, 2))
        else:
            brain_spread_series.append(None)
            brain_profit_bars.append(0.0)
            brain_margin_series.append(0.0)

    # 计算每行相比月卡自然训练的溢价百分比 + 折合 ISK/万SP
    omega_100k = next(
        (
            float(r["isk_per_100k_sp"])
            for r in sp_cost_table
            if "月卡自然训练" in str(r.get("method", "")) and r.get("isk_per_100k_sp")
        ),
        None,
    )
    for row in sp_cost_table:
        v100k = row.get("isk_per_100k_sp")
        row["isk_per_10k_sp"] = round(float(v100k) / 10.0, 2) if v100k is not None else None
        if v100k is not None and omega_100k and omega_100k > 0:
            row["premium_vs_omega_pct"] = round((float(v100k) / omega_100k - 1.0) * 100.0, 1)
        else:
            row["premium_vs_omega_pct"] = None

    # 计算单号月毛利 & 单号月净利序列（按月卡 PLEX 成本）
    brain_monthly_gross_series: list[float | None] = []
    brain_monthly_net_series: list[float | None] = []
    for pv, spread in zip(plex_series, brain_spread_series, strict=False):
        if spread is not None:
            mg = round(float(spread) * monthly_extractions, 2)
            brain_monthly_gross_series.append(mg)
            if pv is not None:
                brain_monthly_net_series.append(round(mg - float(pv) * m_plex, 2))
            else:
                brain_monthly_net_series.append(None)
        else:
            brain_monthly_gross_series.append(None)
            brain_monthly_net_series.append(None)

    # PLEX 90d / 365d 历史价格分位
    valid_plex_365 = [float(x) for x in all_plex if x is not None and float(x) > 0]
    valid_plex_90 = valid_plex_365[-90:] if len(valid_plex_365) > 90 else valid_plex_365
    plex_pct_365 = (
        round(sum(1 for x in valid_plex_365 if x <= float(plex_p)) / len(valid_plex_365) * 100.0, 1)
        if (plex_p and valid_plex_365)
        else None
    )
    plex_pct_90 = (
        round(sum(1 for x in valid_plex_90 if x <= float(plex_p)) / len(valid_plex_90) * 100.0, 1)
        if (plex_p and valid_plex_90)
        else None
    )

    out = dict(base)
    out.update(
        {
            "days": target_days,
            "brain_net_profit": brain_profit,
            "brain_margin_pct": brain_margin,
            "omega_monthly_isk": omega_monthly_isk,
            "skill_farm_monthly_net": skill_farm_monthly_net,
            "single_slot_monthly_gross": single_slot_monthly_gross,
            "breakeven_plex_isk": breakeven_plex_isk,
            "breakeven_plex_500": breakeven_plex_500,
            "price_basis_text": price_basis_text,
            "training_profile": training_profile,
            "sp_cost_table": sp_cost_table,
            "sales_tax_pct": tax_pct,
            "dates": dates,
            "plex_series": plex_series,
            "plex_pct_90d": plex_pct_90,
            "plex_pct_365d": plex_pct_365,
            "plex_low_365d": round(min(valid_plex_365), 2) if valid_plex_365 else None,
            "plex_high_365d": round(max(valid_plex_365), 2) if valid_plex_365 else None,
            "brain_spread_series": brain_spread_series,
            "brain_monthly_gross_series": brain_monthly_gross_series,
            "brain_monthly_net_series": brain_monthly_net_series,
            "brain_profit_bars": brain_profit_bars,
            "brain_margin_series": brain_margin_series,
            "plex_candles": plex_candles,
        }
    )
    return out


def get_affected_plan_alerts(
    region_id: int = JITA_RID,
    days: int = 7,
    limit: int = 20,
    _db=None,
) -> list[dict[str, Any]]:
    """交叉检查活跃生产计划材料与机库库存，返回近 `days` 天涨跌 |chg| >= 3% 的影响告警。"""
    from core.constants import PLAN_ACTIVE_STATUSES

    conn_mgr = _db or get_db()
    with conn_mgr.connect("user", "mkt", "ref", "bp") as conn:
        if not _table_exists(conn, "price_history", schema="mkt"):
            return []

        tracked: dict[int, dict[str, Any]] = {}

        if _table_exists_in(conn, "main", "inventory_items"):
            for tid, qty in conn.execute(
                "SELECT type_id, SUM(quantity) FROM inventory_items WHERE quantity > 0 GROUP BY type_id"
            ).fetchall():
                tid_i = int(tid)
                tracked[tid_i] = {
                    "inventory_qty": float(qty or 0.0),
                    "plan_qty": 0.0,
                    "source": "inventory",
                    "plan_names": [],
                }

        if _table_exists_in(conn, "main", "production_plans"):
            ph = ",".join("?" * len(PLAN_ACTIVE_STATUSES))
            plans = conn.execute(
                f"SELECT product_type_id, product_name, runs, activity FROM production_plans WHERE status IN ({ph})",
                tuple(PLAN_ACTIVE_STATUSES),
            ).fetchall()
            has_bp = _table_exists_in(conn, "bp", "blueprint_products") and _table_exists_in(
                conn, "bp", "blueprint_materials"
            )
            if has_bp and plans:
                act_to_pids: dict[str, set[int]] = {}
                for prod_id, _prod_name, _runs, activity in plans:
                    if prod_id:
                        act = str(activity or "manufacturing").strip() or "manufacturing"
                        act_to_pids.setdefault(act, set()).add(int(prod_id))
                bp_lookup: dict[tuple[int, str], tuple[int, int]] = {}
                for act, pids in act_to_pids.items():
                    for pid_k, bp_info in _batch_blueprint_products(conn, sorted(pids), act).items():
                        bp_lookup[(pid_k, act)] = bp_info
                bp_mats_map: dict[tuple[int, str], list[tuple[int, float]]] = {}
                act_to_bpids: dict[str, set[int]] = {}
                for (_pid_k, act), (bp_tid, _out_q) in bp_lookup.items():
                    act_to_bpids.setdefault(act, set()).add(bp_tid)
                for act, bp_ids in act_to_bpids.items():
                    for chunk in _chunks(sorted(bp_ids)):
                        bph = ",".join("?" * len(chunk))
                        for bp_tid_raw, mat_raw, mqty_raw in conn.execute(
                            f"SELECT blueprint_type_id, material_type_id, quantity FROM bp.blueprint_materials "
                            f"WHERE activity = ? AND blueprint_type_id IN ({bph})",
                            (act, *chunk),
                        ).fetchall():
                            if bp_tid_raw is not None and mat_raw is not None:
                                bp_mats_map.setdefault((int(bp_tid_raw), act), []).append(
                                    (int(mat_raw), float(mqty_raw or 0.0))
                                )

                for prod_id, prod_name, runs, activity in plans:
                    if not prod_id:
                        continue
                    runs_f = float(runs or 1)
                    act = str(activity or "manufacturing").strip() or "manufacturing"
                    pname = str(prod_name or prod_id)
                    bp_info = bp_lookup.get((int(prod_id), act))
                    if not bp_info:
                        continue
                    mats = bp_mats_map.get((bp_info[0], act), [])
                    for mat_id, mqty in mats:
                        entry = tracked.setdefault(
                            mat_id,
                            {
                                "inventory_qty": 0.0,
                                "plan_qty": 0.0,
                                "source": "plan",
                                "plan_names": [],
                            },
                        )
                        entry["source"] = "plan"
                        entry["plan_qty"] = float(entry["plan_qty"]) + mqty * runs_f
                        names_list: list[str] = entry["plan_names"]  # type: ignore[assignment]
                        if pname not in names_list:
                            names_list.append(pname)

        if not tracked:
            return []

        anchor = _latest_history_date(conn, region_id, schema="mkt") or date.today()
        start_s = (anchor - timedelta(days=2 * max(1, int(days)) - 1)).isoformat()
        end_s = anchor.isoformat()

        tids = sorted(tracked.keys())
        series_map: dict[int, dict[str, float]] = {}
        for chunk in _chunks(tids):
            ph = ",".join("?" * len(chunk))
            for tid, day, avg in conn.execute(
                f"""SELECT type_id, date, average FROM mkt.price_history
                    WHERE region_id = ? AND type_id IN ({ph}) AND date BETWEEN ? AND ? AND average > 0
                    ORDER BY date""",
                (region_id, *chunk, start_s, end_s),
            ).fetchall():
                series_map.setdefault(int(tid), {})[str(day)[:10]] = float(avg)

        alerts: list[dict[str, Any]] = []
        for tid, info in tracked.items():
            s = series_map.get(tid)
            if not s:
                continue
            chg = _pct_change_from_series(s, anchor, max(1, int(days)))
            if chg is None or abs(chg) < 3.0:
                continue
            latest_price = s[max(s.keys())]
            inv_qty = float(info["inventory_qty"])
            plan_qty = float(info["plan_qty"])
            if plan_qty > 0 and plan_qty >= inv_qty:
                dom_qty = plan_qty
                if chg > 0:
                    impact_direction = "adverse"
                    impact_label = "补料承压"
                else:
                    impact_direction = "favorable"
                    impact_label = "补料降本"
                source_str = "plan"
                source_label = "制造计划"
            else:
                dom_qty = inv_qty
                if chg > 0:
                    impact_direction = "favorable"
                    impact_label = "库存增值"
                else:
                    impact_direction = "adverse"
                    impact_label = "库存缩水"
                source_str = "inventory"
                source_label = "机库库存"
            impact_isk = round(latest_price * dom_qty * (chg / 100.0), 2)
            alerts.append(
                {
                    "type_id": tid,
                    "name": str(tid),
                    "source": source_str,
                    "source_label": source_label,
                    "chg_pct": chg,
                    "inventory_qty": round(inv_qty, 2),
                    "plan_qty": round(plan_qty, 2),
                    "qty": round(dom_qty, 2),
                    "impact_direction": impact_direction,
                    "impact_label": impact_label,
                    "impact_isk": impact_isk,
                    "plan_names": list(info["plan_names"]),
                }
            )

        alerts.sort(key=lambda a: (-abs(float(a["impact_isk"])), int(a["type_id"])))
        top_alerts = alerts[: max(0, int(limit))]
        if top_alerts:
            names = _resolve_names_ref(conn_mgr, [int(a["type_id"]) for a in top_alerts])
            for alert in top_alerts:
                alert["name"] = names.get(int(alert["type_id"]), str(alert["type_id"]))
        return top_alerts


def search_chain_catalog(
    chain_key: str,
    region_id: int = JITA_RID,
    query: str = "",
    role: str = "product",
    limit: int = 200,
    _db=None,
) -> list[dict[str, Any]]:
    """全量检索某条产业链下的产物或上游原料目录。

    - `role == "product"`: 使用与 `_select_basket` 完全一致的分类规则 `_classify_chain_eligible` 覆盖 `ref.item` 全量候选。
    - `role == "material"`: 返回该链的上游 BOM 原料列表（优先读 `market_chain_members`，否则从篮子蓝图现场汇总）。
    返回字段：`type_id`, `name`, `en_name`, `role`, `price`, `chg_1d`, `chg_7d`, `daily_isk`, `contribution`。
    """
    role_key = "material" if str(role or "").strip().lower() == "material" else "product"
    q_low = str(query or "").strip().lower()
    cap = max(1, int(limit))

    conn_mgr = _db or get_db()
    with conn_mgr.connect("mkt", "ref", "bp") as conn:
        has_ref = _table_exists_in(conn, "ref", "item")
        has_hist = _table_exists(conn, "price_history")
        has_mp = _table_exists(conn, "market_prices")
        if not has_ref:
            return []

        anchor = _latest_history_date(conn, region_id) if has_hist else None
        contrib_map: dict[int, float] = {}
        mat_weight_hint: dict[int, float] = {}
        if _table_exists(conn, "market_chain_members"):
            for tid_raw, d_isk_raw, contrib_raw in conn.execute(
                "SELECT type_id, daily_isk, contribution FROM market_chain_members "
                "WHERE chain_key = ? AND region_id = ? AND role = ?",
                (chain_key, region_id, role_key),
            ).fetchall():
                tid_i = int(tid_raw)
                contrib_map[tid_i] = float(contrib_raw or 0.0)
                if role_key == "material":
                    mat_weight_hint[tid_i] = float(d_isk_raw or 0.0)

        target_ids: set[int] = set()
        if role_key == "product":
            buckets = _classify_chain_eligible(conn)
            if buckets is not None:
                target_ids = set(buckets.get(chain_key, set()))
        else:
            if mat_weight_hint:
                target_ids = set(mat_weight_hint.keys())
            elif (
                has_hist
                and anchor is not None
                and _table_exists_in(conn, "bp", "blueprint_products")
                and _table_exists_in(conn, "bp", "blueprint_materials")
            ):
                from services.bom_cost_engine import batch_load_product_materials

                basket = _select_basket(conn, chain_key, region_id, anchor)
                pm_map = batch_load_product_materials(
                    conn,
                    [pid for pid, _turn in basket],
                    activities=("manufacturing", "reaction"),
                    bp_schema="bp",
                    ref_schema="ref",
                )
                for _pid, (_bp_tid, _out_qty, _act, mats) in pm_map.items():
                    for mat_id, qty in mats:
                        mid = int(mat_id)
                        target_ids.add(mid)
                        mat_weight_hint[mid] = mat_weight_hint.get(mid, 0.0) + float(qty or 0.0)

        if not target_ids:
            return []

        cols = _item_columns(conn)
        has_zh = "zh_name" in cols
        has_en = "en_name" in cols
        sel_zh = "COALESCE(zh_name, '')" if has_zh else "''"
        sel_en = "COALESCE(en_name, '')" if has_en else "''"

        name_map: dict[int, tuple[str, str]] = {}
        for chunk in _chunks(sorted(target_ids)):
            ph = ",".join("?" * len(chunk))
            for tid_raw, zh_raw, en_raw in conn.execute(
                f"SELECT type_id, {sel_zh}, {sel_en} FROM ref.item WHERE type_id IN ({ph})",
                chunk,
            ).fetchall():
                zh_s = str(zh_raw or "").strip()
                en_s = str(en_raw or "").strip()
                if q_low and (q_low not in zh_s.lower()) and (q_low not in en_s.lower()):
                    continue
                name_map[int(tid_raw)] = (zh_s or en_s or str(tid_raw), en_s)

        if not name_map:
            return []

        matched_ids = sorted(name_map.keys())
        mp_sell: dict[int, float] = {}
        if has_mp:
            for chunk in _chunks(matched_ids):
                ph = ",".join("?" * len(chunk))
                for tid_raw, sell_raw, buy_raw in conn.execute(
                    f"SELECT type_id, sell_price, buy_price FROM market_prices "
                    f"WHERE region_id = ? AND type_id IN ({ph})",
                    (region_id, *chunk),
                ).fetchall():
                    sell_f = float(sell_raw or 0.0)
                    buy_f = float(buy_raw or 0.0)
                    if sell_f > 0:
                        mp_sell[int(tid_raw)] = sell_f
                    elif buy_f > 0:
                        mp_sell[int(tid_raw)] = buy_f

        hist_pts: dict[int, list[tuple[str, float, float]]] = {}
        daily_isk_map: dict[int, float] = {}
        if has_hist and anchor is not None:
            start_30 = (anchor - timedelta(days=29)).isoformat()
            end_s = anchor.isoformat()
            for chunk in _chunks(matched_ids):
                ph = ",".join("?" * len(chunk))
                for tid_raw, day_raw, avg_raw, vol_raw in conn.execute(
                    f"""SELECT type_id, date, average, volume FROM price_history
                        WHERE region_id = ? AND type_id IN ({ph}) AND date BETWEEN ? AND ? AND average > 0
                        ORDER BY type_id, date""",
                    (region_id, *chunk, start_30, end_s),
                ).fetchall():
                    tid_i = int(tid_raw)
                    avg_f = float(avg_raw or 0.0)
                    vol_f = float(vol_raw or 0.0)
                    hist_pts.setdefault(tid_i, []).append((str(day_raw)[:10], avg_f, vol_f))
                    daily_isk_map[tid_i] = daily_isk_map.get(tid_i, 0.0) + (avg_f * vol_f) / 30.0

        rows: list[dict[str, Any]] = []
        for tid in matched_ids:
            zh_name, en_name = name_map[tid]
            pts = hist_pts.get(tid, [])
            sell_p = mp_sell.get(tid)
            hist_last = pts[-1][1] if pts else None
            price_val: float | None = (
                round(sell_p, 2)
                if (sell_p is not None and sell_p > 0)
                else (round(hist_last, 2) if hist_last else None)
            )
            chg_1d: float | None = None
            if len(pts) >= 2 and pts[-2][1] > 0:
                chg_1d = round((pts[-1][1] / pts[-2][1] - 1.0) * 100.0, 2)
            chg_7d: float | None = None
            if pts and anchor is not None:
                chg_7d = _pct_change_from_series({d: p for d, p, _ in pts}, anchor, 7)
            d_isk = round(daily_isk_map.get(tid, 0.0), 2)
            rows.append(
                {
                    "type_id": tid,
                    "name": zh_name,
                    "en_name": en_name,
                    "role": role_key,
                    "price": price_val,
                    "chg_1d": chg_1d,
                    "chg_7d": chg_7d,
                    "daily_isk": d_isk,
                    "contribution": round(contrib_map.get(tid, 0.0), 2),
                }
            )

        if role_key == "material":
            rows.sort(
                key=lambda r: (
                    -mat_weight_hint.get(int(r["type_id"]), 0.0),
                    -float(r["daily_isk"]),
                    int(r["type_id"]),
                )
            )
            result = rows[:cap]
            for r in result:
                r["build_cost"] = None
                r["margin_pct"] = None
            return result

        rows.sort(
            key=lambda r: (
                -float(r["daily_isk"]),
                -(float(r["price"]) if r["price"] is not None else 0.0),
                int(r["type_id"]),
            )
        )
        result = rows[:cap]
        prod_ids = [int(r["type_id"]) for r in result]
        prod_prices: dict[int, float | None] = {
            int(r["type_id"]): (float(r["price"]) if r["price"] is not None else None) for r in result
        }
        margin_map = _batch_manufacturing_margins(conn, prod_ids, region_id, prod_prices)
        for r in result:
            bc, mp = margin_map.get(int(r["type_id"]), (None, None))
            r["build_cost"] = bc
            r["margin_pct"] = mp
        return result


#: 宏观行业矩阵 6 大板块定义（每类默认展示 6-8 个核心代表，并支持展开查看全部成分）
_MACRO_SECTOR_DEFS: tuple[dict[str, Any], ...] = (
    {"key": "minerals", "name": "基础矿物", "group_ids": (18,), "benchmark_limit": 8},
    {"key": "moon_reactions", "name": "月矿与反应材", "group_ids": (427, 428, 429, 712, 974), "benchmark_limit": 8},
    {"key": "pi", "name": "行星产物 PI", "category_id": 43, "benchmark_limit": 8},
    {"key": "ice_fuel", "name": "冰矿与燃料块", "group_ids": (423, 1136), "benchmark_limit": 8},
    {
        "key": "plex_sp",
        "name": "PLEX 与技能生态",
        "type_ids": (44992, 40519, 40520, 45635),
        "include_accelerators": True,
        "benchmark_limit": 6,
    },
    {"key": "consumables", "name": "弹药与消耗品", "category_id": 8, "benchmark_limit": 8},
)

_MACRO_MATRIX_CACHE: OrderedDict[tuple[int, str], tuple[float, dict[str, Any]]] = OrderedDict()
_MACRO_MATRIX_TTL_SEC = 600.0
_MACRO_MATRIX_MAX_SIZE = 16


def clear_market_chain_caches() -> None:
    """清空市场产业链服务的进程级只读缓存（同步新行情后调用）。"""
    global _ACCEL_TYPE_CACHE
    _MACRO_MATRIX_CACHE.clear()
    _ACCEL_TYPE_CACHE = None


def get_macro_sector_matrix(region_id: int = JITA_RID, _db=None) -> dict[str, Any]:
    """计算 6 大宏观板块的成交额加权 1d / 7d / 30d / 90d 涨跌矩阵与基准标的（带锚点日期缓存）。"""
    conn_mgr = _db or get_db()
    with conn_mgr.connect("mkt", "ref") as conn:
        has_hist = _table_exists(conn, "price_history")
        has_ref = _table_exists_in(conn, "ref", "item")
        if not has_hist or not has_ref:
            return {"region_id": region_id, "updated_date": None, "sectors": []}

        anchor = _latest_history_date(conn, region_id) or _latest_history_date(conn, PLEX_REGION_ID)
        if anchor is None:
            return {"region_id": region_id, "updated_date": None, "sectors": []}

        cache_key = (int(region_id), anchor.isoformat())
        if _db is None and cache_key in _MACRO_MATRIX_CACHE:
            cached_ts, cached_val = _MACRO_MATRIX_CACHE[cache_key]
            if (time.monotonic() - cached_ts) < _MACRO_MATRIX_TTL_SEC:
                _MACRO_MATRIX_CACHE.move_to_end(cache_key)
                return cached_val
            _MACRO_MATRIX_CACHE.pop(cache_key, None)

        cols = _item_columns(conn)
        has_zh = "zh_name" in cols
        has_en = "en_name" in cols
        has_grp = "group_id" in cols
        has_cat = "category_id" in cols

        sector_items: dict[str, list[int]] = {}
        sector_names: dict[int, str] = {}
        all_tids: set[int] = set()

        name_expr = (
            "COALESCE(NULLIF(zh_name, ''), NULLIF(en_name, ''), CAST(type_id AS TEXT))"
            if (has_zh and has_en)
            else ("COALESCE(NULLIF(zh_name, ''), CAST(type_id AS TEXT))" if has_zh else "CAST(type_id AS TEXT)")
        )

        for sec in _MACRO_SECTOR_DEFS:
            skey = str(sec["key"])
            sql: str | None = None
            params: tuple[Any, ...] = ()
            if "type_ids" in sec:
                tlist = tuple(sec["type_ids"])
                ph = ",".join("?" * len(tlist))
                sql = f"SELECT type_id, {name_expr} FROM ref.item WHERE type_id IN ({ph})"
                params = tlist
            elif "group_ids" in sec and has_grp:
                glist = tuple(sec["group_ids"])
                ph = ",".join("?" * len(glist))
                sql = f"SELECT type_id, {name_expr} FROM ref.item WHERE group_id IN ({ph})"
                params = glist
            elif "category_id" in sec and has_cat:
                sql = f"SELECT type_id, {name_expr} FROM ref.item WHERE category_id = ?"
                params = (int(sec["category_id"]),)

            tids_for_sec: list[int] = []
            if sql is not None:
                for tid_raw, nm_raw in conn.execute(sql, params).fetchall():
                    tid_i = int(tid_raw)
                    tids_for_sec.append(tid_i)
                    sector_names[tid_i] = str(nm_raw or tid_i)
                    all_tids.add(tid_i)
            if sec.get("include_accelerators"):
                for tid_i, nm_raw, _en in _get_cached_accelerator_types(conn)[:12]:
                    if tid_i not in tids_for_sec:
                        tids_for_sec.append(tid_i)
                        sector_names[tid_i] = str(nm_raw or tid_i)
                        all_tids.add(tid_i)
            sector_items[skey] = tids_for_sec

        start_180 = (anchor - timedelta(days=179)).isoformat()
        start_30 = (anchor - timedelta(days=29)).isoformat()
        end_s = anchor.isoformat()

        hist_map: dict[int, list[tuple[str, float, float]]] = {}
        turn_30_map: dict[int, float] = {}
        for chunk in _chunks(sorted(all_tids)):
            ph = ",".join("?" * len(chunk))
            for tid_raw, day_raw, avg_raw, vol_raw in conn.execute(
                f"""SELECT type_id, date, average, volume FROM price_history
                    WHERE region_id = ? AND type_id IN ({ph}) AND date BETWEEN ? AND ? AND average > 0
                    ORDER BY type_id, date""",
                (region_id, *chunk, start_180, end_s),
            ).fetchall():
                tid_i = int(tid_raw)
                day_s = str(day_raw)[:10]
                avg_f = float(avg_raw or 0.0)
                vol_f = float(vol_raw or 0.0)
                hist_map.setdefault(tid_i, []).append((day_s, avg_f, vol_f))
                if day_s >= start_30:
                    turn_30_map[tid_i] = turn_30_map.get(tid_i, 0.0) + avg_f * vol_f

        # PLEX 全域市场兜底
        if PLEX_TYPE_ID not in hist_map and region_id != PLEX_REGION_ID:
            for day_raw, avg_raw, vol_raw in conn.execute(
                """SELECT date, average, volume FROM price_history
                   WHERE region_id = ? AND type_id = ? AND date BETWEEN ? AND ? AND average > 0
                   ORDER BY date""",
                (PLEX_REGION_ID, PLEX_TYPE_ID, start_180, end_s),
            ).fetchall():
                day_s = str(day_raw)[:10]
                avg_f = float(avg_raw or 0.0)
                vol_f = float(vol_raw or 0.0)
                hist_map.setdefault(PLEX_TYPE_ID, []).append((day_s, avg_f, vol_f))
                if day_s >= start_30:
                    turn_30_map[PLEX_TYPE_ID] = turn_30_map.get(PLEX_TYPE_ID, 0.0) + avg_f * vol_f

        sectors_out: list[dict[str, Any]] = []
        for sec in _MACRO_SECTOR_DEFS:
            skey = str(sec["key"])
            tids_for_sec = sector_items.get(skey, [])
            item_stats: list[dict[str, Any]] = []

            w_num = {1: 0.0, 7: 0.0, 30: 0.0, 90: 0.0}
            w_den = {1: 0.0, 7: 0.0, 30: 0.0, 90: 0.0}
            total_daily_isk = 0.0

            for tid in tids_for_sec:
                pts = hist_map.get(tid)
                if not pts:
                    continue
                d_isk = turn_30_map.get(tid, 0.0) / 30.0
                total_daily_isk += d_isk
                weight = d_isk if d_isk > 0 else 1.0
                dp_map = {d: p for d, p, _ in pts}
                c1: float | None = None
                if len(pts) >= 2 and pts[-2][1] > 0:
                    c1 = round((pts[-1][1] / pts[-2][1] - 1.0) * 100.0, 2)
                c7 = _pct_change_from_series(dp_map, anchor, 7)
                c30 = _pct_change_from_series(dp_map, anchor, 30)
                c90 = _pct_change_from_series(dp_map, anchor, 90)
                for win, val in ((1, c1), (7, c7), (30, c30), (90, c90)):
                    if val is not None:
                        w_num[win] += weight * val
                        w_den[win] += weight
                item_stats.append(
                    {
                        "type_id": tid,
                        "name": sector_names.get(tid, str(tid)),
                        "price": round(pts[-1][1], 2),
                        "chg_1d": c1,
                        "chg_7d": c7,
                        "chg_30d": c30,
                        "daily_isk": round(d_isk, 2),
                    }
                )

            item_stats.sort(key=lambda x: (-float(x["daily_isk"]), int(x["type_id"])))
            for it in item_stats:
                it["weight_pct"] = (
                    round(float(it["daily_isk"]) / total_daily_isk * 100.0, 2) if total_daily_isk > 0 else 0.0
                )
            bench_limit = int(sec.get("benchmark_limit") or 8)
            sectors_out.append(
                {
                    "key": skey,
                    "name": str(sec["name"]),
                    "item_count": len(item_stats),
                    "daily_isk_30d": round(total_daily_isk, 2),
                    "chg_1d": round(w_num[1] / w_den[1], 2) if w_den[1] > 0 else None,
                    "chg_7d": round(w_num[7] / w_den[7], 2) if w_den[7] > 0 else None,
                    "chg_30d": round(w_num[30] / w_den[30], 2) if w_den[30] > 0 else None,
                    "chg_90d": round(w_num[90] / w_den[90], 2) if w_den[90] > 0 else None,
                    "benchmarks": item_stats[:bench_limit],
                    "all_items": item_stats[:40],
                }
            )

        result = {
            "region_id": region_id,
            "updated_date": anchor.isoformat(),
            "sectors": sectors_out,
        }
        if _db is None:
            _MACRO_MATRIX_CACHE[cache_key] = (time.monotonic(), result)
            _MACRO_MATRIX_CACHE.move_to_end(cache_key)
            while len(_MACRO_MATRIX_CACHE) > _MACRO_MATRIX_MAX_SIZE:
                _MACRO_MATRIX_CACHE.popitem(last=False)
        return result


#: 原料回调信号适用的 group_id / category_id（矿物、月矿/反应材、冰矿/燃料块、材料与行星产物 PI）
_MATERIAL_GROUP_IDS: frozenset[int] = frozenset({18, 423, 427, 428, 429, 712, 974, 1136})
_MATERIAL_CATEGORY_IDS: frozenset[int] = frozenset({4, 43})


def get_filtered_movers(
    region_id: int = JITA_RID,
    min_daily_isk: float = 500_000_000.0,
    sales_tax_pct: float | None = None,
    broker_fee_pct: float | None = None,
    limit: int = 20,
    _db=None,
) -> dict[str, Any]:
    """交易机会信号 v2（兼容旧版 `gainers`/`losers`/`spread_expanders` 键并新增 3 类信号）。

    新增信号列表：
    - `pullback_materials`: 高流动性原料（矿物/PI/月矿/反应材/冰矿）近 7 日回调 `chg_7d <= -2.0%`
    - `volume_spikes`: 高流动性物品今日成交量 / 近 7 日均量 `>= 2.0x`
    - `net_spread_ops`: 高流动性物品扣税净价差 `spread_pct - (sales_tax + 2*broker_fee) >= 4.0%`
    """
    from core.eve_formulas import BROKER_FEE_BASE, SALES_TAX_BASE

    tax_pct = float(SALES_TAX_BASE) if sales_tax_pct is None else max(0.0, float(sales_tax_pct))
    broker_pct = float(BROKER_FEE_BASE) if broker_fee_pct is None else max(0.0, float(broker_fee_pct))
    fee_total_pct = tax_pct + 2.0 * broker_pct
    top = max(0, int(limit))
    min_d = max(0.0, float(min_daily_isk))

    def _empty() -> dict[str, Any]:
        return {
            "gainers": [],
            "losers": [],
            "spread_expanders": [],
            "pullback_materials": [],
            "volume_spikes": [],
            "net_spread_ops": [],
            "min_daily_isk": min_d,
            "sales_tax_pct": tax_pct,
            "broker_fee_pct": broker_pct,
        }

    conn_mgr = _db or get_db()
    with conn_mgr.connect("mkt", "ref") as conn:
        if not _table_exists(conn, "price_history"):
            return _empty()

        anchor = _latest_history_date(conn, region_id)
        if anchor is None:
            return _empty()

        start_30 = (anchor - timedelta(days=29)).isoformat()
        end_s = anchor.isoformat()

        rows = conn.execute(
            """SELECT type_id, date, average, volume FROM price_history
               WHERE region_id = ? AND date BETWEEN ? AND ? AND average > 0
               ORDER BY type_id, date""",
            (region_id, start_30, end_s),
        ).fetchall()
        if not rows:
            return _empty()

        by_type: dict[int, list[tuple[str, float, float]]] = {}
        for tid_raw, day_raw, avg_raw, vol_raw in rows:
            by_type.setdefault(int(tid_raw), []).append(
                (str(day_raw)[:10], float(avg_raw or 0.0), float(vol_raw or 0.0))
            )

        # 读取最新挂单价差
        spread_map: dict[int, tuple[float, float]] = {}
        if _table_exists(conn, "market_prices"):
            for tid_raw, buy_raw, sell_raw in conn.execute(
                "SELECT type_id, buy_price, sell_price FROM market_prices WHERE region_id = ?",
                (region_id,),
            ).fetchall():
                bp = float(buy_raw or 0.0)
                sp = float(sell_raw or 0.0)
                if sp > 0 and bp > 0 and sp >= bp:
                    raw_spread = (sp - bp) / sp * 100.0
                    net_spread = raw_spread - fee_total_pct
                    spread_map[int(tid_raw)] = (raw_spread, net_spread)

        # 识别原料类物品
        material_ids: set[int] = set()
        if _table_exists_in(conn, "ref", "item"):
            cols = _item_columns(conn)
            has_grp = "group_id" in cols
            has_cat = "category_id" in cols
            if has_grp or has_cat:
                sel_g = "group_id" if has_grp else "NULL"
                sel_c = "category_id" if has_cat else "NULL"
                for chunk in _chunks(sorted(by_type.keys())):
                    ph = ",".join("?" * len(chunk))
                    for tid_raw, grp_raw, cat_raw in conn.execute(
                        f"SELECT type_id, {sel_g}, {sel_c} FROM ref.item WHERE type_id IN ({ph})",
                        chunk,
                    ).fetchall():
                        grp_i = int(grp_raw) if grp_raw is not None else -1
                        cat_i = int(cat_raw) if cat_raw is not None else -1
                        if grp_i in _MATERIAL_GROUP_IDS or cat_i in _MATERIAL_CATEGORY_IDS:
                            material_ids.add(int(tid_raw))

        qualified: list[dict[str, Any]] = []
        for tid, day_rows in by_type.items():
            daily_isk = sum(avg * vol for _d, avg, vol in day_rows) / 30.0
            if daily_isk < min_d:
                continue

            latest_price = day_rows[-1][1]
            latest_vol = day_rows[-1][2]
            dp_map = {d: p for d, p, _v in day_rows}
            chg_7d = _pct_change_from_series(dp_map, anchor, 7)

            # 今日量 vs 近 7 日均量（优先剔除今日避免自稀释）
            prev_vols = [v for _d, _a, v in day_rows[-8:-1] if v > 0]
            if not prev_vols:
                prev_vols = [v for _d, _a, v in day_rows[-7:] if v > 0]
            avg_vol_7d = (sum(prev_vols) / len(prev_vols)) if prev_vols else 0.0
            vol_ratio = (latest_vol / avg_vol_7d) if avg_vol_7d > 0 else None

            spread_pair = spread_map.get(tid)
            spread_pct = round(spread_pair[0], 2) if spread_pair is not None else None
            net_spread_pct = round(spread_pair[1], 2) if spread_pair is not None else None
            min_30d = min(p for _d, p, _v in day_rows if p > 0)

            qualified.append(
                {
                    "type_id": tid,
                    "name": str(tid),
                    "chg_pct": chg_7d if chg_7d is not None else 0.0,
                    "chg_7d": chg_7d,
                    "price": round(latest_price, 2),
                    "daily_isk": round(daily_isk, 2),
                    "vol_ratio": round(vol_ratio, 2) if vol_ratio is not None else None,
                    "volume_ratio": round(vol_ratio, 2) if vol_ratio is not None else None,
                    "spread_pct": spread_pct,
                    "net_spread_pct": net_spread_pct,
                    "is_thin": len(day_rows) < 5,
                    "is_material": tid in material_ids,
                    "near_30d_low": latest_price <= min_30d * 1.05,
                    "signal_note": "",
                }
            )

        def _clone(row: dict[str, Any], note: str = "") -> dict[str, Any]:
            out = {k: v for k, v in row.items() if k not in ("is_material", "near_30d_low")}
            out["signal_note"] = note
            return out

        gainers = [
            _clone(r)
            for r in sorted(
                (r for r in qualified if r["chg_7d"] is not None and r["chg_7d"] > 0),
                key=lambda r: (-float(r["chg_7d"]), int(r["type_id"])),
            )[:top]
        ]
        losers = [
            _clone(r)
            for r in sorted(
                (r for r in qualified if r["chg_7d"] is not None and r["chg_7d"] < 0),
                key=lambda r: (float(r["chg_7d"]), int(r["type_id"])),
            )[:top]
        ]
        spread_expanders = [
            _clone(r)
            for r in sorted(
                (r for r in qualified if r["spread_pct"] is not None and r["spread_pct"] > 0),
                key=lambda r: (-float(r["spread_pct"]), -float(r["daily_isk"]), int(r["type_id"])),
            )[:top]
        ]
        pullback_materials = [
            _clone(
                r,
                "近7日回调，接近30日低位" if r["near_30d_low"] else f"近7日回调 {float(r['chg_7d']):.1f}%",
            )
            for r in sorted(
                (r for r in qualified if r["is_material"] and r["chg_7d"] is not None and r["chg_7d"] <= -2.0),
                key=lambda r: (float(r["chg_7d"]), int(r["type_id"])),
            )[:top]
        ]
        volume_spikes = [
            _clone(r, f"放量 {float(r['volume_ratio']):.1f}x")
            for r in sorted(
                (r for r in qualified if r["volume_ratio"] is not None and r["volume_ratio"] >= 2.0),
                key=lambda r: (-float(r["volume_ratio"]), -float(r["daily_isk"]), int(r["type_id"])),
            )[:top]
        ]
        net_spread_ops = [
            _clone(r, f"扣税净价差 +{float(r['net_spread_pct']):.1f}%")
            for r in sorted(
                (r for r in qualified if r["net_spread_pct"] is not None and r["net_spread_pct"] >= 4.0),
                key=lambda r: (-float(r["net_spread_pct"]), -float(r["daily_isk"]), int(r["type_id"])),
            )[:top]
        ]

        buckets = (gainers, losers, spread_expanders, pullback_materials, volume_spikes, net_spread_ops)
        all_ids = sorted({int(r["type_id"]) for b in buckets for r in b})
        if all_ids:
            names = _resolve_names_ref(conn_mgr, all_ids)
            for b in buckets:
                for row in b:
                    row["name"] = names.get(int(row["type_id"]), str(row["type_id"]))

        return {
            "gainers": gainers,
            "losers": losers,
            "spread_expanders": spread_expanders,
            "pullback_materials": pullback_materials,
            "volume_spikes": volume_spikes,
            "net_spread_ops": net_spread_ops,
            "min_daily_isk": min_d,
            "sales_tax_pct": tax_pct,
            "broker_fee_pct": broker_pct,
        }


def get_plan_cost_impacts(
    region_id: int = JITA_RID,
    limit: int = 20,
    _db=None,
) -> list[dict[str, Any]]:
    """我的生产计划成本冲击 v2：对比每个活跃计划近 7 日 BOM 成本变动与产物价格变动。

    返回按 `|bom_delta_isk|` 降序排列的列表；无计划或缺表时安全返回 `[]`。
    """
    from core.constants import PLAN_ACTIVE_STATUSES

    conn_mgr = _db or get_db()
    with conn_mgr.connect("user", "mkt", "ref", "bp") as conn:
        if not _table_exists_in(conn, "main", "production_plans"):
            return []
        has_hist = _table_exists(conn, "price_history", schema="mkt")
        has_mp = _table_exists(conn, "market_prices", schema="mkt")
        has_bp = _table_exists_in(conn, "bp", "blueprint_products") and _table_exists_in(
            conn, "bp", "blueprint_materials"
        )
        if not has_bp or (not has_hist and not has_mp):
            return []

        plan_cols = {str(r[1]) for r in conn.execute("PRAGMA main.table_info(production_plans)").fetchall()}
        sel_name = "product_name" if "product_name" in plan_cols else "''"
        sel_me = "me_level" if "me_level" in plan_cols else "0"
        sel_act = "activity" if "activity" in plan_cols else "'manufacturing'"
        sel_id = "id" if "id" in plan_cols else "rowid"

        if "status" in plan_cols:
            ph = ",".join("?" * len(PLAN_ACTIVE_STATUSES))
            plans = conn.execute(
                f"SELECT {sel_id}, product_type_id, {sel_name}, runs, {sel_me}, {sel_act} "
                f"FROM production_plans WHERE status IN ({ph})",
                tuple(PLAN_ACTIVE_STATUSES),
            ).fetchall()
        else:
            plans = conn.execute(
                f"SELECT {sel_id}, product_type_id, {sel_name}, runs, {sel_me}, {sel_act} FROM production_plans"
            ).fetchall()

        if not plans:
            return []

        act_to_pids: dict[str, set[int]] = {}
        for _pid_raw, prod_raw, _pname_raw, _runs_raw, _me_raw, act_raw in plans:
            if prod_raw:
                act = str(act_raw or "manufacturing").strip() or "manufacturing"
                act_to_pids.setdefault(act, set()).add(int(prod_raw))
        bp_lookup: dict[tuple[int, str], tuple[int, int]] = {}
        for act, pids in act_to_pids.items():
            for pid_k, bp_info in _batch_blueprint_products(conn, sorted(pids), act).items():
                bp_lookup[(pid_k, act)] = bp_info

        bp_mats_map: dict[tuple[int, str], list[tuple[int, float]]] = {}
        act_to_bpids: dict[str, set[int]] = {}
        for (_pid_k, act), (bp_tid, _out_q) in bp_lookup.items():
            act_to_bpids.setdefault(act, set()).add(bp_tid)
        for act, bp_ids in act_to_bpids.items():
            for chunk in _chunks(sorted(bp_ids)):
                bph = ",".join("?" * len(chunk))
                for bp_tid_raw, mat_raw, mqty_raw in conn.execute(
                    f"SELECT blueprint_type_id, material_type_id, quantity FROM bp.blueprint_materials "
                    f"WHERE activity = ? AND blueprint_type_id IN ({bph})",
                    (act, *chunk),
                ).fetchall():
                    if bp_tid_raw is not None and mat_raw is not None:
                        qty_f = float(mqty_raw or 0.0)
                        if qty_f > 0:
                            bp_mats_map.setdefault((int(bp_tid_raw), act), []).append((int(mat_raw), qty_f))

        plan_specs: list[dict[str, Any]] = []
        all_tids: set[int] = set()
        for pid_raw, prod_raw, pname_raw, runs_raw, me_raw, act_raw in plans:
            if not prod_raw:
                continue
            prod_tid = int(prod_raw)
            runs_f = max(1.0, float(runs_raw or 1))
            me_lvl = max(0.0, min(10.0, float(me_raw or 0)))
            me_factor = 1.0 - me_lvl / 100.0
            act = str(act_raw or "manufacturing").strip() or "manufacturing"
            bp_info = bp_lookup.get((prod_tid, act))
            if not bp_info:
                continue
            bp_tid, out_qty = bp_info
            mats = bp_mats_map.get((bp_tid, act), [])
            if not mats:
                continue
            mat_list = [(mid, float(max(runs_f, math.ceil(base_qty * runs_f * me_factor)))) for mid, base_qty in mats]
            all_tids.add(prod_tid)
            for mid, _q in mat_list:
                all_tids.add(mid)
            plan_specs.append(
                {
                    "plan_id": int(pid_raw or 0),
                    "product_type_id": prod_tid,
                    "product_name": str(pname_raw or "").strip(),
                    "runs": int(runs_f) if runs_f.is_integer() else round(runs_f, 2),
                    "runs_f": runs_f,
                    "out_qty": max(1, int(out_qty or 1)),
                    "me": int(me_lvl) if me_lvl.is_integer() else round(me_lvl, 1),
                    "activity": act,
                    "materials": mat_list,
                }
            )

        if not plan_specs:
            return []

        anchor = _latest_history_date(conn, region_id, schema="mkt") if has_hist else date.today()
        if anchor is None:
            anchor = date.today()
        target_7d = (anchor - timedelta(days=7)).isoformat()
        start_scan = (anchor - timedelta(days=14)).isoformat()
        end_scan = anchor.isoformat()

        hist_map: dict[int, list[tuple[str, float]]] = {}
        if has_hist:
            for chunk in _chunks(sorted(all_tids)):
                ph = ",".join("?" * len(chunk))
                for tid_raw, day_raw, avg_raw in conn.execute(
                    f"""SELECT type_id, date, average FROM mkt.price_history
                        WHERE region_id = ? AND type_id IN ({ph}) AND date BETWEEN ? AND ? AND average > 0
                        ORDER BY type_id, date""",
                    (region_id, *chunk, start_scan, end_scan),
                ).fetchall():
                    hist_map.setdefault(int(tid_raw), []).append((str(day_raw)[:10], float(avg_raw)))

        mp_sell: dict[int, float] = {}
        if has_mp:
            for chunk in _chunks(sorted(all_tids)):
                ph = ",".join("?" * len(chunk))
                for tid_raw, sell_raw in conn.execute(
                    f"SELECT type_id, sell_price FROM mkt.market_prices WHERE region_id = ? AND type_id IN ({ph})",
                    (region_id, *chunk),
                ).fetchall():
                    sf = float(sell_raw or 0.0)
                    if sf > 0:
                        mp_sell[int(tid_raw)] = sf

        def _pair_prices(tid: int) -> tuple[float | None, float | None]:
            pts = hist_map.get(tid, [])
            p_now: float | None = pts[-1][1] if pts else mp_sell.get(tid)
            p_7d: float | None = None
            if pts:
                before = [p for d, p in pts if d <= target_7d]
                p_7d = before[-1] if before else pts[0][1]
            return p_now, p_7d

        names = _resolve_names_ref(conn_mgr, sorted(all_tids))
        results: list[dict[str, Any]] = []
        for spec in plan_specs:
            prod_tid = int(spec["product_type_id"])
            runs_f = float(spec["runs_f"])
            out_qty = int(spec["out_qty"])
            bom_cost_now = 0.0
            bom_cost_7d = 0.0
            bom_delta_isk = 0.0

            top_driver_tid: int | None = None
            top_driver_delta = 0.0
            top_driver_chg: float | None = None

            for mid, eff_qty in spec["materials"]:
                m_now, m_7d = _pair_prices(mid)
                if m_now is None or m_now <= 0:
                    continue
                bom_cost_now += eff_qty * m_now
                if m_7d is not None and m_7d > 0:
                    mat_d = eff_qty * (m_now - m_7d)
                    bom_cost_7d += eff_qty * m_7d
                    bom_delta_isk += mat_d
                    if top_driver_tid is None or abs(mat_d) > abs(top_driver_delta):
                        top_driver_tid = mid
                        top_driver_delta = mat_d
                        top_driver_chg = round((m_now / m_7d - 1.0) * 100.0, 2)
                else:
                    bom_cost_7d += eff_qty * m_now

            prod_now, prod_7d = _pair_prices(prod_tid)
            prod_delta_isk: float | None = None
            prod_chg_7d: float | None = None
            if prod_now is not None and prod_7d is not None and prod_7d > 0:
                prod_delta_isk = round(prod_now - prod_7d, 2)
                prod_chg_7d = round((prod_now / prod_7d - 1.0) * 100.0, 2)

            bom_delta_pct: float | None = round(bom_delta_isk / bom_cost_7d * 100.0, 2) if bom_cost_7d > 0 else None
            net_impact_isk = round((prod_delta_isk or 0.0) * out_qty * runs_f - bom_delta_isk, 2)
            disp_name = spec["product_name"] or names.get(prod_tid, str(prod_tid))

            results.append(
                {
                    "plan_id": int(spec["plan_id"]),
                    "product_type_id": prod_tid,
                    "product_name": disp_name,
                    "plan_name": disp_name,
                    "runs": spec["runs"],
                    "out_qty": out_qty,
                    "me": spec["me"],
                    "bom_cost_now": round(bom_cost_now, 2),
                    "bom_delta_isk": round(bom_delta_isk, 2),
                    "bom_delta_pct": bom_delta_pct,
                    "product_price_now": round(prod_now, 2) if prod_now is not None else None,
                    "product_delta_isk": prod_delta_isk,
                    "product_chg_7d": prod_chg_7d,
                    "net_impact_isk": net_impact_isk,
                    "top_driver_type_id": top_driver_tid,
                    "top_driver_name": names.get(top_driver_tid, str(top_driver_tid))
                    if top_driver_tid is not None
                    else "",
                    "top_driver_chg_7d": top_driver_chg,
                    "top_driver_chg_pct": top_driver_chg,
                    "top_driver_delta_isk": round(top_driver_delta, 2) if top_driver_tid is not None else 0.0,
                }
            )

        results.sort(key=lambda r: (-abs(float(r["bom_delta_isk"])), int(r["plan_id"])))
        return results[: max(0, int(limit))]


_LAST_SP_SIGN: dict[int, int] = {}


def get_item_industrial_anchors(
    type_id: int,
    region_id: int = JITA_RID,
    hangar_id: int | None = None,
    *,
    _db=None,
) -> list[dict[str, Any]]:
    """返回指定物品的 K 线工业成本与持仓参考线（`FLineChart` 兼容 `refLines` 列表）。

    每项格式：`{"value": float, "label": str, "color": str, "kind": str}`，最多包含 4 类锚点：
    1. 「持仓均价」 (`kind="holding"`): 来自 `inventory_items` 加权平均成本
    2. 「BOM 造价」 (`kind="bom"`): 来自 `bom_cost_engine.get_item_bom_cost`
    3. 「进料预警」 (`kind="buy_alert"`): 来自 `watchlist_items.price_threshold_buy`
    4. 「止盈预警」 (`kind="sell_alert"`): 来自 `watchlist_items.price_threshold_sell`
    """
    tid = int(type_id)
    rid = int(region_id)
    if tid <= 0:
        return []

    anchors: list[dict[str, Any]] = []
    conn_mgr = _db or get_db()

    # 1) 持仓均价 & 3) 进料/止盈预警（均在 user 库）
    try:
        with conn_mgr.connect("user") as uconn:
            if _table_exists(uconn, "inventory_items"):
                if hangar_id is not None:
                    row = uconn.execute(
                        """SELECT SUM(quantity * COALESCE(cost_price, 0)) / NULLIF(SUM(quantity), 0)
                           FROM inventory_items
                           WHERE type_id = ? AND hangar_id = ? AND quantity > 0""",
                        (tid, int(hangar_id)),
                    ).fetchone()
                else:
                    row = uconn.execute(
                        """SELECT SUM(quantity * COALESCE(cost_price, 0)) / NULLIF(SUM(quantity), 0)
                           FROM inventory_items
                           WHERE type_id = ? AND quantity > 0""",
                        (tid,),
                    ).fetchone()
                if row and row[0] and float(row[0]) > 0:
                    anchors.append(
                        {
                            "value": round(float(row[0]), 2),
                            "label": "持仓均价",
                            "color": "#8be9fd",
                            "kind": "holding",
                        }
                    )

            if _table_exists(uconn, "watchlist_items"):
                wrow = uconn.execute(
                    """SELECT price_threshold_buy, price_threshold_sell
                       FROM watchlist_items
                       WHERE type_id = ? AND region_id = ?
                       ORDER BY id DESC LIMIT 1""",
                    (tid, rid),
                ).fetchone()
                if wrow:
                    buy_th = float(wrow[0] or 0.0)
                    sell_th = float(wrow[1] or 0.0)
                    if buy_th > 0:
                        anchors.append(
                            {
                                "value": round(buy_th, 2),
                                "label": "进料预警",
                                "color": "#50fa7b",
                                "kind": "buy_alert",
                            }
                        )
                    if sell_th > 0:
                        anchors.append(
                            {
                                "value": round(sell_th, 2),
                                "label": "止盈预警",
                                "color": "#ff5555",
                                "kind": "sell_alert",
                            }
                        )
    except Exception:
        pass

    # 2) BOM 造价
    try:
        from services.bom_cost_engine import get_item_bom_cost

        bom = get_item_bom_cost(tid, region_id=rid, _db=conn_mgr)
        if bom and float(bom.get("total_unit_cost") or 0.0) > 0:
            anchors.append(
                {
                    "value": round(float(bom["total_unit_cost"]), 2),
                    "label": "BOM 造价",
                    "color": "#ffb86c",
                    "kind": "bom",
                }
            )
    except Exception:
        pass

    return anchors


_TRIGGER_LAST_FIRED: dict[tuple[int, str, int, str], tuple[float, float]] = {}
_TRIGGER_LOCK = threading.Lock()
_TRIGGER_COOLDOWN_SECONDS = 1800.0


def _should_fire_persistent_trigger(
    key: tuple[int, str, int, str],
    value: float,
    now_ts: float,
    *,
    min_delta: float,
    cooldown: float = _TRIGGER_COOLDOWN_SECONDS,
) -> bool:
    """持久化告警去抖：30 分钟冷却期内若数值变化未达阈值则抑制重复触发。"""
    with _TRIGGER_LOCK:
        prev = _TRIGGER_LAST_FIRED.get(key)
        if prev is None:
            _TRIGGER_LAST_FIRED[key] = (now_ts, value)
            return True
        last_ts, last_val = prev
        if (now_ts - last_ts) >= cooldown or abs(value - last_val) >= min_delta:
            _TRIGGER_LAST_FIRED[key] = (now_ts, value)
            return True
        return False


def compute_ai_alert_triggers(
    region_id: int = JITA_RID,
    hangar_id: int | None = None,
    *,
    _db=None,
) -> dict[str, Any]:
    """0-Token 纯本地规则引擎：检测 4 类高价值工业/市场异动触发器。

    1. 关注列表阈值触发（买价 ≤ 阈值 / 卖价 ≥ 阈值）
    2. 活跃生产计划主料近 7 日涨幅 ≥ 5%（复用 `get_plan_cost_impacts`）
    3. 脑浆农场月度净利润符号翻转或显著盈亏状态（复用 `get_economic_barometer`）
    4. 动态产业链工业剪刀差突破 ±3pp（复用 `get_dynamic_chains`）

    返回 `{"count": int, "triggers": list[dict], "summary": str}`（`triggers` 最多 8 条）。
    """
    rid = int(region_id)
    _ = hangar_id
    conn_mgr = _db or get_db()
    triggers: list[dict[str, Any]] = []
    now_ts = time.monotonic()

    # 1) Watchlist threshold breach
    try:
        with conn_mgr.connect("user", "mkt", "ref") as conn:
            if _table_exists_in(conn, "main", "watchlist_items") and _table_exists(conn, "market_prices", schema="mkt"):
                rows = conn.execute(
                    """SELECT wi.type_id, wi.price_threshold_buy, wi.price_threshold_sell,
                              mp.buy_price, mp.sell_price, i.zh_name
                       FROM watchlist_items wi
                       LEFT JOIN mkt.market_prices mp
                         ON mp.type_id = wi.type_id
                        AND mp.region_id = wi.region_id
                        AND mp.fetch_time = (
                            SELECT MAX(mp2.fetch_time)
                            FROM mkt.market_prices mp2
                            WHERE mp2.type_id = wi.type_id AND mp2.region_id = wi.region_id
                        )
                       LEFT JOIN ref.item i ON i.type_id = wi.type_id
                       WHERE wi.region_id = ?""",
                    (rid,),
                ).fetchall()
                for tid_raw, buy_th_raw, sell_th_raw, buy_p_raw, sell_p_raw, zh_raw in rows:
                    name = str(zh_raw or tid_raw)
                    buy_p = float(buy_p_raw or 0.0)
                    sell_p = float(sell_p_raw or 0.0)
                    buy_th = float(buy_th_raw or 0.0)
                    sell_th = float(sell_th_raw or 0.0)
                    if buy_th > 0 and buy_p > 0 and buy_p <= buy_th:
                        triggers.append(
                            {
                                "kind": "watchlist_buy",
                                "severity": "info",
                                "type_id": int(tid_raw),
                                "title": f"{name} 触及进料预警",
                                "detail": f"买价 {buy_p:,.2f} ≤ 阈值 {buy_th:,.2f}",
                            }
                        )
                    if sell_th > 0 and sell_p > 0 and sell_p >= sell_th:
                        triggers.append(
                            {
                                "kind": "watchlist_sell",
                                "severity": "warn",
                                "type_id": int(tid_raw),
                                "title": f"{name} 触及止盈预警",
                                "detail": f"卖价 {sell_p:,.2f} ≥ 阈值 {sell_th:,.2f}",
                            }
                        )
    except Exception:
        log.debug("compute_ai_alert_triggers: 关注列表阈值检测失败 (region_id=%s)", rid, exc_info=True)

    # 2) Active manufacturing plan primary material surge >= 5%
    try:
        impacts = get_plan_cost_impacts(region_id=rid, limit=10, _db=conn_mgr)
        for imp in impacts:
            chg = imp.get("top_driver_chg_7d")
            if chg is not None and float(chg) >= 5.0:
                driver_name = str(imp.get("top_driver_name") or imp.get("top_driver_type_id") or "主料")
                plan_name = str(imp.get("product_name") or imp.get("plan_name") or "")
                triggers.append(
                    {
                        "kind": "plan_material_surge",
                        "severity": "warn",
                        "type_id": int(imp.get("top_driver_type_id") or 0),
                        "title": f"计划「{plan_name}」主料 {driver_name} +{float(chg):.1f}%",
                        "detail": f"BOM 成本变动 {float(imp.get('bom_delta_isk') or 0.0):+,.0f} ISK",
                    }
                )
    except Exception:
        log.debug("compute_ai_alert_triggers: 活跃计划主料异动检测失败 (region_id=%s)", rid, exc_info=True)

    # 3) SP farm monthly net profit sign flip
    try:
        baro = get_economic_barometer(region_id=rid, _db=conn_mgr)
        sp_net = baro.get("skill_farm_monthly_net") if isinstance(baro, dict) else None
        if sp_net is not None:
            sp_val = float(sp_net)
            cur_sign = 1 if sp_val > 0 else (-1 if sp_val < 0 else 0)
            prev_sign = _LAST_SP_SIGN.get(rid)
            _LAST_SP_SIGN[rid] = cur_sign
            if prev_sign is not None and prev_sign != cur_sign:
                direction = "转正盈利" if cur_sign > 0 else ("转负亏损" if cur_sign < 0 else "归零")
                triggers.append(
                    {
                        "kind": "sp_farm_sign_flip",
                        "severity": "warn" if cur_sign < 0 else "info",
                        "type_id": SKILL_INJECTOR_TYPE_ID,
                        "title": f"脑浆农场月净利{direction}",
                        "detail": f"当前 {sp_val / 1e6:+,.1f}M ISK/月",
                    }
                )
            elif abs(sp_val) <= 50_000_000.0:
                if _should_fire_persistent_trigger(
                    (rid, "sp_farm_breakeven", SKILL_INJECTOR_TYPE_ID, ""),
                    sp_val,
                    now_ts,
                    min_delta=10_000_000.0,
                ):
                    triggers.append(
                        {
                            "kind": "sp_farm_breakeven",
                            "severity": "info",
                            "type_id": SKILL_INJECTOR_TYPE_ID,
                            "title": "脑浆农场逼近盈亏平衡线",
                            "detail": f"当前 {sp_val / 1e6:+,.1f}M ISK/月",
                        }
                    )
    except Exception:
        log.debug("compute_ai_alert_triggers: 脑浆农场盈亏检测失败 (region_id=%s)", rid, exc_info=True)

    # 4) Industrial scissors spread crossing ±3pp
    try:
        chains = get_dynamic_chains(region_id=rid, days=30, _db=conn_mgr)
        for ch in chains:
            s7 = ch.get("spread_7d")
            if s7 is not None and abs(float(s7)) >= 3.0:
                cname = str(ch.get("name") or ch.get("chain_key") or "")
                ckey = str(ch.get("chain_key") or ch.get("key") or cname)
                s_val = float(s7)
                if _should_fire_persistent_trigger(
                    (rid, "chain_spread_cross", 0, ckey),
                    s_val,
                    now_ts,
                    min_delta=1.0,
                ):
                    triggers.append(
                        {
                            "kind": "chain_spread_cross",
                            "severity": "info" if s_val > 0 else "warn",
                            "type_id": 0,
                            "title": f"{cname} 7日剪刀差 {s_val:+.2f}pp",
                            "detail": "成品与原料走势显著分化（≥ ±3pp）",
                        }
                    )
    except Exception:
        log.debug("compute_ai_alert_triggers: 产业链剪刀差检测失败 (region_id=%s)", rid, exc_info=True)

    _severity_rank = {"warn": 0, "info": 1}
    triggers.sort(key=lambda t: _severity_rank.get(str(t.get("severity") or ""), 2))
    top_triggers = triggers[:8]
    summary = " · ".join(t["title"] for t in top_triggers[:4]) if top_triggers else ""
    return {
        "count": len(triggers),
        "triggers": top_triggers,
        "summary": summary,
    }


__all__ = [
    "CHG_WINDOWS",
    "JITA_RID",
    "MARKET_CHAIN_DAILY_DDL",
    "MARKET_CHAIN_MEMBERS_DDL",
    "PLEX_REGION_ID",
    "compute_ai_alert_triggers",
    "get_affected_plan_alerts",
    "get_dynamic_chains",
    "get_economic_barometer",
    "get_filtered_movers",
    "get_item_industrial_anchors",
    "get_item_kline",
    "get_macro_sector_matrix",
    "get_plan_cost_impacts",
    "get_transmission_chain",
    "refresh_chain_daily",
    "search_chain_catalog",
]
