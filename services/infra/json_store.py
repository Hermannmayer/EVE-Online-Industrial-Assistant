"""统一 JSON 文件原子读写与 `user.db.kv_settings` 键值持久化。"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from core.logger import log

if TYPE_CHECKING:
    from services.infra.database_manager import DatabaseManager

_PATH_LOCKS: dict[str, threading.RLock] = {}
_PATH_LOCKS_GUARD = threading.Lock()

_KV_TABLE_DDL = """
CREATE TABLE IF NOT EXISTS kv_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
)
"""


def _get_path_lock(path: str | Path) -> threading.RLock:
    """按归一化绝对路径返回可重入锁。"""
    key = os.path.abspath(str(path))
    with _PATH_LOCKS_GUARD:
        lock = _PATH_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _PATH_LOCKS[key] = lock
        return lock


def _resolve_db(db: DatabaseManager | None) -> DatabaseManager:
    if db is not None:
        return db
    from services.infra.database_manager import get_db

    return get_db()


def read_json(path: str | Path, default: Any = None) -> Any:
    """读取 JSON 文件；文件不存在、损坏或读取失败时返回 default。"""
    target = str(path)
    try:
        with open(target, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except (json.JSONDecodeError, OSError):
        log.debug("读取 JSON 失败，返回默认值: %s", target, exc_info=True)
        return default


def read_json_strict(path: str | Path) -> tuple[Any, bool]:
    """严格读取 JSON 文件。

    返回值 `(data, failed)`：文件不存在返回 `(None, False)`；
    解析失败或 IO 错误返回 `(None, True)`；成功返回 `(data, False)`。
    """
    target = str(path)
    try:
        with open(target, encoding="utf-8") as f:
            return json.load(f), False
    except FileNotFoundError:
        return None, False
    except (json.JSONDecodeError, OSError):
        return None, True


def write_json(
    path: str | Path,
    data: Any,
    *,
    indent: int | None = 2,
    fsync: bool = False,
) -> None:
    """通过同目录临时文件与 `os.replace` 原子写入 JSON 文件。"""
    target = os.path.abspath(str(path))
    lock = _get_path_lock(target)
    with lock:
        os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
        tmp_path = f"{target}.tmp.{os.getpid()}.{threading.get_ident()}"
        try:
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=indent)
                if fsync:
                    f.flush()
                    os.fsync(f.fileno())
            os.replace(tmp_path, target)
        except Exception:
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
            raise


def update_json(
    path: str | Path,
    patch: dict[str, Any],
    *,
    indent: int | None = 2,
    fsync: bool = False,
) -> dict[str, Any]:
    """在路径锁保护下对 JSON 字典文件执行合并写入并返回合并结果。"""
    target = os.path.abspath(str(path))
    lock = _get_path_lock(target)
    with lock:
        current = read_json(target, default={})
        merged: dict[str, Any] = dict(current) if isinstance(current, dict) else {}
        merged.update(patch or {})
        write_json(target, merged, indent=indent, fsync=fsync)
        return merged


def ensure_kv_table(db: DatabaseManager | None = None) -> None:
    """幂等创建 `user.db.kv_settings` 表。"""
    manager = _resolve_db(db)
    manager.execute_write("user", _KV_TABLE_DDL)


def get_kv(key: str, default: Any = None, *, db: DatabaseManager | None = None) -> Any:
    """从 `user.db.kv_settings` 读取并反序列化 JSON 值；表或键不存在时返回 default。"""
    manager = _resolve_db(db)
    try:
        row = manager.query_one("user", "SELECT value FROM kv_settings WHERE key = ?", (key,))
    except sqlite3.OperationalError:
        return default
    if row is None:
        return default
    try:
        return json.loads(row["value"])
    except (json.JSONDecodeError, TypeError):
        log.debug("kv_settings 值解析失败: key=%s", key, exc_info=True)
        return default


def set_kv(key: str, value: Any, *, db: DatabaseManager | None = None) -> None:
    """将 value 序列化为 JSON 并 upsert 写入 `user.db.kv_settings`。"""
    manager = _resolve_db(db)
    ensure_kv_table(manager)
    payload = json.dumps(value, ensure_ascii=False)
    updated_at = datetime.now(UTC).isoformat()
    manager.execute_write(
        "user",
        "INSERT INTO kv_settings (key, value, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
        (key, payload, updated_at),
    )


def delete_kv(key: str, *, db: DatabaseManager | None = None) -> bool:
    """从 `user.db.kv_settings` 删除指定键，返回是否实际删除了记录。"""
    manager = _resolve_db(db)
    try:
        deleted = manager.execute_write("user", "DELETE FROM kv_settings WHERE key = ?", (key,))
    except sqlite3.OperationalError:
        return False
    return deleted > 0


def load_kv_or_migrate_json(
    key: str,
    legacy_path: str | Path,
    default: Any = None,
    *,
    db: DatabaseManager | None = None,
) -> Any:
    """优先读取 `kv_settings`；未命中时尝试从旧 JSON 文件迁入（保留旧文件）。"""
    sentinel = object()
    current = get_kv(key, sentinel, db=db)
    if current is not sentinel:
        return current
    legacy_data, failed = read_json_strict(legacy_path)
    if failed or legacy_data is None:
        return default
    set_kv(key, legacy_data, db=db)
    return legacy_data
