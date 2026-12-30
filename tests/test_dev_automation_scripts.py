"""Phase A 开发提效与发版脚本单元测试（check_all.py 与 cut_release.py）。"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from scripts import check_all, cut_release

ROOT = Path(__file__).resolve().parent.parent


def _init_temp_repo(tmp_path: Path) -> Path:
    """在临时目录构建最小可校验发版态 Git 仓库。"""
    repo = tmp_path / "repo"
    (repo / "core").mkdir(parents=True)
    (repo / "desktop-electron").mkdir(parents=True)
    (repo / "web").mkdir(parents=True)
    (repo / "scripts").mkdir(parents=True)

    (repo / "core" / "version.py").write_text('__version__ = "1.0.4"\n', encoding="utf-8")
    (repo / "pyproject.toml").write_text(
        '[project]\nname = "demo"\nversion = "1.0.4"\n',
        encoding="utf-8",
    )
    (repo / "uv.lock").write_text(
        '[[package]]\nname = "eve-industrial-assistant"\nversion = "1.0.4"\n',
        encoding="utf-8",
    )
    (repo / "CHANGELOG.md").write_text(
        "# 更新日志\n\n<!-- version list -->\n\n## v1.0.4 (2026-12-29)\n\n### Changes\n\n- init\n",
        encoding="utf-8",
    )
    (repo / "desktop-electron" / "package.json").write_text(
        json.dumps({"name": "desktop", "version": "1.0.4"}, indent=2),
        encoding="utf-8",
    )
    (repo / "desktop-electron" / "package-lock.json").write_text(
        json.dumps({"name": "desktop", "version": "1.0.4", "packages": {"": {"version": "1.0.4"}}}, indent=2),
        encoding="utf-8",
    )
    (repo / "web" / "package.json").write_text(
        json.dumps({"name": "web", "version": "0.0.0"}, indent=2),
        encoding="utf-8",
    )
    (repo / "web" / "package-lock.json").write_text(
        json.dumps({"name": "web", "version": "0.0.0", "packages": {"": {"version": "0.0.0"}}}, indent=2),
        encoding="utf-8",
    )
    shutil.copy2(ROOT / "scripts" / "check_version.py", repo / "scripts" / "check_version.py")

    subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "chore: initial 1.0.4"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "tag", "v1.0.4"], cwd=repo, check=True, capture_output=True)
    return repo


def test_cut_release_rejects_invalid_version(tmp_path: Path) -> None:
    repo = _init_temp_repo(tmp_path)
    with pytest.raises(SystemExit):
        cut_release.cut_release("v1.0.5", root=repo)
    with pytest.raises(SystemExit):
        cut_release.cut_release("1.0", root=repo)


def test_cut_release_blocks_dirty_worktree(tmp_path: Path) -> None:
    repo = _init_temp_repo(tmp_path)
    (repo / "dirty.txt").write_text("uncommitted", encoding="utf-8")
    with pytest.raises(SystemExit):
        cut_release.cut_release("1.0.5", root=repo)
    assert '__version__ = "1.0.4"' in (repo / "core" / "version.py").read_text(encoding="utf-8")


def test_cut_release_blocks_existing_tag(tmp_path: Path) -> None:
    repo = _init_temp_repo(tmp_path)
    with pytest.raises(SystemExit):
        cut_release.cut_release("1.0.4", root=repo)


def test_cut_release_dry_run_makes_zero_disk_changes(tmp_path: Path) -> None:
    repo = _init_temp_repo(tmp_path)
    rc = cut_release.cut_release("1.0.5", root=repo, dry_run=True, today="2026-12-30")
    assert rc == 0
    assert '__version__ = "1.0.4"' in (repo / "core" / "version.py").read_text(encoding="utf-8")
    tag_check = subprocess.run(["git", "tag", "-l", "v1.0.5"], cwd=repo, capture_output=True, text=True, check=True)
    assert tag_check.stdout.strip() == ""


def test_cut_release_updates_all_sources_commits_and_tags(tmp_path: Path) -> None:
    repo = _init_temp_repo(tmp_path)
    (repo / "docs").mkdir()
    (repo / "docs" / "note.md").write_text("hello\n", encoding="utf-8")
    subprocess.run(["git", "add", "docs/note.md"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "docs: add release note"], cwd=repo, check=True, capture_output=True)

    rc = cut_release.cut_release("1.0.5", root=repo, notes_from_git=True, today="2026-12-30")
    assert rc == 0
    assert '__version__ = "1.0.5"' in (repo / "core" / "version.py").read_text(encoding="utf-8")
    assert 'version = "1.0.5"' in (repo / "pyproject.toml").read_text(encoding="utf-8")
    assert 'version = "1.0.5"' in (repo / "uv.lock").read_text(encoding="utf-8")
    assert json.loads((repo / "desktop-electron" / "package.json").read_text(encoding="utf-8"))["version"] == "1.0.5"
    assert json.loads((repo / "web" / "package.json").read_text(encoding="utf-8"))["version"] == "0.0.0"

    changelog = (repo / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## v1.0.5 (2026-12-30)" in changelog
    assert "- docs: add release note" in changelog

    head_msg = subprocess.run(
        ["git", "log", "-1", "--pretty=format:%s"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert head_msg == "chore(release): 发布 v1.0.5"
    tag_out = subprocess.run(
        ["git", "describe", "--tags", "--exact-match", "HEAD"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert tag_out == "v1.0.5"


def test_check_all_fast_routing_and_full_matrix() -> None:
    py_tasks = [t.name for t in check_all.build_fast_tasks(["services/foo.py"], ROOT)]
    assert "ruff" in py_tasks
    assert "check_version" in py_tasks
    assert "pytest (targeted)" in py_tasks
    assert "web:typecheck" not in py_tasks

    web_tasks = [t.name for t in check_all.build_fast_tasks(["web/src/App.tsx"], ROOT)]
    assert "check_i18n_keys" in web_tasks
    assert "web:typecheck" in web_tasks
    assert "web:test" in web_tasks
    assert "ruff" not in web_tasks

    desktop_tasks = [t.name for t in check_all.build_fast_tasks(["desktop-electron/src/main.ts"], ROOT)]
    assert "desktop:typecheck" in desktop_tasks
    assert "desktop:test" in desktop_tasks
    assert "pytest (gates)" in desktop_tasks

    docs_tasks = [t.name for t in check_all.build_fast_tasks(["docs/dev/task-nav.md"], ROOT)]
    assert docs_tasks == ["check_docs_links"]

    clean_tasks = [t.name for t in check_all.build_fast_tasks([], ROOT)]
    assert clean_tasks == ["ruff", "check_version", "check_docs_links", "check_architecture", "check_i18n_keys"]

    full_tasks = [t.name for t in check_all.build_full_tasks(ROOT)]
    for required in (
        "ruff",
        "mypy",
        "check_version",
        "check_docs_links",
        "check_architecture",
        "check_i18n_keys",
        "pytest (full)",
        "web:typecheck",
        "web:test",
        "web:build",
        "desktop:typecheck",
        "desktop:test",
        "e2e:synthetic-smoke",
        "e2e:synthetic-playwright",
    ):
        assert required in full_tasks


def test_e2e_synthetic_smoke_passes() -> None:
    """本地强制走 CI 同款最小合成库冒烟，防止 e2e_server 建表与真实查询再次漂移。"""
    import sys

    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "e2e_server.py"), "--synthetic", "--smoke-check"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"


def test_e2e_synthetic_schema_matches_canonical(tmp_path: Path, monkeypatch) -> None:
    """合成库关键表列名集合必须与各 importer 权威 DDL 完全一致。"""
    import importlib
    import re
    import sqlite3

    monkeypatch.setenv("EVE_ASSISTANT_APP_ROOT", str(tmp_path))
    e2e_server = importlib.import_module("scripts.e2e_server")
    e2e_server._bootstrap_minimal_dbs(tmp_path)

    from services.importers import getblueprints, getindustry, getitems, getprices, getrigdata, sde_loader
    from services.market.price_history import PRICE_HISTORY_DDL

    def _cols_from_db(db_file: Path, table: str) -> set[str]:
        with sqlite3.connect(str(db_file)) as conn:
            return {str(r[1]) for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}

    def _cols_from_ddl(ddl: str, table: str) -> set[str]:
        with sqlite3.connect(":memory:") as conn:
            conn.executescript(ddl)
            return {str(r[1]) for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}

    ref_db = tmp_path / "database" / "reference.db"
    bp_db = tmp_path / "database" / "blueprint.db"
    mkt_db = tmp_path / "database" / "market.db"

    assert _cols_from_db(ref_db, "item") == _cols_from_ddl(getitems.ITEM_TABLE_DDL, "item")
    assert _cols_from_db(ref_db, "market_tree") == _cols_from_ddl(getitems.MARKET_TREE_TABLE_DDL, "market_tree")
    assert len(sde_loader.REFERENCE_TABLE_DDLS) >= 17
    for ddl in sde_loader.REFERENCE_TABLE_DDLS:
        match = re.search(r"CREATE TABLE IF NOT EXISTS\s+(\w+)", ddl, re.IGNORECASE)
        assert match is not None, f"无法从 DDL 解析表名: {ddl}"
        table_name = match.group(1)
        assert _cols_from_db(ref_db, table_name) == _cols_from_ddl(ddl, table_name), f"列集合不一致: {table_name}"
    assert _cols_from_db(ref_db, "industry_system_costs") == _cols_from_ddl(
        getindustry.INDUSTRY_SYSTEM_COSTS_DDL, "industry_system_costs"
    )
    assert _cols_from_db(ref_db, "industry_facilities") == _cols_from_ddl(
        getindustry.INDUSTRY_FACILITIES_DDL, "industry_facilities"
    )
    rig_canonical = tmp_path / "rig_canonical.db"
    getrigdata.init_db(str(rig_canonical))
    assert _cols_from_db(ref_db, "structure_rigs") == _cols_from_db(rig_canonical, "structure_rigs")

    for tbl in ("blueprint_products", "blueprint_activities", "blueprint_materials", "blueprint_skills"):
        assert _cols_from_db(bp_db, tbl) == _cols_from_ddl(getblueprints.CREATE_TABLES_SQL, tbl)

    assert _cols_from_db(mkt_db, "market_prices") == _cols_from_ddl(getprices.MARKET_PRICES_DDL, "market_prices")
    assert _cols_from_db(mkt_db, "market_volume_snapshots") == _cols_from_ddl(
        getprices.MARKET_VOLUME_SNAPSHOTS_DDL, "market_volume_snapshots"
    )
    assert _cols_from_db(mkt_db, "price_history") == _cols_from_ddl(PRICE_HISTORY_DDL, "price_history")
    assert _cols_from_db(mkt_db, "global_price_daily") == _cols_from_ddl(
        getprices.GLOBAL_PRICE_DDL, "global_price_daily"
    )


def test_check_all_e2e_flag_appends_synthetic_playwright_task() -> None:
    """--full 默认包含隔离合成库 Playwright E2E，--no-e2e 可跳过，--fast --e2e 可追加。"""
    from scripts import check_all

    full_names = [t.name for t in check_all.build_full_tasks(ROOT)]
    assert "e2e:synthetic-playwright" in full_names
    assert full_names.count("e2e:synthetic-playwright") == 1

    no_e2e_names = [t.name for t in check_all.build_full_tasks(ROOT, include_e2e=False)]
    assert "e2e:synthetic-playwright" not in no_e2e_names

    e2e_task = check_all.build_e2e_task(ROOT)
    assert e2e_task.name == "e2e:synthetic-playwright"
    assert e2e_task.env == {"E2E_FORCE_SYNTHETIC": "1"}
    assert e2e_task.cwd == ROOT / "web"

    assert check_all.main(["--full", "--no-e2e", "--dry-run"]) == 0
    assert check_all.main(["--fast", "--e2e", "--dry-run"]) == 0


def test_check_all_skip_lint_and_worker_throttling(monkeypatch) -> None:
    """验证 --skip-lint 跳过前置重复检查，且本地模式按 ~50% 核心限核、CI 模式使用 auto。"""
    from scripts import check_all

    skip_lint_names = [t.name for t in check_all.build_full_tasks(ROOT, include_e2e=False, include_lint=False)]
    for skipped in ("ruff", "mypy", "check_docs_links", "e2e:synthetic-playwright"):
        assert skipped not in skip_lint_names
    for kept in ("check_version", "check_architecture", "check_i18n_keys", "pytest (full)", "web:test", "desktop:test"):
        assert kept in skip_lint_names
    assert check_all.main(["--full", "--no-e2e", "--skip-lint", "--dry-run"]) == 0

    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setattr(check_all.os, "cpu_count", lambda: 12)
    assert check_all._resolve_pytest_workers() == "6"

    monkeypatch.setenv("CI", "true")
    assert check_all._resolve_pytest_workers() == "auto"
