"""数据库管理器单元测试 — 验证 DatabaseManager 的连接和 ATTACH 逻辑"""

import asyncio
import json
import os
import sqlite3
import threading
import time
from pathlib import Path

import pytest

from core import paths, single_instance
from scripts import migrate_split_db as legacy_migrations
from services.infra import database_manager as dm
from services.infra import db_backup, db_locks, init_check, user_settings
from services.infra import schema_migrations as sm
from services.infra.database_manager import DB_PATH_MAP, DatabaseManager
from services.repositories.blueprint_repository import BlueprintRepository
from services.repositories.plan_repository import PlanRepository


class TestConnectPrimary:
    """connect(primary) 主库连接"""

    def test_connect_ref_can_query(self, temp_db):
        """连接 ref 库后应能查询 item 表"""
        with temp_db.connect("ref") as conn:
            row = conn.execute("SELECT COUNT(*) FROM item").fetchone()
            assert row[0] >= 4  # 至少有 4 条测试数据

    def test_connect_mkt_returns_connection(self, temp_db):
        """连接 mkt 主库应返回有效连接"""
        with temp_db.connect("mkt") as conn:
            row = conn.execute("SELECT COUNT(*) FROM market_prices").fetchone()
            assert row[0] >= 4


class TestConnectWithAttach:
    """connect(primary, *attach) 跨库 ATTACH"""

    def test_attach_bp_to_ref(self, temp_db):
        """ATTACH bp 到 ref 后应能跨库 JOIN"""
        with temp_db.connect("ref", "bp") as conn:
            # bp.blueprint_products 表应可访问
            row = conn.execute("SELECT COUNT(*) FROM bp.blueprint_products").fetchone()
            assert row[0] >= 2

    def test_attach_mkt_to_ref(self, temp_db):
        """ATTACH mkt 到 ref 后应能跨库查询"""
        with temp_db.connect("ref", "mkt") as conn:
            row = conn.execute("SELECT COUNT(*) FROM mkt.market_prices").fetchone()
            assert row[0] >= 4

    def test_attach_multiple_databases(self, temp_db):
        """同时 ATTACH ref + mkt + bp 三库"""
        with temp_db.connect("ref", "mkt", "bp") as conn:
            r1 = conn.execute("SELECT COUNT(*) FROM item").fetchone()
            r2 = conn.execute("SELECT COUNT(*) FROM mkt.market_prices").fetchone()
            r3 = conn.execute("SELECT COUNT(*) FROM bp.blueprint_products").fetchone()
            assert r1[0] >= 4
            assert r2[0] >= 4
            assert r3[0] >= 2

    def test_duplicate_attach_ignored(self, temp_db):
        """重复 ATTACH 同一库不应报错"""
        with temp_db.connect("ref", "ref") as conn:
            row = conn.execute("SELECT COUNT(*) FROM item").fetchone()
            assert row[0] >= 4

    def test_row_factory_is_row(self, temp_db):
        """连接应使用 sqlite3.Row 作为 row_factory"""
        with temp_db.connect("ref") as conn:
            assert conn.row_factory == sqlite3.Row
            row = conn.execute("SELECT * FROM item LIMIT 1").fetchone()
            assert row is not None
            # Row 对象支持按列名访问
            assert "type_id" in row.keys()


class TestDirectConnect:
    """direct_connect — 非缓存直连"""

    def test_direct_connect_ref(self, temp_db):
        """direct_connect 应返回有效的连接"""
        conn = temp_db.direct_connect("ref")
        try:
            row = conn.execute("SELECT COUNT(*) FROM item").fetchone()
            assert row[0] >= 4
        finally:
            conn.close()

    def test_direct_connect_mkt(self, temp_db):
        """direct_connect mkt 库"""
        conn = temp_db.direct_connect("mkt")
        try:
            row = conn.execute("SELECT COUNT(*) FROM market_prices").fetchone()
            assert row[0] >= 4
        finally:
            conn.close()

    def test_direct_connect_returns_separate_connections(self, temp_db):
        """两次 direct_connect 应返回不同的连接对象"""
        c1 = temp_db.direct_connect("ref")
        c2 = temp_db.direct_connect("ref")
        try:
            assert c1 is not c2
        finally:
            c1.close()
            c2.close()

    def test_direct_connect_row_factory(self, temp_db):
        """direct_connect 应设置 row_factory = sqlite3.Row"""
        conn = temp_db.direct_connect("ref")
        try:
            assert conn.row_factory == sqlite3.Row
        finally:
            conn.close()


class TestBoundaryInvalidAlias:
    """边界测试 1 — 无效数据库别名 → ValueError"""

    def test_invalid_primary_raises_valueerror(self, temp_db):
        """无效主库别名应抛出 ValueError"""
        with pytest.raises(ValueError, match="Unknown database alias"):
            with temp_db.connect("invalid"):
                pass

    def test_invalid_attach_raises_valueerror(self, temp_db):
        """无效 ATTACH 别名应抛出 ValueError"""
        with pytest.raises(ValueError, match="Unknown database alias"):
            with temp_db.connect("ref", "invalid_attach"):
                pass

    def test_empty_string_primary_raises_valueerror(self, temp_db):
        """空字符串主库别名应抛出 ValueError"""
        with pytest.raises(ValueError, match="Unknown database alias"):
            with temp_db.connect(""):
                pass

    def test_multiple_attach_all_valid(self, temp_db):
        """全部有效的 ATTACH 别名不应报错"""
        with temp_db.connect("ref", "mkt", "bp") as conn:
            assert conn is not None
            row = conn.execute("SELECT COUNT(*) FROM mkt.market_prices").fetchone()
            assert row[0] >= 4


class TestBoundaryConnectionReuse:
    """边界测试 2 — 连接复用验证（同一 key 返回同一 conn）"""

    def test_same_key_returns_same_connection(self, temp_db):
        """同一 (primary,) key 应返回同一连接对象"""
        with temp_db.connect("ref") as conn1:
            conn1.execute("SELECT 1")
        with temp_db.connect("ref") as conn2:
            assert conn1 is conn2, "同一配置应复用连接"

    def test_same_key_with_attach_returns_same_connection(self, temp_db):
        """含 ATTACH 的同一 key 应返回同一连接对象"""
        with temp_db.connect("ref", "mkt") as conn1:
            conn1.execute("SELECT 1")
        with temp_db.connect("ref", "mkt") as conn2:
            assert conn1 is conn2, "含 ATTACH 的同一配置应复用连接"

    def test_different_primary_returns_different_connection(self, temp_db):
        """不同主库应返回不同连接对象"""
        with temp_db.connect("ref") as conn_ref:
            pass
        with temp_db.connect("mkt") as conn_mkt:
            assert conn_ref is not conn_mkt, "不同主库不应复用连接"

    def test_different_attach_returns_different_connection(self, temp_db):
        """不同 ATTACH 配置应返回不同连接对象"""
        with temp_db.connect("ref") as conn_plain:
            pass
        with temp_db.connect("ref", "mkt") as conn_attached:
            assert conn_plain is not conn_attached, "不同 ATTACH 配置不应复用连接"

    def test_connection_stays_open_after_context(self, temp_db):
        """连接在 with 块结束后应保持打开（留给后续复用）"""
        with temp_db.connect("ref") as conn:
            pass
        # 连接应仍可查询
        with temp_db.connect("ref") as conn2:
            assert conn2 is conn  # 复用
            row = conn2.execute("SELECT COUNT(*) FROM item").fetchone()
            assert row[0] >= 4


class TestBoundaryCrossDbQuery:
    """边界测试 3 — ATTACH 后跨库查询"""

    def test_cross_db_join_ref_mkt(self, temp_db):
        """跨库 JOIN ref.item + mkt.market_prices 应返回正确数据"""
        with temp_db.connect("ref", "mkt") as conn:
            row = conn.execute(
                "SELECT i.en_name, mp.sell_price "
                "FROM item i "
                "JOIN mkt.market_prices mp ON i.type_id = mp.type_id "
                "WHERE i.type_id = ?",
                (1001,),
            ).fetchone()
            assert row is not None, "跨库 JOIN 应返回结果"
            assert row["en_name"] == "Tritanium"
            assert row["sell_price"] == 5.0

    def test_cross_db_join_ref_bp(self, temp_db):
        """跨库 JOIN ref.item + bp.blueprint_products 应返回正确数据"""
        with temp_db.connect("ref", "bp") as conn:
            row = conn.execute(
                "SELECT i.en_name, bp.quantity "
                "FROM item i "
                "JOIN bp.blueprint_products bp ON i.type_id = bp.product_type_id "
                "WHERE i.type_id = ?",
                (2001,),
            ).fetchone()
            assert row is not None, "跨库 JOIN ref + bp 应返回结果"
            assert row["en_name"] == "Raven"
            assert row["quantity"] == 1

    def test_cross_db_three_way_join(self, temp_db):
        """三库跨库 JOIN ref + mkt + bp 应返回完整数据"""
        with temp_db.connect("ref", "mkt", "bp") as conn:
            row = conn.execute(
                "SELECT i.en_name, mp.sell_price, bp.quantity AS bp_qty "
                "FROM item i "
                "JOIN mkt.market_prices mp ON i.type_id = mp.type_id "
                "JOIN bp.blueprint_products bp ON i.type_id = bp.product_type_id "
                "WHERE i.type_id = ?",
                (2001,),
            ).fetchone()
            assert row is not None, "三库跨库 JOIN 应返回结果"
            assert row["en_name"] == "Raven"
            assert row["sell_price"] == 55000000
            assert row["bp_qty"] == 1


def test_direct_connect_applies_busy_timeout(temp_db):
    """direct_connect 也应设置 busy_timeout（审计发现：绕过 PRAGMA 会在并发写时 locked）"""
    conn = temp_db.direct_connect("user")
    try:
        pragma = conn.execute("PRAGMA busy_timeout").fetchone()
        assert pragma[0] == 30000, f"busy_timeout 应为 30000，实际 {pragma[0]}"
    finally:
        conn.close()


def test_connect_sets_busy_timeout(temp_db):
    """缓存连接应设置 busy_timeout"""
    with temp_db.connect("user") as conn:
        pragma = conn.execute("PRAGMA busy_timeout").fetchone()
        assert pragma[0] == 30000


def test_parallel_write_no_locked_error(tmp_path):
    """两个连接并发写同一库不应抛 database is locked（busy_timeout 兜底）"""
    import sqlite3 as _sqlite3
    import threading

    db = tmp_path / "user.db"

    # 主线程建表
    setup = _sqlite3.connect(str(db))
    setup.executescript(
        """
        CREATE TABLE IF NOT EXISTS hangars (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE
        );
        PRAGMA busy_timeout=30000;
        """
    )
    setup.commit()
    setup.close()

    errors = []

    def writer(rows):
        # sqlite3 连接不可跨线程使用（check_same_thread）→ 线程内自建
        conn = _sqlite3.connect(str(db), timeout=30)
        try:
            for r in rows:
                conn.execute("INSERT INTO hangars (name) VALUES (?)", (r,))
            conn.commit()
        except Exception as e:  # - 测试收集错误
            errors.append(e)
        finally:
            conn.close()

    t1 = threading.Thread(target=writer, args=([f"a{i}" for i in range(50)],))
    t2 = threading.Thread(target=writer, args=([f"b{i}" for i in range(50)],))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    assert not errors, f"并发写不应报 locked: {errors}"
    conn = _sqlite3.connect(str(db))
    cnt = conn.execute("SELECT COUNT(*) FROM hangars").fetchone()[0]
    conn.close()
    assert cnt == 100


# ── Merged from test_phase0_persistence.py ──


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
    monkeypatch.setattr(legacy_migrations, "REF_DB_PATH", str(ref_db))
    monkeypatch.setattr(legacy_migrations, "BP_DB_PATH", str(bp_db))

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

    legacy_migrations._migrate_blueprint_db()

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


# ── Merged from test_phase1_persistence_base.py ──


def test_paths_db_path_dynamic_and_aliases(tmp_path, monkeypatch):
    monkeypatch.setenv("EVE_ASSISTANT_APP_ROOT", str(tmp_path))
    expected_db_dir = str(tmp_path / "database")
    assert paths.db_path("ref") == os.path.join(expected_db_dir, "reference.db")
    assert paths.db_path("reference") == os.path.join(expected_db_dir, "reference.db")
    assert paths.db_path("mkt") == os.path.join(expected_db_dir, "market.db")
    assert paths.db_path("market") == os.path.join(expected_db_dir, "market.db")
    assert paths.db_path("user") == os.path.join(expected_db_dir, "user.db")
    assert paths.db_path("bp") == os.path.join(expected_db_dir, "blueprint.db")
    assert paths.db_path("blueprint") == os.path.join(expected_db_dir, "blueprint.db")
    with pytest.raises(ValueError):
        paths.db_path("unknown")
    assert isinstance(paths.REF_DB_PATH, str)
    assert isinstance(paths.MKT_DB_PATH, str)
    assert isinstance(paths.USR_DB_PATH, str)
    assert isinstance(paths.BP_DB_PATH, str)


def test_db_locks_sync_and_async_isolation():
    lock_a = db_locks.get_sync_db_write_lock("user")
    lock_b = db_locks.get_sync_db_write_lock("user")
    assert lock_a is lock_b
    reentered = False
    with lock_a:
        with lock_b:
            reentered = True
    assert reentered

    async def _acquire_and_return():
        lock = db_locks.get_db_write_lock("ref")
        async with lock:
            return lock

    first_lock = asyncio.run(_acquire_and_return())
    second_lock = asyncio.run(_acquire_and_return())
    assert first_lock is not second_lock

    async def _reset_while_locked():
        lock = db_locks.get_db_write_lock("mkt")
        await lock.acquire()
        try:
            db_locks.reset_db_locks()
            assert db_locks.get_db_write_lock("mkt") is lock
        finally:
            lock.release()
        db_locks.reset_db_locks()
        assert db_locks.get_db_write_lock("mkt") is not lock

    asyncio.run(_reset_while_locked())


def test_database_manager_pragmas_and_attach_foreign_keys(tmp_path, monkeypatch):
    monkeypatch.setitem(DB_PATH_MAP, "ref", str(tmp_path / "reference.db"))
    monkeypatch.setitem(DB_PATH_MAP, "mkt", str(tmp_path / "market.db"))
    monkeypatch.setitem(DB_PATH_MAP, "user", str(tmp_path / "user.db"))
    monkeypatch.setitem(DB_PATH_MAP, "bp", str(tmp_path / "blueprint.db"))

    dm = DatabaseManager()
    try:
        conn = dm.direct_connect("user")
        try:
            assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 30000
            assert str(conn.execute("PRAGMA journal_mode").fetchone()[0]).lower() == "wal"
            assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        finally:
            conn.close()

        conn2 = dm.direct_connect("user")
        try:
            assert str(conn2.execute("PRAGMA journal_mode").fetchone()[0]).lower() == "wal"
        finally:
            conn2.close()

        with dm.connect("ref", "user") as attached_conn:
            assert attached_conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    finally:
        dm.close_all()


def test_user_settings_atomic_write_and_concurrent_updates(tmp_path, monkeypatch):
    settings_file = tmp_path / "settings.json"
    monkeypatch.setattr(user_settings, "SETTINGS_PATH", str(settings_file))

    errors: list[Exception] = []

    def _worker(idx: int):
        try:
            user_settings.save_settings({f"key_{idx}": idx})
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=_worker, args=(i,)) for i in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors
    data = json.loads(settings_file.read_text(encoding="utf-8"))
    for i in range(12):
        assert data[f"key_{i}"] == i
    leftovers = [p for p in tmp_path.iterdir() if ".tmp." in p.name]
    assert leftovers == []


def test_db_backup_export_preserves_existing_dest_on_failure(tmp_path, monkeypatch):
    user_db = tmp_path / "user.db"
    conn = sqlite3.connect(str(user_db))
    conn.execute("CREATE TABLE production_plans (id INTEGER PRIMARY KEY, product_type_id INTEGER)")
    conn.execute("CREATE TABLE esi_tokens (character_id INTEGER PRIMARY KEY, token TEXT)")
    conn.execute("INSERT INTO production_plans VALUES (1, 34)")
    conn.execute("INSERT INTO esi_tokens VALUES (100, 'secret')")
    conn.commit()
    conn.close()

    monkeypatch.setitem(DB_PATH_MAP, "user", str(user_db))

    backup_path = db_backup.backup_user_db(keep=3)
    assert backup_path is not None and os.path.exists(backup_path)

    dest = tmp_path / "exported.db"
    assert db_backup.export_user_db(str(dest)) == str(dest)

    user_db.write_bytes(b"not a sqlite database")
    sentinel = b"preserve-me"
    dest.write_bytes(sentinel)
    assert db_backup.export_user_db(str(dest)) is None
    assert dest.read_bytes() == sentinel
    assert not os.path.exists(f"{dest}.tmp")


def test_init_check_readonly_no_zero_byte_db(tmp_path, monkeypatch):
    ref_p = tmp_path / "reference.db"
    mkt_p = tmp_path / "market.db"
    bp_p = tmp_path / "blueprint.db"
    usr_p = tmp_path / "user.db"
    monkeypatch.setattr(init_check, "REF_DB_PATH", str(ref_p))
    monkeypatch.setattr(init_check, "MKT_DB_PATH", str(mkt_p))
    monkeypatch.setattr(init_check, "BP_DB_PATH", str(bp_p))
    monkeypatch.setattr(init_check, "USR_DB_PATH", str(usr_p))

    assert init_check.check_items() == 0
    assert init_check.check_prices() == 0
    assert init_check.check_blueprints() == 0
    assert init_check.check_blueprint_names() == 9999
    status = init_check.check_all()
    assert status["items"] is False
    assert not ref_p.exists()
    assert not mkt_p.exists()
    assert not bp_p.exists()
    assert not usr_p.exists()


def test_single_instance_mutex_cleanup_and_readonly_unlock(tmp_path, monkeypatch):
    lock_file = tmp_path / "app.lock"
    lock_file.write_text(f"{os.getppid()}:{os.name}:-", encoding="utf-8")

    assert single_instance.try_lock(lock_file=lock_file) is False
    assert single_instance._mutex_name(lock_file) not in single_instance._MUTEX_HANDLES

    ro_lock = tmp_path / "ro.lock"
    monkeypatch.setattr(single_instance, "_try_exclusive_acquire", lambda pid, target: None)
    assert single_instance.try_lock(lock_file=ro_lock) is True
    single_instance.unlock(lock_file=ro_lock)
    assert single_instance._mutex_name(ro_lock) not in single_instance._MUTEX_HANDLES


def test_plan_repository_rowcount_chunking_and_bindings_cleanup(tmp_path, monkeypatch):
    monkeypatch.setitem(DB_PATH_MAP, "user", str(tmp_path / "user.db"))
    dm = DatabaseManager()
    try:
        repo = PlanRepository(dm)
        repo.ensure_table()
        with dm.connect("user") as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS plan_blueprint_bindings "
                "(plan_id INTEGER NOT NULL, item_id INTEGER NOT NULL, PRIMARY KEY (plan_id, item_id))"
            )

        existing_id = repo.save({"product_type_id": 34, "product_name": "Tritanium"})
        assert repo.update(existing_id, notes="ok") is True
        assert repo.update(999999, notes="missing") is False
        assert repo.delete(999999) is False

        bulk_ids = [repo.save({"product_type_id": 34 + i, "product_name": f"Item {i}"}) for i in range(505)]
        with dm.connect("user") as conn:
            conn.executemany(
                "INSERT INTO plan_blueprint_bindings (plan_id, item_id) VALUES (?, ?)",
                [(pid, 10000 + pid) for pid in bulk_ids],
            )

        assert repo.update_many(bulk_ids, notes="bulk") == 505
        assert repo.delete_many(bulk_ids) == 505
        with dm.connect("user") as conn:
            assert conn.execute("SELECT COUNT(*) FROM plan_blueprint_bindings").fetchone()[0] == 0
    finally:
        dm.close_all()


def test_blueprint_repository_materials_region_filter(tmp_path, monkeypatch):
    monkeypatch.setitem(DB_PATH_MAP, "ref", str(tmp_path / "reference.db"))
    monkeypatch.setitem(DB_PATH_MAP, "mkt", str(tmp_path / "market.db"))
    monkeypatch.setitem(DB_PATH_MAP, "bp", str(tmp_path / "blueprint.db"))

    dm = DatabaseManager()
    try:
        with dm.connect("ref") as conn:
            conn.execute("CREATE TABLE item (type_id INTEGER PRIMARY KEY, en_name TEXT, zh_name TEXT)")
            conn.execute("INSERT INTO item VALUES (100, 'Product', '产物')")
            conn.execute("INSERT INTO item VALUES (34, 'Tritanium', '三钛合金')")
        with dm.connect("bp") as conn:
            conn.execute(
                "CREATE TABLE blueprint_products "
                "(blueprint_type_id INTEGER, activity TEXT, product_type_id INTEGER, quantity INTEGER)"
            )
            conn.execute("CREATE TABLE blueprint_activities (blueprint_type_id INTEGER, activity TEXT, time INTEGER)")
            conn.execute(
                "CREATE TABLE blueprint_materials "
                "(blueprint_type_id INTEGER, activity TEXT, material_type_id INTEGER, quantity INTEGER)"
            )
            conn.execute("INSERT INTO blueprint_products VALUES (200, 'manufacturing', 100, 1)")
            conn.execute("INSERT INTO blueprint_activities VALUES (200, 'manufacturing', 600)")
            conn.execute("INSERT INTO blueprint_materials VALUES (200, 'manufacturing', 34, 50)")
        with dm.connect("mkt") as conn:
            conn.execute(
                "CREATE TABLE market_prices (type_id INTEGER, region_id INTEGER, sell_price REAL, fetch_time TEXT)"
            )
            conn.execute("INSERT INTO market_prices VALUES (34, 10000002, 5.0, '2026-12-11T00:00:00Z')")
            conn.execute("INSERT INTO market_prices VALUES (34, 10000043, 8.0, '2026-12-11T00:00:00Z')")

        repo = BlueprintRepository(dm)
        res_jita = repo.get_manufacturing_materials(100)
        assert res_jita == (200, [(34, 50, "三钛合金", "Tritanium", 5.0)])

        res_amarr = repo.get_manufacturing_materials(100, region_id=10000043)
        assert res_amarr == (200, [(34, 50, "三钛合金", "Tritanium", 8.0)])
    finally:
        dm.close_all()


# ── Merged from test_adversarial_audit_fixes.py (db barrier & locks) ──


def test_a2_database_manager_maintenance_barrier():
    from services.infra.database_manager import DatabaseManager

    mgr = DatabaseManager()
    entered = threading.Event()
    released = threading.Event()
    maintenance_entered = threading.Event()

    def _worker():
        with mgr.connect("user"):
            entered.set()
            time.sleep(0.03)
            released.set()

    t = threading.Thread(target=_worker)
    t.start()
    assert entered.wait(timeout=2.0)

    def _maint():
        with mgr.suspend_for_maintenance(timeout=2.0):
            # 必须等在途事务释放后才进入维护块
            assert released.is_set()
            maintenance_entered.set()

    tm = threading.Thread(target=_maint)
    tm.start()
    t.join(timeout=3.0)
    tm.join(timeout=3.0)
    assert maintenance_entered.is_set()


def test_wave3a_db_locks_cross_thread_exclusion():
    """A5: async get_db_write_lock 与 sync get_sync_db_write_lock 必须真正跨线程互斥。"""
    import asyncio
    import threading

    from services.infra.db_locks import get_db_write_lock, get_sync_db_write_lock

    events: list[str] = []
    sync_lock = get_sync_db_write_lock("audit_test_alias")

    async def _run():
        async with get_db_write_lock("audit_test_alias"):
            events.append("async_acquired")

            def _worker():
                with sync_lock:
                    events.append("sync_acquired")

            t = threading.Thread(target=_worker)
            t.start()
            await asyncio.sleep(0.02)
            events.append("async_releasing")
        t.join(timeout=2.0)

    asyncio.run(_run())
    assert events == ["async_acquired", "async_releasing", "sync_acquired"]
