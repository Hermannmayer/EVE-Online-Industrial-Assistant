"""回归测试：Windows 下目标数据库被持有句柄时，种子库仍可通过在线 backup 成功恢复。"""

from __future__ import annotations

import sqlite3
import zipfile
from pathlib import Path

from services.infra import seed_bootstrap


def _make_db(path: Path, table_sql: str, insert_sql: str, rows: int) -> None:
    conn = sqlite3.connect(str(path))
    try:
        conn.execute(table_sql)
        conn.executemany(insert_sql, [(i,) for i in range(1, rows + 1)])
        conn.commit()
    finally:
        conn.close()


def test_try_restore_seed_dbs_handles_open_target_connection(tmp_path: Path, monkeypatch) -> None:
    """目标 reference.db 存在打开连接时，try_restore_seed_dbs 应仍能完成恢复。"""
    db_dir = tmp_path / "database"
    db_dir.mkdir()
    ref_target = db_dir / "reference.db"
    bp_target = db_dir / "blueprint.db"

    _make_db(ref_target, "CREATE TABLE item (type_id INTEGER PRIMARY KEY)", "INSERT INTO item VALUES (?)", 10)
    held_conn = sqlite3.connect(str(ref_target))
    try:
        held_conn.execute("SELECT COUNT(*) FROM item").fetchone()

        src_dir = tmp_path / "seed_src"
        src_dir.mkdir()
        src_ref = src_dir / "reference.db"
        src_bp = src_dir / "blueprint.db"
        _make_db(src_ref, "CREATE TABLE item (type_id INTEGER PRIMARY KEY)", "INSERT INTO item VALUES (?)", 10_005)
        _make_db(
            src_bp,
            "CREATE TABLE blueprint_products (blueprint_type_id INTEGER PRIMARY KEY)",
            "INSERT INTO blueprint_products VALUES (?)",
            1_005,
        )

        seed_zip = tmp_path / "sde-seed.zip"
        with zipfile.ZipFile(seed_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(src_ref, "reference.db")
            zf.write(src_bp, "blueprint.db")

        monkeypatch.setattr(seed_bootstrap, "reference_db_path", lambda: str(ref_target))
        monkeypatch.setattr(seed_bootstrap, "blueprint_db_path", lambda: str(bp_target))
        monkeypatch.setattr(seed_bootstrap, "find_local_seed_zip", lambda: seed_zip)

        ok, msg = seed_bootstrap.try_restore_seed_dbs()
        assert ok is True, msg
        assert seed_bootstrap._verify_sqlite_table(ref_target, "item", 10_000)
        assert seed_bootstrap._verify_sqlite_table(bp_target, "blueprint_products", 1_000)
    finally:
        held_conn.close()
