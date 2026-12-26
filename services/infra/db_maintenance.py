"""本地数据库自动维护服务（每日后台低优先级执行，不阻塞冷启动）。

职责（严格不改动 ``user.db`` 业务数据）：
1. ``market.db`` 滚动裁剪：清理超过 ``HISTORY_KEEP_DAYS``（默认 180 天）的 ``price_history``
   与 ``market_volume_snapshots`` 记录，防止本地行情库无限膨胀。
2. 空间回收：执行 ``PRAGMA wal_checkpoint(TRUNCATE)`` 与 ``PRAGMA optimize``；当死页占比
   达到阈值（>= 20% 且 >= 8 MB）时自动 ``VACUUM`` 收缩磁盘体积。
3. 冗余清理：按 ADR-003 清理 ``database/backups/market*.db``、0 字节 ``bp.db``/``ref.db``、
   归档遗留 ``items.db``、清理 ``reference.db`` 中未使用的 ``blueprint_*`` 表。
4. 24 小时节流：通过 ``database/.last_maintenance_ts`` 控制每天最多跑一次。
"""

from __future__ import annotations

import shutil
import sqlite3
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from core.logger import log

__all__ = [
    "DEFAULT_KEEP_DAYS",
    "MAINTENANCE_INTERVAL_SECONDS",
    "maybe_run_daily_maintenance",
    "prune_market_history",
    "run_daily_maintenance",
]

DEFAULT_KEEP_DAYS: int = 180
MAINTENANCE_INTERVAL_SECONDS: int = 24 * 3600
_VACUUM_MIN_FREE_RATIO: float = 0.20
_VACUUM_MIN_FREE_BYTES: int = 8 * 1024 * 1024  # 8 MB
_MARKER_NAME = ".last_maintenance_ts"
_ZERO_BYTE_TARGETS = ("bp.db", "ref.db")
_POLLUTED_PATTERNS = ("';", "DROP TABLE", "UNION SELECT", "test_inject", "sqli")


def _default_db_dir() -> Path:
    from core.paths import database_dir

    return Path(database_dir())


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (name,),
    ).fetchone()
    return row is not None


def prune_market_history(
    market_db_path: Path,
    *,
    keep_days: int = DEFAULT_KEEP_DAYS,
    vacuum_min_free_bytes: int = _VACUUM_MIN_FREE_BYTES,
) -> dict[str, Any]:
    """对 ``market.db`` 执行滚动日期裁剪、WAL 截断与按需 ``VACUUM``。"""
    stats: dict[str, Any] = {
        "pruned_price_history": 0,
        "pruned_volume_snapshots": 0,
        "vacuumed": False,
        "reclaimed_bytes": 0,
    }
    if not market_db_path.exists() or not market_db_path.is_file():
        return stats

    cutoff = (datetime.now(UTC) - timedelta(days=max(1, int(keep_days)))).strftime("%Y-%m-%d")
    size_before = market_db_path.stat().st_size

    conn = sqlite3.connect(str(market_db_path), timeout=5.0)
    try:
        conn.execute("PRAGMA busy_timeout = 3000")
        if _table_exists(conn, "price_history"):
            cur = conn.execute("DELETE FROM price_history WHERE date < ?", (cutoff,))
            stats["pruned_price_history"] = max(0, cur.rowcount or 0)
        if _table_exists(conn, "market_volume_snapshots"):
            cols = {r[1] for r in conn.execute("PRAGMA table_info(market_volume_snapshots)").fetchall()}
            date_col = "snapshot_date" if "snapshot_date" in cols else ("date" if "date" in cols else "")
            if date_col:
                cur = conn.execute(f'DELETE FROM market_volume_snapshots WHERE "{date_col}" < ?', (cutoff,))
                stats["pruned_volume_snapshots"] = max(0, cur.rowcount or 0)
        conn.commit()

        try:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except sqlite3.DatabaseError:
            log.debug("market.db wal_checkpoint 跳过", exc_info=True)

        page_count = int((conn.execute("PRAGMA page_count").fetchone() or (0,))[0] or 0)
        freelist_count = int((conn.execute("PRAGMA freelist_count").fetchone() or (0,))[0] or 0)
        page_size = int((conn.execute("PRAGMA page_size").fetchone() or (4096,))[0] or 4096)
        free_bytes = freelist_count * page_size
        free_ratio = (freelist_count / page_count) if page_count > 0 else 0.0

        if free_ratio >= _VACUUM_MIN_FREE_RATIO and free_bytes >= vacuum_min_free_bytes:
            conn.execute("VACUUM")
            stats["vacuumed"] = True

        try:
            conn.execute("PRAGMA optimize")
        except sqlite3.DatabaseError:
            log.debug("market.db PRAGMA optimize 跳过", exc_info=True)
    finally:
        conn.close()

    size_after = market_db_path.stat().st_size if market_db_path.exists() else size_before
    stats["reclaimed_bytes"] = max(0, size_before - size_after)
    return stats


def _cleanup_legacy_files(db_dir: Path) -> dict[str, int]:
    """清理 ADR-003 冗余市场备份、0 字节占位库、污染测试库与 reference.db 废弃表。"""
    cleaned = {"market_backups": 0, "junk_files": 0, "archived_items_db": 0, "dropped_ref_bp_tables": 0}
    if not db_dir.exists():
        return cleaned

    # 1. 清理 database/backups/market*.db
    backups_dir = db_dir / "backups"
    if backups_dir.is_dir():
        for bkp in backups_dir.glob("market*.db"):
            if bkp.is_file():
                try:
                    bkp.unlink()
                    cleaned["market_backups"] += 1
                except OSError:
                    log.debug("清理旧市场备份失败: %s", bkp, exc_info=True)

    # 2. 清理 0 字节 bp.db / ref.db 与异常测试库文件
    for entry in db_dir.iterdir():
        if not entry.is_file():
            continue
        name = entry.name
        is_zero_junk = name in _ZERO_BYTE_TARGETS and entry.stat().st_size == 0
        is_polluted = any(pat.lower() in name.lower() for pat in _POLLUTED_PATTERNS)
        if is_zero_junk or is_polluted:
            try:
                entry.unlink()
                cleaned["junk_files"] += 1
            except OSError:
                log.debug("清理冗余文件失败: %s", entry, exc_info=True)

    # 3. 归档遗留 items.db -> database/archive/items.db
    legacy_items = db_dir / "items.db"
    if legacy_items.is_file():
        try:
            archive_dir = db_dir / "archive"
            archive_dir.mkdir(parents=True, exist_ok=True)
            dest = archive_dir / legacy_items.name
            if not dest.exists():
                shutil.move(str(legacy_items), str(dest))
                cleaned["archived_items_db"] += 1
        except OSError:
            log.debug("归档 legacy items.db 失败", exc_info=True)

    # 4. 清理 reference.db 中遗留未用的 blueprint_* 表
    ref_db = db_dir / "reference.db"
    if ref_db.is_file():
        conn = sqlite3.connect(str(ref_db), timeout=5.0)
        try:
            rows = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'blueprint_%'"
            ).fetchall()
            if rows:
                for (tbl,) in rows:
                    safe_tbl = str(tbl).replace('"', '""')
                    conn.execute(f'DROP TABLE IF EXISTS "{safe_tbl}"')
                    cleaned["dropped_ref_bp_tables"] += 1
                conn.commit()
                conn.execute("VACUUM")
        except sqlite3.DatabaseError:
            log.debug("清理 reference.db 遗留蓝图表失败", exc_info=True)
        finally:
            conn.close()

    return cleaned


def run_daily_maintenance(
    db_dir: Path | None = None,
    *,
    keep_days: int = DEFAULT_KEEP_DAYS,
    vacuum_min_free_bytes: int = _VACUUM_MIN_FREE_BYTES,
) -> dict[str, Any]:
    """立即执行一次本地数据库自动维护（不检查 24h 节流）。"""
    target_dir = Path(db_dir) if db_dir is not None else _default_db_dir()
    market_stats = prune_market_history(
        target_dir / "market.db",
        keep_days=keep_days,
        vacuum_min_free_bytes=vacuum_min_free_bytes,
    )
    file_stats = _cleanup_legacy_files(target_dir)
    result = {**market_stats, **file_stats, "skipped": False}

    if any(
        (
            result["pruned_price_history"],
            result["pruned_volume_snapshots"],
            result["vacuumed"],
            result["market_backups"],
            result["junk_files"],
            result["archived_items_db"],
            result["dropped_ref_bp_tables"],
        )
    ):
        log.info(
            "数据库自动维护完成: price_history裁剪=%d, volume_snapshots裁剪=%d, "
            "vacuum=%s, 回收=%.2fMB, 旧市场备份=%d, 冗余文件=%d, reference废弃表=%d",
            result["pruned_price_history"],
            result["pruned_volume_snapshots"],
            result["vacuumed"],
            result["reclaimed_bytes"] / (1024 * 1024),
            result["market_backups"],
            result["junk_files"],
            result["dropped_ref_bp_tables"],
        )
    return result


def maybe_run_daily_maintenance(
    db_dir: Path | None = None,
    *,
    interval_seconds: int = MAINTENANCE_INTERVAL_SECONDS,
    keep_days: int = DEFAULT_KEEP_DAYS,
    force: bool = False,
) -> dict[str, Any]:
    """按 24 小时节流执行自动维护；未到期时直接跳过（耗时 <1 ms）。"""
    target_dir = Path(db_dir) if db_dir is not None else _default_db_dir()
    marker = target_dir / _MARKER_NAME
    now = time.time()

    if not force and marker.is_file():
        try:
            last_ts = float(marker.read_text(encoding="utf-8").strip() or "0")
            if now - last_ts < max(0, int(interval_seconds)):
                return {"skipped": True}
        except (OSError, ValueError):
            pass

    result = run_daily_maintenance(target_dir, keep_days=keep_days)
    try:
        if target_dir.is_dir():
            marker.write_text(f"{now:.3f}\n", encoding="utf-8")
    except OSError:
        log.debug("写入数据库维护时间戳失败", exc_info=True)
    return result
