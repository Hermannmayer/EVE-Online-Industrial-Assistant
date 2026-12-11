"""Phase 1 持久层、锁、路径与仓储底座的最小回归测试。"""

from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import threading

import pytest

from core import paths, single_instance
from services import db_backup, db_locks, init_check, user_settings
from services.database_manager import DB_PATH_MAP, DatabaseManager
from services.repositories.blueprint_repository import BlueprintRepository
from services.repositories.plan_repository import PlanRepository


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
    with lock_a:
        with lock_b:
            assert True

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
    exp_conn = sqlite3.connect(str(dest))
    try:
        assert exp_conn.execute("SELECT COUNT(*) FROM esi_tokens").fetchone()[0] == 0
        assert exp_conn.execute("SELECT COUNT(*) FROM production_plans").fetchone()[0] == 1
    finally:
        exp_conn.close()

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
            conn.execute(
                "CREATE TABLE blueprint_activities "
                "(blueprint_type_id INTEGER, activity TEXT, time INTEGER)"
            )
            conn.execute(
                "CREATE TABLE blueprint_materials "
                "(blueprint_type_id INTEGER, activity TEXT, material_type_id INTEGER, quantity INTEGER)"
            )
            conn.execute("INSERT INTO blueprint_products VALUES (200, 'manufacturing', 100, 1)")
            conn.execute("INSERT INTO blueprint_activities VALUES (200, 'manufacturing', 600)")
            conn.execute("INSERT INTO blueprint_materials VALUES (200, 'manufacturing', 34, 50)")
        with dm.connect("mkt") as conn:
            conn.execute(
                "CREATE TABLE market_prices "
                "(type_id INTEGER, region_id INTEGER, sell_price REAL, fetch_time TEXT)"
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
