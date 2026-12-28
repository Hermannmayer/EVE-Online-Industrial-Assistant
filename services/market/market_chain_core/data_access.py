"""产业链数据访问辅助：表探测、分批、成交额与名称查询。"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, timedelta

from core.logger import log
from services.infra.name_resolver import resolve_item_names_batch
from services.market.market_chain_core.constants import _SQL_PARAM_CHUNK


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
            log.debug("批量预加载 blueprint_products 失败", exc_info=True)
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
