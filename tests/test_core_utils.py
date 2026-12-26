"""基础工具与构建测试：日志、路径、格式化、热重载、崩溃转储、环境守卫与发布打包。"""

from __future__ import annotations

import logging
import os
import sqlite3
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

import build_release as br
from core import hot_reload, paths
from core.diagnostics import _thread_excepthook, install_background_hooks, write_crash_dump
from core.formatting import fmt_isk_exact, fmt_tag
from core.logger import log, prune_logs, prune_temp_workspaces, set_debug
from core.paths import (
    app_root,
    blueprint_db_path,
    data_dir,
    database_dir,
    database_path,
    icon_cache_dir,
    is_frozen,
    market_db_path,
    reference_db_path,
    user_db_path,
)

pytestmark = pytest.mark.fast


# ── core.formatting ──────────────────────────────────────────────


@pytest.mark.parametrize(
    ("daily_profit", "expected"),
    [
        (50_000_000, "0.5亿 S"),
        (10_000_000, "1000万 A"),
        (1_000_000, "100万 B"),
        (100_000, "10万 C"),
        (50_000, "5万 D"),
    ],
    ids=["S", "A", "B", "C", "D"],
)
def test_fmt_tag_ranks(daily_profit, expected):
    assert fmt_tag(daily_profit) == expected


def test_fmt_tag_veto_wins_over_rank():
    assert fmt_tag(100_000_000, veto="no_depth") == "✗"


def test_fmt_isk_exact_keeps_full_precision():
    assert fmt_isk_exact(1234.5) == "1,234.50"


# ── core.hot_reload ──────────────────────────────────────────────


class TestHotReload:
    @pytest.fixture(autouse=True)
    def _isolate_data_dir(self, monkeypatch, tmp_path):
        monkeypatch.setattr(hot_reload, "_DATA_DIR", tmp_path)
        monkeypatch.setattr(hot_reload, "TRIGGER_FILE", tmp_path / ".hot_reload_trigger")
        monkeypatch.setattr(hot_reload, "STATE_FILE", tmp_path / ".hot_reload_state")

    def test_write_and_read_state(self):
        state = {"version": 1, "current_page": "query", "pages": {"query": {"search_text": "test"}}}
        hot_reload.write_state(state)
        assert hot_reload.read_state() == state
        hot_reload.clear_state()
        assert hot_reload.read_state() is None

    def test_trigger_cycle(self):
        hot_reload.clear_trigger()
        assert not hot_reload.is_triggered()
        hot_reload.write_trigger()
        assert hot_reload.is_triggered()
        hot_reload.clear_trigger()
        assert not hot_reload.is_triggered()

    def test_clear_all(self):
        hot_reload.write_trigger()
        hot_reload.write_state({"k": "v"})
        hot_reload.clear_all()
        assert not hot_reload.is_triggered()
        assert hot_reload.read_state() is None


# ── core.paths ───────────────────────────────────────────────────


class TestAppRoot:
    def test_app_root_contains_project_metadata(self):
        root = app_root()
        assert os.path.isfile(os.path.join(root, "pyproject.toml"))

    def test_app_root_is_absolute(self):
        assert os.path.isabs(app_root())


class TestDatabaseDir:
    def test_database_dir_is_under_app_root(self):
        assert database_dir() == os.path.join(app_root(), "database")


class TestDatabasePaths:
    def test_all_db_paths_under_database_dir(self):
        expected = {
            reference_db_path: "reference.db",
            market_db_path: "market.db",
            user_db_path: "user.db",
            blueprint_db_path: "blueprint.db",
        }
        for fn, filename in expected.items():
            assert fn() == os.path.join(database_dir(), filename), fn.__name__


class TestDataPaths:
    def test_icon_cache_under_data_dir(self):
        assert icon_cache_dir() == os.path.join(data_dir(), "caches", "icons")


class TestFrozenBoundary:
    def test_app_root_frozen_uses_executable_dir(self, monkeypatch):
        monkeypatch.setattr("sys.frozen", True, raising=False)
        assert app_root() == os.path.dirname(sys.executable)

    def test_frozen_flag_off_by_default(self, monkeypatch):
        monkeypatch.delattr("sys.frozen", raising=False)
        assert is_frozen() is False

    def test_app_root_env_override_wins(self, monkeypatch):
        monkeypatch.setenv("EVE_ASSISTANT_APP_ROOT", "C:/fake/release/env")
        monkeypatch.setattr("sys.frozen", True, raising=False)
        assert app_root() == "C:/fake/release/env"
        assert database_dir() == os.path.join("C:/fake/release/env", "database")
        assert data_dir() == os.path.join("C:/fake/release/env", "data")

    def test_app_root_env_unset_uses_dev(self, monkeypatch):
        monkeypatch.delenv("EVE_ASSISTANT_APP_ROOT", raising=False)
        monkeypatch.delattr("sys.frozen", raising=False)
        assert app_root() == str(Path(__file__).resolve().parents[1])


class TestCompatBoundary:
    def test_database_path_differs_from_all_split_dbs(self):
        split_dbs = [
            reference_db_path(),
            market_db_path(),
            user_db_path(),
            blueprint_db_path(),
        ]
        assert database_path() not in split_dbs

    def test_database_path_is_under_database_dir(self):
        assert database_path() == os.path.join(database_dir(), "items.db")


# ── core.logger ──────────────────────────────────────────────────


def test_logger_default_level():
    assert log._logger.level == logging.DEBUG
    console_handlers = [h for h in log._logger.handlers if isinstance(h, logging.StreamHandler)]
    assert len(console_handlers) > 0
    assert console_handlers[0].level == logging.INFO


def test_file_handler_level_is_info(tmp_path, monkeypatch):
    import core.logger as logger_mod

    monkeypatch.setattr(logger_mod, "log_dir", lambda: tmp_path / "logs")
    lgr = logger_mod._Logger(name="eve-assistant-test-info")
    fhs = [h for h in lgr._logger.handlers if isinstance(h, logging.FileHandler)]
    assert fhs, "应挂载文件 handler"
    assert all(h.level == logging.INFO for h in fhs)

    lgr.info("功能运行信息")
    logfile = next(tmp_path.glob("logs/app_*.log"))
    assert "功能运行信息" in logfile.read_text(encoding="utf-8")


def test_set_debug_hits_file_handler(tmp_path, monkeypatch):
    import core.logger as logger_mod

    monkeypatch.setattr(logger_mod, "log_dir", lambda: tmp_path / "logs")
    logger_mod._Logger(name="eve-assistant-test-setdebug")

    console = next(
        h
        for h in log._logger.handlers
        if isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler)
    )
    set_debug(True)
    try:
        assert console.level == logging.DEBUG
    finally:
        set_debug(False)
        assert console.level == logging.INFO


def test_prune_logs_removes_expired_only(tmp_path):
    now = time.time()
    logs = tmp_path / "logs"
    crashes = tmp_path / "crashes"
    logs.mkdir()
    crashes.mkdir()

    old_log = logs / "app_20200101.log"
    old_log.write_text("old", encoding="utf-8")
    os.utime(old_log, (now - 20 * 86400, now - 20 * 86400))

    fresh_log = logs / "app_20260830.log"
    fresh_log.write_text("fresh", encoding="utf-8")
    os.utime(fresh_log, (now - 1 * 86400, now - 1 * 86400))

    old_crash = crashes / "crash_old.log"
    old_crash.write_text("old", encoding="utf-8")
    os.utime(old_crash, (now - 30 * 86400, now - 30 * 86400))

    keep_crash = crashes / "crash_keep.log"
    keep_crash.write_text("fresh", encoding="utf-8")
    os.utime(keep_crash, (now - 5, now - 5))

    unrelated = logs / "unrelated.txt"
    unrelated.write_text("x", encoding="utf-8")
    os.utime(unrelated, (now - 30 * 86400, now - 30 * 86400))

    removed = prune_logs(logs, crashes)

    assert removed == 2
    assert not old_log.exists()
    assert fresh_log.exists()
    assert not old_crash.exists()
    assert keep_crash.exists()
    assert unrelated.exists()


def test_prune_temp_workspaces_spares_unrelated_names_and_files(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    now = time.time()

    old_hit = tmp_path / "eve-shell-check-old"
    old_hit.mkdir()
    os.utime(old_hit, (now - 10 * 86400, now - 10 * 86400))

    fresh_hit = tmp_path / "eve-shell-check-fresh"
    fresh_hit.mkdir()

    unrelated = tmp_path / "some-other-tool"
    unrelated.mkdir()
    os.utime(unrelated, (now - 30 * 86400, now - 30 * 86400))

    same_name_file = tmp_path / "eve-shell-check-file"
    same_name_file.write_text("x", encoding="utf-8")
    os.utime(same_name_file, (now - 30 * 86400, now - 30 * 86400))

    removed = prune_temp_workspaces()

    assert removed == 1
    assert not old_hit.exists()
    assert fresh_hit.exists()
    assert unrelated.exists()
    assert same_name_file.exists()


# ── core.diagnostics ─────────────────────────────────────────────


def test_write_crash_dump_contains_header_and_traceback(tmp_path):
    try:
        raise ValueError("syndrome boom")
    except ValueError:
        exc_info = sys.exc_info()

    crash_file = write_crash_dump(exc_info, crash_dir=tmp_path)

    assert crash_file is not None
    assert crash_file.name.startswith("crash_")
    assert crash_file.name.endswith(".log")
    text = crash_file.read_text(encoding="utf-8")
    assert text.startswith("=")
    assert "崩溃转储" in text
    assert "app_version" in text
    assert "ValueError" in text
    assert "syndrome boom" in text


def test_write_crash_dump_accepts_bare_exception(tmp_path):
    crash_file = write_crash_dump(ValueError("bare"), crash_dir=tmp_path)
    assert crash_file is not None
    assert "ValueError" in crash_file.read_text(encoding="utf-8")


def test_thread_excepthook_writes_crash_file(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "crashes_dir", lambda: tmp_path / "crashes")

    captured = {}

    def spy(args):
        captured["args"] = args

    orig = threading.excepthook
    threading.excepthook = spy
    try:

        def boom():
            raise RuntimeError("thread boom")

        t = threading.Thread(target=boom)
        t.start()
        t.join()
    finally:
        threading.excepthook = orig

    assert "args" in captured, "真实线程异常应触发 threading.excepthook"
    _thread_excepthook(captured["args"])
    files = list((tmp_path / "crashes").glob("crash_*.log"))
    assert files
    assert "thread boom" in files[0].read_text(encoding="utf-8")


def test_install_background_hooks_registers_thread_excepthook(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "crashes_dir", lambda: tmp_path / "crashes")
    install_background_hooks()
    assert threading.excepthook is _thread_excepthook
    install_background_hooks()


# ── build_release ────────────────────────────────────────────────


def _make_release_src(tmp_path: Path) -> Path:
    (tmp_path / "database").mkdir()
    for name in ("reference.db", "blueprint.db", "user.db"):
        sqlite3.connect(str(tmp_path / "database" / name)).close()
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "terminology.json").write_text("{}", encoding="utf-8")
    (tmp_path / "data" / "mfg_browser_settings.json").write_text("{}", encoding="utf-8")
    (tmp_path / "data" / "sde.zip").write_bytes(b"x" * 10)
    (tmp_path / "data" / "universe_data.json").write_text("{}", encoding="utf-8")
    (tmp_path / "data" / "caches").mkdir()
    (tmp_path / "README.md").write_text("readme", encoding="utf-8")
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "EVE商人助手.exe").write_bytes(b"exe")
    return tmp_path


def _patch_release_paths(monkeypatch, src: Path, tmp_path: Path) -> Path:
    release = tmp_path / "release"
    monkeypatch.setattr(br, "PROJECT_ROOT", str(src))
    monkeypatch.setattr(br, "DIST_DIR", str(src / "dist"))
    monkeypatch.setattr(br, "BUILD_EXE_DIR", str(src / "build_exe"))
    monkeypatch.setattr(br, "RELEASE_DIR", str(release))
    return release


def test_organize_release_copies_whitelist_only(tmp_path, monkeypatch):
    src = _make_release_src(tmp_path)
    release = _patch_release_paths(monkeypatch, src, tmp_path)

    br.organize_release()

    assert sorted(p.name for p in (release / "database").iterdir()) == ["blueprint.db", "reference.db"]
    assert sorted(p.name for p in (release / "data").iterdir()) == [
        "mfg_browser_settings.json",
        "terminology.json",
    ]
    assert (release / "EVE商人助手.exe").exists()
    assert (release / "README.md").exists()


def test_organize_release_fails_without_template_db(tmp_path, monkeypatch):
    src = _make_release_src(tmp_path)
    (src / "database" / "reference.db").unlink()
    _patch_release_paths(monkeypatch, src, tmp_path)

    with pytest.raises(SystemExit):
        br.organize_release()


def test_organize_release_fails_without_whitelisted_data_file(tmp_path, monkeypatch):
    src = _make_release_src(tmp_path)
    (src / "data" / "terminology.json").unlink()
    _patch_release_paths(monkeypatch, src, tmp_path)

    with pytest.raises(SystemExit):
        br.organize_release()


def test_organize_release_checkpoints_wal_before_copy(tmp_path, monkeypatch):
    src = _make_release_src(tmp_path)
    db = src / "database" / "reference.db"
    db.unlink()
    conn = sqlite3.connect(str(db))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("CREATE TABLE t (v INTEGER)")
    conn.execute("INSERT INTO t VALUES (1)")
    conn.commit()
    try:
        release = _patch_release_paths(monkeypatch, src, tmp_path)
        br.organize_release()

        copied = sqlite3.connect(str(release / "database" / "reference.db"))
        try:
            assert copied.execute("SELECT count(*) FROM t").fetchone()[0] == 1
        finally:
            copied.close()
    finally:
        conn.close()
