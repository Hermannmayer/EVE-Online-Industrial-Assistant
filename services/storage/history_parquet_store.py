"""DuckDB + Parquet 历史行情冷热分离引擎（零 Qt 依赖）。

负责将 `market.db.price_history` 导出为按 `year_month` 分区的 ZSTD 压缩 Parquet 文件，
并提供增量合并写入及基于 DuckDB 窗口函数的历史行情、加权指数与滚动指标查询。
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import threading
import time
import uuid
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb

from core.logger import log

__all__ = [
    "append_history_rows",
    "default_parquet_dir",
    "export_sqlite_history_to_parquet",
    "has_parquet_history",
    "query_daily_weighted_index",
    "query_item_history",
    "query_latest_history_date",
    "query_rolling_item_metrics",
]

_DUCKDB_THREADS = 2
_DUCKDB_MEMORY_LIMIT = "256MB"
_DUCKDB_LOCK = threading.RLock()
_SHARED_READ_CON: duckdb.DuckDBPyConnection | None = None
_SHARED_READ_LAST_USED: float = 0.0
_SHARED_READ_IDLE_SEC: float = 120.0
_LATEST_DATE_TTL_SEC = 30.0
_LATEST_DATE_CACHE: dict[tuple[str, int | None], tuple[float, int, str | None]] = {}
_LATEST_DATE_LOCK = threading.Lock()


def release_idle_duckdb(*, force: bool = False) -> None:
    """释放空闲超时（或强制）的共享只读 DuckDB 连接以归还 OS 内存。"""
    global _SHARED_READ_CON, _SHARED_READ_LAST_USED
    with _DUCKDB_LOCK:
        if _SHARED_READ_CON is None:
            return
        idle = time.monotonic() - _SHARED_READ_LAST_USED
        if not force and idle < _SHARED_READ_IDLE_SEC:
            return
        try:
            _SHARED_READ_CON.close()
        except Exception:
            log.debug("释放空闲 DuckDB 连接失败", exc_info=True)
        _SHARED_READ_CON = None
        _SHARED_READ_LAST_USED = 0.0


def _configure_duckdb(con: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyConnection:
    """限制 DuckDB 单实例线程数与内存上限，防止高并发扫描打爆主机资源。"""
    con.execute(f"SET threads = {_DUCKDB_THREADS}")
    con.execute(f"SET memory_limit = '{_DUCKDB_MEMORY_LIMIT}'")
    return con


def _new_limited_duckdb() -> duckdb.DuckDBPyConnection:
    """创建受线程数与内存上限约束的 DuckDB 内存连接（用于写入/导出）。"""
    return _configure_duckdb(duckdb.connect(database=":memory:"))


def _get_cache_generation() -> int:
    """读取全局数据缓存代际；查询失败时退回 0。"""
    try:
        from core.cache_generation import get_cache_generation

        return int(get_cache_generation())
    except Exception:
        log.debug("读取缓存代际失败，退回 0", exc_info=True)
        return 0


@contextmanager
def _shared_read_duckdb() -> Generator[duckdb.DuckDBPyConnection]:
    """借用进程级受控只读 DuckDB 连接（RLock 串行化，空闲超时或异常后安全重建）。"""
    global _SHARED_READ_CON, _SHARED_READ_LAST_USED
    with _DUCKDB_LOCK:
        now = time.monotonic()
        if _SHARED_READ_CON is not None and (now - _SHARED_READ_LAST_USED) >= _SHARED_READ_IDLE_SEC:
            release_idle_duckdb(force=True)
        if _SHARED_READ_CON is None:
            _SHARED_READ_CON = _new_limited_duckdb()
        _SHARED_READ_LAST_USED = now
        try:
            yield _SHARED_READ_CON
        except duckdb.Error:
            try:
                _SHARED_READ_CON.close()
            except Exception:
                log.debug("关闭异常 DuckDB 连接失败", exc_info=True)
            _SHARED_READ_CON = None
            _SHARED_READ_LAST_USED = 0.0
            raise
        finally:
            _SHARED_READ_LAST_USED = time.monotonic()


_EXPORT_BATCH_SIZE = 50_000
_CREATE_HISTORY_TABLE_SQL = """
CREATE TABLE hist (
    type_id BIGINT,
    region_id BIGINT,
    date VARCHAR,
    average DOUBLE,
    highest DOUBLE,
    lowest DOUBLE,
    volume BIGINT,
    order_count BIGINT,
    fetched_at VARCHAR,
    etag VARCHAR,
    year_month VARCHAR
)
"""


def default_parquet_dir() -> Path:
    """返回默认的 Parquet 历史行情分区目录（动态跟随 `DB_PATH_MAP['mkt']`）。"""
    from services.infra.database_manager import DB_PATH_MAP

    return Path(DB_PATH_MAP["mkt"]).parent / "price_history_parquet"


def _resolve_dir(parquet_dir: str | Path | None) -> Path:
    return Path(parquet_dir) if parquet_dir is not None else default_parquet_dir()


def _sql_quote_path(p: Path) -> str:
    """返回可嵌入 DuckDB SQL 单引号字面量的路径文本（POSIX 分隔符，`'` 转义为 `''`）。"""
    return p.as_posix().replace("'", "''")


def _parquet_glob(root: Path) -> str:
    """返回已转义、可直接放入 DuckDB SQL 字符串字面量的分区 glob 路径。"""
    return _sql_quote_path(root / "year_month=*" / "*.parquet")


def has_parquet_history(parquet_dir: str | Path | None = None) -> bool:
    """检查目标目录下是否已存在至少一个 Parquet 分区文件。"""
    root = _resolve_dir(parquet_dir)
    if not root.exists():
        return False
    return any(root.glob("year_month=*/*.parquet"))


def _dir_size_bytes(root: Path) -> int:
    total = 0
    if not root.exists():
        return 0
    for fp in root.rglob("*.parquet"):
        try:
            total += fp.stat().st_size
        except OSError:
            pass
    return total


def _export_via_sqlite_cursor(mkt_db_path: Path, con: duckdb.DuckDBPyConnection) -> int:
    """离线安全回退：通过 Python sqlite3 分批读取并写入 DuckDB 内存/临时表。"""
    src = sqlite3.connect(str(mkt_db_path), timeout=30.0)
    try:
        cols_info = src.execute("PRAGMA table_info(price_history)").fetchall()
        if not cols_info:
            return 0
        col_names = {str(r[1]) for r in cols_info}
        etag_expr = "etag" if "etag" in col_names else "NULL"
        fetched_expr = "fetched_at" if "fetched_at" in col_names else "''"
        select_sql = (
            f"SELECT type_id, region_id, date, average, highest, lowest, "
            f"volume, order_count, {fetched_expr}, {etag_expr} FROM price_history"
        )
        cur = src.execute(select_sql)
        total = 0
        while True:
            batch = cur.fetchmany(_EXPORT_BATCH_SIZE)
            if not batch:
                break
            rows = [
                (
                    int(r[0]),
                    int(r[1]),
                    str(r[2]),
                    float(r[3] or 0.0),
                    float(r[4] or 0.0),
                    float(r[5] or 0.0),
                    int(r[6] or 0),
                    int(r[7] or 0),
                    str(r[8] or ""),
                    str(r[9]) if r[9] is not None else None,
                    str(r[2])[:7],
                )
                for r in batch
            ]
            con.executemany(
                "INSERT INTO hist VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
            total += len(rows)
        return total
    finally:
        src.close()


def _export_via_duckdb_sqlite(
    mkt_db_path: Path, con: duckdb.DuckDBPyConnection, tmp_dir: Path
) -> tuple[int, int] | None:
    """优先使用 DuckDB 原生 sqlite 扩展直读并流式写出 Parquet 分区（426 万行秒级）。"""
    try:
        con.execute("LOAD sqlite")
    except Exception:
        try:
            con.execute("INSTALL sqlite; LOAD sqlite;")
        except Exception:
            log.debug("安装或加载 DuckDB sqlite 扩展失败，将回退 sqlite3 游标", exc_info=True)
            return None

    db_posix = _sql_quote_path(mkt_db_path.resolve())
    tmp_posix = _sql_quote_path(tmp_dir)
    try:
        con.execute(f"ATTACH '{db_posix}' AS _src_mkt (TYPE SQLITE, READ_ONLY)")
        cols_info = con.execute("PRAGMA table_info('_src_mkt.price_history')").fetchall()
        if not cols_info:
            return 0, 0
        col_names = {str(r[1]) for r in cols_info}
        etag_expr = "CAST(etag AS VARCHAR)" if "etag" in col_names else "CAST(NULL AS VARCHAR)"
        fetched_expr = "CAST(fetched_at AS VARCHAR)" if "fetched_at" in col_names else "''"
        total_row = con.execute("SELECT COUNT(*) FROM _src_mkt.price_history").fetchone()
        total_rows = int(total_row[0]) if total_row else 0
        if total_rows == 0:
            return 0, 0
        con.execute(
            f"""
            COPY (
                SELECT
                    CAST(type_id AS BIGINT) AS type_id,
                    CAST(region_id AS BIGINT) AS region_id,
                    CAST(date AS VARCHAR) AS date,
                    COALESCE(CAST(average AS DOUBLE), 0.0) AS average,
                    COALESCE(CAST(highest AS DOUBLE), 0.0) AS highest,
                    COALESCE(CAST(lowest AS DOUBLE), 0.0) AS lowest,
                    COALESCE(CAST(volume AS BIGINT), 0) AS volume,
                    COALESCE(CAST(order_count AS BIGINT), 0) AS order_count,
                    COALESCE({fetched_expr}, '') AS fetched_at,
                    {etag_expr} AS etag,
                    SUBSTR(CAST(date AS VARCHAR), 1, 7) AS year_month
                FROM _src_mkt.price_history
            ) TO '{tmp_posix}' (FORMAT PARQUET, COMPRESSION ZSTD, PARTITION_BY (year_month), OVERWRITE_OR_IGNORE 1)
            """
        )
        partitions = len([p for p in tmp_dir.iterdir() if p.is_dir() and p.name.startswith("year_month=")])
        return total_rows, partitions
    except Exception:
        log.debug("DuckDB sqlite 扩展直读导出失败，回退 sqlite3 游标", exc_info=True)
        return None


def export_sqlite_history_to_parquet(
    mkt_db_path: str | Path | None = None,
    parquet_dir: str | Path | None = None,
) -> dict[str, Any]:
    """将 SQLite `price_history` 全量无损导出为按月分区、ZSTD 压缩的 Parquet 目录。

    优先使用 DuckDB 原生 sqlite 扩展直读导出；离线或扩展不可用时回退 Python sqlite3 游标。
    使用临时目录导出完成后再原子替换目标目录，失败时保留既有分区。
    返回 `{"rows", "partitions", "parquet_bytes", "elapsed_ms"}`。
    """
    t0 = time.perf_counter()
    if mkt_db_path is not None:
        src_path = Path(mkt_db_path)
    else:
        from services.infra.database_manager import DB_PATH_MAP

        src_path = Path(DB_PATH_MAP["mkt"])
    target_dir = _resolve_dir(parquet_dir)
    if not src_path.exists():
        return {"rows": 0, "partitions": 0, "parquet_bytes": 0, "elapsed_ms": 0.0}

    parent = target_dir.parent
    parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = parent / f".{target_dir.name}.tmp-{uuid.uuid4().hex[:8]}"
    backup_dir = parent / f".{target_dir.name}.bak-{uuid.uuid4().hex[:8]}"

    con = _new_limited_duckdb()
    try:
        fast = _export_via_duckdb_sqlite(src_path, con, tmp_dir)
        if fast is not None:
            total_rows, partitions = fast
            if total_rows == 0:
                elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                return {"rows": 0, "partitions": 0, "parquet_bytes": 0, "elapsed_ms": elapsed_ms}
        else:
            con.execute(_CREATE_HISTORY_TABLE_SQL)
            total_rows = _export_via_sqlite_cursor(src_path, con)
            if total_rows == 0:
                elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                return {"rows": 0, "partitions": 0, "parquet_bytes": 0, "elapsed_ms": elapsed_ms}

            tmp_posix = _sql_quote_path(tmp_dir)
            con.execute(
                f"COPY hist TO '{tmp_posix}' "
                "(FORMAT PARQUET, COMPRESSION ZSTD, PARTITION_BY (year_month), OVERWRITE_OR_IGNORE 1)"
            )
            partitions = len([p for p in tmp_dir.iterdir() if p.is_dir() and p.name.startswith("year_month=")])
    except Exception:
        if tmp_dir.exists():
            shutil.rmtree(tmp_dir, ignore_errors=True)
        raise
    finally:
        con.close()

    with _DUCKDB_LOCK:
        release_idle_duckdb(force=True)
        try:
            if target_dir.exists():
                os.replace(target_dir, backup_dir)
            os.replace(tmp_dir, target_dir)
        except Exception:
            if backup_dir.exists() and not target_dir.exists():
                os.replace(backup_dir, target_dir)
            if tmp_dir.exists():
                shutil.rmtree(tmp_dir, ignore_errors=True)
            raise
    if backup_dir.exists():
        shutil.rmtree(backup_dir, ignore_errors=True)

    parquet_bytes = _dir_size_bytes(target_dir)
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "rows": total_rows,
        "partitions": partitions,
        "parquet_bytes": parquet_bytes,
        "elapsed_ms": elapsed_ms,
    }


def append_history_rows(
    rows: Sequence[dict[str, Any]],
    parquet_dir: str | Path | None = None,
) -> int:
    """将增量 `price_history` 行按月度分区去重合并（保留最新 `fetched_at`）后原子写回。"""
    if not rows:
        return 0
    root = _resolve_dir(parquet_dir)
    by_ym: dict[str, list[tuple[Any, ...]]] = {}
    for entry in rows:
        dt = str(entry.get("date") or "")
        if len(dt) < 7:
            continue
        ym = dt[:7]
        by_ym.setdefault(ym, []).append(
            (
                int(entry["type_id"]),
                int(entry["region_id"]),
                dt,
                float(entry.get("average") or 0.0),
                float(entry.get("highest") or entry.get("average") or 0.0),
                float(entry.get("lowest") or entry.get("average") or 0.0),
                int(entry.get("volume") or 0),
                int(entry.get("order_count") or 0),
                str(entry.get("fetched_at") or ""),
                str(entry["etag"]) if entry.get("etag") is not None else None,
            )
        )

    written = 0
    for ym, batch in by_ym.items():
        part_dir = root / f"year_month={ym}"
        part_dir.mkdir(parents=True, exist_ok=True)
        tmp_file = part_dir / f".merge-{uuid.uuid4().hex[:8]}.parquet"
        out_file = part_dir / "data_0.parquet"
        with _DUCKDB_LOCK:
            existing_files = sorted(part_dir.glob("*.parquet"))
            con = _new_limited_duckdb()
            try:
                try:
                    con.execute(
                        """
                        CREATE TABLE incoming (
                            type_id BIGINT,
                            region_id BIGINT,
                            date VARCHAR,
                            average DOUBLE,
                            highest DOUBLE,
                            lowest DOUBLE,
                            volume BIGINT,
                            order_count BIGINT,
                            fetched_at VARCHAR,
                            etag VARCHAR
                        )
                        """
                    )
                    con.executemany(
                        "INSERT INTO incoming VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        batch,
                    )
                    if existing_files:
                        src_glob = _sql_quote_path(part_dir / "*.parquet")
                        con.execute(
                            f"""
                            COPY (
                                SELECT type_id, region_id, date, average, highest, lowest,
                                       volume, order_count, fetched_at, etag
                                FROM (
                                    SELECT *,
                                           ROW_NUMBER() OVER (
                                               PARTITION BY type_id, region_id, date
                                               ORDER BY fetched_at DESC, _src_prio DESC
                                           ) AS _rn
                                    FROM (
                                        SELECT type_id, region_id, date, average, highest, lowest,
                                               volume, order_count, fetched_at, etag, 0 AS _src_prio
                                        FROM read_parquet('{src_glob}')
                                        UNION ALL
                                        SELECT type_id, region_id, date, average, highest, lowest,
                                               volume, order_count, fetched_at, etag, 1 AS _src_prio
                                        FROM incoming
                                    )
                                )
                                WHERE _rn = 1
                                ORDER BY type_id, region_id, date
                            ) TO '{_sql_quote_path(tmp_file)}' (FORMAT PARQUET, COMPRESSION ZSTD)
                            """
                        )
                    else:
                        con.execute(
                            f"""
                            COPY (
                                SELECT type_id, region_id, date, average, highest, lowest,
                                       volume, order_count, fetched_at, etag
                                FROM (
                                    SELECT *,
                                           ROW_NUMBER() OVER (
                                               PARTITION BY type_id, region_id, date
                                               ORDER BY fetched_at DESC
                                           ) AS _rn
                                    FROM incoming
                                )
                                WHERE _rn = 1
                                ORDER BY type_id, region_id, date
                            ) TO '{_sql_quote_path(tmp_file)}' (FORMAT PARQUET, COMPRESSION ZSTD)
                            """
                        )
                finally:
                    con.close()
                release_idle_duckdb(force=True)
                os.replace(tmp_file, out_file)
                for old_fp in existing_files:
                    if old_fp != out_file:
                        old_fp.unlink(missing_ok=True)
                written += len(batch)
            finally:
                if tmp_file.exists():
                    try:
                        tmp_file.unlink()
                    except OSError:
                        pass
    return written


def query_item_history(
    type_id: int,
    region_id: int = 10000002,
    days: int | None = None,
    *,
    parquet_dir: str | Path | None = None,
) -> list[dict[str, Any]]:
    """查询单物品历史行情（字段与 `services.market.price_history.get_cached_history` 等价）。"""
    root = _resolve_dir(parquet_dir)
    if not has_parquet_history(root):
        return []
    glob_path = _parquet_glob(root)
    sql = (
        f"SELECT date, average, highest, lowest, volume, order_count "
        f"FROM read_parquet('{glob_path}', hive_partitioning=true) "
        f"WHERE type_id = ? AND region_id = ?"
    )
    params: list[Any] = [int(type_id), int(region_id)]
    if days is not None and int(days) > 0:
        cutoff = (datetime.now(UTC).date() - timedelta(days=int(days))).isoformat()
        sql += " AND date >= ?"
        params.append(cutoff)
    sql += " ORDER BY date ASC"

    try:
        with _shared_read_duckdb() as con:
            rows = con.execute(sql, params).fetchall()
        return [
            {
                "date": str(r[0]),
                "average": float(r[1] or 0.0),
                "highest": float(r[2] or 0.0),
                "lowest": float(r[3] or 0.0),
                "volume": int(r[4] or 0),
                "order_count": int(r[5] or 0),
            }
            for r in rows
        ]
    except Exception:
        log.debug("DuckDB query_item_history 失败 type_id=%s region_id=%s", type_id, region_id, exc_info=True)
        return []


def query_daily_weighted_index(
    type_ids: Sequence[int],
    region_id: int = 10000002,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    ma_window: int = 7,
    parquet_dir: str | Path | None = None,
) -> list[dict[str, Any]]:
    """使用 DuckDB 窗口函数计算日度成交额加权指数与移动均线。"""
    clean_ids = sorted({int(t) for t in type_ids if int(t) > 0})
    if not clean_ids:
        return []
    root = _resolve_dir(parquet_dir)
    if not has_parquet_history(root):
        return []
    window = max(1, int(ma_window))
    preceding = window - 1
    glob_path = _parquet_glob(root)
    ph = ",".join("?" for _ in clean_ids)
    where_clauses = ["region_id = ?", f"type_id IN ({ph})"]
    params: list[Any] = [int(region_id), *clean_ids]
    if start_date:
        where_clauses.append("date >= ?")
        params.append(str(start_date))
    if end_date:
        where_clauses.append("date <= ?")
        params.append(str(end_date))
    where_sql = " AND ".join(where_clauses)

    sql = f"""
    WITH daily AS (
        SELECT
            date,
            SUM(average * volume) AS turnover,
            SUM(volume) AS total_volume,
            COUNT(DISTINCT type_id) AS item_count,
            CASE WHEN SUM(volume) > 0 THEN SUM(average * volume) / SUM(volume) ELSE AVG(average) END AS weighted_avg
        FROM read_parquet('{glob_path}', hive_partitioning=true)
        WHERE {where_sql}
        GROUP BY date
    )
    SELECT
        date,
        weighted_avg,
        turnover,
        total_volume,
        item_count,
        AVG(weighted_avg) OVER (ORDER BY date ROWS BETWEEN {preceding} PRECEDING AND CURRENT ROW) AS ma
    FROM daily
    ORDER BY date ASC
    """
    with _shared_read_duckdb() as con:
        rows = con.execute(sql, params).fetchall()
    return [
        {
            "date": str(r[0]),
            "weighted_avg": float(r[1] or 0.0),
            "turnover": float(r[2] or 0.0),
            "total_volume": int(r[3] or 0),
            "item_count": int(r[4] or 0),
            "ma": float(r[5] or 0.0),
        }
        for r in rows
    ]


def _list_year_month_dirs(root: Path) -> list[Path]:
    """返回目录下按字典序排列的 year_month=* 分区子目录。"""
    if not root.exists():
        return []
    return sorted(p for p in root.iterdir() if p.is_dir() and p.name.startswith("year_month="))


def query_rolling_item_metrics(
    type_ids: Sequence[int],
    region_id: int = 10000002,
    *,
    days: int = 30,
    parquet_dir: str | Path | None = None,
) -> dict[int, dict[str, Any]]:
    """使用 DuckDB 窗口函数批量计算各物品最新价、7d/30d 均价、日均成交额与 7d 涨跌幅。"""
    clean_ids = sorted({int(t) for t in type_ids if int(t) > 0})
    if not clean_ids:
        return {}
    root = _resolve_dir(parquet_dir)
    if not has_parquet_history(root):
        return {}
    glob_path = _parquet_glob(root)
    ph = ",".join("?" for _ in clean_ids)
    window = max(7, int(days))
    lookback_days = max(window * 2, 60)
    cutoff_date = (date.today() - timedelta(days=lookback_days)).isoformat()

    def _run_query(where_extra: str, extra_params: list[Any]) -> list[tuple[Any, ...]]:
        sql = f"""
        WITH ranked AS (
            SELECT
                type_id,
                date,
                average,
                volume,
                average * volume AS turnover,
                ROW_NUMBER() OVER (PARTITION BY type_id ORDER BY date DESC) AS rn
            FROM read_parquet('{glob_path}', hive_partitioning=true)
            WHERE region_id = ? AND type_id IN ({ph}){where_extra}
        ),
        scoped AS (
            SELECT * FROM ranked WHERE rn <= {window}
        )
        SELECT
            type_id,
            MAX(CASE WHEN rn = 1 THEN date END) AS latest_date,
            MAX(CASE WHEN rn = 1 THEN average END) AS latest_price,
            AVG(CASE WHEN rn <= 7 THEN average END) AS avg_7d,
            AVG(average) AS avg_window,
            AVG(turnover) AS avg_daily_turnover,
            MAX(CASE WHEN rn = 7 THEN average END) AS price_7d_ago
        FROM scoped
        GROUP BY type_id
        """
        with _shared_read_duckdb() as con:
            return list(con.execute(sql, [int(region_id), *clean_ids, *extra_params]).fetchall())

    rows = _run_query(" AND date >= ?", [cutoff_date])
    found_ids = {int(r[0]) for r in rows}
    missing_ids = [tid for tid in clean_ids if tid not in found_ids]
    if missing_ids:
        miss_ph = ",".join("?" for _ in missing_ids)
        fb_sql = f"""
        WITH ranked AS (
            SELECT
                type_id,
                date,
                average,
                volume,
                average * volume AS turnover,
                ROW_NUMBER() OVER (PARTITION BY type_id ORDER BY date DESC) AS rn
            FROM read_parquet('{glob_path}', hive_partitioning=true)
            WHERE region_id = ? AND type_id IN ({miss_ph})
        ),
        scoped AS (
            SELECT * FROM ranked WHERE rn <= {window}
        )
        SELECT
            type_id,
            MAX(CASE WHEN rn = 1 THEN date END) AS latest_date,
            MAX(CASE WHEN rn = 1 THEN average END) AS latest_price,
            AVG(CASE WHEN rn <= 7 THEN average END) AS avg_7d,
            AVG(average) AS avg_window,
            AVG(turnover) AS avg_daily_turnover,
            MAX(CASE WHEN rn = 7 THEN average END) AS price_7d_ago
        FROM scoped
        GROUP BY type_id
        """
        with _shared_read_duckdb() as con:
            rows.extend(con.execute(fb_sql, [int(region_id), *missing_ids]).fetchall())

    out: dict[int, dict[str, Any]] = {}
    for r in rows:
        tid = int(r[0])
        latest_price = float(r[2] or 0.0)
        price_7d_ago = float(r[6]) if r[6] is not None else None
        chg_7d_pct: float | None = None
        if price_7d_ago is not None and price_7d_ago > 0:
            chg_7d_pct = (latest_price - price_7d_ago) / price_7d_ago * 100.0
        out[tid] = {
            "type_id": tid,
            "latest_date": str(r[1] or ""),
            "latest_price": latest_price,
            "avg_7d": float(r[3] or 0.0),
            "avg_window": float(r[4] or 0.0),
            "avg_daily_turnover": float(r[5] or 0.0),
            "change_7d_pct": chg_7d_pct,
        }
    return out


def query_latest_history_date(
    region_id: int | None = None,
    *,
    parquet_dir: str | Path | None = None,
) -> str | None:
    """查询 Parquet 历史行情中的最新日期（优先仅扫最新 year_month 分区，带 30s TTL 与缓存代际失效）。"""
    root = _resolve_dir(parquet_dir)
    if not has_parquet_history(root):
        return None
    cache_key = (str(root), int(region_id) if region_id is not None else None)
    gen = _get_cache_generation()
    now = time.monotonic()
    with _LATEST_DATE_LOCK:
        cached = _LATEST_DATE_CACHE.get(cache_key)
        if cached is not None and cached[1] == gen and now - cached[0] < _LATEST_DATE_TTL_SEC:
            return cached[2]

    def _query_glob(gpath: str) -> str | None:
        sql = f"SELECT MAX(date) FROM read_parquet('{gpath}', hive_partitioning=true)"
        params: list[Any] = []
        if region_id is not None:
            sql += " WHERE region_id = ?"
            params.append(int(region_id))
        with _shared_read_duckdb() as con:
            row = con.execute(sql, params).fetchone()
        return str(row[0]) if row and row[0] else None

    result: str | None = None
    ym_dirs = _list_year_month_dirs(root)
    if ym_dirs:
        for ym_dir in reversed(ym_dirs):
            if any(ym_dir.rglob("*.parquet")):
                pat = f"{ym_dir.resolve().as_posix()}/**/*.parquet"
                result = _query_glob(pat)
                if result:
                    break
    if not result:
        result = _query_glob(_parquet_glob(root))
    with _LATEST_DATE_LOCK:
        _LATEST_DATE_CACHE[cache_key] = (now, gen, result)
    return result
