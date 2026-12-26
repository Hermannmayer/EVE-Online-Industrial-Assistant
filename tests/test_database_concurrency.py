"""Milestone 2: SQLite WAL 并发读写、journal_size_limit、write_transaction 与 checkpoint 压测。"""

from __future__ import annotations

import threading
from collections.abc import Generator
from pathlib import Path

import pytest

from services.infra import database_manager as db_mod
from services.infra.database_manager import DatabaseManager


@pytest.fixture()
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[DatabaseManager]:
    """隔离到 tmp_path 的 DatabaseManager 实例，避免污染仓库数据库。"""
    path_map = {
        "ref": str(tmp_path / "reference.db"),
        "mkt": str(tmp_path / "market.db"),
        "user": str(tmp_path / "user.db"),
        "bp": str(tmp_path / "blueprint.db"),
    }
    monkeypatch.setattr(db_mod, "DB_PATH_MAP", path_map)
    mgr = DatabaseManager()
    yield mgr
    mgr.close_all()


def test_wal_and_journal_size_limit_configured(isolated_db: DatabaseManager) -> None:
    """connect() 与 direct_connect() 均应配置 WAL 与 64MB journal_size_limit。"""
    with isolated_db.connect("user") as conn:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        limit = conn.execute("PRAGMA journal_size_limit").fetchone()[0]
        fk = conn.execute("PRAGMA foreign_keys").fetchone()[0]
    assert str(mode).lower() == "wal"
    assert int(limit) == 67108864
    assert int(fk) == 1

    dconn = isolated_db.direct_connect("mkt")
    try:
        assert str(dconn.execute("PRAGMA journal_mode").fetchone()[0]).lower() == "wal"
        assert int(dconn.execute("PRAGMA journal_size_limit").fetchone()[0]) == 67108864
    finally:
        dconn.close()


def test_write_transaction_nested_savepoint_and_rollback(isolated_db: DatabaseManager) -> None:
    """write_transaction 支持同线程重入（SAVEPOINT）与异常回滚。"""
    with isolated_db.write_transaction("user") as conn:
        conn.execute("CREATE TABLE kv (k TEXT PRIMARY KEY, v INTEGER)")
        conn.execute("INSERT INTO kv (k, v) VALUES ('outer', 1)")
        with pytest.raises(RuntimeError, match="inner-boom"):
            with isolated_db.write_transaction("user") as inner:
                inner.execute("INSERT INTO kv (k, v) VALUES ('inner', 2)")
                raise RuntimeError("inner-boom")

    with isolated_db.connect("user") as conn:
        rows = {r["k"]: r["v"] for r in conn.execute("SELECT k, v FROM kv").fetchall()}
    assert rows == {"outer": 1}


def test_concurrent_readers_and_writers_zero_busy_errors(isolated_db: DatabaseManager) -> None:
    """8 读线程 + 4 写线程并发压测：零 database is locked / OperationalError。"""
    with isolated_db.write_transaction("user") as conn:
        conn.execute("CREATE TABLE events (id INTEGER PRIMARY KEY AUTOINCREMENT, worker INTEGER, seq INTEGER)")

    errors: list[BaseException] = []
    start_barrier = threading.Barrier(12)

    def _writer(wid: int) -> None:
        try:
            start_barrier.wait(timeout=5)
            for seq in range(40):
                with isolated_db.write_transaction("user") as conn:
                    conn.execute("INSERT INTO events (worker, seq) VALUES (?, ?)", (wid, seq))
        except BaseException as exc:  # pragma: no cover
            errors.append(exc)
        finally:
            isolated_db.close_thread_connections()

    def _reader(_rid: int) -> None:
        try:
            start_barrier.wait(timeout=5)
            for _ in range(60):
                with isolated_db.connect("user") as conn:
                    conn.execute("SELECT COUNT(*), COALESCE(MAX(seq), 0) FROM events").fetchone()
        except BaseException as exc:  # pragma: no cover
            errors.append(exc)
        finally:
            isolated_db.close_thread_connections()

    threads = [threading.Thread(target=_writer, args=(i,)) for i in range(4)] + [
        threading.Thread(target=_reader, args=(i,)) for i in range(8)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
        assert not t.is_alive(), "worker thread hung during SQLite stress test"

    assert errors == []
    with isolated_db.connect("user") as conn:
        total = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    assert total == 4 * 40


def test_checkpoint_passive_and_truncate(isolated_db: DatabaseManager) -> None:
    """checkpoint(PASSIVE/TRUNCATE) 与 checkpoint_all 正常返回三元组。"""
    with isolated_db.write_transaction("mkt") as conn:
        conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, payload TEXT)")
        conn.executemany("INSERT INTO t (payload) VALUES (?)", [("x" * 256,) for _ in range(100)])

    passive = isolated_db.checkpoint("mkt", mode="PASSIVE")
    assert len(passive) == 3 and all(isinstance(v, int) for v in passive)

    isolated_db.close_all()
    trunc = isolated_db.checkpoint("mkt", mode="TRUNCATE")
    assert len(trunc) == 3 and trunc[0] == 0

    all_res = isolated_db.checkpoint_all(mode="TRUNCATE")
    assert "mkt" in all_res
    with pytest.raises(ValueError):
        isolated_db.checkpoint("mkt", mode="INVALID")  # type: ignore[arg-type]
