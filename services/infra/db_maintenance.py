"""本地数据库自动维护、存储诊断与一键瘦身服务（不阻塞冷启动）。

职责（严格不改动 ``user.db`` 业务数据）：
1. ``market.db`` 滚动裁剪：清理超过 ``DEFAULT_KEEP_DAYS``（35 天）的 ``price_history``
   与超过 ``SNAPSHOT_KEEP_DAYS``（30 天）的 ``market_volume_snapshots`` 记录，
   并清理同 ``region_id`` 下旧 ``fetch_time`` 的 ``market_prices`` 快照。
2. 空间回收：执行 ``PRAGMA wal_checkpoint(TRUNCATE)`` 与 ``PRAGMA optimize``；当死页占比
   达到阈值（>= 20% 且 >= 8 MB）或显式指定 ``force_vacuum`` 时 ``VACUUM`` 收缩磁盘体积。
3. 冗余清理：按 ADR-003 清理 ``database/backups/market*.db``、0 字节 ``bp.db``/``ref.db``、
   归档遗留 ``items.db``、清理 ``reference.db`` 中未使用的 ``blueprint_*`` 表。
4. 存储诊断与按需瘦身：统计四库体积、``market.db`` 前 8 大表行数、Parquet 目录体积及
   ``data/`` 下可安全清理的 SDE 原始离线包，并支持一键裁剪与白名单清理。
5. 24 小时节流：通过 ``database/.last_maintenance_ts`` 控制每天最多自动跑一次。
"""

from __future__ import annotations

import contextlib
import os
import shutil
import sqlite3
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from core.logger import log

__all__ = [
    "CLEANABLE_SDE_FILES",
    "DEFAULT_KEEP_DAYS",
    "MAINTENANCE_INTERVAL_SECONDS",
    "SNAPSHOT_KEEP_DAYS",
    "cleanup_storage",
    "get_storage_stats",
    "maybe_run_daily_maintenance",
    "prune_market_history",
    "run_daily_maintenance",
]

DEFAULT_KEEP_DAYS: int = 35
SNAPSHOT_KEEP_DAYS: int = 30
MAINTENANCE_INTERVAL_SECONDS: int = 24 * 3600
_VACUUM_MIN_FREE_RATIO: float = 0.20
_VACUUM_MIN_FREE_BYTES: int = 8 * 1024 * 1024  # 8 MB
_REF_DB_MIN_VALID_BYTES: int = 1 * 1024 * 1024  # 1 MB
_MARKER_NAME = ".last_maintenance_ts"
_ZERO_BYTE_TARGETS = ("bp.db", "ref.db")
_POLLUTED_PATTERNS = ("';", "DROP TABLE", "UNION SELECT", "test_inject", "sqli")
_DB_FILE_NAMES: tuple[str, ...] = ("market.db", "reference.db", "user.db", "blueprint.db")

#: 建库完成后可从 ``data/`` 安全移除的 SDE 原始离线包白名单。
CLEANABLE_SDE_FILES: tuple[str, ...] = (
    "universe_data.json",
    "typeIDs.yaml",
    "typeIDs.pkl",
    "sde.zip",
    "blueprints.yaml",
    "typeMaterials.yaml",
    "staStations.yaml",
    "stationOperations.yaml",
    "stationServices.yaml",
    "dogmaEffects.yaml",
    "dogmaAttributes.yaml",
    "npcCorporations.yaml",
    "marketGroups.yaml",
    "marketGroups.pkl",
    "agents.yaml",
    "researchAgents.yaml",
    "groupIDs.yaml",
    "iconIDs.yaml",
    "categories.yaml",
    "metaGroups.yaml",
)
_CLEANABLE_SDE_SET = frozenset(CLEANABLE_SDE_FILES)


def _default_db_dir() -> Path:
    from core.paths import database_dir

    return Path(database_dir())


def _default_data_dir() -> Path:
    from core.paths import data_dir

    return Path(data_dir())


def _bytes_to_mb(size_bytes: int) -> float:
    return round(max(0, size_bytes) / (1024 * 1024), 2)


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (name,),
    ).fetchone()
    return row is not None


def _prune_old_market_prices(conn: sqlite3.Connection) -> int:
    """清理 ``market_prices`` 中每个 ``region_id`` 下早于最新 ``fetch_time`` 的旧快照。"""
    if not _table_exists(conn, "market_prices"):
        return 0
    cols = {r[1] for r in conn.execute("PRAGMA table_info(market_prices)").fetchall()}
    if "fetch_time" not in cols or "region_id" not in cols:
        return 0
    cur = conn.execute(
        """
        DELETE FROM market_prices
        WHERE EXISTS (
            SELECT 1
            FROM market_prices AS latest
            WHERE latest.region_id = market_prices.region_id
              AND latest.fetch_time > market_prices.fetch_time
        )
        """
    )
    return max(0, cur.rowcount or 0)


def prune_market_history(
    market_db_path: Path,
    *,
    keep_days: int = DEFAULT_KEEP_DAYS,
    snapshot_keep_days: int = SNAPSHOT_KEEP_DAYS,
    prune_history: bool = True,
    prune_snapshots: bool = True,
    prune_old_prices: bool = True,
    vacuum: bool = True,
    force_vacuum: bool = False,
    vacuum_min_free_bytes: int = _VACUUM_MIN_FREE_BYTES,
) -> dict[str, Any]:
    """对 ``market.db`` 执行滚动日期裁剪、旧价格快照清理、WAL 截断与按需/强制 ``VACUUM``。"""
    stats: dict[str, Any] = {
        "pruned_price_history": 0,
        "pruned_volume_snapshots": 0,
        "pruned_old_market_prices": 0,
        "vacuumed": False,
        "reclaimed_bytes": 0,
    }
    if not market_db_path.exists() or not market_db_path.is_file():
        return stats

    history_cutoff = (datetime.now(UTC) - timedelta(days=max(1, int(keep_days)))).strftime("%Y-%m-%d")
    snapshot_cutoff = (datetime.now(UTC) - timedelta(days=max(1, int(snapshot_keep_days)))).strftime("%Y-%m-%d")
    size_before = market_db_path.stat().st_size

    def _db_write_lock(alias: str, target_path: Path):
        try:
            from services.infra.database_manager import get_db

            db_mgr = get_db()
            mapped = db_mgr._paths.get(alias) if hasattr(db_mgr, "_paths") else None
            if mapped is not None and Path(mapped).resolve() == target_path.resolve():
                lock = db_mgr._write_locks.get(alias)
                if lock is not None:
                    return lock
        except Exception:
            log.debug("获取 DatabaseManager 写锁失败，降级无锁执行", exc_info=True)
        return contextlib.nullcontext()

    with _db_write_lock("mkt", market_db_path):
        conn = sqlite3.connect(str(market_db_path), timeout=10.0)
        try:
            conn.execute("PRAGMA busy_timeout = 5000")
            if prune_history and _table_exists(conn, "price_history"):
                cur = conn.execute("DELETE FROM price_history WHERE date < ?", (history_cutoff,))
                stats["pruned_price_history"] = max(0, cur.rowcount or 0)
            if prune_snapshots and _table_exists(conn, "market_volume_snapshots"):
                cols = {r[1] for r in conn.execute("PRAGMA table_info(market_volume_snapshots)").fetchall()}
                date_col = "snapshot_date" if "snapshot_date" in cols else ("date" if "date" in cols else "")
                if date_col:
                    cur = conn.execute(
                        f'DELETE FROM market_volume_snapshots WHERE "{date_col}" < ?', (snapshot_cutoff,)
                    )
                    stats["pruned_volume_snapshots"] = max(0, cur.rowcount or 0)
            if prune_old_prices:
                stats["pruned_old_market_prices"] = _prune_old_market_prices(conn)
            conn.commit()

            try:
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            except sqlite3.DatabaseError:
                log.debug("market.db wal_checkpoint 跳过", exc_info=True)

            if vacuum:
                page_count = int((conn.execute("PRAGMA page_count").fetchone() or (0,))[0] or 0)
                freelist_count = int((conn.execute("PRAGMA freelist_count").fetchone() or (0,))[0] or 0)
                page_size = int((conn.execute("PRAGMA page_size").fetchone() or (4096,))[0] or 4096)
                free_bytes = freelist_count * page_size
                free_ratio = (freelist_count / page_count) if page_count > 0 else 0.0

                if force_vacuum or (free_ratio >= _VACUUM_MIN_FREE_RATIO and free_bytes >= vacuum_min_free_bytes):
                    conn.execute("VACUUM")
                    stats["vacuumed"] = True

            try:
                conn.execute("PRAGMA optimize")
            except sqlite3.DatabaseError:
                log.debug("market.db PRAGMA optimize 跳过", exc_info=True)
        except sqlite3.OperationalError:
            log.warning("market.db 维护因锁冲突跳过", exc_info=True)
        finally:
            conn.close()

    size_after = market_db_path.stat().st_size if market_db_path.exists() else size_before
    stats["reclaimed_bytes"] = max(0, size_before - size_after)
    return stats


def _reference_db_is_ready(db_dir: Path) -> bool:
    """判断 ``reference.db`` 是否已建库且体积超过 1MB（允许安全清理 SDE 原始包）。"""
    ref_db = db_dir / "reference.db"
    if not ref_db.is_file():
        return False
    try:
        return ref_db.stat().st_size > _REF_DB_MIN_VALID_BYTES
    except OSError:
        return False


def _dir_size_and_count(path: Path) -> tuple[int, int]:
    """统计目录下所有普通文件的总字节数与文件数。"""
    if not path.is_dir():
        return 0, 0
    total_bytes = 0
    file_count = 0
    for item in path.rglob("*"):
        if item.is_file():
            try:
                total_bytes += item.stat().st_size
                file_count += 1
            except OSError:
                log.debug("统计文件体积失败: %s", item, exc_info=True)
    return total_bytes, file_count


def _market_top_tables(market_db_path: Path, limit: int = 8) -> list[dict[str, Any]]:
    """返回 ``market.db`` 行数最多的前 ``limit`` 张用户表。"""
    if not market_db_path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    conn = sqlite3.connect(str(market_db_path), timeout=5.0)
    try:
        tables = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
        for (tbl,) in tables:
            safe_tbl = str(tbl).replace('"', '""')
            try:
                count = int((conn.execute(f'SELECT COUNT(*) FROM "{safe_tbl}"').fetchone() or (0,))[0] or 0)
            except sqlite3.DatabaseError:
                log.debug("统计表行数失败: %s", tbl, exc_info=True)
                continue
            rows.append({"name": str(tbl), "rows": count})
    finally:
        conn.close()
    rows.sort(key=lambda item: item["rows"], reverse=True)
    return rows[: max(1, int(limit))]


def get_storage_stats(
    db_dir: Path | None = None,
    data_root: Path | None = None,
) -> dict[str, Any]:
    """汇总四库体积、``market.db`` 前 8 大表行数、Parquet 体积与可清理 SDE 原始包列表。"""
    target_db_dir = Path(db_dir) if db_dir is not None else _default_db_dir()
    target_data_dir = Path(data_root) if data_root is not None else _default_data_dir()

    databases: dict[str, dict[str, Any]] = {}
    total_db_bytes = 0
    for name in _DB_FILE_NAMES:
        db_file = target_db_dir / name
        exists = db_file.is_file()
        size_bytes = db_file.stat().st_size if exists else 0
        total_db_bytes += size_bytes
        databases[name] = {
            "exists": exists,
            "path": str(db_file),
            "size_bytes": size_bytes,
            "size_mb": _bytes_to_mb(size_bytes),
        }

    parquet_dir = target_db_dir / "price_history_parquet"
    pq_bytes, pq_count = _dir_size_and_count(parquet_dir)

    ref_ready = _reference_db_is_ready(target_db_dir)
    sde_files: list[dict[str, Any]] = []
    cleanable_sde_bytes = 0
    if target_data_dir.is_dir():
        for name in CLEANABLE_SDE_FILES:
            candidate = target_data_dir / name
            if not candidate.is_file():
                continue
            try:
                sz = candidate.stat().st_size
            except OSError:
                log.debug("读取 SDE 文件体积失败: %s", candidate, exc_info=True)
                continue
            if ref_ready:
                cleanable_sde_bytes += sz
            sde_files.append(
                {
                    "name": name,
                    "size_bytes": sz,
                    "size_mb": _bytes_to_mb(sz),
                    "cleanable": ref_ready,
                }
            )
    sde_files.sort(key=lambda item: item["size_bytes"], reverse=True)

    return {
        "databases": databases,
        "total_db_bytes": total_db_bytes,
        "total_db_mb": _bytes_to_mb(total_db_bytes),
        "market_top_tables": _market_top_tables(target_db_dir / "market.db", limit=8),
        "parquet": {
            "path": str(parquet_dir),
            "exists": parquet_dir.is_dir(),
            "file_count": pq_count,
            "size_bytes": pq_bytes,
            "size_mb": _bytes_to_mb(pq_bytes),
        },
        "sde_files": sde_files,
        "reference_db_ready": ref_ready,
        "total_cleanable_sde_bytes": cleanable_sde_bytes,
        "total_cleanable_sde_mb": _bytes_to_mb(cleanable_sde_bytes),
        "retention": {
            "price_history_days": DEFAULT_KEEP_DAYS,
            "market_volume_snapshots_days": SNAPSHOT_KEEP_DAYS,
        },
    }


def _safe_clean_sde_files(
    names: list[str] | tuple[str, ...] | set[str],
    *,
    db_dir: Path,
    data_root: Path,
) -> tuple[list[str], list[dict[str, str]], int]:
    """按严格白名单删除 ``data/`` 下 SDE 原始离线包，防止路径穿越。"""
    removed: list[str] = []
    rejected: list[dict[str, str]] = []
    freed_bytes = 0

    if not names:
        return removed, rejected, freed_bytes
    if not _reference_db_is_ready(db_dir):
        for raw in names:
            rejected.append({"name": str(raw), "reason": "reference.db 未就绪（<=1MB），禁止清理 SDE 原始包"})
        return removed, rejected, freed_bytes

    data_root_resolved = data_root.resolve()
    for raw in names:
        name = str(raw or "").strip()
        if not name or "/" in name or "\\" in name or ".." in name or Path(name).name != name:
            rejected.append({"name": name, "reason": "非法文件名（禁止路径穿越）"})
            continue
        if name not in _CLEANABLE_SDE_SET:
            rejected.append({"name": name, "reason": "不在可清理 SDE 白名单内"})
            continue
        target = (data_root / name).resolve()
        if target.parent != data_root_resolved:
            rejected.append({"name": name, "reason": "解析路径越界"})
            continue
        if not target.is_file():
            continue
        try:
            sz = target.stat().st_size
            target.unlink()
            removed.append(name)
            freed_bytes += sz
        except OSError as exc:
            rejected.append({"name": name, "reason": str(exc)})
    return removed, rejected, freed_bytes


def cleanup_storage(
    prune_history: bool = True,
    prune_snapshots: bool = True,
    prune_old_prices: bool = True,
    vacuum: bool = True,
    clean_sde_files: list[str] | None = None,
    *,
    db_dir: Path | None = None,
    data_root: Path | None = None,
) -> dict[str, Any]:
    """执行数据库热冷裁剪、可选 ``VACUUM`` 与白名单 SDE 原始包清理。

    参数:
        prune_history: 是否裁剪超过 35 天的 ``price_history``。
        prune_snapshots: 是否裁剪超过 30 天的 ``market_volume_snapshots``。
        prune_old_prices: 是否清理 ``market_prices`` 中每个区域早于最新 ``fetch_time`` 的旧快照。
        vacuum: 是否对 ``market.db`` 强制执行 ``VACUUM`` 回收空间。
        clean_sde_files: 可选待删除的 ``data/`` SDE 原始包文件名列表（严格校验白名单）。
    返回:
        ``{"ok": bool, "before_mb": float, "after_mb": float, "freed_mb": float, "details": dict}``。
    """
    target_db_dir = Path(db_dir) if db_dir is not None else _default_db_dir()
    target_data_dir = Path(data_root) if data_root is not None else _default_data_dir()

    def _total_db_bytes() -> int:
        total = 0
        for name in _DB_FILE_NAMES:
            p = target_db_dir / name
            if p.is_file():
                try:
                    total += p.stat().st_size
                except OSError:
                    log.debug("读取数据库文件大小失败: %s", p, exc_info=True)
        return total

    before_db_bytes = _total_db_bytes()
    sde_list = list(clean_sde_files) if clean_sde_files else []
    before_sde_bytes = 0
    for raw in sde_list:
        name = str(raw or "").strip()
        if name in _CLEANABLE_SDE_SET and Path(name).name == name:
            p = target_data_dir / name
            if p.is_file():
                try:
                    before_sde_bytes += p.stat().st_size
                except OSError:
                    log.debug("读取 SDE 文件大小失败: %s", p, exc_info=True)

    before_bytes = before_db_bytes + before_sde_bytes
    market_stats = prune_market_history(
        target_db_dir / "market.db",
        keep_days=DEFAULT_KEEP_DAYS,
        snapshot_keep_days=SNAPSHOT_KEEP_DAYS,
        prune_history=prune_history,
        prune_snapshots=prune_snapshots,
        prune_old_prices=prune_old_prices,
        vacuum=vacuum,
        force_vacuum=vacuum,
    )
    removed_sde, rejected_sde, freed_sde_bytes = _safe_clean_sde_files(
        sde_list,
        db_dir=target_db_dir,
        data_root=target_data_dir,
    )

    after_db_bytes = _total_db_bytes()
    after_sde_bytes = max(0, before_sde_bytes - freed_sde_bytes)
    after_bytes = after_db_bytes + after_sde_bytes
    freed_bytes = max(0, before_bytes - after_bytes)

    return {
        "ok": True,
        "before_mb": _bytes_to_mb(before_bytes),
        "after_mb": _bytes_to_mb(after_bytes),
        "freed_mb": _bytes_to_mb(freed_bytes),
        "details": {
            **market_stats,
            "removed_sde_files": removed_sde,
            "rejected_sde_files": rejected_sde,
            "freed_sde_bytes": freed_sde_bytes,
            "freed_sde_mb": _bytes_to_mb(freed_sde_bytes),
        },
    }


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
        ref_lock: Any = contextlib.nullcontext()
        try:
            from services.infra.database_manager import get_db

            db_mgr = get_db()
            mapped = db_mgr._paths.get("ref") if hasattr(db_mgr, "_paths") else None
            if mapped is not None and Path(mapped).resolve() == ref_db.resolve():
                ref_lock = db_mgr._write_locks.get("ref") or ref_lock
        except Exception:
            log.debug("获取 reference.db 写锁失败，降级无锁执行", exc_info=True)
        with ref_lock:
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
            tmp = target_dir / f"{_MARKER_NAME}.{os.getpid()}.tmp"
            tmp.write_text(f"{now:.3f}\n", encoding="utf-8")
            os.replace(tmp, marker)
    except OSError:
        log.debug("写入数据库维护时间戳失败", exc_info=True)
    return result
