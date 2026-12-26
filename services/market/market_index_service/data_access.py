"""大盘指数的数据读取、锚定日判定与官方成员集合。"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date, timedelta
from typing import Any

from services.infra.name_resolver import pick_item_name
from services.market import market_index_service as _pkg

from .constants import (
    _ANCHOR_LOOKBACK_DAYS,
    _HISTORY_PK_INDEX,
    _SQL_CHUNK,
    _UNSET_ANCHOR,
    COVERAGE_RATIO,
    JITA_RID,
    MPI_TYPES,
    PLEX_REGION_ID,
    PLEX_TYPE_ID,
)


def _table_has_column(conn, table: str, column: str) -> bool:
    """`table` 是否存在且含 `column`（表不存在 → False）。

    `table` / `column` 只接受模块内常量，不做外部输入拼接。
    """
    row = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
    if row is None:
        return False
    return column in {info[1] for info in conn.execute(f"PRAGMA table_info({table})")}


def _table_exists(conn, name: str) -> bool:
    """表是否存在。`name` 可以带库前缀（如 `ref.item`）—— 带前缀时查那张库的 `sqlite_master`。

    ⚠️ 不带前缀的查询只看**主库**：`db.connect("bp", "ref")` 之后
    `SELECT ... FROM sqlite_master WHERE name='item'` 是查不到 `ref.item` 的（ATTACH 进来的库
    有自己的 `sqlite_master`），照那样判会把「有效配方过滤」整条静默跳过。
    """
    if "." in name:
        schema, _, table = name.partition(".")
        row = conn.execute(f"SELECT 1 FROM {schema}.sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
    else:
        row = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()
    return row is not None


def _last_history_day(conn_mgr, region_id: int) -> date | None:
    """最新**已补齐**的**成交**数据日（只看 `price_history`，覆盖数达标的那天）。

    广度/成交额这类「当日成交」统计必须用它：全服价表里的日子没有成交量，
    拿来当统计日会得到 0 家涨跌（见 `get_breadth`）。

    优化：先通过 `(region_id, date)` 索引 O(log N) 取 `MAX(date)`，再把 `GROUP BY date`
    限制在近 `_ANCHOR_LOOKBACK_DAYS` 天窗口内，避免扫描整张星域历史表。
    """
    best: str | None = None
    with conn_mgr.connect("mkt") as conn:
        if _pkg._table_exists(conn, "price_history"):
            max_row = conn.execute(
                "SELECT MAX(date) FROM price_history WHERE region_id = ?",
                (region_id,),
            ).fetchone()
            max_day_raw = max_row[0] if max_row else None
            if max_day_raw:
                try:
                    cutoff = (date.fromisoformat(str(max_day_raw)) - timedelta(days=_ANCHOR_LOOKBACK_DAYS)).isoformat()
                except ValueError:
                    cutoff = None
                if cutoff is not None:
                    rows = conn.execute(
                        "SELECT date, COUNT(*) FROM price_history "
                        "WHERE region_id = ? AND date >= ? GROUP BY date ORDER BY date",
                        (region_id, cutoff),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT date, COUNT(*) FROM price_history WHERE region_id = ? GROUP BY date ORDER BY date",
                        (region_id,),
                    ).fetchall()
                if rows:
                    typical = max(int(r[1] or 0) for r in rows)
                    threshold = typical * COVERAGE_RATIO
                    # 从最后往前找第一个「覆盖数达标」的日子（通常就是倒数第二天）
                    for day, count in reversed(rows):
                        if int(count or 0) >= threshold:
                            best = str(day)
                            break
    if not best:
        return None
    try:
        return date.fromisoformat(best)
    except ValueError:
        for day_val, _cnt in reversed(rows):
            try:
                return date.fromisoformat(str(day_val))
            except ValueError:
                continue
        return None


def latest_price_day(region_id: int = JITA_RID, _db=None) -> str | None:
    """`price_history` / 全服价的最新日期（**不做覆盖度校验**，~ms）。

    仅供桥层判断「磁盘缓存是否已经跨了交易日」：同一天重复打开可继续用 payload 文件；
    出现新日期（哪怕尾部残缺日）就认为需要增量刷新一次。口径与 :func:`_last_day` 不同：
    这里要的是「有没有新行」而不是「指数锚定日」，所以故意取裸 MAX(date)。
    """
    conn_mgr = _db or _pkg.get_db()
    with conn_mgr.connect("mkt") as conn:
        best: str | None = None
        if _pkg._table_exists(conn, "price_history"):
            row = conn.execute(
                "SELECT MAX(date) FROM price_history WHERE region_id IN (?, ?)",
                (region_id, PLEX_REGION_ID),
            ).fetchone()
            if row and row[0]:
                best = str(row[0])
        if _pkg._table_exists(conn, "global_price_daily"):
            row = conn.execute("SELECT MAX(date) FROM global_price_daily").fetchone()
            if row and row[0]:
                best = max(best or "", str(row[0])) or None
    return best


def _last_plex_day(conn_mgr) -> date | None:
    """PLEX 指数的最新数据日：全域 PLEX 成交已补齐日与 `global_price_daily` 最新日取较晚者。"""
    best = _pkg._last_history_day(conn_mgr, PLEX_REGION_ID)
    with conn_mgr.connect("mkt") as conn:
        if _pkg._table_exists(conn, "global_price_daily"):
            row = conn.execute("SELECT MAX(date) FROM global_price_daily").fetchone()
            if row and row[0]:
                global_day = date.fromisoformat(str(row[0]))
                if best is None or global_day > best:
                    best = global_day
    return best


def _split_anchors(conn_mgr, region_id: int) -> tuple[date | None, date | None]:
    """返回 `(区域成交锚定日, PLEX 锚定日)`。"""
    return _pkg._last_history_day(conn_mgr, region_id), _pkg._last_plex_day(conn_mgr)


def _last_day(conn_mgr, region_id: int) -> date | None:
    """指数计算用的最新数据日：**区域成交**已补齐日与 **PLEX** 最新日取较晚者。"""
    region_anchor, plex_anchor = _pkg._split_anchors(conn_mgr, region_id)
    if region_anchor is None:
        return plex_anchor
    if plex_anchor is None:
        return region_anchor
    return max(region_anchor, plex_anchor)


def _active_history_ids(conn, region_id: int) -> set[int]:
    """该区域 `price_history` 里**有任意历史行**的 type_id 集合（覆盖索引扫描，不读表）。"""
    return {
        int(row[0])
        for row in conn.execute(
            f"SELECT DISTINCT type_id FROM price_history INDEXED BY {_HISTORY_PK_INDEX} WHERE region_id = ?",
            (region_id,),
        )
    }


def _global_price_type_ids(conn) -> set[int]:
    """`global_price_daily` 里有行的 type_id（只有 PLEX 这类全服统一价品种，表很小）。"""
    if not _pkg._table_exists(conn, "global_price_daily"):
        return set()
    return {int(row[0]) for row in conn.execute("SELECT DISTINCT type_id FROM global_price_daily")}


def _read_region_history(
    conn,
    out: dict[int, list[tuple[str, float, int]]],
    region_id: int,
    ids: Sequence[int],
    start: date,
    end: date,
) -> None:
    """把 `price_history` 里 `region_id` 的 `ids` 行追加进 `out`（按 `_SQL_CHUNK` 分批）。"""
    for offset in range(0, len(ids), _SQL_CHUNK):
        chunk = ids[offset : offset + _SQL_CHUNK]
        placeholders = ",".join("?" * len(chunk))
        # 流式迭代（不先 fetchall 出 70 万行列表）+ 不再逐值 str()/float()/int() 转换：
        # price_history 的列亲和性保证返回已是 str/float/int，转换只是白花 ~3×70 万次调用。
        for tid, day, average, volume in conn.execute(
            f"SELECT type_id, date, average, volume FROM price_history "
            f"WHERE region_id = ? AND date >= ? AND date <= ? AND type_id IN ({placeholders}) "
            f"ORDER BY type_id, date",
            (region_id, start.isoformat(), end.isoformat(), *chunk),
        ):
            out.setdefault(tid, []).append((day, average, volume))


def _load_observations(
    conn_mgr,
    region_id: int,
    type_ids: Iterable[int],
    start: date,
    end: date,
    *,
    region_end: Any = _UNSET_ANCHOR,
) -> dict[int, list[tuple[str, float, int]]]:
    """读 `price_history` → `{type_id: [(date, average, volume), ...]}`（按日期升序）。

    ``region_end`` 用于把区域成交品种的右端独立截断到区域成交锚定日，避免 PLEX
    ``global_price_daily`` 领先一天时把区域残缺日带入四大区域指数。
    """
    effective_region_end: date | None = end if region_end is _UNSET_ANCHOR else region_end
    ids = sorted({int(t) for t in type_ids})
    out: dict[int, list[tuple[str, float, int]]] = {}
    if not ids:
        return out
    with conn_mgr.connect("mkt") as conn:
        if _pkg._table_exists(conn, "price_history"):
            active = _pkg._active_history_ids(conn, region_id)
            active |= _pkg._global_price_type_ids(conn)
            if PLEX_TYPE_ID in ids:
                active.add(PLEX_TYPE_ID)
            ids = [tid for tid in ids if tid in active]
            plex_ids = [PLEX_TYPE_ID] if PLEX_TYPE_ID in ids else []
            other_ids = [tid for tid in ids if tid != PLEX_TYPE_ID]
            if other_ids and effective_region_end is not None and start <= effective_region_end:
                _pkg._read_region_history(conn, out, region_id, other_ids, start, min(end, effective_region_end))
            if plex_ids:
                _pkg._read_region_history(conn, out, PLEX_REGION_ID, plex_ids, start, end)
        for tid, rows in _pkg._load_global_observations(conn, ids, start, end).items():
            if not out.get(tid):
                out[tid] = rows
    return out


def _load_global_observations(
    conn,
    type_ids: Iterable[int],
    start: date,
    end: date,
) -> dict[int, list[tuple[str, float, int]]]:
    """读 `global_price_daily`（全服统一价）→ 与 `price_history` 同形的序列。

    成交量给 0：这张表只有价格，没有成交（它是 `/markets/prices/` 的每日快照，
    不含成交量）。PLEX 的**权威序列已经换成** `PLEX_REGION_ID` 的成交历史
    （那份**带**真实 `volume`），这里只剩「那个 region 还没拉过」时的兜底。
    """
    ids = sorted({int(t) for t in type_ids})
    out: dict[int, list[tuple[str, float, int]]] = {}
    if not ids or not _pkg._table_exists(conn, "global_price_daily"):
        return out
    for offset in range(0, len(ids), _SQL_CHUNK):
        chunk = ids[offset : offset + _SQL_CHUNK]
        placeholders = ",".join("?" * len(chunk))
        rows = conn.execute(
            f"SELECT type_id, date, average_price FROM global_price_daily "
            f"WHERE date >= ? AND date <= ? AND type_id IN ({placeholders}) ORDER BY type_id, date",
            (start.isoformat(), end.isoformat(), *chunk),
        ).fetchall()
        for tid, day, average in rows:
            out.setdefault(int(tid), []).append((str(day), float(average or 0.0), 0))
    return out


def _load_names(conn_mgr, type_ids: Iterable[int]) -> dict[int, str]:
    """`{type_id: 中文名（退回英文名，再退回 #id）}`；reference.db 没表 → `{}`。"""
    ids = sorted({int(t) for t in type_ids})
    out: dict[int, str] = {}
    if not ids:
        return out
    with conn_mgr.connect("ref") as conn:
        if not _pkg._table_exists(conn, "item"):
            return out
        for offset in range(0, len(ids), _SQL_CHUNK):
            chunk = ids[offset : offset + _SQL_CHUNK]
            placeholders = ",".join("?" * len(chunk))
            rows = conn.execute(
                f"SELECT type_id, zh_name, en_name FROM item WHERE type_id IN ({placeholders})", chunk
            ).fetchall()
            for tid, zh, en in rows:
                out[int(tid)] = pick_item_name(zh, en) or f"#{int(tid)}"
    return out


def official_index_members(conn_mgr=None) -> dict[str, set[int]]:
    """官方 MER 四指数篮子（`{mpi, pppi, sppi, cpi}` → type_id 集合）—— 指数与异动榜的唯一口径。

    读 `reference.db.item(type_id, market_group_id)`，逐个套 :func:`classify_official_basket`。
    篮子成员来自**官方逐 type 清单**；`market_group_id` 只是把清单压缩到本地 SDE 的映射方式
    （覆盖率见模块 docstring）。

    `reference.db` 缺 `item` 表或 `market_group_id` 列时，只返回固定 MPI、其余为空集并 warning
    —— 数据没导好时不拿旧启发式猜。
    """
    conn_mgr = conn_mgr or _pkg.get_db()
    out: dict[str, set[int]] = {"mpi": set(MPI_TYPES), "pppi": set(), "sppi": set(), "cpi": set()}
    with conn_mgr.connect("ref") as conn:
        if not _pkg._table_exists(conn, "item"):
            _pkg.log.warning("reference.db 缺 item 表，指数篮子退化为只剩固定篮子（MPI/PLEX）")
            return out
        if not _pkg._table_has_column(conn, "item", "market_group_id"):
            _pkg.log.warning("reference.db.item 缺 market_group_id 列，官方篮子无法映射（只剩固定 MPI/PLEX）")
            return out
        for tid, mg in conn.execute("SELECT type_id, market_group_id FROM item"):
            index = _pkg.classify_official_basket(int(tid), mg)
            if index is not None:
                out[index].add(int(tid))
    return out


def _official_classes(conn_mgr) -> tuple[set[int], set[int]]:
    """官方 MER 篮子的 PPPI / SPPI 成员集合（= :func:`official_index_members` 的对应两项）。"""
    sets = _pkg.official_index_members(conn_mgr)
    return sets["pppi"], sets["sppi"]


def production_input_classes(db=None) -> tuple[set[int], set[int]]:
    """**生产投入品**的 PPPI / SPPI 划分 —— 指数篮子与异动榜共用的唯一口径。

    成员 = 官方 MER 的 Primary / Secondary Producer Price Index 篮子（官方逐 type 清单，
    映射见 :func:`official_index_members`）。`db` 传 `services.infra.database_manager` 的 manager
    （含临时库 fixture），不传则用 `get_db()`。

    异动榜（`services.market.market_movers_service`）复用本函数、不自己抄一份：
    两份口径一旦分叉，用户就会看到「同一件东西在指数篮子里、却在异动榜里标成另一个指数」。
    """
    return _pkg._official_classes(db or _pkg.get_db())


def production_inputs(db=None) -> set[int]:
    """生产投入品 = PPPI ∪ SPPI（见 :func:`production_input_classes`）。"""
    pppi, sppi = _pkg.production_input_classes(db)
    return pppi | sppi


def _member_sets(conn_mgr, keys: Sequence[str]) -> dict[str, set[int]]:
    """`{key: 候选成分}`：**官方 MER 篮子**的成员集合（指数与异动榜同一口径）。

    成员来自 :func:`official_index_members`：MPI 固定 8 矿、PLEX 固定 44992、
    PPPI/SPPI/CPI 取官方清单映射结果。候选成分**未**做准入过滤（准入在逐日权重里做）。
    """
    official = _pkg.official_index_members(conn_mgr)
    out: dict[str, set[int]] = {}
    for key in keys:
        if key == "mpi":
            out[key] = set(MPI_TYPES)
        elif key == "plex":
            out[key] = {PLEX_TYPE_ID}
        elif key in official:
            out[key] = set(official[key])
    return out
