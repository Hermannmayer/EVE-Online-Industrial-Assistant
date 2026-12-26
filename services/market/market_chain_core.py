"""市场产业链核心模块：链定义、资格筛选、篮子权重、K 线构建与动态产业链查询。

由 `services/market_chain_service.py` 拆分而来，供上层门面与兄弟服务复用。
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from datetime import date, timedelta
from typing import Any

from core.logger import log
from services.industry.bom_expander import expand_bom
from services.infra.database_manager import get_db
from services.infra.name_resolver import resolve_item_names_batch

#: 吉他（The Forge）—— 与 `services.market.price_history.REGION_ID` 同值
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
        log.debug("services/market_chain_core.py:41 suppressed exception", exc_info=True)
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
    `_db` 只影响本模块自己的 SQL —— 测试里要同时 patch `services.industry.bom_expander._default_db`。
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
        from services.storage.blueprint_reader import get_blueprint_products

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
        log.debug("services/market_chain_core.py:463 suppressed exception", exc_info=True)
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
        log.debug("services/market_chain_core.py:476 suppressed exception", exc_info=True)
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
            from services.esi.data_sync_service import get_cache_generation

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
        log.debug("services/market_chain_core.py:795 suppressed exception", exc_info=True)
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
        from services.industry.bom_cost_engine import batch_load_product_materials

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
                from services.industry.bom_cost_engine import batch_load_product_materials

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
        log.debug("读取工业锚点告警阈值失败 (type_id=%s, region_id=%s)", tid, rid, exc_info=True)

    # 2) BOM 造价
    try:
        from services.industry.bom_cost_engine import get_item_bom_cost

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
        log.debug("计算工业锚点 BOM 造价失败 (type_id=%s, region_id=%s)", tid, rid, exc_info=True)

    return anchors
