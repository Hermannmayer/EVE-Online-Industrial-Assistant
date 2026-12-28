"""端到端链路与核心业务逻辑 P0/P1 修复回归测试。"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from api.app import create_app
from core.constants import TRADE_HUB_IDS
from services.esi import esi_oauth_service
from services.importers.everef_history import DEFAULT_TRADE_HUB_REGION_IDS
from services.industry import bom_decision_service
from services.infra import db_backup, update_mirror_fallback, update_service
from services.storage import history_parquet_store


def _make_sqlite(path: Path, tag: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT)")
        conn.execute("INSERT OR REPLACE INTO kv VALUES ('tag', ?)", (tag,))
        conn.commit()
    finally:
        conn.close()


def _read_tag(path: Path) -> str:
    conn = sqlite3.connect(path)
    try:
        row = conn.execute("SELECT v FROM kv WHERE k = 'tag'").fetchone()
    finally:
        conn.close()
    return str(row[0]) if row else ""


def test_restore_oldest_backup_survives_keep_cleanup(tmp_path: Path, monkeypatch) -> None:
    """P0 #1 & P1 #13: 选中最老备份还原时不被 keep 清理误删，且还原后清空 OAuth 表缓存。"""
    db_file = tmp_path / "user.db"
    bdir = tmp_path / "backups"
    bdir.mkdir()
    _make_sqlite(db_file, "live")
    oldest = bdir / "user-20260101-000000-000001.db"
    newer = bdir / "user-20260102-000000-000001.db"
    _make_sqlite(oldest, "oldest_target")
    _make_sqlite(newer, "newer_backup")

    monkeypatch.setattr(db_backup, "user_db_path", lambda: str(db_file))
    monkeypatch.setattr(db_backup, "backup_dir", lambda: str(bdir))
    esi_oauth_service._ENSURED_PATHS.add(str(db_file))

    ok = db_backup.restore_user_db(str(oldest), keep=2)
    assert ok is True
    assert _read_tag(db_file) == "oldest_target"
    assert str(db_file) not in esi_oauth_service._ENSURED_PATHS


def test_cors_options_preflight_exempt_from_app_token() -> None:
    """P0 #5: 开启 app_token 时，CORS OPTIONS 预检请求不应被鉴权拦截。"""
    app = create_app(app_token="secret-token-xyz")
    client = TestClient(app)

    opt_resp = client.options(
        "/api/system/backups",
        headers={
            "Origin": "http://127.0.0.1:5173",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "X-App-Token",
        },
    )
    assert opt_resp.status_code == 200

    get_no_token = client.get("/api/system/backups")
    assert get_no_token.status_code == 403

    get_with_token = client.get("/api/system/backups", headers={"X-App-Token": "secret-token-xyz"})
    assert get_with_token.status_code == 200


def test_semver_prerelease_comparison() -> None:
    """P1 #16: 同号正式版严格高于预发布版，预发布版不得高于正式版。"""
    assert update_service._is_newer_version("1.0.2", "1.0.2-rc1") is True
    assert update_service._is_newer_version("1.0.2-rc1", "1.0.2") is False
    assert update_service._is_newer_version("1.0.3-rc1", "1.0.2") is True
    assert update_service._is_newer_version("1.0.2", "1.0.2") is False


def test_safe_redirect_handler_blocks_private_redirect() -> None:
    """P0 #7: 重定向到内网/HTTP 地址必须被每跳复验拦截。"""
    handler = update_mirror_fallback._SafeHttpsRedirectHandler()
    with pytest.raises(ValueError, match="重定向目标被拒绝"):
        handler.redirect_request(None, None, 302, "Found", {}, "http://127.0.0.1:8080/evil")


def test_hek_region_id_unified_to_metropolis() -> None:
    """P0 #10: Hek 必须统一映射到 Metropolis (10000042)，而非 Molden Heath (10000028)。"""
    assert TRADE_HUB_IDS["Hek"] == 10000042
    assert 10000042 in DEFAULT_TRADE_HUB_REGION_IDS
    assert 10000028 not in DEFAULT_TRADE_HUB_REGION_IDS


def test_bom_decision_child_remaining_sec_and_stacked_bpc(tmp_path: Path) -> None:
    """P1: 子计划倒计时应传 started_at+calculated_time，且叠放 BPC 应按 quantity 计入并线数。"""
    db_file = tmp_path / "user.db"
    started = (datetime.now(UTC) - timedelta(seconds=60)).strftime("%Y-%m-%d %H:%M:%S")
    with sqlite3.connect(db_file) as conn:
        conn.execute(
            "CREATE TABLE production_plans ("
            "id INTEGER PRIMARY KEY, product_type_id INTEGER, group_number INTEGER, sub_level INTEGER, "
            "status TEXT, runs INTEGER, parallels INTEGER, source_mother_ids TEXT, "
            "started_at TEXT, calculated_time INTEGER)"
        )
        conn.execute(
            "CREATE TABLE user_blueprints (id INTEGER PRIMARY KEY, is_bpo INTEGER, runs INTEGER, quantity INTEGER)"
        )
        conn.execute("CREATE TABLE plan_blueprint_bindings (plan_id INTEGER, blueprint_id INTEGER, runs_used INTEGER)")
        conn.execute(
            "INSERT INTO production_plans VALUES (20, 587, 1, 1, 'running', 10, 3, '10', ?, 600)",
            (started,),
        )
        conn.execute("INSERT INTO user_blueprints VALUES (1, 0, 10, 3)")
        conn.execute("INSERT INTO plan_blueprint_bindings VALUES (20, 1, 30)")
        conn.commit()

    db = SimpleNamespace(connect=lambda _name: sqlite3.connect(db_file))
    children = bom_decision_service._collect_existing_child_plans(db, {"id": 10, "group_number": 1})
    assert 587 in children
    entry = children[587]
    assert entry["remaining_sec"] is not None
    assert 500 <= entry["remaining_sec"] <= 550
    assert entry["bound_count"] == 3
    assert entry["bp_ready"] is True


def test_has_parquet_history_matches_hive_partition_glob(tmp_path: Path) -> None:
    """P1 #8: has_parquet_history 与 Hive 分区查询口径对齐。"""
    (tmp_path / "stray.parquet").write_bytes(b"PAR1")
    assert history_parquet_store.has_parquet_history(tmp_path) is False
    part_dir = tmp_path / "year_month=2026-01"
    part_dir.mkdir()
    (part_dir / "part-0.parquet").write_bytes(b"PAR1")
    assert history_parquet_store.has_parquet_history(tmp_path) is True
