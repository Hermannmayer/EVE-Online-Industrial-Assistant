"""发版防呆、SDE 种子库契约、空目录冷启动与仓库资产卫生门禁测试。"""

from __future__ import annotations

import sqlite3
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.app import create_app
from scripts import build_sde_seed, check_version

REPO_ROOT = Path(__file__).resolve().parent.parent


def _build_seed_pair(
    tmp_path: Path,
    *,
    items: int = 12_000,
    systems: int = 1_000,
    stargates: int = 5_200,
    regions: int = 64,
    blueprint_products: int = 1_200,
) -> tuple[Path, Path]:
    """在临时目录构造最小可校验的 reference.db 与 blueprint.db 种子库样本。"""
    tmp_path.mkdir(parents=True, exist_ok=True)
    ref_db = tmp_path / "reference.db"
    bp_db = tmp_path / "blueprint.db"

    conn = sqlite3.connect(str(ref_db))
    try:
        conn.execute("CREATE TABLE item (type_id INTEGER PRIMARY KEY)")
        conn.execute("CREATE TABLE solar_system (solar_system_id INTEGER PRIMARY KEY)")
        conn.execute("CREATE TABLE stargate (stargate_id INTEGER PRIMARY KEY)")
        conn.execute("CREATE TABLE region (region_id INTEGER PRIMARY KEY)")
        conn.execute("CREATE TABLE market_tree (market_group_id INTEGER PRIMARY KEY)")
        conn.execute("CREATE TABLE structure_rigs (type_id INTEGER PRIMARY KEY)")
        if items:
            conn.executemany("INSERT INTO item VALUES (?)", [(i,) for i in range(1, items + 1)])
        if systems:
            conn.executemany("INSERT INTO solar_system VALUES (?)", [(30000000 + i,) for i in range(1, systems + 1)])
        if stargates:
            conn.executemany("INSERT INTO stargate VALUES (?)", [(50000000 + i,) for i in range(1, stargates + 1)])
        if regions:
            conn.executemany("INSERT INTO region VALUES (?)", [(10000000 + i,) for i in range(1, regions + 1)])
        conn.commit()
    finally:
        conn.close()

    conn = sqlite3.connect(str(bp_db))
    try:
        conn.execute("CREATE TABLE blueprint_products (blueprint_id INTEGER, product_id INTEGER)")
        conn.execute("CREATE TABLE blueprint_materials (blueprint_id INTEGER, material_id INTEGER)")
        if blueprint_products:
            conn.executemany(
                "INSERT INTO blueprint_products VALUES (?, ?)",
                [(i, i) for i in range(1, blueprint_products + 1)],
            )
        conn.commit()
    finally:
        conn.close()

    return ref_db, bp_db


def test_sde_seed_contract_accepts_complete_seed_and_rejects_missing_core_tables(tmp_path: Path) -> None:
    """种子库校验必须接受完整表集合，并在丢表或行数不足时硬失败。"""
    ok_ref, ok_bp = _build_seed_pair(tmp_path / "ok")
    counts = build_sde_seed._validate_seed_dbs(ok_ref, ok_bp)
    assert counts["item"] == 12_000
    assert counts["stargate"] == 5_200
    assert counts["region"] == 64
    assert counts["blueprint_products"] == 1_200

    cases = [
        ("missing_stargate", {"stargates": 0}, "stargate"),
        ("missing_region", {"regions": 0}, "region"),
        ("missing_system", {"systems": 0}, "solar_system"),
        ("short_items", {"items": 100}, "item"),
        ("short_blueprints", {"blueprint_products": 50}, "blueprint_products"),
    ]
    for name, overrides, expected_msg in cases:
        bad_ref, bad_bp = _build_seed_pair(tmp_path / name, **overrides)
        with pytest.raises(RuntimeError, match=expected_msg):
            build_sde_seed._validate_seed_dbs(bad_ref, bad_bp)


def test_cold_start_empty_app_root_api_smoke(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """模拟全新玩家空数据目录冷启动：核心只读接口不得抛出未捕获 500。"""
    empty_root = tmp_path / "fresh_user_root"
    empty_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("EVE_ASSISTANT_APP_ROOT", str(empty_root))

    from services.infra.database_manager import DB_PATH_MAP

    resolved_root = empty_root.resolve()
    for alias in ("ref", "mkt", "user", "bp"):
        assert Path(DB_PATH_MAP[alias]).resolve().is_relative_to(resolved_root), (
            f"DB_PATH_MAP[{alias!r}] 未响应 EVE_ASSISTANT_APP_ROOT: {DB_PATH_MAP[alias]}"
        )

    app = create_app()
    endpoints = (
        "/api/health",
        "/api/system/status",
        "/api/system/settings",
        "/api/system/init/status",
        "/api/system/startup-checks",
        "/api/system/hangars",
        "/api/system/characters",
        "/api/system/esi/status",
        "/api/inventory/items",
        "/api/market/prices",
        "/api/market/index",
        "/api/market/cart",
        "/api/commerce/trade/cart",
        "/api/ai/tools",
    )
    with TestClient(app, raise_server_exceptions=False) as client:
        app.state.ensure_deferred_routes()
        failures: list[str] = []
        for path in endpoints:
            resp = client.get(path)
            if resp.status_code >= 500:
                failures.append(f"{path} -> {resp.status_code}: {resp.text[:200]}")
        assert failures == [], "空目录冷启动核心只读接口出现 500：\n" + "\n".join(failures)


def test_repo_has_no_tracked_binary_cache_or_bulk_icon_pollution() -> None:
    """禁止把本地 SQLite 库、种子/缓存压缩包或批量图标缓存误提交进 Git 仓库。"""
    proc = subprocess.run(
        ["git", "ls-files"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    tracked = [line.strip() for line in proc.stdout.splitlines() if line.strip()]

    forbidden_exts = (".db", ".sqlite", ".sqlite3", ".zip")
    forbidden_dirs = ("cache/", "downloads/", "data/icons/", "database/")
    offenders: list[str] = []
    for rel in tracked:
        norm = rel.replace("\\", "/")
        if norm.startswith("tests/fixtures/"):
            continue
        if norm.lower().endswith(forbidden_exts) or norm.startswith(forbidden_dirs):
            offenders.append(norm)

    assert offenders == [], "仓库跟踪了禁止入库的二进制/缓存资产：\n" + "\n".join(offenders[:20])


def test_release_tag_commit_isolation_checker(monkeypatch: pytest.MonkeyPatch) -> None:
    """发版 tag 提交仅允许改动版本/文档/打包元数据，混入业务源码时必须拦截。"""
    monkeypatch.delenv("EVE_ALLOW_MIXED_RELEASE_COMMIT", raising=False)
    clean_release_files = [
        "core/version.py",
        "CHANGELOG.md",
        "pyproject.toml",
        "desktop-electron/package.json",
        "web/package.json",
        "docs/dev/changelog.md",
    ]
    assert check_version._check_release_commit_isolation(clean_release_files) == []

    mixed_files = [*clean_release_files, "services/market/logistics.py", "web/src/App.tsx"]
    assert check_version._check_release_commit_isolation(mixed_files) == [
        "services/market/logistics.py",
        "web/src/App.tsx",
    ]

    monkeypatch.setenv("EVE_ALLOW_MIXED_RELEASE_COMMIT", "1")
    assert check_version._check_release_commit_isolation(mixed_files) == []
