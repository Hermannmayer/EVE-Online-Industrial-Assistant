"""阶段 A 回归测试：启动自检字段对齐、SQLite 死线程连接回收、DuckDB 限额与 SSE shutdown。"""

from __future__ import annotations

import threading
from typing import Any

import pytest

from api import events
from services.infra.database_manager import DatabaseManager
from services.storage import history_parquet_store

pytestmark = pytest.mark.web_api


def test_startup_checks_exposes_splash_compatible_fields(isolated_web_env: dict[str, Any]) -> None:
    resp = isolated_web_env["client"].get("/api/system/startup-checks")
    assert resp.status_code == 200
    data = resp.json()
    assert "ready" in data
    assert data["ready"] == data["ok"]
    steps = data["steps"]
    assert isinstance(steps, list) and len(steps) > 0
    for step in steps:
        assert step["name"] == step["label"]
        assert step["ready"] == step["ok"]
        assert step["state"] in ("ready", "missing")


def test_database_manager_reaps_dead_thread_connections() -> None:
    mgr = DatabaseManager()
    entered = threading.Event()

    def _short_lived() -> None:
        with mgr.connect("user") as conn:
            conn.execute("SELECT 1").fetchone()
        entered.set()

    worker = threading.Thread(target=_short_lived, name="test-dead-thread")
    worker.start()
    assert entered.wait(timeout=5.0)
    worker.join(timeout=5.0)

    # 触发新线程缓存申请，应自动回收已退出线程的字典与连接
    with mgr.connect("user") as conn:
        conn.execute("SELECT 1").fetchone()

    alive = {t.ident for t in threading.enumerate() if t.ident is not None}
    for tid, _cache in mgr._thread_caches:
        assert tid in alive
    for tid, _depths in mgr._thread_depths:
        assert tid in alive
    mgr.close_thread_connections()


def test_duckdb_shared_connection_has_resource_limits() -> None:
    with history_parquet_store._shared_read_duckdb() as con:
        threads_row = con.execute("SELECT current_setting('threads')").fetchone()
        mem_row = con.execute("SELECT current_setting('memory_limit')").fetchone()
        assert threads_row is not None and int(threads_row[0]) == history_parquet_store._DUCKDB_THREADS
        assert history_parquet_store._DUCKDB_MEMORY_LIMIT == "256MB"
        assert mem_row is not None and "MiB" in str(mem_row[0])
        limit_mib = float(str(mem_row[0]).split()[0])
        assert abs(limit_mib - 256 * 1000 * 1000 / (1024 * 1024)) < 1.0


def test_event_broadcaster_shutdown_flag() -> None:
    b = events.EventBroadcaster()
    assert not b.is_shutting_down()
    b.shutdown()
    assert b.is_shutting_down()
    b.reset_shutdown()
    assert not b.is_shutting_down()
