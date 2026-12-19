"""BOM 传导链 —— 从某个产物逐级下钻：用量、成本占比、30/90/180 天涨跌、「未跟涨度」。

完整说明见 docs/dev/module-notes.md 的 services/market_chain_service.py 一节。
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, timedelta
from typing import Any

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


def _table_exists(conn, name: str) -> bool:
    """market.db 里有没有这张表。

    必须写 `mkt.sqlite_master`：本服务的连接主库是 `ref`，裸 `sqlite_master` 只会看到
    `reference.db`（踩过：`price_history` 明明有数据，这里却判成没有表，于是全链 `source=None`）。
    """
    return conn.execute("SELECT 1 FROM mkt.sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _chunks(ids: list[int]) -> Iterator[list[int]]:
    for start in range(0, len(ids), _SQL_PARAM_CHUNK):
        yield ids[start : start + _SQL_PARAM_CHUNK]


def _fetch_series(conn, ids: list[int], region_id: int, lookback_start: str) -> dict[int, tuple[str, list[_Point]]]:
    """`{type_id: (source, [(date, price, weight)])}` —— 成交均价优先，挂单价兜底。

    `weight` 是窗口加权用的权重：成交均价用成交量；挂单价没有成交量，权重固定 0（= 算术平均）。
    """
    out: dict[int, tuple[str, list[_Point]]] = {}
    if _table_exists(conn, "price_history"):
        history: dict[int, list[_Point]] = {}
        for chunk in _chunks(ids):
            ph = ",".join("?" * len(chunk))
            for tid, day, avg, vol in conn.execute(
                f"SELECT type_id, date, average, volume FROM price_history "
                f"WHERE region_id = ? AND type_id IN ({ph}) AND date >= ? ORDER BY type_id, date",
                (region_id, *chunk, lookback_start),
            ).fetchall():
                history.setdefault(int(tid), []).append((str(day), float(avg), float(vol or 0)))
        out.update({tid: ("history", rows) for tid, rows in history.items()})

    missing = [tid for tid in ids if tid not in out]
    if missing and _table_exists(conn, "market_volume_snapshots"):
        snapshots: dict[int, list[_Point]] = {}
        for chunk in _chunks(missing):
            ph = ",".join("?" * len(chunk))
            for tid, day, sell in conn.execute(
                f"SELECT type_id, date, sell_price FROM market_volume_snapshots "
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
        series = _fetch_series(conn, involved, region_id, lookback_start)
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

#: 3 条动态产业链定义
_CHAIN_DEFS: tuple[dict[str, str], ...] = (
    {
        "key": "t1_ships",
        "name": "T1 舰船链",
        "subtitle": "Ships (category 6, T1) · 30日成交额 Top 8",
    },
    {
        "key": "t2_ships_gear",
        "name": "T2 舰船与装备链",
        "subtitle": "T2 Ships & Modules (meta 2) · 30日成交额 Top 8",
    },
    {
        "key": "faction_ships_gear",
        "name": "势力舰船与装备链",
        "subtitle": "Faction Ships & Modules (meta 4) · 30日成交额 Top 8",
    },
)

#: 宏观晴雨表锚点物品
PLEX_TYPE_ID = 44992
SKILL_EXTRACTOR_TYPE_ID = 40519
SKILL_INJECTOR_TYPE_ID = 40520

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


def _latest_history_date(conn, region_id: int) -> date | None:
    if not _table_exists(conn, "price_history"):
        return None
    row = conn.execute("SELECT MAX(date) FROM mkt.price_history WHERE region_id = ?", (region_id,)).fetchone()
    if not row or not row[0]:
        return None
    try:
        return date.fromisoformat(str(row[0])[:10])
    except ValueError:
        return None


def _select_basket(
    conn,
    chain_key: str,
    region_id: int,
    anchor_date: date,
    *,
    top_n: int = 8,
    min_daily_isk: float | None = None,
) -> list[tuple[int, float]]:
    """从近 30 天 `price_history` 中按 ISK 成交额选出某条链的 Top N 产品。"""
    if not _table_exists(conn, "price_history"):
        return []

    if min_daily_isk is None:
        total_types = int(
            conn.execute("SELECT COUNT(DISTINCT type_id) FROM mkt.price_history WHERE region_id = ?", (region_id,))
            .fetchone()[0]
            or 0
        )
        min_daily_isk = 500_000_000.0 if total_types > 500 else 0.0

    start_30 = (anchor_date - timedelta(days=29)).isoformat()
    end_30 = anchor_date.isoformat()

    turnover_rows = conn.execute(
        """SELECT type_id, SUM(volume * average) AS turnover
           FROM mkt.price_history
           WHERE region_id = ? AND date BETWEEN ? AND ? AND average > 0 AND volume > 0
           GROUP BY type_id
           ORDER BY turnover DESC""",
        (region_id, start_30, end_30),
    ).fetchall()
    if not turnover_rows:
        return []

    cols = _item_columns(conn)
    has_cat = "category_id" in cols
    has_meta = "meta_group_id" in cols

    eligible_ids: set[int] | None = None
    if has_cat and _table_exists_in(conn, "ref", "item"):
        if chain_key == "t1_ships":
            if has_meta:
                q = "SELECT type_id FROM ref.item WHERE category_id = 6 AND (meta_group_id IS NULL OR meta_group_id = 1)"
            else:
                q = "SELECT type_id FROM ref.item WHERE category_id = 6"
        elif chain_key == "t2_ships_gear":
            if has_meta:
                q = "SELECT type_id FROM ref.item WHERE meta_group_id = 2 AND category_id IN (6, 7)"
            else:
                q = "SELECT type_id FROM ref.item WHERE category_id IN (6, 7)"
        else:
            if has_meta:
                q = "SELECT type_id FROM ref.item WHERE meta_group_id = 4 AND category_id IN (6, 7)"
            else:
                q = "SELECT type_id FROM ref.item WHERE category_id IN (6, 7)"
        eligible_ids = {int(r[0]) for r in conn.execute(q).fetchall()}

    min_total_30 = min_daily_isk * 30.0
    selected: list[tuple[int, float]] = []
    fallback: list[tuple[int, float]] = []
    for tid, turn in turnover_rows:
        tid_i = int(tid)
        turn_f = float(turn or 0.0)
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


def _compute_chain_data(
    conn,
    chain_def: dict[str, str],
    region_id: int,
    days: int,
    anchor_date: date,
) -> tuple[dict[str, Any], list[tuple[Any, ...]]]:
    """计算单条动态产业链的时间序列与成分贡献。"""
    chain_key = chain_def["key"]
    basket = _select_basket(conn, chain_key, region_id, anchor_date)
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
            "top_movers": [],
            "caliber": "Jita 30日成交额动态篮子（25%权重上限，基准=100）",
        }
        return empty, []

    prod_ids = [tid for tid, _ in basket]
    prod_weights = _cap_weights(dict(basket))

    # 收集蓝图直接材料（manufacturing 优先，否则 reaction）
    mat_weights_raw: dict[int, float] = {}
    if _table_exists_in(conn, "bp", "blueprint_products") and _table_exists_in(conn, "bp", "blueprint_materials"):
        from services.blueprint_reader import get_blueprint_products

        for pid in prod_ids:
            pw = prod_weights.get(pid, 0.0)
            for activity in ("manufacturing", "reaction"):
                bp_row = get_blueprint_products(conn, pid, activity)
                if not bp_row:
                    continue
                mats = conn.execute(
                    "SELECT material_type_id, quantity FROM bp.blueprint_materials "
                    "WHERE blueprint_type_id = ? AND activity = ?",
                    (int(bp_row[0]), activity),
                ).fetchall()
                if mats:
                    for mat_id, qty in mats:
                        mat_weights_raw[int(mat_id)] = mat_weights_raw.get(int(mat_id), 0.0) + float(qty or 0.0) * pw
                    break

    all_ids = sorted(set(prod_ids) | set(mat_weights_raw.keys()))
    start_date = (anchor_date - timedelta(days=max(1, int(days)) - 1)).isoformat()
    end_date = anchor_date.isoformat()

    price_by_tid: dict[int, dict[str, float]] = {}
    turn_by_tid: dict[int, dict[str, float]] = {}
    for chunk in _chunks(all_ids):
        ph = ",".join("?" * len(chunk))
        for tid, day, avg, vol in conn.execute(
            f"""SELECT type_id, date, average, volume FROM mkt.price_history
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

    prod_chg_7 = _idx_chg(product_series, 7)
    cost_chg_7 = _idx_chg(cost_series, 7)
    prod_chg_30 = _idx_chg(product_series, 30)
    cost_chg_30 = _idx_chg(cost_series, 30)
    spread_7 = round(prod_chg_7 - cost_chg_7, 2) if (prod_chg_7 is not None and cost_chg_7 is not None) else None
    spread_30 = round(prod_chg_30 - cost_chg_30, 2) if (prod_chg_30 is not None and cost_chg_30 is not None) else None

    daily_isk_turnover = round(sum(turn for _, turn in basket) / 30.0, 2)
    member_rows: list[tuple[Any, ...]] = []
    top_movers: list[dict[str, Any]] = []
    for pid, turn in basket:
        chg_7 = _pct_change_from_series(price_by_tid.get(pid, {}), anchor_date, 7)
        w = prod_weights.get(pid, 0.0)
        contrib = round((chg_7 or 0.0) * w, 2)
        d_isk = round(turn / 30.0, 2)
        member_rows.append((chain_key, region_id, pid, "product", chg_7, d_isk, contrib))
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

    top_mats = sorted(mat_weights.items(), key=lambda kv: -kv[1])[:8]
    for mid, w in top_mats:
        chg_7 = _pct_change_from_series(price_by_tid.get(mid, {}), anchor_date, 7)
        contrib = round((chg_7 or 0.0) * w, 2)
        m_turn_30 = sum(
            v for d, v in turn_by_tid.get(mid, {}).items() if d >= (anchor_date - timedelta(days=29)).isoformat()
        )
        d_isk = round(m_turn_30 / 30.0, 2)
        member_rows.append((chain_key, region_id, mid, "material", chg_7, d_isk, contrib))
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
    names = resolve_item_names_batch(conn, [int(r["type_id"]) for r in top_movers]) if top_movers else {}
    for row in top_movers:
        row["name"] = names.get(int(row["type_id"]), str(row["type_id"]))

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
        "top_movers": top_movers,
        "caliber": "Jita 30日成交额动态篮子（25%权重上限，基准=100）",
    }
    return payload, member_rows


def refresh_chain_daily(region_id: int = JITA_RID, days: int = 180, _db=None) -> dict[str, Any]:
    """计算并物化 3 条动态产业链的日度指数与成员贡献到 `market.db`。"""
    from datetime import UTC, datetime

    now_iso = datetime.now(UTC).isoformat()
    conn_mgr = _db or get_db()
    with conn_mgr.connect("mkt", "ref", "bp") as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS mkt.market_chain_daily (chain_key TEXT NOT NULL, region_id INTEGER NOT NULL, date TEXT NOT NULL, product_idx REAL, cost_idx REAL, turnover_isk REAL, member_count INTEGER, PRIMARY KEY (chain_key, region_id, date))")
        conn.execute("CREATE TABLE IF NOT EXISTS mkt.market_chain_members (chain_key TEXT NOT NULL, region_id INTEGER NOT NULL, type_id INTEGER NOT NULL, role TEXT NOT NULL, chg_7d REAL, daily_isk REAL, contribution REAL, updated_at TEXT, PRIMARY KEY (chain_key, region_id, type_id, role))")

        anchor_date = _latest_history_date(conn, region_id) or date.today()
        daily_rows_total = 0
        member_rows_total = 0

        for chain_def in _CHAIN_DEFS:
            payload, member_rows = _compute_chain_data(conn, chain_def, region_id, days, anchor_date)
            chain_key = chain_def["key"]
            conn.execute(
                "DELETE FROM mkt.market_chain_daily WHERE chain_key = ? AND region_id = ?",
                (chain_key, region_id),
            )
            conn.execute(
                "DELETE FROM mkt.market_chain_members WHERE chain_key = ? AND region_id = ?",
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
                    """INSERT OR REPLACE INTO mkt.market_chain_daily
                       (chain_key, region_id, date, product_idx, cost_idx, turnover_isk, member_count)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    d_batch,
                )
                daily_rows_total += len(d_batch)

            m_batch = [(*mr, now_iso) for mr in member_rows]
            if m_batch:
                conn.executemany(
                    """INSERT OR REPLACE INTO mkt.market_chain_members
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
                    "SELECT COUNT(*) FROM mkt.market_chain_daily WHERE region_id = ?",
                    (region_id,),
                ).fetchone()[0]
                or 0
            )
            if cnt > 0:
                out: list[dict[str, Any]] = []
                for chain_def in _CHAIN_DEFS:
                    ck = chain_def["key"]
                    rows = conn.execute(
                        """SELECT date, product_idx, cost_idx, turnover_isk, member_count
                           FROM mkt.market_chain_daily
                           WHERE chain_key = ? AND region_id = ?
                           ORDER BY date DESC LIMIT ?""",
                        (ck, region_id, max(1, int(days))),
                    ).fetchall()
                    rows.reverse()
                    dates = [str(r[0]) for r in rows]
                    p_series = [float(r[1]) if r[1] is not None else None for r in rows]
                    c_series = [float(r[2]) if r[2] is not None else None for r in rows]
                    t_series = [float(r[3] or 0.0) for r in rows]
                    member_count = int(rows[-1][4] or 0) if rows else 0

                    def _idx_chg(series: list[float | None], step: int) -> float | None:
                        valid = [v for v in series if v is not None]
                        if len(valid) < 2:
                            return None
                        base_val = valid[max(0, len(valid) - 1 - step)]
                        if not base_val or base_val <= 0:
                            return None
                        return round((valid[-1] / base_val - 1.0) * 100.0, 2)

                    p7 = _idx_chg(p_series, 7)
                    c7 = _idx_chg(c_series, 7)
                    p30 = _idx_chg(p_series, 30)
                    c30 = _idx_chg(c_series, 30)
                    s7 = round(p7 - c7, 2) if (p7 is not None and c7 is not None) else None
                    s30 = round(p30 - c30, 2) if (p30 is not None and c30 is not None) else None
                    daily_isk = round(sum(t_series[-30:]) / len(t_series[-30:]), 2) if t_series else 0.0

                    m_rows = conn.execute(
                        """SELECT type_id, role, chg_7d, daily_isk, contribution
                           FROM mkt.market_chain_members
                           WHERE chain_key = ? AND region_id = ?
                           ORDER BY ABS(COALESCE(contribution, 0)) DESC, type_id ASC""",
                        (ck, region_id),
                    ).fetchall()
                    names = resolve_item_names_batch(conn, [int(r[0]) for r in m_rows]) if m_rows else {}
                    top_movers = [
                        {
                            "type_id": int(tid),
                            "name": names.get(int(tid), str(tid)),
                            "role": str(role),
                            "chg_7d": float(c7_m) if c7_m is not None else None,
                            "daily_isk": float(d_isk or 0.0),
                            "contribution": float(contrib or 0.0),
                        }
                        for tid, role, c7_m, d_isk, contrib in m_rows
                    ]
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
                            "top_movers": top_movers,
                            "caliber": "Jita 30日成交额动态篮子（25%权重上限，基准=100）",
                        }
                    )
                return out

        if not _table_exists(conn, "price_history"):
            return []
        anchor_date = _latest_history_date(conn, region_id) or date.today()
        return [_compute_chain_data(conn, cd, region_id, days, anchor_date)[0] for cd in _CHAIN_DEFS]


def get_economic_barometer(region_id: int = JITA_RID, days: int = 90, _db=None) -> dict[str, Any]:
    """宏观晴雨表：PLEX、技能提取器、大型技能注入器与脑浆套利空间。"""
    from core.eve_formulas import SALES_TAX_BASE

    tax_rate = float(SALES_TAX_BASE) / 100.0
    conn_mgr = _db or get_db()
    with conn_mgr.connect("mkt") as conn:
        if not _table_exists(conn, "price_history"):
            return {
                "region_id": region_id,
                "days": days,
                "plex_price": None,
                "plex_chg_7d": None,
                "extractor_price": None,
                "extractor_chg_7d": None,
                "injector_price": None,
                "injector_chg_7d": None,
                "brain_net_profit": None,
                "brain_margin_pct": None,
                "sales_tax_pct": float(SALES_TAX_BASE),
                "dates": [],
                "plex_series": [],
                "brain_spread_series": [],
            }

        anchor = _latest_history_date(conn, region_id) or date.today()
        start_s = (anchor - timedelta(days=max(1, int(days)) - 1)).isoformat()
        end_s = anchor.isoformat()

        tids = (PLEX_TYPE_ID, SKILL_EXTRACTOR_TYPE_ID, SKILL_INJECTOR_TYPE_ID)
        ph = ",".join("?" * len(tids))
        series_map: dict[int, dict[str, float]] = {tid: {} for tid in tids}
        for tid, day, avg in conn.execute(
            f"""SELECT type_id, date, average FROM mkt.price_history
                WHERE region_id = ? AND type_id IN ({ph}) AND date BETWEEN ? AND ? AND average > 0
                ORDER BY date""",
            (region_id, *tids, start_s, end_s),
        ).fetchall():
            series_map[int(tid)][str(day)[:10]] = float(avg)

        def _latest(tid: int) -> float | None:
            s = series_map.get(tid, {})
            if not s:
                return None
            return round(s[max(s.keys())], 2)

        plex_p = _latest(PLEX_TYPE_ID)
        ext_p = _latest(SKILL_EXTRACTOR_TYPE_ID)
        inj_p = _latest(SKILL_INJECTOR_TYPE_ID)
        brain_profit: float | None = None
        brain_margin: float | None = None
        if ext_p is not None and inj_p is not None and ext_p > 0:
            brain_profit = round(inj_p * (1.0 - tax_rate) - ext_p, 2)
            brain_margin = round(brain_profit / ext_p * 100.0, 2)

        dates = sorted({d for s in series_map.values() for d in s})
        plex_series: list[float | None] = []
        brain_spread_series: list[float | None] = []
        for d in dates:
            plex_series.append(round(series_map[PLEX_TYPE_ID][d], 2) if d in series_map[PLEX_TYPE_ID] else None)
            ep = series_map[SKILL_EXTRACTOR_TYPE_ID].get(d)
            ip = series_map[SKILL_INJECTOR_TYPE_ID].get(d)
            if ep is not None and ip is not None:
                brain_spread_series.append(round(ip * (1.0 - tax_rate) - ep, 2))
            else:
                brain_spread_series.append(None)

        return {
            "region_id": region_id,
            "days": days,
            "plex_price": plex_p,
            "plex_chg_7d": _pct_change_from_series(series_map[PLEX_TYPE_ID], anchor, 7),
            "extractor_price": ext_p,
            "extractor_chg_7d": _pct_change_from_series(series_map[SKILL_EXTRACTOR_TYPE_ID], anchor, 7),
            "injector_price": inj_p,
            "injector_chg_7d": _pct_change_from_series(series_map[SKILL_INJECTOR_TYPE_ID], anchor, 7),
            "brain_net_profit": brain_profit,
            "brain_margin_pct": brain_margin,
            "sales_tax_pct": float(SALES_TAX_BASE),
            "dates": dates,
            "plex_series": plex_series,
            "brain_spread_series": brain_spread_series,
        }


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
        if not _table_exists(conn, "price_history"):
            return []

        tracked: dict[int, dict[str, Any]] = {}

        if _table_exists_in(conn, "user", "inventory_items"):
            for tid, qty in conn.execute(
                "SELECT type_id, SUM(quantity) FROM user.inventory_items WHERE quantity > 0 GROUP BY type_id"
            ).fetchall():
                tid_i = int(tid)
                tracked[tid_i] = {
                    "qty": float(qty or 0.0),
                    "source": "inventory",
                    "plan_names": [],
                }

        if _table_exists_in(conn, "user", "production_plans"):
            ph = ",".join("?" * len(PLAN_ACTIVE_STATUSES))
            plans = conn.execute(
                f"SELECT product_type_id, product_name, runs, activity FROM user.production_plans "
                f"WHERE status IN ({ph})",
                tuple(PLAN_ACTIVE_STATUSES),
            ).fetchall()
            has_bp = _table_exists_in(conn, "bp", "blueprint_products") and _table_exists_in(
                conn, "bp", "blueprint_materials"
            )
            if has_bp:
                from services.blueprint_reader import get_blueprint_products

                for prod_id, prod_name, runs, activity in plans:
                    if not prod_id:
                        continue
                    runs_f = float(runs or 1)
                    act = str(activity or "manufacturing")
                    pname = str(prod_name or prod_id)
                    bp_row = get_blueprint_products(conn, int(prod_id), act)
                    if not bp_row:
                        continue
                    mats = conn.execute(
                        "SELECT material_type_id, quantity FROM bp.blueprint_materials "
                        "WHERE blueprint_type_id = ? AND activity = ?",
                        (int(bp_row[0]), act),
                    ).fetchall()
                    for mat_id, qty in mats:
                        mid = int(mat_id)
                        entry = tracked.setdefault(mid, {"qty": 0.0, "source": "plan", "plan_names": []})
                        entry["source"] = "plan"
                        entry["qty"] = float(entry["qty"]) + float(qty or 0.0) * runs_f
                        names_list: list[str] = entry["plan_names"]  # type: ignore[assignment]
                        if pname not in names_list:
                            names_list.append(pname)

        if not tracked:
            return []

        anchor = _latest_history_date(conn, region_id) or date.today()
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
            qty = float(info["qty"])
            impact_isk = round(latest_price * qty * (chg / 100.0), 2)
            alerts.append(
                {
                    "type_id": tid,
                    "name": str(tid),
                    "source": str(info["source"]),
                    "chg_pct": chg,
                    "qty": round(qty, 2),
                    "impact_isk": impact_isk,
                    "plan_names": list(info["plan_names"]),
                }
            )

        alerts.sort(key=lambda a: (-abs(float(a["impact_isk"])), int(a["type_id"])))
        top_alerts = alerts[: max(0, int(limit))]
        if top_alerts:
            names = resolve_item_names_batch(conn, [int(a["type_id"]) for a in top_alerts])
            for alert in top_alerts:
                alert["name"] = names.get(int(alert["type_id"]), str(alert["type_id"]))
        return top_alerts


__all__ = [
    "CHG_WINDOWS",
    "JITA_RID",
    "MARKET_CHAIN_DAILY_DDL",
    "MARKET_CHAIN_MEMBERS_DDL",
    "get_affected_plan_alerts",
    "get_dynamic_chains",
    "get_economic_barometer",
    "get_transmission_chain",
    "refresh_chain_daily",
]
