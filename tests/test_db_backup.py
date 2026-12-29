"""用户数据备份/导出（`services/db_backup`）的护栏。

备份是**不可逆操作的对立面**：它唯一的用途是在用户数据出问题时能回退。所以这里
钉死三件事 —— 备份出来的是**能打开、内容完整**的库；保留策略**只删自己的目录**；
「每天一次」不会变成「每次启动一次」。
"""

from __future__ import annotations

import json
import os
import sqlite3
import zipfile
from pathlib import Path

from services.infra import db_backup
from services.infra.diagnostic_bundle import export_diagnostic_bundle


def _seed(db_manager) -> str:
    with db_manager.connect("user") as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS t (id INTEGER PRIMARY KEY, v TEXT)")
        conn.execute("INSERT INTO t (v) VALUES ('hello')")
    return db_backup.user_db_path()


def test_backup_writes_a_consistent_copy_in_its_own_directory(db_manager):
    """备份落到 `<库目录>/backups/user/`，且是可打开、内容完整的库。

    特意与 `schema_migrations` 的迁移前快照（`backups/<name>-<ts>.db`）**分一层目录**：
    两边的保留策略各管各的，否则用户设「保留 3 份」会把迁移快照一起清掉，
    迁移失败时就退不回去了。
    """
    src = _seed(db_manager)
    path = db_backup.backup_user_db()

    assert path is not None and os.path.exists(path)
    assert os.path.dirname(path) == os.path.join(os.path.dirname(src), "backups", "user")

    conn = sqlite3.connect(path)
    try:
        assert conn.execute("SELECT v FROM t").fetchone()[0] == "hello"
    finally:
        conn.close()


def test_backup_keeps_only_the_requested_number(db_manager):
    """保留策略：只留最近 keep 份。"""
    _seed(db_manager)
    # 手工造「更早的备份」并把 mtime 压到 1970 年代（真实备份是秒级时间戳，
    # 同一秒连备两次会撞同名文件，没法在一条用例里造出多份真备份）
    d = db_backup.backup_dir()
    for i in range(4):
        p = Path(d) / f"user-2020010{i}-000000.db"
        p.write_text("")
        os.utime(p, (1000 + i, 1000 + i))

    fresh = db_backup.backup_user_db(keep=2)
    assert fresh is not None

    left = db_backup.list_backups()
    assert len(left) == 2, left
    assert left[0] == fresh, "最新的那份必须留着"


def test_daily_backup_runs_at_most_once_per_day(db_manager):
    """「每天一次」：同一天第二次调用不再备份（否则每次启动都堆一份）。"""
    _seed(db_manager)

    assert db_backup.maybe_daily_backup(today="2026-09-28") is not None
    assert db_backup.maybe_daily_backup(today="2026-09-28") is None, "同一天不该备第二次"
    assert db_backup.maybe_daily_backup(today="2026-09-29") is not None, "换一天要照常备"


def test_export_copies_to_the_chosen_path(tmp_path, db_manager):
    """导出到用户指定路径（保存框已确认过覆盖），内容同样完整。"""
    _seed(db_manager)
    dest = tmp_path / "out" / "my-user-data.db"

    assert db_backup.export_user_db(str(dest)) == str(dest)

    conn = sqlite3.connect(str(dest))
    try:
        assert conn.execute("SELECT v FROM t").fetchone()[0] == "hello"
    finally:
        conn.close()


def test_restore_writes_the_backup_back_and_keeps_a_way_out(db_manager):
    """还原要把备份内容写回 user.db，并且**先把还原前那份也存下来**。

    回归背景（2026-09-28，用户要求）：「只能备份不能还原」等于只占空间。而还原是
    **覆盖用户数据**的动作 —— 选错一份备份就该还能退回来，所以还原前必须自动再备一份。
    """
    _seed(db_manager)
    good = db_backup.backup_user_db()
    assert good is not None

    # 模拟一次误操作：把库改得面目全非
    with db_manager.connect("user") as conn:
        conn.execute("DELETE FROM t")
        conn.execute("INSERT INTO t (v) VALUES ('bad')")
    # 还原前先关连接 —— 真实应用里 `restore_user_db` 自己会 `get_db().close_all()`，
    # 但这里是 fixture 的**独立** DatabaseManager 实例，它不会替我们关；
    # 留着未 checkpoint 的 WAL，还原写进去的新数据会被旧事务盖住。
    db_manager.close_all()

    assert db_backup.restore_user_db(good) is True

    conn = sqlite3.connect(db_backup.user_db_path())
    try:
        assert conn.execute("SELECT v FROM t").fetchone()[0] == "hello", "备份内容没写回去"
    finally:
        conn.close()

    # 还原前那一份（内容 'bad'）必须也在备份目录里 —— 否则还原错了没有退路
    assert len(db_backup.list_backups()) >= 2, db_backup.list_backups()


def test_restore_refuses_a_missing_or_broken_file(tmp_path, db_manager):
    """备份不存在 / 不是合法 sqlite → 拒绝还原，绝不拿坏文件覆盖用户数据。"""
    _seed(db_manager)

    assert db_backup.restore_user_db(str(tmp_path / "nope.db")) is False

    junk = tmp_path / "junk.db"
    junk.write_bytes(b"this is definitely not a sqlite database")
    assert db_backup.restore_user_db(str(junk)) is False

    # 库必须原样还在
    conn = sqlite3.connect(db_backup.user_db_path())
    try:
        assert conn.execute("SELECT v FROM t").fetchone()[0] == "hello"
    finally:
        conn.close()


# ── Merged from test_phase3_features.py (diagnostic bundle) ──


def test_export_diagnostic_bundle_sanitizes_secrets_and_excludes_sensitive_files(
    tmp_path: Path,
) -> None:
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    crashes_dir = tmp_path / "crashes"
    crashes_dir.mkdir()
    (log_dir / "app.log").write_text(
        "INFO key=sk-abc123XYZ_999\n"
        "DEBUG Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload123.sig456\n"
        r"PATH C:\Users\Alice\AppData\Roaming\EVE\app.log" + "\n"
        "URL https://user:pass@proxy.local:8080/api?api_key=leak999\n"
        "ESI https://esi.evetech.net/latest/characters/12345678/assets/\n"
        "CRED b64:c2VjcmV0X2ZhbGxiYWNr\n",
        encoding="utf-8",
    )
    (log_dir / "user.db").write_bytes(b"SQLite format 3\x00secret")
    (log_dir / "esi_tokens").write_text("refresh_token=super_secret", encoding="utf-8")
    (crashes_dir / "crash_test.log").write_text("Traceback token=crash_secret_val\n", encoding="utf-8")

    settings_path = tmp_path / "settings.json"
    settings_path.write_text(
        json.dumps(
            {
                "theme": "dark",
                "wallet_balance": 999999999,
                "active_char_name": "SecretPilot",
                "esi_client_id": "client-id-secret",
                "ai": {
                    "provider": "openai",
                    "model": "gpt-4o",
                    "base_url": "https://user:pw@llm.internal:8443/v1?key=abc",
                    "api_key_enc": "b64:DPAPI_FALLBACK_BLOB",
                    "note": "Bearer temp_token_123",
                },
                "esi_tokens": {"char1": "secret_refresh"},
            }
        ),
        encoding="utf-8",
    )

    dest_zip = tmp_path / "out" / "diag.zip"
    out_path = export_diagnostic_bundle(
        dest_zip,
        log_dir=log_dir,
        crashes_dir=crashes_dir,
        settings_path=settings_path,
    )

    assert out_path == dest_zip
    assert dest_zip.is_file()

    with zipfile.ZipFile(dest_zip, "r") as zf:
        names = set(zf.namelist())
        assert "manifest.json" in names
        assert "env.json" in names
        assert "settings.redacted.json" in names
        assert "logs/app.log" in names
        assert "crashes/crash_test.log" in names
        assert all("user.db" not in name for name in names)
        assert all("esi_tokens" not in name for name in names)

        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        assert manifest["bundle_version"] == 2
        assert manifest["mode"] == "backend_healthy"
        assert "databases" in manifest

        env_data = json.loads(zf.read("env.json").decode("utf-8"))
        assert "app_version" in env_data
        assert "python" in env_data

        log_text = zf.read("logs/app.log").decode("utf-8")
        assert "sk-abc123XYZ_999" not in log_text
        assert "eyJhbGciOiJIUzI1NiJ9" not in log_text
        assert "Alice" not in log_text
        assert "user:pass@" not in log_text
        assert "leak999" not in log_text
        assert "12345678" not in log_text
        assert "c2VjcmV0X2ZhbGxiYWNr" not in log_text
        assert "[REDACTED_API_KEY]" in log_text
        assert "Bearer [REDACTED]" in log_text
        assert "/characters/<ID>" in log_text

        crash_text = zf.read("crashes/crash_test.log").decode("utf-8")
        assert "crash_secret_val" not in crash_text

        exported_settings = json.loads(zf.read("settings.redacted.json").decode("utf-8"))
        assert exported_settings["theme"] == "dark"
        assert "wallet_balance" not in exported_settings
        assert "active_char_name" not in exported_settings
        assert "esi_client_id" not in exported_settings
        assert "esi_tokens" not in exported_settings
        assert "api_key_enc" not in exported_settings["ai"]
        assert "note" not in exported_settings["ai"]
        assert exported_settings["ai"]["has_api_key"] is True
        assert exported_settings["ai"]["secret_storage_mode"] == "b64"
        assert exported_settings["ai"]["base_url"] == "https://llm.internal:8443"


def test_db_maintenance_prunes_old_history_cleans_junk_and_throttles(tmp_path) -> None:
    """db_maintenance 裁剪 180 天前行情、清理旧市场备份与废弃表，并按 24h 节流且不碰 user.db 备份。"""
    import sqlite3
    from datetime import UTC, datetime, timedelta

    from services.infra.db_maintenance import maybe_run_daily_maintenance, run_daily_maintenance

    db_dir = tmp_path / "database"
    backups_dir = db_dir / "backups"
    backups_dir.mkdir(parents=True)

    # 1. 造一个包含新旧日期的 market.db
    mkt_db = db_dir / "market.db"
    old_day = (datetime.now(UTC) - timedelta(days=240)).strftime("%Y-%m-%d")
    keep_day = (datetime.now(UTC) - timedelta(days=10)).strftime("%Y-%m-%d")
    conn = sqlite3.connect(str(mkt_db))
    conn.execute("CREATE TABLE price_history (type_id INTEGER, region_id INTEGER, date TEXT, average REAL)")
    conn.executemany(
        "INSERT INTO price_history VALUES (?, ?, ?, ?)",
        [(i, 10000002, old_day, 100.0) for i in range(500)] + [(1, 10000002, keep_day, 200.0)],
    )
    conn.commit()
    conn.close()

    # 2. 造旧 market 备份、有效 user 备份、0 字节 junk、遗留 items.db、reference.db 废弃蓝图表
    (backups_dir / "market-20260101.db").write_bytes(b"old-market-backup")
    user_bkp = backups_dir / "user-20260101.db"
    user_bkp.write_bytes(b"keep-user-backup")
    (db_dir / "bp.db").write_bytes(b"")
    (db_dir / "items.db").write_bytes(b"legacy")

    ref_db = db_dir / "reference.db"
    rconn = sqlite3.connect(str(ref_db))
    rconn.execute("CREATE TABLE item (type_id INTEGER PRIMARY KEY)")
    rconn.execute("CREATE TABLE blueprint_materials (blueprint_type_id INTEGER)")
    rconn.commit()
    rconn.close()

    # 3. 执行维护（压低 vacuum 字节阈值以验证 VACUUM 触发）
    res = run_daily_maintenance(db_dir, keep_days=180, vacuum_min_free_bytes=1)
    assert res["pruned_price_history"] == 500
    assert res["vacuumed"] is True
    assert res["market_backups"] == 1
    assert res["junk_files"] == 1
    assert res["archived_items_db"] == 1
    assert res["dropped_ref_bp_tables"] == 1

    # user.db 备份完好无损，近期行情保留，items.db 已归档，reference.db 仅剩 item 表
    assert user_bkp.is_file()
    assert not (backups_dir / "market-20260101.db").exists()
    assert (db_dir / "archive" / "items.db").is_file()

    c2 = sqlite3.connect(str(mkt_db))
    assert c2.execute("SELECT COUNT(*) FROM price_history").fetchone()[0] == 1
    c2.close()

    rc2 = sqlite3.connect(str(ref_db))
    tables = {r[0] for r in rc2.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    assert tables == {"item"}
    rc2.close()

    # 4. 24h 节流：首次执行写 marker，紧接着第二次直接跳过
    first = maybe_run_daily_maintenance(db_dir, interval_seconds=3600)
    assert first["skipped"] is False
    second = maybe_run_daily_maintenance(db_dir, interval_seconds=3600)
    assert second["skipped"] is True
