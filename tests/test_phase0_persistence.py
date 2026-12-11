"""Phase 0 持久层与启动引导 P0 最小复现回归测试。"""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

import pytest

import Main
from services import database_manager as dm
from services import db_backup
from services import schema_migrations as sm


def test_p0_1_nested_connect_uses_savepoint_and_preserves_outer_tx(tmp_path, monkeypatch):
    """验证嵌套 DatabaseManager.connect 使用 SAVEPOINT，内层回滚不破坏外层事务。"""
    user_db = tmp_path / "user.db"
    monkeypatch.setitem(dm.DB_PATH_MAP, "user", str(user_db))
    manager = dm.DatabaseManager()
    try:
        with manager.connect("user") as conn:
            conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, val TEXT)")

        with manager.connect("user") as outer:
            outer.execute("INSERT INTO items (id, val) VALUES (1, 'outer')")
            assert outer.in_transaction
            with pytest.raises(RuntimeError):
                with manager.connect("user") as inner:
                    inner.execute("INSERT INTO items (id, val) VALUES (2, 'inner')")
                    raise RuntimeError("inner failure")
            assert outer.in_transaction

        with manager.connect("user") as verify:
            rows = verify.execute("SELECT id, val FROM items ORDER BY id").fetchall()
            assert [(r["id"], r["val"]) for r in rows] == [(1, "outer")]
    finally:
        manager.close_all()


def test_p0_2_close_all_cross_thread_and_restore_validation(tmp_path, monkeypatch):
    """验证跨线程 close_all 与 restore_user_db 的前置备份、URI 编码、核心表校验及原子替换。"""
    user_db = tmp_path / "user.db"
    monkeypatch.setitem(dm.DB_PATH_MAP, "user", str(user_db))
    manager = dm.DatabaseManager()
    monkeypatch.setattr(dm, "_db_manager", manager)

    with manager.connect("user") as conn:
        conn.execute("CREATE TABLE inventory_items (id INTEGER PRIMARY KEY, qty INTEGER)")
        conn.execute("CREATE TABLE production_plans (id INTEGER PRIMARY KEY, name TEXT)")
        conn.execute("INSERT INTO inventory_items (id, qty) VALUES (1, 100)")

    special_dir = tmp_path / "dir#1 with space"
    special_dir.mkdir()
    good_backup = special_dir / "good#backup.db"
    assert db_backup.export_user_db(str(good_backup)) == str(good_backup)

    worker_conn_holder: list[sqlite3.Connection] = []

    def _worker():
        with manager.connect("user") as wconn:
            worker_conn_holder.append(wconn)
            wconn.execute("INSERT INTO inventory_items (id, qty) VALUES (2, 200)")

    t = threading.Thread(target=_worker)
    t.start()
    t.join()

    assert len(worker_conn_holder) == 1
    manager.close_all()
    with pytest.raises(sqlite3.ProgrammingError):
        worker_conn_holder[0].execute("SELECT 1")

    wrong_db = tmp_path / "market.db"
    wconn = sqlite3.connect(str(wrong_db))
    wconn.execute("CREATE TABLE market_prices (type_id INTEGER PRIMARY KEY)")
    wconn.commit()
    wconn.close()
    assert db_backup.restore_user_db(str(wrong_db)) is False

    missing_core_db = tmp_path / "missing_core.db"
    mconn = sqlite3.connect(str(missing_core_db))
    mconn.execute("CREATE TABLE inventory_items (id INTEGER PRIMARY KEY, qty INTEGER)")
    mconn.commit()
    mconn.close()
    assert db_backup.restore_user_db(str(missing_core_db)) is False

    with monkeypatch.context() as m:
        m.setattr(db_backup, "backup_user_db", lambda **_kw: None)
        assert db_backup.restore_user_db(str(good_backup)) is False

    assert db_backup.restore_user_db(str(good_backup)) is True
    assert not Path(f"{user_db}.restore.tmp").exists()
    check_conn = sqlite3.connect(str(user_db))
    try:
        rows = check_conn.execute("SELECT id, qty FROM inventory_items ORDER BY id").fetchall()
        assert rows == [(1, 100)]
    finally:
        check_conn.close()


def test_p0_3_migrate_blueprint_db_preserves_ddl_and_indexes(tmp_path, monkeypatch):
    """验证 _migrate_blueprint_db 保留主键/约束/索引并先原子替换正式文件再删旧表。"""
    ref_db = tmp_path / "reference.db"
    bp_db = tmp_path / "blueprint.db"
    monkeypatch.setattr(Main, "REF_DB_PATH", str(ref_db))
    monkeypatch.setattr(Main, "BP_DB_PATH", str(bp_db))

    conn = sqlite3.connect(str(ref_db))
    conn.execute("CREATE TABLE item (type_id INTEGER PRIMARY KEY, zh_name TEXT)")
    conn.execute(
        "CREATE TABLE blueprint_materials ("
        "blueprint_type_id INTEGER NOT NULL, "
        "activity TEXT NOT NULL, "
        "material_type_id INTEGER NOT NULL, "
        "quantity INTEGER NOT NULL, "
        "PRIMARY KEY (blueprint_type_id, activity, material_type_id))"
    )
    conn.execute("CREATE INDEX idx_bp_mat_lookup ON blueprint_materials(material_type_id)")
    conn.execute("INSERT INTO blueprint_materials VALUES (10, 'manufacturing', 34, 500)")
    conn.commit()
    conn.close()

    Main._migrate_blueprint_db()

    assert bp_db.exists()
    assert not Path(f"{bp_db}.tmp").exists()

    bp_conn = sqlite3.connect(str(bp_db))
    try:
        pk_cols = [r[1] for r in bp_conn.execute("PRAGMA table_info(blueprint_materials)") if r[5] > 0]
        assert pk_cols == ["blueprint_type_id", "activity", "material_type_id"]
        idxs = {r[0] for r in bp_conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        assert "idx_bp_mat_lookup" in idxs
        assert bp_conn.execute("SELECT quantity FROM blueprint_materials").fetchone()[0] == 500
    finally:
        bp_conn.close()

    ref_conn = sqlite3.connect(str(ref_db))
    try:
        tables = {r[0] for r in ref_conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert "blueprint_materials" not in tables
        assert "item" in tables
    finally:
        ref_conn.close()


def test_p0_4_export_user_db_strips_esi_tokens(tmp_path, monkeypatch):
    """验证 export_user_db 清除导出副本中的 esi_tokens 而保留源库令牌。"""
    user_db = tmp_path / "user.db"
    monkeypatch.setitem(dm.DB_PATH_MAP, "user", str(user_db))
    manager = dm.DatabaseManager()
    try:
        with manager.connect("user") as conn:
            conn.executescript(sm.ESI_TOKENS_SQL)
            conn.execute(
                "INSERT INTO esi_tokens (character_id, character_name, refresh_token) "
                "VALUES (90001, 'Pilot', 'secret-refresh-token')"
            )
    finally:
        manager.close_all()

    exported = tmp_path / "exported.db"
    assert db_backup.export_user_db(str(exported)) == str(exported)

    exp_conn = sqlite3.connect(str(exported))
    try:
        assert exp_conn.execute("SELECT COUNT(*) FROM esi_tokens").fetchone()[0] == 0
    finally:
        exp_conn.close()

    src_conn = sqlite3.connect(str(user_db))
    try:
        assert src_conn.execute("SELECT COUNT(*) FROM esi_tokens").fetchone()[0] == 1
    finally:
        src_conn.close()


def test_p0_5_schema_migration_rollback_and_v20_detach_safety(tmp_path, monkeypatch):
    """验证迁移失败自动回滚真实版本、无备份时返回真实磁盘版本及 v20→v21 异常时安全 DETACH。"""
    mkt_db = tmp_path / "market.db"
    monkeypatch.setitem(sm._DB_PATH_MAP, "mkt", str(mkt_db))
    mconn = sqlite3.connect(str(mkt_db))
    mconn.execute("CREATE TABLE market_prices (type_id INTEGER PRIMARY KEY, region_id INTEGER)")
    mconn.execute("PRAGMA user_version = 1")
    mconn.commit()
    mconn.close()

    def _boom_no_backup(_db_path: str, conn: sqlite3.Connection | None = None) -> str:
        raise sqlite3.OperationalError("simulated failure")

    monkeypatch.setattr(sm, "_backup_db", lambda _p: None)
    monkeypatch.setitem(sm._MIGRATIONS["mkt"], 2, _boom_no_backup)
    res_no_bak = sm.ensure_schema("mkt")
    assert res_no_bak["failed"] is True
    assert res_no_bak["before"] == 1
    assert res_no_bak["after"] == 2

    mconn = sqlite3.connect(str(mkt_db))
    mconn.execute("PRAGMA user_version = 1")
    mconn.commit()
    mconn.close()
    monkeypatch.undo()
    monkeypatch.setitem(sm._DB_PATH_MAP, "mkt", str(mkt_db))
    monkeypatch.setitem(sm._MIGRATIONS["mkt"], 2, _boom_no_backup)
    res_with_bak = sm.ensure_schema("mkt")
    assert res_with_bak["failed"] is True
    assert res_with_bak["before"] == 1
    assert res_with_bak["after"] == 1
    assert sm.get_db_version("mkt") == 1

    user_db = tmp_path / "user.db"
    ref_db = tmp_path / "reference.db"
    monkeypatch.setitem(sm._DB_PATH_MAP, "user", str(user_db))
    monkeypatch.setitem(sm._DB_PATH_MAP, "ref", str(ref_db))

    rconn = sqlite3.connect(str(ref_db))
    rconn.execute("CREATE TABLE item (type_id INTEGER PRIMARY KEY, zh_name TEXT, en_name TEXT)")
    rconn.execute("INSERT INTO item VALUES (1, '测试', 'Test')")
    rconn.commit()
    rconn.close()

    uconn = sqlite3.connect(str(user_db))
    uconn.execute("CREATE TABLE production_plans (id INTEGER PRIMARY KEY, product_type_id INTEGER)")
    uconn.execute("INSERT INTO production_plans VALUES (1, 1)")
    uconn.commit()
    uconn.close()

    with pytest.raises(sqlite3.OperationalError, match="no such column: product_name"):
        sm._migrate_user_v20_to_v21(str(user_db))
